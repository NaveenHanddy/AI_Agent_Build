"""Change requests (AR-04, task 22): which parts of the approved designs a new requirement
version affects, and the rule that an update changes only those parts.

`stale_sections` on an approved design is a list of entries:
- {"section": "CMP-002", "reason": ..., "requirement_codes": [...]}: a section whose
  requirement_codes include a code that was changed or removed.
- {"section": "document", "scope": "additions", "reason": ..., "requirement_codes": [...]}:
  new requirement codes to design; existing sections stay as they are.
- {"section": "document", "scope": "all", "reason": ...}: the architecture a database design
  was made from changed, so any part of it may change.
Marking a design stale never changes its content: the update is a new draft based on it.
"""
from designs.ids import SECTIONS
from designs.models import DesignVersion

APPROVED = DesignVersion.Status.APPROVED
ITEM_FIELDS = (
    "type", "module", "title", "description", "priority", "source", "acceptance_criteria", "metric", "target", "unit",
)


def _active_items(version) -> dict[str, dict]:
    from requirements.models import RequirementItem

    return {
        i.code: {f: getattr(i, f) for f in ITEM_FIELDS}
        for i in version.items.filter(status=RequirementItem.Status.ACTIVE)
    }


def code_changes(old_version, new_version) -> dict[str, list[str]]:
    """Codes changed, removed and added between two requirement versions (active items)."""
    before, after = _active_items(old_version), _active_items(new_version)
    return {
        "changed": sorted(c for c in set(before) & set(after) if before[c] != after[c]),
        "removed": sorted(set(before) - set(after)),
        "added": sorted(set(after) - set(before)),
    }


def stale_entries(design: DesignVersion, new_version) -> list[dict]:
    changes = code_changes(design.requirement_version, new_version)
    touched = set(changes["changed"]) | set(changes["removed"])
    entries = []
    for key, _, field in SECTIONS[design.kind]:
        for item in design.content.get(key, []):
            codes = sorted(touched & set(item.get("requirement_codes", [])))
            if codes:
                entries.append({
                    "section": item["id"],
                    "reason": f"{item[field]}: requirements changed or removed ({', '.join(codes)}).",
                    "requirement_codes": codes,
                })
    if changes["added"]:
        entries.append({
            "section": "document", "scope": "additions",
            "reason": f"New requirements to design: {', '.join(changes['added'])}.",
            "requirement_codes": changes["added"],
        })
    return entries


def _architecture_note(design: DesignVersion) -> list[dict]:
    return [e for e in design.stale_sections or [] if e.get("section") == "document" and e.get("scope") == "all"]


def mark_for_requirement_approval(new_version) -> list[DesignVersion]:
    """Called inside the approval of a requirement version: the latest approved design of each
    kind made from an earlier version gets its stale sections (recomputed against that design's
    own requirement version, so several approvals in a row add up). A database design also goes
    stale when its architecture does."""
    from audit.services import record_for_project_id

    marked = []
    architecture_stale = False
    for kind in (DesignVersion.Kind.ARCHITECTURE, DesignVersion.Kind.DATABASE):
        design = (
            DesignVersion.objects.select_for_update()
            .filter(project_id=new_version.project_id, kind=kind, status=APPROVED)
            .order_by("-number").first()
        )
        if design is None or design.requirement_version_id == new_version.id:
            continue
        entries = stale_entries(design, new_version)
        if kind == DesignVersion.Kind.ARCHITECTURE:
            architecture_stale = bool(entries)
        else:
            entries += _architecture_note(design)
            if architecture_stale and not _architecture_note(design):
                entries.append({"section": "document", "scope": "all",
                                "reason": "The architecture it was made from is out of date.", "requirement_codes": []})
        design.stale_sections = entries
        design.save(update_fields=["stale_sections", "updated_at"])
        record_for_project_id("design.marked_stale", design.project_id, design_id=design.id, kind=kind,
                              number=design.number, sections=len(entries))
        marked.append(design)
    return marked


def mark_database_for_architecture(architecture: DesignVersion) -> None:
    """Called when an architecture is approved: the latest approved database design made from
    an earlier architecture may change anywhere."""
    from audit.services import record_for_project_id

    database = (
        DesignVersion.objects.select_for_update()
        .filter(project_id=architecture.project_id, kind=DesignVersion.Kind.DATABASE, status=APPROVED)
        .order_by("-number").first()
    )
    if database is None or database.architecture_version_id == architecture.id or _architecture_note(database):
        return
    if database.architecture_version and database.architecture_version.content == architecture.content:
        return  # The same architecture carried over to a new requirement version.
    database.stale_sections = [*(database.stale_sections or []), {
        "section": "document", "scope": "all",
        "reason": f"Architecture v{architecture.number} was approved after it.", "requirement_codes": [],
    }]
    database.save(update_fields=["stale_sections", "updated_at"])
    record_for_project_id("design.marked_stale", database.project_id, design_id=database.id, kind=database.kind,
                          number=database.number, sections=len(database.stale_sections))


def changeable_ids(design: DesignVersion) -> set[str] | None:
    """Ids of the sections an update may change; None when anything may change."""
    entries = design.stale_sections or []
    if any(e.get("scope") == "all" for e in entries):
        return None
    return {e["section"] for e in entries if e["section"] != "document"}


def unchanged_errors(kind: str, output: dict, base: DesignVersion, all_contents: list[dict]) -> list[str]:
    """Sections of the approved design that are not stale must come back unchanged: same id
    (matched by name) and same content."""
    import copy

    from designs.ids import assign_from_model

    allowed = changeable_ids(base)
    if allowed is None:
        return []
    preview = assign_from_model(copy.deepcopy(output), kind, base.content, all_contents)
    errors = []
    for key, _, field in SECTIONS[kind]:
        returned = {i["id"]: i for i in preview.get(key, [])}
        for item in base.content.get(key, []):
            if item["id"] in allowed:
                continue
            new = returned.get(item["id"])
            if new is None:
                errors.append(f"{key}: {item[field]} ({item['id']}) is not out of date and must be kept, with the same name.")
            elif {k: v for k, v in new.items() if k != "id"} != {k: v for k, v in item.items() if k != "id"}:
                errors.append(f"{key}: {item[field]} ({item['id']}) is not out of date and must come back unchanged.")
    return errors
