"""Rendering a design agent's input as tagged text blocks (docs/DESIGN_AGENTS.md: inputs are
data, never instructions). The whole text is masked before any model call."""
import json
import re

from ai_models.types import Message

_TAG = re.compile(r"<\s*/?\s*(requirements|context|design|architecture|changes|answers)\s*>", re.IGNORECASE)


def neutralise_tags(text: str) -> str:
    """Stop data from closing or opening our blocks."""
    return _TAG.sub(lambda m: f"[{m.group(1).lower()} tag removed]", str(text))


def render_requirements(data: dict) -> str:
    project, req = data["project"], data["requirements"]
    lines = [f"Project: {project['name']}"]
    if project.get("description"):
        lines.append(f"Description: {project['description']}")
    lines.append(f"Approved requirement version: {req['number']}")
    if req.get("overview"):
        lines.append(f"Overview: {req['overview']}")
    for module in req.get("modules") or []:
        lines.append(f"Module: {module.get('name', '')}: {module.get('description', '')}".rstrip(": "))
    lines.append("Requirements:")
    for item in req["items"]:
        line = f"- {item['code']} [{item['type']}, {item['priority']}, {item['source']}]"
        if item.get("module"):
            line += f" ({item['module']})"
        line += f" {item['title']}: {item['description']}"
        if item.get("metric"):
            line += f" Target: {item['metric']} {item['target']} {item['unit']}".rstrip()
        if item.get("acceptance_criteria"):
            line += " Acceptance: " + "; ".join(item["acceptance_criteria"])
        lines.append(" ".join(line.split()))
    return "\n".join(lines)


def render_context(data: dict) -> str:
    entries = data.get("context") or []
    if not entries:
        return "(none)"
    return "\n\n".join(f"[{e['kind']}] {e['title']}\n{e['content']}" for e in entries)


def block(tag: str, text: str) -> str:
    return f"<{tag}>\n{neutralise_tags(text)}\n</{tag}>"


def json_block(tag: str, value) -> str:
    return block(tag, json.dumps(value, ensure_ascii=False, indent=1))


def build_messages(system_prompt: str, text: str, errors: list[str] | None = None) -> list[Message]:
    messages = [Message("system", system_prompt), Message("user", text)]
    if errors:
        problems = "\n".join(f"- {e}" for e in errors[:30])
        messages.append(Message(
            "user",
            "Your previous answer was rejected for these reasons:\n"
            f"{problems}\n"
            "Return a corrected, complete answer that follows the schema and the rules.",
        ))
    return messages
