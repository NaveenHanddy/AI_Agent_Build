"""Analysis runs: start, status, cancel, resume, interrupted runs, usage. Eager Celery and
the fake provider: no Redis, worker or real model."""
from datetime import timedelta

import pytest
from celery.exceptions import SoftTimeLimitExceeded
from django.test import Client, override_settings
from django.utils import timezone

from agents.models import AgentExecution
from agents.services import stale_after
from ai_models.models import AIModelConfig, AIModelUsage
from projects.models import Project, ProjectMember
from requirements.models import RequirementVersion
from requirements.services import submit_requirement

pytestmark = pytest.mark.django_db

NOT_FOUND = {"error": {"code": "not_found", "message": "Not found."}}


def good_output(title="Log in"):
    return {
        "overview": "A made-up shop.",
        "modules": [{"name": "Accounts", "description": ""}],
        "requirements": [
            {
                "type": "functional",
                "module": "Accounts",
                "title": title,
                "description": "Customers log in.",
                "priority": "must",
                "source": "stated",
                "acceptance_criteria": ["Given valid details, when they log in, then they see their account."],
            }
        ],
        "dependencies": [],
        "assumptions": [],
        "clarification_questions": [],
    }


@pytest.fixture
def owner(make_user):
    return make_user("olivia")


@pytest.fixture
def editor(make_user):
    return make_user("eddie")


@pytest.fixture
def viewer(make_user):
    return make_user("vera")


@pytest.fixture
def outsider(make_user):
    return make_user("oscar")


@pytest.fixture
def project(owner, editor, viewer):
    project = Project.objects.create(name="Shop", owner=owner)
    for user, role in [(owner, "owner"), (editor, "editor"), (viewer, "viewer")]:
        ProjectMember.objects.create(project=project, user=user, role=role)
    return project


@pytest.fixture
def config(db):
    return AIModelConfig.objects.create(provider="fake", model="fake-analyst", purpose="requirement_analysis")


@pytest.fixture
def source(project, owner):
    return submit_requirement(project, owner, "Made-up shop: customers log in.")


@pytest.fixture
def run_tasks(django_capture_on_commit_callbacks):
    """Run whatever is queued after commit (the analysis task) inside the `with` block."""
    return lambda: django_capture_on_commit_callbacks(execute=True)


def start(api, project, **data):
    return api.post(f"/api/projects/{project.id}/analyses", data)


def get(api, run_id):
    return api.get(f"/api/analyses/{run_id}").json()


# --- Start and poll -------------------------------------------------------------------


def test_start_runs_analysis_and_status_reports_result(api_for, fake_provider, config, project, source, editor, viewer, run_tasks):
    fake_provider.add_json(good_output(), input_tokens=300, output_tokens=120)

    with run_tasks():
        response = start(api_for(editor), project)

    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "pending"
    assert body["source_input_id"] == source.id
    assert body["created_by"] == {"id": editor.id, "username": "eddie"}

    status = get(api_for(viewer), body["id"])
    version = RequirementVersion.objects.get(project=project)
    assert status["status"] == "succeeded"
    assert status["version_id"] == version.id
    assert status["step"] == "save"
    assert status["error"] == ""
    assert status["model"] == "fake/fake-analyst"
    assert status["prompt_version"] == "requirement-analysis-v2"
    assert (status["model_calls"], status["input_tokens"], status["output_tokens"]) == (1, 300, 120)
    assert status["started_at"] and status["finished_at"]
    assert version.created_by == editor
    assert "state" not in status


