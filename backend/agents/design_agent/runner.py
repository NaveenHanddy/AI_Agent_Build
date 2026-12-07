"""Shared runner for the design agents (docs/DESIGN_AGENTS.md). Each agent supplies a
DesignAgentSpec; the graph is the same:

check_input -> reuse_check -> generate -> validate -> save
                   |             ^           |
                   |             +-- once ---+  (invalid output: retry once with the problems)
                   +-> END  (same input as an earlier succeeded run: its design is reused)

The run is taken only from `pending`, and every status write requires it to still be
`running` (as for the requirement agent), so a cancel is never overwritten. The state saved on
the run holds only masked text, ids, attempts, the last valid output and errors.
"""
import logging
from dataclasses import dataclass
from typing import Callable, Optional, TypedDict

from celery.exceptions import SoftTimeLimitExceeded
from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from langgraph.graph import END, START, StateGraph

from agents.models import AgentExecution
from agents.requirement_agent.graph import RunStopped
from agents.requirement_agent.masking import mask
from ai_models import service
from ai_models.errors import ModelError, ModelOutputError
from ai_models.models import AIModelUsage
from audit.services import record_for_project_id

logger = logging.getLogger(__name__)

Status = AgentExecution.Status
MAX_ATTEMPTS = 2
SAVED_STATE_KEYS = (
    "text", "sources", "mask_counts", "attempts", "output", "errors", "design_version_id", "input_hash",
    "reused_from", "failure", "error_temporary", "carried_over",
)


@dataclass
class DesignAgentSpec:
    agent: str
    kind: str  # designs.models.DesignVersion.Kind
    purpose: str  # ai_model_config purpose
    prompt_version: str
    system_prompt: str
    schema: type
    # execution -> the sources for context.build_for (ids of the versions it works from)
    sources: Callable[[AgentExecution], dict]
    # (input data from build_for) -> the user message text (before masking)
    render: Callable[[dict], str]
    # (execution, validated output dict, sources) -> extra problems found by code checks
    checks: Callable[[AgentExecution, dict, dict], list[str]]
    # (execution, validated output dict, sources) -> saved DesignVersion
    save: Callable[[AgentExecution, dict, dict], object]


class State(TypedDict, total=False):
    text: str
    sources: dict
    mask_counts: dict
    attempts: int
    output: Optional[dict]
    errors: list[str]
    design_version_id: Optional[int]
    input_hash: str
    reused_from: Optional[int]
    carried_over: bool  # A change request with nothing to change (no model call).
    failure: Optional[str]
    error_temporary: bool


def _update_running(execution: AgentExecution, **fields) -> None:
    fields["updated_at"] = timezone.now()
    if not AgentExecution.objects.filter(pk=execution.pk, status=Status.RUNNING).update(**fields):
        raise RunStopped()
    for name, value in fields.items():
        setattr(execution, name, value)


def start_node(state: State) -> str:
    if state.get("design_version_id"):
        return END
    if state.get("output") is not None:
        return "validate"
    if state.get("text"):
        return "generate"
    return "check_input"


def base_up_to_date(design_id: int, requirement_version_id: int) -> bool:
    from designs.models import DesignVersion

    base = DesignVersion.objects.get(pk=design_id)
    return base.requirement_version_id == requirement_version_id and not base.stale_sections


def effective_prompt_version(spec: DesignAgentSpec, sources: dict) -> str:
    from agents.design_agent.prompts import UPDATE_PROMPT_VERSION

    return f"{spec.prompt_version}+{UPDATE_PROMPT_VERSION}" if sources.get("base_design_id") else spec.prompt_version


def system_prompt(spec: DesignAgentSpec, sources: dict) -> str:
    from agents.design_agent.prompts import UPDATE_RULES

    return spec.system_prompt + (UPDATE_RULES if sources.get("base_design_id") else "")


def base_design_id(execution: AgentExecution, kind: str):
    """For a change request: the latest approved design of the kind (None: design from scratch)."""
    from designs.models import DesignVersion

    if not execution.input.get("update"):
        return None
    base = (
        DesignVersion.objects.filter(project_id=execution.project_id, kind=kind, status="approved")
        .order_by("-number").first()
    )
    return base.id if base else None


