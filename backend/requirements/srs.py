"""SRS markdown for a version (FR-004: structured, organised by module, unique IDs).

All text from users or the model is escaped (docs/SECURITY.md: escape model output): HTML
special characters become entities and markdown syntax characters are backslash-escaped,
so rendering the document cannot create raw HTML, links, images or headings from content.
"""
import html
import re

from requirements.models import RequirementItem, RequirementVersion

_MD_CHARS = re.compile(r"([\\`*_\[\]()#!|~{}])")
_LINE_START = re.compile(r"(?m)^(\s*)([-+=>]|\d+\.)")

TYPE_SECTIONS = [
    (RequirementItem.Type.FUNCTIONAL, "Functional requirements"),
    (RequirementItem.Type.NON_FUNCTIONAL, "Non-functional requirements"),
    (RequirementItem.Type.BUSINESS_RULE, "Business rules"),
    (RequirementItem.Type.TECHNICAL, "Technical requirements"),
]
NONE = "_None._"


def esc(text) -> str:
    """Escape user or model text for markdown."""
    text = html.escape(str(text), quote=False)
    text = _MD_CHARS.sub(r"\\\1", text)
    return _LINE_START.sub(lambda m: m.group(1) + "\\" + m.group(2), text)


def esc_inline(text) -> str:
    """Escape, and keep it on one line (for list items and headings)."""
    return esc(" ".join(str(text).split()))


def _item(item: RequirementItem) -> list[str]:
    source = "Stated" if item.source == "stated" else "Inferred (not stated in the original text)"
    lines = [
        f"#### {item.code}: {esc_inline(item.title)}",
        "",
        esc(item.description.strip()),
        "",
        f"- **Priority:** {item.priority.capitalize()}",
        f"- **Source:** {source}",
    ]
    if item.module:
        lines.append(f"- **Module:** {esc_inline(item.module)}")
    if item.type == RequirementItem.Type.NON_FUNCTIONAL:
        if item.metric and item.target:
            # Escaped as one string: a value like "99.9" must not be read as a list number.
            target = " ".join(part for part in (item.target, item.unit) if part)
            lines.append(f"- **Target:** {esc_inline(f'{item.metric}: {target}')}")
        else:
            lines.append("- **Target:** *needs a measurable target*")
    if item.acceptance_criteria:
        lines += ["", "**Acceptance criteria**", ""]
        lines += [f"{n}. {esc_inline(c)}" for n, c in enumerate(item.acceptance_criteria, start=1)]
    return lines + [""]


def build_srs(version: RequirementVersion) -> str:
    from requirements.services import latest_approval

    content = version.content or {}
    items = list(version.items.all())
    active = [i for i in items if i.status == RequirementItem.Status.ACTIVE]
    removed = [i for i in items if i.status == RequirementItem.Status.REMOVED]

    out = [f"# Software Requirements Specification: {esc_inline(version.project.name)}", ""]
    out.append(f"- **Version:** {version.number}")
    approval = latest_approval(version) if version.status == RequirementVersion.Status.APPROVED else None
    if approval:
        when = approval.created_at.strftime("%Y-%m-%d %H:%M UTC")
        out.append(f"- **Status:** Approved by {esc_inline(approval.user.username)} on {when}")
        if approval.comment:
            out.append(f"- **Approval comment:** {esc_inline(approval.comment)}")
    else:
        out.append("- **Status:** Draft (not approved)")
    if version.based_on_id:
        out.append(f"- **Based on:** version {version.based_on.number}")
    out.append("")

    section = 1
    out += [f"## {section}. Overview", "", esc(content.get("overview", "").strip()) or NONE, ""]

    section += 1
    out += [f"## {section}. Modules", ""]
    modules = content.get("modules") or []
    out += [
        f"- **{esc_inline(m['name'])}**" + (f": {esc_inline(m['description'])}" if m.get("description") else "")
        for m in modules
    ] or [NONE]
    out.append("")

    for item_type, title in TYPE_SECTIONS:
        section += 1
        out += [f"## {section}. {title}", ""]
        of_type = [i for i in active if i.type == item_type]
        if not of_type:
            out += [NONE, ""]
            continue
        if item_type == RequirementItem.Type.FUNCTIONAL:
            # Organised by module, in the order modules first appear.
            groups: dict[str, list[RequirementItem]] = {}
            for item in of_type:
                groups.setdefault(item.module or "General", []).append(item)
            for module, group in groups.items():
                out += [f"### {esc_inline(module)}", ""]
                for item in group:
                    out += _item(item)
        else:
            for item in of_type:
                out += _item(item)

    for key, title in (("dependencies", "Dependencies"), ("assumptions", "Assumptions")):
        section += 1
        values = content.get(key) or []
        out += [f"## {section}. {title}", ""] + ([f"- {esc_inline(v)}" for v in values] or [NONE]) + [""]

    section += 1
    out += [f"## {section}. Open questions", ""]
    questions = content.get("clarification_questions") or []
    for q in questions:
        line = f"- **{esc_inline(q['id'])}.** {esc_inline(q['question'])}"
        if q.get("why_it_matters"):
            line += f" _Why it matters:_ {esc_inline(q['why_it_matters'])}"
        out.append(line)
    out += ([] if questions else [NONE]) + [""]

    if removed:
        out += ["## Appendix: Removed in this version", ""]
        out += [f"- {i.code}: {esc_inline(i.title)}" for i in removed] + [""]

    return "\n".join(out).rstrip() + "\n"