def test_task_is_queued_only_after_commit(api_for, fake_provider, config, project, source, editor, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        response = start(api_for(editor), project)

    assert len(callbacks) == 1
    assert get(api_for(editor), response.json()["id"])["status"] == "pending"
    assert fake_provider.calls == []


def test_uses_latest_text_by_default_or_the_one_given(api_for, fake_provider, config, project, source, editor, owner):
    newer = submit_requirement(project, owner, "Made-up newer text.")
    api = api_for(editor)

    default = start(api, project).json()
    AgentExecution.objects.filter(pk=default["id"]).update(status="cancelled")
    chosen = start(api, project, source_input_id=source.id).json()

    assert default["source_input_id"] == newer.id
    assert chosen["source_input_id"] == source.id


def test_answers_are_passed_to_the_run(api_for, fake_provider, config, project, source, editor, run_tasks):
    fake_provider.add_json(good_output())

    with run_tasks():
        start(api_for(editor), project, answers=[{"question_id": "Q1", "answer": "Visa only"}])

    assert "Q1: Visa only" in fake_provider.calls[0].messages[1].content


@pytest.mark.parametrize("answers", [[{"question_id": "", "answer": "x"}], [{"answer": "x"}], "nope"])
def test_bad_answers_are_rejected(api_for, config, project, source, editor, answers):
    assert start(api_for(editor), project, answers=answers).status_code == 422
    assert not AgentExecution.objects.exists()


def test_start_needs_submitted_text(api_for, config, project, editor):
    response = start(api_for(editor), project)

    assert response.status_code == 422
    assert "Submit requirement text first" in response.json()["error"]["message"]


def test_source_from_another_project_is_not_found(api_for, config, project, source, editor, owner):
    other = Project.objects.create(name="Other", owner=owner)
    other_source = submit_requirement(other, owner, "Made-up other text.")

    response = start(api_for(editor), project, source_input_id=other_source.id)

    assert response.status_code == 404
    assert not AgentExecution.objects.exists()


def test_only_one_active_run_per_project(api_for, config, project, source, editor):
    api = api_for(editor)
    assert start(api, project).status_code == 202

    response = start(api, project)

    assert response.status_code == 409
    assert AgentExecution.objects.count() == 1


def test_archived_project_cannot_be_analysed(api_for, config, project, source, editor):
    project.status = "archived"
    project.save()

    assert start(api_for(editor), project).status_code == 409


def test_start_permissions(api_for, config, project, source, viewer, outsider):
    assert start(api_for(viewer), project).status_code == 403
    assert start(api_for(outsider), project).json() == NOT_FOUND
    assert start(api_for(None), project).status_code == 401
    assert not AgentExecution.objects.exists()


def test_start_requires_csrf(config, project, source, editor):
    client = Client(enforce_csrf_checks=True)
    client.force_login(editor)

    response = client.post(f"/api/projects/{project.id}/analyses", {}, content_type="application/json")

    assert response.status_code == 403


def test_status_access(api_for, config, project, source, editor, outsider):
    run_id = start(api_for(editor), project).json()["id"]

    assert api_for(outsider).get(f"/api/analyses/{run_id}").json() == NOT_FOUND
    assert api_for(outsider).get("/api/analyses/999999").json() == NOT_FOUND
    assert api_for(None).get(f"/api/analyses/{run_id}").status_code == 401


# --- Cancel ---------------------------------------------------------------------------


def test_cancel_before_start_means_no_model_call(api_for, fake_provider, config, project, source, editor, run_tasks):
    api = api_for(editor)
    fake_provider.add_json(good_output())

    with run_tasks():
        run_id = start(api, project).json()["id"]
        response = api.post(f"/api/analyses/{run_id}/cancel")
        assert response.status_code == 200
        assert response.json()["status"] == "cancelled"

    assert get(api, run_id)["status"] == "cancelled"
    assert fake_provider.calls == []
    assert not RequirementVersion.objects.exists()


def test_cancel_during_model_call_stops_the_run(api_for, fake_provider, config, project, source, editor, run_tasks, monkeypatch):
    api = api_for(editor)
    original = fake_provider.generate

    def cancel_while_running(*args):
        result = original(*args)
        api.post(f"/api/analyses/{AgentExecution.objects.get().id}/cancel")
        return result

    monkeypatch.setattr(fake_provider, "generate", cancel_while_running)
    fake_provider.add_json(good_output())

    with run_tasks():
        run_id = start(api, project).json()["id"]

    status = get(api, run_id)
    assert status["status"] == "cancelled"
    assert status["version_id"] is None
    assert status["finished_at"] is not None
    assert not RequirementVersion.objects.exists()


def test_cancel_just_before_save_wins(fake_provider, config, project, source, editor, monkeypatch):
    """The save step re-checks the status under a row lock. Here the lock sees a cancel that
    another request committed after the last step check."""
    from agents.requirement_agent import graph
    from agents.requirement_agent.runner import run_requirement_analysis

    created = []
    monkeypatch.setattr(graph, "create_version", lambda **kwargs: created.append(kwargs))
    original_lock = graph.AgentExecution.objects.select_for_update

    class SeesCommittedCancel:
        def get(self, **kwargs):
            row = original_lock().get(**kwargs)
            row.status = "cancelled"
            return row

    monkeypatch.setattr(graph.AgentExecution.objects, "select_for_update", lambda: SeesCommittedCancel())
    execution = AgentExecution.objects.create(project=project, created_by=editor, input={"source_input_id": source.id})
    fake_provider.add_json(good_output())

    run_requirement_analysis(execution)

    assert created == []
    assert not RequirementVersion.objects.exists()


@pytest.mark.parametrize("final_status", ["succeeded", "failed", "cancelled", "interrupted"])
def test_finished_runs_cannot_be_cancelled(api_for, config, project, source, editor, final_status):
    run = AgentExecution.objects.create(project=project, created_by=editor, status=final_status, input={"source_input_id": source.id})

    response = api_for(editor).post(f"/api/analyses/{run.id}/cancel")

    assert response.status_code == 409
    run.refresh_from_db()
    assert run.status == final_status


def test_viewer_cannot_cancel_or_resume(api_for, config, project, source, editor, viewer):
    run_id = start(api_for(editor), project).json()["id"]
    api = api_for(viewer)

    assert api.post(f"/api/analyses/{run_id}/cancel").status_code == 403
    assert api.post(f"/api/analyses/{run_id}/resume").status_code == 403
    assert get(api, run_id)["status"] == "pending"


# --- Failures and resume --------------------------------------------------------------


@override_settings(AI_MODEL_MAX_RETRIES=0)
def test_api_failure_leaves_readable_run_that_can_be_resumed(api_for, fake_provider, config, project, source, editor, run_tasks):
    api = api_for(editor)
    fake_provider.add_unavailable()

    with run_tasks():
        run_id = start(api, project).json()["id"]
    failed = get(api, run_id)
    assert (failed["status"], failed["error"], failed["step"]) == ("failed", "The model provider is unavailable.", "analyze")
    assert not RequirementVersion.objects.exists()

    fake_provider.add_json(good_output())
    with run_tasks():
        response = api.post(f"/api/analyses/{run_id}/resume")

    assert response.status_code == 202
    assert response.json()["status"] == "pending"
    resumed = get(api, run_id)
    assert (resumed["status"], resumed["error"]) == ("succeeded", "")
    assert resumed["model_calls"] == 2
    assert RequirementVersion.objects.count() == 1


def test_resume_reuses_saved_output_without_a_model_call(fake_provider, config, project, source, editor, run_tasks):
    from agents.services import resume_analysis

    from agents.requirement_agent.masking import mask

    execution = AgentExecution.objects.create(
        project=project,
        created_by=editor,
        status="failed",
        step="validate",
        input={"source_input_id": source.id},
        state={"text": mask(source.raw_text).text, "answers": [], "output": good_output(), "errors": []},
    )

    with run_tasks():
        resume_analysis(execution)

    execution.refresh_from_db()
    assert execution.status == "succeeded"
    assert fake_provider.calls == []
    assert RequirementVersion.objects.count() == 1


def test_resume_continues_from_masked_text(fake_provider, config, project, source, editor, run_tasks):
    from agents.services import resume_analysis

    execution = AgentExecution.objects.create(
        project=project,
        created_by=editor,
        status="failed",
        step="analyze",
        input={"source_input_id": source.id},
        state={"text": "Masked text from the first attempt.", "answers": [], "mask_counts": {}},
    )
    fake_provider.add_json(good_output())

    with run_tasks():
        resume_analysis(execution)

    execution.refresh_from_db()
    assert execution.status == "succeeded"
    assert "Masked text from the first attempt." in fake_provider.calls[0].messages[1].content


@override_settings(AGENT_MAX_TOKENS_PER_RUN=1000)
def test_token_limit_counts_only_the_current_attempt(api_for, fake_provider, config, project, source, editor, run_tasks):
    api = api_for(editor)
    fake_provider.add_text("not json", input_tokens=900, output_tokens=200)

    with run_tasks():
        run_id = start(api, project).json()["id"]
    assert "token limit" in get(api, run_id)["error"]

    fake_provider.add_json(good_output(), input_tokens=100, output_tokens=50)
    with run_tasks():
        api.post(f"/api/analyses/{run_id}/resume")

    assert get(api, run_id)["status"] == "succeeded"


def test_invalid_output_twice_then_resume_gets_fresh_attempts(api_for, fake_provider, config, project, source, editor, run_tasks):
    api = api_for(editor)
    fake_provider.add_text("bad").add_text("bad again")

    with run_tasks():
        run_id = start(api, project).json()["id"]
    assert get(api, run_id)["status"] == "failed"

    fake_provider.add_text("still bad").add_json(good_output())
    with run_tasks():
        api.post(f"/api/analyses/{run_id}/resume")

    assert get(api, run_id)["status"] == "succeeded"
    assert RequirementVersion.objects.count() == 1


def test_cancelled_run_can_be_resumed(api_for, fake_provider, config, project, source, editor, run_tasks):
    api = api_for(editor)
    run_id = start(api, project).json()["id"]
    api.post(f"/api/analyses/{run_id}/cancel")
    fake_provider.add_json(good_output())

    with run_tasks():
        assert api.post(f"/api/analyses/{run_id}/resume").status_code == 202

    assert get(api, run_id)["status"] == "succeeded"


@pytest.mark.parametrize("current", ["pending", "running", "succeeded"])
def test_only_stopped_runs_can_be_resumed(api_for, config, project, source, editor, current):
    run = AgentExecution.objects.create(project=project, created_by=editor, status=current, input={"source_input_id": source.id})

    assert api_for(editor).post(f"/api/analyses/{run.id}/resume").status_code == 409


def test_resume_blocked_while_another_run_is_active(api_for, config, project, source, editor):
    failed = AgentExecution.objects.create(project=project, created_by=editor, status="failed", input={"source_input_id": source.id})
    AgentExecution.objects.create(project=project, created_by=editor, status="running", input={"source_input_id": source.id})

    assert api_for(editor).post(f"/api/analyses/{failed.id}/resume").status_code == 409


def test_time_limit_fails_the_run(fake_provider, config, project, source, editor, monkeypatch):
    from agents.requirement_agent.runner import run_requirement_analysis

    def too_slow(*args):
        raise SoftTimeLimitExceeded()

    monkeypatch.setattr(fake_provider, "generate", too_slow)
    execution = AgentExecution.objects.create(project=project, created_by=editor, input={"source_input_id": source.id})

    execution = run_requirement_analysis(execution)

    assert (execution.status, execution.error) == ("failed", "The run exceeded its time limit.")
    assert not RequirementVersion.objects.exists()


def test_duplicate_delivery_runs_only_once(fake_provider, config, project, source, editor):
    from agents.tasks import run_analysis

    execution = AgentExecution.objects.create(project=project, created_by=editor, input={"source_input_id": source.id})
    fake_provider.add_json(good_output())

    run_analysis(execution.id)
    run_analysis(execution.id)

    assert len(fake_provider.calls) == 1
    assert RequirementVersion.objects.count() == 1


def test_task_for_missing_run_does_nothing(fake_provider):
    from agents.tasks import run_analysis

    run_analysis(999999)

    assert fake_provider.calls == []


# --- Interrupted runs -----------------------------------------------------------------


def stale(run):
    AgentExecution.objects.filter(pk=run.pk).update(updated_at=timezone.now() - stale_after() - timedelta(seconds=5))


def test_stale_running_run_is_marked_interrupted_and_can_be_resumed(api_for, fake_provider, config, project, source, editor, run_tasks):
    run = AgentExecution.objects.create(
        project=project, created_by=editor, status="running", step="analyze",
        input={"source_input_id": source.id}, state={"text": "Masked text.", "answers": []},
    )
    stale(run)
    api = api_for(editor)

    status = get(api, run.id)
    assert status["status"] == "interrupted"
    assert "Resume it" in status["error"]

    fake_provider.add_json(good_output())
    with run_tasks():
        assert api.post(f"/api/analyses/{run.id}/resume").status_code == 202
    assert get(api, run.id)["status"] == "succeeded"


def test_recent_running_run_is_left_alone(api_for, config, project, source, editor):
    run = AgentExecution.objects.create(project=project, created_by=editor, status="running", input={"source_input_id": source.id})

    assert get(api_for(editor), run.id)["status"] == "running"


def test_stale_run_does_not_block_a_new_one(api_for, config, project, source, editor):
    run = AgentExecution.objects.create(project=project, created_by=editor, status="running", input={"source_input_id": source.id})
    stale(run)

    assert start(api_for(editor), project).status_code == 202
    run.refresh_from_db()
    assert run.status == "interrupted"


def test_worker_that_lost_its_run_stops_without_saving(fake_provider, config, project, source, editor, monkeypatch):
    """If a slow run was marked interrupted, its worker must not save a version afterwards."""
    from agents.requirement_agent.runner import run_requirement_analysis

    execution = AgentExecution.objects.create(project=project, created_by=editor, input={"source_input_id": source.id})
    original = fake_provider.generate

    def marked_interrupted_meanwhile(*args):
        result = original(*args)
        AgentExecution.objects.filter(pk=execution.pk).update(status="interrupted")
        return result

    monkeypatch.setattr(fake_provider, "generate", marked_interrupted_meanwhile)
    fake_provider.add_json(good_output())

    execution = run_requirement_analysis(execution)

    assert execution.status == "interrupted"
    assert not RequirementVersion.objects.exists()


# --- Usage ----------------------------------------------------------------------------


def test_project_usage_lists_runs_and_totals(api_for, fake_provider, config, project, source, editor, viewer, run_tasks):
    api = api_for(editor)
    fake_provider.add_json(good_output(), input_tokens=100, output_tokens=40)
    with run_tasks():
        first = start(api, project).json()["id"]
    fake_provider.add_text("bad", input_tokens=50, output_tokens=5).add_json(good_output(), input_tokens=60, output_tokens=30)
    with run_tasks():
        # The same input again: a fresh run calls the model instead of reusing the first result.
        second = start(api, project, fresh=True).json()["id"]

    response = api_for(viewer).get(f"/api/projects/{project.id}/usage")

    assert response.status_code == 200
    body = response.json()
    assert body["totals"] == {
        "runs": 2, "model_calls": 3, "input_tokens": 210, "output_tokens": 75,
        "duration_ms": body["totals"]["duration_ms"],
    }
    assert [(r["id"], r["status"], r["model_calls"], r["input_tokens"], r["output_tokens"]) for r in body["runs"]] == [
        (second, "succeeded", 2, 110, 35),
        (first, "succeeded", 1, 100, 40),
    ]
    assert body["runs"][0]["version_id"] is not None


def test_usage_is_isolated_per_project(api_for, fake_provider, config, project, source, editor, outsider, run_tasks):
    fake_provider.add_json(good_output())
    with run_tasks():
        start(api_for(editor), project)
    other = Project.objects.create(name="Oscar's", owner=outsider)
    ProjectMember.objects.create(project=other, user=outsider, role="owner")

    assert api_for(outsider).get(f"/api/projects/{project.id}/usage").json() == NOT_FOUND
    own = api_for(outsider).get(f"/api/projects/{other.id}/usage").json()
    assert own["runs"] == [] and own["totals"]["model_calls"] == 0


def test_usage_requires_login(api_for, project):
    assert api_for(None).get(f"/api/projects/{project.id}/usage").status_code == 401


# --- Agent registry -------------------------------------------------------------------


def test_runs_record_their_agent_and_use_its_runner(api_for, fake_provider, config, project, source, editor, run_tasks, monkeypatch):
    from agents import registry

    used = []
    original = registry.RUNNERS[registry.REQUIREMENT_ANALYSIS]
    monkeypatch.setitem(registry.RUNNERS, registry.REQUIREMENT_ANALYSIS, lambda e: used.append(e.pk) or original(e))
    fake_provider.add_json(good_output())

    with run_tasks():
        run = start(api_for(editor), project).json()

    assert AgentExecution.objects.get(pk=run["id"]).agent == "requirement_analysis"
    assert used == [run["id"]]
    assert get(api_for(editor), run["id"])["status"] == "succeeded"


def test_run_for_an_unknown_agent_fails_readably(fake_provider, config, project, source, editor):
    from agents.tasks import run_analysis

    execution = AgentExecution.objects.create(project=project, created_by=editor, agent="no_such_agent", input={"source_input_id": source.id})

    run_analysis(execution.pk)

    execution.refresh_from_db()
    assert (execution.status, execution.error) == ("failed", "This run is for an agent that is not available.")
    assert fake_provider.calls == []
