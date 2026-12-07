"""LangGraph graph for the Requirement Analysis Agent (docs/REQUIREMENT_AGENT.md).

check_input -> reuse_check -> analyze -> validate -> save
                     |            ^           |
                     |            +-- once ---+  (invalid output: retry once with the errors)
                     +-> END  (same input as an earlier succeeded run: its version is reused)

Every node returns a partial state update. A node that sets `failure` ends the run.
A resumed run starts at the first step its saved state has not completed (start_node).
`before_step` runs before every node and raises to stop the run (for example when it
was cancelled).
"""
from typing import Callable, Optional, TypedDict

from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from agents.requirement_agent.masking import mask
from agents.requirement_agent.prompts import build_messages
from agents.requirement_agent.schemas import AnalysisOutput, missing_target_errors
from ai_models import service
from ai_models.errors import ModelError, ModelOutputError
from ai_models.models import PURPOSE_REQUIREMENT_ANALYSIS, AIModelUsage
from agents.models import AgentExecution
from agents.registry import REQUIREMENT_ANALYSIS
from agents.requirement_agent.prompts import PROMPT_VERSION
from context.services import find_reusable, input_hash
from requirements.models import RequirementVersion
from requirements.schemas import VersionData
from requirements.services import RequirementError, create_version

MAX_ATTEMPTS = 2  # The first answer plus one retry with the errors.


class AnalysisState(TypedDict, total=False):
    text: str  # Masked requirement text. The original is never put in the state.
    answers: list[dict]  # Masked answers to earlier clarification questions.
    mask_counts: dict[str, int]
    attempts: int
    output: Optional[dict]  # Last model output that passed the schema.
    errors: list[str]  # Problems with the last answer.
    version_id: Optional[int]
    input_hash: str  # sha256 of the masked input, prompt version and model (task 18).
    reused_from: Optional[int]  # The earlier run whose version this run reused.
    failure: Optional[str]  # Readable reason the run failed.


def _validation_errors(exc: ValidationError) -> list[str]:
    return [f"{'.'.join(str(p) for p in e['loc']) or '(root)'}: {e['msg']}" for e in exc.errors()]


class RunStopped(Exception):
    """The run is no longer running (cancelled, or taken over); stop without saving."""


def start_node(state: AnalysisState) -> str:
    """Where a run with this saved state continues."""
    if state.get("version_id"):
        return END
    if state.get("output") is not None:
        return "validate"
    if state.get("text"):
        return "analyze"
    return "check_input"


