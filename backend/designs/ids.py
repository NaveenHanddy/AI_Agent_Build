"""Stable section ids (docs/DESIGN_AGENTS.md): CMP-001, INT-001, INF-001, DEC-001, ENT-001,
TBL-001. The application assigns them, not the model; they are kept across versions and never
reused within a project."""
import re

from designs.checks import norm

# kind -> [(content key, id prefix, field that names the item)]
SECTIONS = {
    "architecture": [
        ("components", "CMP", "name"),
        ("integrations", "INT", "name"),
        ("infrastructure", "INF", "item"),
        ("decisions", "DEC", "title"),
    ],
    "database": [
        ("entities", "ENT", "name"),
        ("tables", "TBL", "name"),
    ],
}
_ID = re.compile(r"^([A-Z]{3})-(\d+)$")


def highest_numbers(contents: list[dict], kind: str) -> dict[str, int]:
    highest = {prefix: 0 for _, prefix, _ in SECTIONS[kind]}
    for content in contents:
        for key, prefix, _ in SECTIONS[kind]:
            for item in content.get(key, []):
                m = _ID.match(item.get("id") or "")
                if m and m.group(1) == prefix:
                    highest[prefix] = max(highest[prefix], int(m.group(2)))
    return highest


def assign_from_model(content: dict, kind: str, previous: dict | None, all_contents: list[dict]) -> dict:
    """Agent output: ids from the model are ignored. An item named like an item of the previous
    design keeps that item's id; anything else gets the next free id."""
    highest = highest_numbers(all_contents, kind)
    for key, prefix, field in SECTIONS[kind]:
        earlier = {norm(i[field]): i.get("id") for i in (previous or {}).get(key, []) if i.get("id")}
        used = set()
        for item in content.get(key, []):
            item_id = earlier.get(norm(item[field]))
            if item_id and item_id not in used:
                item["id"] = item_id
            else:
                highest[prefix] += 1
                item["id"] = f"{prefix}-{highest[prefix]:03d}"
            used.add(item["id"])
    return content


def assign_for_edit(content: dict, kind: str, current: dict, all_contents: list[dict]) -> tuple[dict, list[str]]:
    """An edit: items keep the ids they were sent with, which must belong to the version being
    edited; new items (no id) get the next free id. Returns (content, problems)."""
    highest = highest_numbers(all_contents, kind)
    errors = []
    for key, prefix, field in SECTIONS[kind]:
        allowed = {i.get("id") for i in current.get(key, []) if i.get("id")}
        used = set()
        for item in content.get(key, []):
            item_id = item.get("id") or ""
            if item_id:
                if item_id not in allowed:
                    errors.append(f"{key}: unknown id {item_id}. Leave the id empty for a new item.")
                elif item_id in used:
                    errors.append(f"{key}: id {item_id} is used twice.")
                used.add(item_id)
            else:
                highest[prefix] += 1
                item["id"] = f"{prefix}-{highest[prefix]:03d}"
    return content, errors