def update_problems(execution: AgentExecution, kind: str, output: dict, sources: dict) -> list[str]:
    """In a change request, sections that are not stale must come back unchanged."""
    from designs.models import DesignVersion
    from designs.services import _all_contents
    from designs.stale import unchanged_errors

    if not sources.get("base_design_id"):
        return []
    base = DesignVersion.objects.get(pk=sources["base_design_id"], project_id=execution.project_id)
    return unchanged_errors(kind, output, base, _all_contents(execution.project_id, kind))


def model_config(purpose: str):
    """The active model for the agent's purpose; without one, the requirement analysis model
    (so one `seed_model_config` is enough). Raises ModelConfigError if neither is configured."""
    from ai_models.errors import ModelConfigError
    from ai_models.models import PURPOSE_REQUIREMENT_ANALYSIS
    from ai_models.service import get_active_config

    try:
        return get_active_config(purpose)
    except ModelConfigError:
        return get_active_config(PURPOSE_REQUIREMENT_ANALYSIS)


def build_graph(spec: DesignAgentSpec, execution: AgentExecution, on_step, before_step, config=None):
    from context.services import ContextError, build_for, find_reusable, input_hash
    from designs.models import DesignVersion
    from designs.services import DesignError

    def node(name):
        def wrap(fn):
            def run(state: State) -> State:
                before_step(name)
                update = fn(state)
                on_step(name, {**state, **update})
                return update

            return run

        return wrap

    @node("check_input")
    def check_input(state):
        try:
            sources = spec.sources(execution)
            data = build_for(spec.agent, execution.project, sources)
        except ContextError as exc:
            return {"failure": exc.message}
        if not data["requirements"]["items"]:
            return {"failure": "The approved requirement version has no active requirements."}
        sources = {**sources, **data.get("sources", {})}
        update = {}
        if "design" in data:
            base, changes = data["design"], data["changes"]
            if base_up_to_date(base["id"], sources["requirement_version_id"]):
                # Nothing to do: the approved design is kept as it is (its gate passes at once).
                return {"sources": sources, "design_version_id": base["id"], "carried_over": True}
            if not changes["stale_sections"]:
                # Nothing it covers changed: a new draft with the same content, no model call.
                update = {"output": base["content"], "carried_over": True}
        prompt_version = effective_prompt_version(spec, sources)
        masked = mask(spec.render(data))
        digest = input_hash(masked.text, prompt_version, execution.model)
        AgentExecution.objects.filter(pk=execution.pk).update(input_hash=digest, prompt_version=prompt_version)
        return {"text": masked.text, "sources": sources, "mask_counts": masked.counts, "attempts": 0, "errors": [],
                "input_hash": digest, **update}

    @node("reuse_check")
    def reuse_check(state):
        if execution.input.get("fresh"):
            return {}
        earlier = find_reusable(spec.agent, execution.project_id, state["input_hash"], exclude_id=execution.pk)
        design_id = (earlier.state or {}).get("design_version_id") if earlier else None
        if not design_id or not DesignVersion.objects.filter(
            pk=design_id, project_id=execution.project_id, kind=spec.kind
        ).exists():
            return {}
        return {"design_version_id": design_id, "reused_from": earlier.pk}

    @node("generate")
    def generate(state):
        used = AIModelUsage.objects.filter(execution=execution, created_at__gte=execution.started_at).aggregate(
            total=Sum("input_tokens") + Sum("output_tokens")
        )["total"] or 0
        if used >= settings.AGENT_MAX_TOKENS_PER_RUN:
            return {"failure": f"The run reached its token limit ({settings.AGENT_MAX_TOKENS_PER_RUN} tokens)."}
        from agents.design_agent.prompts import build_messages

        attempts = state["attempts"] + 1
        try:
            result = service.generate(
                purpose=spec.purpose,
                messages=build_messages(system_prompt(spec, state["sources"]), state["text"], state.get("errors") or None),
                schema=spec.schema,
                execution=execution,
                config=config,
            )
        except ModelOutputError as exc:
            return {"attempts": attempts, "output": None, "errors": exc.errors}
        except ModelError as exc:
            return {"attempts": attempts, "failure": exc.message, "error_temporary": exc.temporary}
        return {"attempts": attempts, "output": result.output.model_dump(), "errors": []}

    @node("validate")
    def validate(state):
        if state.get("output") is None:
            return {}
        problems = spec.checks(execution, state["output"], state["sources"])
        if problems:
            return {"output": None, "errors": problems}
        return {"errors": []}

    @node("save")
    def save(state):
        try:
            with transaction.atomic():
                locked = AgentExecution.objects.select_for_update().get(pk=execution.pk)
                if locked.status != Status.RUNNING:
                    raise RunStopped()
                design = spec.save(execution, state["output"], state["sources"])
                AgentExecution.objects.filter(pk=execution.pk).update(
                    step="save", state={**locked.state, "design_version_id": design.id}
                )
        except DesignError as exc:
            return {"failure": f"{exc.message} {' '.join(exc.errors[:5])}"}
        return {"design_version_id": design.id}

    @node("give_up")
    def give_up(state):
        shown = "; ".join(state["errors"][:5])
        return {"failure": f"The model returned invalid output {MAX_ATTEMPTS} times. Last problems: {shown}"}

    def after_validate(state):
        if not state.get("errors"):
            return "save"
        return "generate" if state["attempts"] < MAX_ATTEMPTS else "give_up"

    graph = StateGraph(State)
    for name, fn in (("check_input", check_input), ("reuse_check", reuse_check), ("generate", generate),
                     ("validate", validate), ("save", save), ("give_up", give_up)):
        graph.add_node(name, fn)
    graph.add_conditional_edges(START, start_node, ["check_input", "generate", "validate", END])
    def after_check(state):
        if state.get("failure") or state.get("design_version_id"):
            return END
        return "validate" if state.get("output") is not None else "reuse_check"

    graph.add_conditional_edges("check_input", after_check, ["reuse_check", "validate", END])
    graph.add_conditional_edges("reuse_check", lambda s: END if s.get("design_version_id") else "generate", ["generate", END])
    graph.add_conditional_edges("generate", lambda s: END if s.get("failure") else "validate", ["validate", END])
    graph.add_conditional_edges("validate", after_validate, ["save", "generate", "give_up"])
    graph.add_edge("save", END)
    graph.add_edge("give_up", END)
    return graph.compile()


