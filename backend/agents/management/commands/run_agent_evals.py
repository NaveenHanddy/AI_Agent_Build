"""python backend/manage.py run_agent_evals: score an agent's prompt and model (AR-01).

Uses the active model configuration, like real runs. With a real provider this spends tokens,
so it asks first unless --yes is given."""
from django.core.management.base import BaseCommand, CommandError

from agents.evals import registry
from agents.evals.cases import load_cases
from agents.evals.runner import compare, model_config, run_evals
from agents.registry import REQUIREMENT_ANALYSIS
from ai_models.errors import ModelConfigError


class Command(BaseCommand):
    help = "Run the evaluation set for an agent and compare it with the previous run."

    def add_arguments(self, parser):
        parser.add_argument(
            "--agent", default=REQUIREMENT_ANALYSIS,
            help="The agent to evaluate: requirement_analysis (default), architecture_design or database_design.",
        )
        parser.add_argument("--case", action="append", dest="cases", metavar="ID", help="Run only this case (repeatable).")
        parser.add_argument("--provider", default=None, help="Compare another provider (with --model); real runs are unchanged.")
        parser.add_argument("--model", default=None, help="The model to use with --provider.")
        parser.add_argument("--yes", action="store_true", help="Do not ask before calling the model.")
        parser.add_argument(
            "--fail-under", type=float, default=None, metavar="SCORE",
            help="Exit with an error if the share of checks passed is below SCORE (0 to 1).",
        )

    def handle(self, *args, agent, cases, yes, fail_under, provider, model, **options):
        if fail_under is not None and not 0 <= fail_under <= 1:
            raise CommandError("--fail-under must be between 0 and 1.")
        try:
            known = registry.agent_names()
        except registry.EvalSetError as exc:
            raise CommandError(str(exc))
        if agent not in known:
            raise CommandError(f"No evaluation set for agent '{agent}'. Known: {', '.join(known)}.")
        try:
            selected = load_cases(agent, cases)
            config = model_config(agent, provider, model)
        except (ValueError, ModelConfigError) as exc:
            raise CommandError(str(getattr(exc, "message", exc)))

        self.stdout.write(
            f"{len(selected)} case(s) for {agent} with {config.provider}/{config.model}: "
            f"about {len(selected)} to {2 * len(selected)} model calls."
        )
        if not yes:
            answer = input("Call the model now? This uses tokens. [y/N] ").strip().lower()
            if answer not in ("y", "yes"):
                raise CommandError("Cancelled; nothing was run.")

        run = run_evals(agent, cases, on_case=self._print_case, provider=provider, model=model)

        self.stdout.write("")
        self.stdout.write(
            f"Eval run {run.id}: {run.cases_passed}/{run.cases_total} cases passed, "
            f"{run.checks_passed}/{run.checks_total} checks ({run.score:.0%}). "
            f"Tokens: {run.input_tokens} in, {run.output_tokens} out. Prompt {run.prompt_version}."
        )
        diff = compare(run)
        if diff is None:
            self.stdout.write("No earlier run to compare with: this is the baseline.")
        else:
            prev = diff["previous"]
            note = "" if diff["same_cases"] else " (different cases, so scores are not directly comparable)"
            self.stdout.write(
                f"Compared with run {prev.id} ({prev.prompt_version}, {prev.provider}/{prev.model}, {prev.score:.0%}): "
                f"{diff['score_change']:+.0%}{note}."
            )
            if diff["now_passing"]:
                self.stdout.write(f"  Now passing: {', '.join(diff['now_passing'])}")
            if diff["now_failing"]:
                self.stdout.write(self.style.WARNING(f"  Now failing: {', '.join(diff['now_failing'])}"))

        if fail_under is not None and run.score < fail_under:
            raise CommandError(f"Score {run.score:.0%} is below {fail_under:.0%}.")

    def _print_case(self, result):
        mark = self.style.SUCCESS("PASS") if result["passed"] else self.style.ERROR("FAIL")
        self.stdout.write(f"{mark} {result['case']} ({result['tokens']} tokens)")
        for check in result["checks"]:
            if not check["passed"]:
                self.stdout.write(f"     - {check['name']}: {check['detail']}")
