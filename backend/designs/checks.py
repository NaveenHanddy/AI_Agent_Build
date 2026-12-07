"""Code checks on design content (docs/DESIGN_AGENTS.md). They run on agent output (the problems
go back to the model once) and on every edit. Each returns a list of readable problems."""
import re

MERMAID_MAX = 20000
_FORBIDDEN = [
    (re.compile(r"(?i)\bclick\b"), "click callbacks"),
    (re.compile(r"%%\s*\{"), "%%{init} directives"),
    (re.compile(r"<\s*[A-Za-z/!?]"), "HTML"),
    (re.compile(r"(?i)javascript\s*:"), "javascript: links"),
    (re.compile(r"(?i)\bhref\b"), "links"),
    (re.compile(r"(?i)\bcall\s+\w+\s*\("), "callbacks"),
]
# A flowchart node with a label: A[Label], A(Label), A((Label)), A{Label}, A[(Label)], A[["Label"]] ...
_NODE = re.compile(r"\b([A-Za-z_][\w-]*)\s*[\[\(\{>]+\s*\"?([^\]\)\}\"\n]+?)\"?\s*[\]\)\}]+")


def norm(name: str) -> str:
    return " ".join(name.split()).casefold()


def duplicates(names) -> list[str]:
    seen, dupes = set(), []
    for name in names:
        key = norm(name)
        if key in seen and name not in dupes:
            dupes.append(name)
        seen.add(key)
    return dupes


def check_mermaid(text: str, expected: str, where: str) -> list[str]:
    errors = []
    first = next((line.strip() for line in text.splitlines() if line.strip()), "")
    if not first.split(maxsplit=1) or first.split(maxsplit=1)[0] not in ({"flowchart", "graph"} if expected == "flowchart" else {expected}):
        errors.append(f"{where}: must start with '{expected}'.")
    if len(text) > MERMAID_MAX:
        errors.append(f"{where}: longer than {MERMAID_MAX} characters.")
    for pattern, label in _FORBIDDEN:
        if pattern.search(text):
            errors.append(f"{where}: {label} are not allowed.")
    return errors


def flowchart_labels(text: str) -> list[str]:
    labels = []
    for line in text.splitlines()[1:]:
        stripped = line.strip()
        if not stripped or stripped.startswith(("subgraph", "end", "%%", "classDef", "class ", "style", "linkStyle", "direction", "click")):
            continue
        labels += [m.group(2).strip() for m in _NODE.finditer(stripped)]
    return labels


def check_codes(sections: dict[str, list[dict]], uncovered: list[dict], active: set[str], to_cover: set[str]) -> list[str]:
    """Requirement codes are valid and active; every functional and non-functional code is
    covered by some section, or listed in uncovered_requirements with a reason."""
    errors, covered = [], set()
    for label, items in sections.items():
        for item in items:
            for code in item.get("requirement_codes", []):
                if code not in active:
                    errors.append(f"{label} '{item.get('name') or item.get('item') or item.get('id')}': unknown or removed requirement code {code}.")
                covered.add(code)
    listed = set()
    for entry in uncovered:
        if entry["code"] not in active:
            errors.append(f"uncovered_requirements: unknown or removed requirement code {entry['code']}.")
        listed.add(entry["code"])
    missing = sorted(to_cover - covered - listed)
    if missing:
        errors.append(
            "These requirements are neither covered nor listed in uncovered_requirements with a reason: "
            + ", ".join(missing) + "."
        )
    return errors


def architecture_checks(content: dict, active: set[str], to_cover: set[str]) -> list[str]:
    errors = []
    components = content.get("components", [])
    integrations = content.get("integrations", [])
    infrastructure = content.get("infrastructure", [])
    for label, names in (
        ("component", [c["name"] for c in components]),
        ("integration", [i["name"] for i in integrations]),
        ("infrastructure item", [i["item"] for i in infrastructure]),
        ("decision", [d["title"] for d in content.get("decisions", [])]),
    ):
        for name in duplicates(names):
            errors.append(f"Duplicate {label} name: {name}.")

    known = {norm(c["name"]) for c in components}
    for entry in content.get("low_level", []):
        if norm(entry["component"]) not in known:
            errors.append(f"low_level names a component that does not exist: {entry['component']}.")

    diagrams = content.get("diagrams", [])
    for kind in ("component", "data_flow"):
        if not any(d["kind"] == kind for d in diagrams):
            errors.append(f"At least one {kind} diagram is required.")
    nameable = known | {norm(i["name"]) for i in integrations}
    for n, diagram in enumerate(diagrams, start=1):
        where = f"Diagram {n} ({diagram['title']})"
        errors += check_mermaid(diagram["mermaid"], "flowchart", where)
        if diagram["kind"] == "component":
            unknown = sorted({label for label in flowchart_labels(diagram["mermaid"]) if norm(label) not in nameable})
            if unknown:
                errors.append(f"{where}: names components that do not exist: {', '.join(unknown)}.")

    errors += check_codes(
        {"component": components, "integration": integrations, "infrastructure": infrastructure},
        content.get("uncovered_requirements", []), active, to_cover,
    )
    return errors
