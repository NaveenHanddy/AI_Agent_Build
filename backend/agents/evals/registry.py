"""Which agents have an evaluation set, and which check types each agent's cases may use.

An agent joins by shipping `agents/<package>/eval_set.py`, which calls `register_agent` and
`register_check`. The shared runner finds these files itself (`discover`), so a new agent adds
its cases and checks without editing the runner. A file that fails to import stops the run with
a clear error: a broken evaluation set is never skipped silently.
"""
import importlib
import importlib.util
import pkgutil
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Union

from pydantic import BaseModel

EVAL_SET_MODULE = "eval_set"


class EvalSetError(Exception):
    """An evaluation set could not be loaded, or an agent or check type is unknown."""


@dataclass
class CheckType:
    name: str
    spec: type[BaseModel]  # validates the check's JSON; must have `type` and a `label` property
    fn: Callable[[Any, dict], tuple[bool, str]]  # (check, output) -> (passed, detail)


@dataclass
class EvalAgent:
    name: str
    case_model: type[BaseModel]  # validates a case file (its `checks` are parsed by the registry)
    prompt_version: Callable[[], str]
    purpose: str  # ai_model_config purpose
    # (case, eval_run, config) -> (output or None, problem, attempts)
    produce: Callable
    # purpose -> the active AIModelConfig, as real runs of this agent choose it
    active_config: Callable[[str], Any]


_AGENTS: dict[str, EvalAgent] = {}
_CHECKS: dict[str, dict[str, CheckType]] = {}
_discovered = False


def register_agent(agent: EvalAgent) -> EvalAgent:
    _AGENTS[agent.name] = agent
    return agent


def register_check(agents: Union[str, Iterable[str]], *types: str, spec: type[BaseModel]):
    """Decorator: `fn(check, output)` handles check `types` for `agents`."""
    names = [agents] if isinstance(agents, str) else list(agents)

    def wrap(fn):
        for agent in names:
            for type_ in types:
                _CHECKS.setdefault(agent, {})[type_] = CheckType(type_, spec, fn)
        return fn

    return wrap


def discover(package: str = "agents") -> None:
    """Import every `<package>.<subpackage>.eval_set` module, once."""
    global _discovered
    if _discovered and package == "agents":
        return
    root = importlib.import_module(package)
    for info in pkgutil.iter_modules(root.__path__):
        if not info.ispkg:
            continue
        name = f"{package}.{info.name}.{EVAL_SET_MODULE}"
        try:
            if importlib.util.find_spec(name) is None:
                continue
            importlib.import_module(name)
        except Exception as exc:
            raise EvalSetError(
                f"Could not load the evaluation set {name.replace('.', '/')}.py: {type(exc).__name__}: {exc}"
            ) from exc
    if package == "agents":
        _discovered = True


def agent_names() -> list[str]:
    discover()
    return sorted(_AGENTS)


def get_agent(name: str) -> EvalAgent:
    discover()
    if name not in _AGENTS:
        raise ValueError(f"No evaluation set for agent '{name}'. Known: {', '.join(sorted(_AGENTS))}.")
    return _AGENTS[name]


def check_types(agent: str) -> dict[str, CheckType]:
    discover()
    return dict(_CHECKS.get(agent, {}))


def parse_check(agent: str, raw: dict):
    """Validate one check from a case file with the spec of its type for this agent."""
    types = check_types(agent)
    type_ = raw.get("type") if isinstance(raw, dict) else None
    if type_ not in types:
        raise ValueError(f"Check type '{type_}' is not available for {agent}. Known: {', '.join(sorted(types))}.")
    return types[type_].spec.model_validate(raw)


def run_check(agent: str, check, output: dict) -> tuple[bool, str]:
    types = check_types(agent)
    if check.type not in types:
        raise ValueError(f"Unknown check type {check.type}")
    return types[check.type].fn(check, output)