def run_design_agent(spec: DesignAgentSpec, execution: AgentExecution) -> AgentExecution:
    """Run (or resume) a design agent. Never raises for an expected failure."""
    now = timezone.now()
    claimed = AgentExecution.objects.filter(pk=execution.pk, status=Status.PENDING).update(
        status=Status.RUNNING, started_at=now, finished_at=None, error="", prompt_version=spec.prompt_version,
        updated_at=now,
    )
    execution.refresh_from_db()
    if not claimed:
        return execution
    try:
        config = model_config(spec.purpose)
        _update_running(execution, model=f"{config.provider}/{config.model}")

        def before_step(name):
            if not AgentExecution.objects.filter(pk=execution.pk, status=Status.RUNNING).exists():
                raise RunStopped()

        def on_step(name, state):
            _update_running(execution, step=name, state={k: state.get(k) for k in SAVED_STATE_KEYS if k in state})

        initial = {**(execution.state or {}), "attempts": 0, "errors": [], "failure": None, "error_temporary": False}
        final = build_graph(spec, execution, on_step, before_step, config).invoke(initial)
    except RunStopped:
        execution.refresh_from_db()
        return execution
    except SoftTimeLimitExceeded:
        return _finish(execution, "The run exceeded its time limit.")
    except ModelError as exc:
        return _finish(execution, exc.message, exc.temporary)
    except Exception:
        logger.exception("Design agent %s run %s crashed", spec.agent, execution.pk)
        return _finish(execution, "An unexpected error occurred during the design run.")
    return _finish(execution, final.get("failure"), bool(final.get("error_temporary")))


def _finish(execution: AgentExecution, failure, temporary: bool = False) -> AgentExecution:
    now = timezone.now()
    status = Status.FAILED if failure else Status.SUCCEEDED
    with transaction.atomic():
        current = AgentExecution.objects.filter(pk=execution.pk).values_list("state", flat=True).first() or {}
        finished = AgentExecution.objects.filter(pk=execution.pk, status=Status.RUNNING).update(
            status=status, error=failure or "", finished_at=now, updated_at=now,
            state={**current, "error_temporary": bool(failure and temporary)},
        )
        execution.refresh_from_db()
        if finished:
            details = {"run_id": execution.pk, "step": execution.step}
            if status == Status.SUCCEEDED:
                details["design_version_id"] = (execution.state or {}).get("design_version_id")
            record_for_project_id(f"analysis.{status}", execution.project_id, **details)
    return execution
