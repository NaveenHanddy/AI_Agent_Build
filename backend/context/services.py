"""Project context (FR-019, task 18): entries, the input each agent gets, and input hashes.

Every query here is filtered by project: an agent of one project never sees another
project's context. Callers check the user's access first (context.access, projects.access).
"""
import hashlib
import json
from typing import Optional

from django.db import transaction

from audit.services import record
from context.models import ContextEntry
from projects.models import Project

Kind = ContextEntry.Kind
WRITABLE_KINDS = (Kind.STANDARD, Kind.TECHNOLOGY)  # Kinds people add; the others are automatic.
TITLE_MAX = 200
CONTENT_MAX = 20000
MAX_ACTIVE_ENTRIES = 200
TRUNCATED = "\n[... shortened]"


class ContextError(Exception):
    def __init__(self, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def _clean(title: str, content: str) -> tuple[str, str]:
    title, content = " ".join(title.split()), content.strip()
    if not title or not content:
        raise ContextError("A context entry needs a title and content.")
    if len(title) > TITLE_MAX:
        raise ContextError(f"The title is longer than {TITLE_MAX} characters.")
    if len(content) > CONTENT_MAX:
        raise ContextError(f"The content is longer than {CONTENT_MAX} characters.")
    return title, content


def _check_writable(project: Project) -> None:
    if project.status == Project.Status.ARCHIVED:
        raise ContextError("Archived projects cannot be changed.", 409)


def _check_room(project: Project) -> None:
    if ContextEntry.objects.filter(project=project, active=True).count() >= MAX_ACTIVE_ENTRIES:
        raise ContextError(f"A project can have at most {MAX_ACTIVE_ENTRIES} active context entries.")


def add_entry(project: Project, user, kind: str, title: str, content: str) -> ContextEntry:
    if kind not in WRITABLE_KINDS:
        raise ContextError("Only standard and technology entries can be added by hand.")
    title, content = _clean(title, content)
    with transaction.atomic():
        project = Project.objects.select_for_update().get(pk=project.pk)
        _check_writable(project)
        _check_room(project)
        entry = ContextEntry.objects.create(project=project, kind=kind, title=title, content=content, created_by=user)
        record("context.added", user=user, project=project, entry_id=entry.id, kind=kind)
    return entry


def update_entry(entry: ContextEntry, user, title=None, content=None, active=None) -> ContextEntry:
    """Change an entry's text or switch it on or off. The version it came from never changes."""
    with transaction.atomic():
        project = Project.objects.select_for_update().get(pk=entry.project_id)
        _check_writable(project)
        locked = ContextEntry.objects.select_for_update().get(pk=entry.pk)
        new_title, new_content = _clean(
            locked.title if title is None else title, locked.content if content is None else content
        )
        fields = [name for name, old, new in (("title", locked.title, new_title), ("content", locked.content, new_content)) if old != new]
        locked.title, locked.content = new_title, new_content
        if active is not None and active != locked.active:
            if active:
                _check_room(project)
            locked.active = active
            fields.append("active")
        if fields:
            locked.save(update_fields=[*fields, "updated_at"])
            action = "context.deactivated" if fields == ["active"] and not locked.active else "context.updated"
            record(action, user=user, project=project, entry_id=locked.id, kind=locked.kind, fields=fields)
    return locked


# --- Automatic entries -------------------------------------------------------------------


def _shorten(text: str) -> str:
    return text if len(text) <= CONTENT_MAX else text[: CONTENT_MAX - len(TRUNCATED)] + TRUNCATED


def requirements_summary(version) -> str:
    from requirements.models import RequirementItem

    content = version.content or {}
    lines = [f"Overview: {content.get('overview', '').strip() or '(none)'}"]
    modules = [m.get("name", "") for m in content.get("modules") or []]
    if modules:
        lines.append(f"Modules: {', '.join(modules)}")
    lines.append("Requirements:")
    for item in version.items.filter(status=RequirementItem.Status.ACTIVE):
        target = f" [target: {item.metric} {item.target} {item.unit}]".rstrip() if item.metric else ""
        lines.append(f"- {item.code} ({item.priority}): {item.title}{target}")
    return _shorten("\n".join(lines))


def record_requirement_approval(version, user) -> ContextEntry:
    """Called inside the approval transaction: the approved version becomes the project's
    requirements context, replacing the entry of the version approved before it."""
    ContextEntry.objects.filter(project_id=version.project_id, kind=Kind.REQUIREMENTS, active=True).update(active=False)
    return ContextEntry.objects.create(
        project_id=version.project_id,
        kind=Kind.REQUIREMENTS,
        title=f"Approved requirements v{version.number}",
        content=requirements_summary(version),
        source_requirement_version=version,
        created_by=user,
    )


def record_design_approval(design, user) -> list[ContextEntry]:
    """Called inside the approval transaction of an architecture: its technology stack and
    decisions become the project's architecture_decision context, replacing those of the
    architecture approved before it."""
    if design.kind != "architecture":
        return []
    ContextEntry.objects.filter(project_id=design.project_id, kind=Kind.ARCHITECTURE_DECISION, active=True).exclude(
        source_design_version__isnull=True
    ).update(active=False)
    content = design.content or {}
    entries = []
    stack = content.get("technology_stack") or []
    if stack:
        lines = [f"- {t['layer']}: {t['choice']} ({t['reason']})" for t in stack]
        entries.append(("Technology stack (architecture v%d)" % design.number, "\n".join(lines)))
    for decision in content.get("decisions") or []:
        text = f"{decision['decision']}\nReason: {decision['reason']}"
        if decision.get("alternatives"):
            text += f"\nAlternatives considered: {', '.join(decision['alternatives'])}"
        entries.append((f"{decision.get('id', '')}: {decision['title']}".strip(": ")[:TITLE_MAX], text))
    return [
        ContextEntry.objects.create(
            project_id=design.project_id, kind=Kind.ARCHITECTURE_DECISION, title=title[:TITLE_MAX],
            content=_shorten(text), source_design_version=design, created_by=user,
        )
        for title, text in entries
    ]


# --- Agent input ----------------------------------------------------------------------------


def latest_approved_requirements(project_id: int):
    from requirements.models import RequirementVersion

    return (
        RequirementVersion.objects.filter(project_id=project_id, status=RequirementVersion.Status.APPROVED)
        .order_by("-number")
        .first()
    )


def requirement_input(version) -> dict:
    from requirements.models import RequirementItem

    content = version.content or {}
    return {
        "id": version.id,
        "number": version.number,
        "overview": content.get("overview", ""),
        "modules": content.get("modules") or [],
        "items": [
            {
                "code": i.code, "type": i.type, "module": i.module, "title": i.title, "description": i.description,
                "priority": i.priority, "source": i.source, "acceptance_criteria": i.acceptance_criteria,
                "metric": i.metric, "target": i.target, "unit": i.unit,
            }
            for i in version.items.filter(status=RequirementItem.Status.ACTIVE)
        ],
    }


def active_context(project_id: int, exclude_kinds=(Kind.REQUIREMENTS,)) -> list[dict]:
    """Active entries of one project. The requirements entry is left out by default: agents get
    the approved version itself."""
    entries = ContextEntry.objects.filter(project_id=project_id, active=True).exclude(kind__in=exclude_kinds)
    return [
        {"id": e.id, "kind": e.kind, "title": e.title, "content": e.content}
        for e in entries.order_by("kind", "id")
    ]


def build_for(agent: str, project: Project, sources: Optional[dict] = None) -> dict:
    """Everything an agent needs for one run of `project`, as plain data.

    `sources` may name `requirement_version_id` (it must be an approved version of this
    project; default: the latest approved one). The database agent also gets the approved
    architecture (`architecture_version_id`, default: the latest approved one). Later tasks add
    earlier designs. Raises ContextError if something required is missing.
    """
    from requirements.models import RequirementVersion

    sources = sources or {}
    version_id = sources.get("requirement_version_id")
    if version_id is not None:
        version = RequirementVersion.objects.filter(
            pk=version_id, project=project, status=RequirementVersion.Status.APPROVED
        ).first()
    else:
        version = latest_approved_requirements(project.id)
    if version is None:
        raise ContextError("Approve a requirement version first.", 409)
    data = {
        "agent": agent,
        "project": {"id": project.id, "name": project.name, "description": project.description},
        "requirements": requirement_input(version),
        "context": active_context(project.id),
        "sources": {"requirement_version_id": version.id},
    }
    if agent == "database_design":
        architecture = _approved_architecture(project, sources.get("architecture_version_id"))
        data["architecture"] = architecture_input(architecture)
        data["sources"]["architecture_version_id"] = architecture.id
    if sources.get("base_design_id"):
        data.update(_change_request(project, sources["base_design_id"], version))
        data["sources"]["base_design_id"] = sources["base_design_id"]
    return data


def _change_request(project: Project, design_id: int, version) -> dict:
    """For a change request (task 22): the approved design being updated, its stale sections and
    the requirement codes changed since it was made."""
    from designs.models import DesignVersion
    from designs.stale import code_changes

    base = DesignVersion.objects.filter(pk=design_id, project=project, status="approved").first()
    if base is None:
        raise ContextError("The design to update was not found or is not approved.", 409)
    return {
        "design": {"id": base.id, "kind": base.kind, "number": base.number, "content": base.content},
        "changes": {"stale_sections": base.stale_sections or [], **code_changes(base.requirement_version, version)},
    }

def _approved_architecture(project: Project, design_id=None):
    from designs.models import DesignVersion

    designs = DesignVersion.objects.filter(project=project, kind="architecture", status="approved")
    design = designs.filter(pk=design_id).first() if design_id else designs.order_by("-number").first()
    if design is None:
        raise ContextError("Approve an architecture first.", 409)
    return design


def architecture_input(design) -> dict:
    content = design.content or {}
    return {
        "id": design.id,
        "number": design.number,
        "overview": content.get("overview", ""),
        "technology_stack": content.get("technology_stack", []),
        "components": [
            {"id": c.get("id"), "name": c["name"], "type": c["type"], "responsibility": c["responsibility"],
             "requirement_codes": c.get("requirement_codes", [])}
            for c in content.get("components", [])
        ],
        "decisions": [{"title": d["title"], "decision": d["decision"]} for d in content.get("decisions", [])],
    }


def input_hash(data, prompt_version: str, model: str) -> str:
    """sha256 of an agent's assembled input with the prompt version and model (AR-07)."""
    payload = json.dumps(
        {"input": data, "prompt_version": prompt_version, "model": model},
        sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def find_reusable(agent: str, project_id: int, digest: str, exclude_id: Optional[int] = None):
    """The latest succeeded run of the same agent in the same project with the same input."""
    from agents.models import AgentExecution

    runs = AgentExecution.objects.filter(
        project_id=project_id, agent=agent, input_hash=digest, status=AgentExecution.Status.SUCCEEDED
    )
    if exclude_id is not None:
        runs = runs.exclude(pk=exclude_id)
    return runs.order_by("-finished_at", "-id").first()