def build_graph(
    execution,
    source_input,
    on_step: Callable[[str, AnalysisState], None],
    before_step: Callable[[str], None] = lambda name: None,
):
    """Build the graph for one run. `on_step(name, state)` is called after every node."""

    def node(name):
        def wrap(fn):
            def run(state: AnalysisState) -> AnalysisState:
                before_step(name)
                update = fn(state)
                on_step(name, {**state, **update})
                return update

            return run

        return wrap

    @node("check_input")
    def check_input(state):
        raw = source_input.raw_text
        if not raw.strip():
            return {"failure": "The requirement text is empty."}
        if len(raw) > settings.REQUIREMENT_MAX_CHARS:
            return {"failure": f"The requirement text is longer than {settings.REQUIREMENT_MAX_CHARS} characters."}
        masked = mask(raw)
        counts = dict(masked.counts)
        answers = []
        for answer in execution.input.get("answers", []):
            question = mask(str(answer.get("question_id", "")))
            reply = mask(str(answer.get("answer", "")))
            for result in (question, reply):
                for category, n in result.counts.items():
                    counts[category] = counts.get(category, 0) + n
            answers.append({"question_id": question.text, "answer": reply.text})
        digest = input_hash({"text": masked.text, "answers": answers}, PROMPT_VERSION, execution.model)
        AgentExecution.objects.filter(pk=execution.pk).update(input_hash=digest)
        return {
            "text": masked.text, "answers": answers, "mask_counts": counts, "attempts": 0, "errors": [],
            "input_hash": digest,
        }

    @node("reuse_check")
    def reuse_check(state):
        """Unchanged input: point at the earlier run's version instead of calling the model,
        unless the user asked for a fresh run."""
        if execution.input.get("fresh"):
            return {}
        earlier = find_reusable(REQUIREMENT_ANALYSIS, execution.project_id, state["input_hash"], exclude_id=execution.pk)
        version_id = (earlier.state or {}).get("version_id") if earlier else None
        if not version_id or not RequirementVersion.objects.filter(pk=version_id, project_id=execution.project_id).exists():
            return {}
        return {"version_id": version_id, "reused_from": earlier.pk}

    @node("analyze")
    def analyze(state):
        # Tokens used since this run (or its latest resume) started.
        used = AIModelUsage.objects.filter(
            execution=execution, created_at__gte=execution.started_at
        ).aggregate(
            total=Sum("input_tokens") + Sum("output_tokens")
        )["total"] or 0
        if used >= settings.AGENT_MAX_TOKENS_PER_RUN:
            return {"failure": f"The run reached its token limit ({settings.AGENT_MAX_TOKENS_PER_RUN} tokens)."}

        messages = build_messages(state["text"], state["answers"], state["errors"] or None)
        attempts = state["attempts"] + 1
        try:
            result = service.generate(
                purpose=PURPOSE_REQUIREMENT_ANALYSIS,
                messages=messages,
                schema=AnalysisOutput,
                execution=execution,
            )
        except ModelOutputError as exc:
            return {"attempts": attempts, "output": None, "errors": exc.errors}
        except ModelError as exc:
            return {"attempts": attempts, "failure": exc.message}
        return {"attempts": attempts, "output": result.output.model_dump(), "errors": []}

    @node("validate")
    def validate(state):
        if state.get("output") is None:
            return {}  # The model call already reported the errors.
        output = AnalysisOutput.model_validate(state["output"])
        try:
            VersionData.model_validate(output.to_version_data())
        except ValidationError as exc:
            return {"output": None, "errors": _validation_errors(exc)}
        missing = missing_target_errors(output)
        if missing:
            return {"output": None, "errors": missing}
        return {"errors": []}

    @node("save")
    def save(state):
        output = AnalysisOutput.model_validate(state["output"])
        try:
            with transaction.atomic():
                # Lock the run: a cancel that arrived during the model call wins, and the
                # version and the run's record of it are saved together.
                locked = AgentExecution.objects.select_for_update().get(pk=execution.pk)
                if locked.status != AgentExecution.Status.RUNNING:
                    raise RunStopped()
                version = create_version(
                    project=execution.project,
                    source_input=source_input,
                    data=output.to_version_data(),
                    created_by=execution.created_by or source_input.created_by,
                )
                AgentExecution.objects.filter(pk=execution.pk).update(
                    step="save", state={**locked.state, "version_id": version.id}
                )
        except RequirementError as exc:
            return {"failure": f"{exc.message} {' '.join(exc.errors[:5])}"}
        return {"version_id": version.id}

    def after_check(state):
        return END if state.get("failure") else "reuse_check"

    def after_reuse(state):
        return END if state.get("version_id") else "analyze"

    def after_analyze(state):
        return END if state.get("failure") else "validate"

    def after_validate(state):
        if not state.get("errors"):
            return "save"
        if state["attempts"] < MAX_ATTEMPTS:
            return "analyze"
        return "give_up"

    @node("give_up")
    def give_up(state):
        shown = "; ".join(state["errors"][:5])
        return {"failure": f"The model returned invalid output {MAX_ATTEMPTS} times. Last problems: {shown}"}

    graph = StateGraph(AnalysisState)
    graph.add_node("check_input", check_input)
    graph.add_node("reuse_check", reuse_check)
    graph.add_node("analyze", analyze)
    graph.add_node("validate", validate)
    graph.add_node("save", save)
    graph.add_node("give_up", give_up)
    graph.add_conditional_edges(START, start_node, ["check_input", "analyze", "validate", END])
    graph.add_conditional_edges("check_input", after_check, ["reuse_check", END])
    graph.add_conditional_edges("reuse_check", after_reuse, ["analyze", END])
    graph.add_conditional_edges("analyze", after_analyze, ["validate", END])
    graph.add_conditional_edges("validate", after_validate, ["save", "analyze", "give_up"])
    graph.add_edge("save", END)
    graph.add_edge("give_up", END)
    return graph.compile()
