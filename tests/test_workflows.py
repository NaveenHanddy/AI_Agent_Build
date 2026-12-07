"""Task 19 (FR-016, FR-024): the orchestrator. Workflow runs and their tasks, dependencies,
approval gates, automatic retries of temporary failures, cancel, resume, the execution log and
approval history. The design agents are stand-ins here (tasks 20 and 21 add the real ones)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from agents import registry
from agents.models import AgentExecution
from audit.models import AuditLog
from projects.models import Project, ProjectMember
from requirements.services import approve_version, create_version, submit_requirement
from workflows.models import AgentTask, WorkflowRun
from workflows.services import WorkflowError, decide_gate, waiting_gate_for

pytestmark = pytest.mark.django_db


def item(title):
    return {
        "type": "functional", "module": "Accounts", "title": title, "description": f"{title}.",
        "priority": "must", "source": "stated", "acceptance_criteria": [f"{title} works."],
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


def new_version(project, owner, approve=True):
    source = submit_requirement(project, owner, "Made-up shop text.")
    version = create_version(project=project, source_input=source, created_by=owner,
                             data={"content": {"overview": "A shop."}, "items": [item("Log in")]})
    return approve_version(version, owner) if approve else version


@pytest.fixture
def approved(project, owner):
    return new_version(project, owner)


class Script:
    """Stand-in agents. Each run takes the next outcome for its agent: an int (succeeds with that
    design version id), "temporary" or "permanent" (fails), or "hold" (stays running)."""

    def __init__(self):
        self.outcomes: dict[str, list] = {registry.ARCHITECTURE_DESIGN: [], registry.DATABASE_DESIGN: []}
        self.runs: list[AgentExecution] = []

    def add(self, agent, *outcomes):
        self.outcomes[agent] += outcomes
        return self

    def run(self, execution):
        now = timezone.now()
        if not AgentExecution.objects.filter(pk=execution.pk, status="pending").update(
            status="running", started_at=now, updated_at=now
        ):
            return execution
        execution.refresh_from_db()
        self.runs.append(execution)
        outcome = self.outcomes[execution.agent].pop(0)
        if outcome == "hold":
            return execution
        fields = {"finished_at": now, "updated_at": now}
        if isinstance(outcome, int):
            fields.update(status="succeeded", state={"design_version_id": outcome})
        elif outcome == "temporary":
            fields.update(status="failed", error="The model did not respond in time.", state={"error_temporary": True})
        else:
            fields.update(status="failed", error="No active model is configured.", state={})
        AgentExecution.objects.filter(pk=execution.pk, status="running").update(**fields)
        execution.refresh_from_db()
        return execution


ARCH, DB = registry.ARCHITECTURE_DESIGN, registry.DATABASE_DESIGN


@pytest.fixture
def script(monkeypatch):
    script = Script()
    monkeypatch.setitem(registry.RUNNERS, ARCH, script.run)
    monkeypatch.setitem(registry.RUNNERS, DB, script.run)
    return script


@pytest.fixture
def act(django_capture_on_commit_callbacks):
    """Run an action and everything it queues after commit (the workflow and its agents)."""

    def run(action, *args, **kwargs):
        with django_capture_on_commit_callbacks(execute=True):
            return action(*args, **kwargs)

    return run


def start(api, project, version):
    return api.post(f"/api/projects/{project.id}/workflows", {"template": "design", "requirement_version_id": version.id})


def statuses(run_id):
    return [(t.key, t.status) for t in AgentTask.objects.filter(workflow_run_id=run_id).order_by("position")]


def gate(run_id, key):
    return AgentTask.objects.get(workflow_run_id=run_id, key=key)


# --- The design workflow --------------------------------------------------------------------------


def test_design_workflow_runs_to_the_end_through_both_gates(api_for, project, approved, editor, owner, viewer, script, act):
    script.add(ARCH, 101).add(DB, 202)
    response = act(start, api_for(editor), project, approved)
    assert response.status_code == 202
    run_id = response.json()["id"]
    assert response.json()["template"] == "design"

    body = api_for(viewer).get(f"/api/workflows/{run_id}").json()
    assert body["status"] == "waiting_approval"
    assert [(t["key"], t["status"]) for t in body["tasks"]] == [
        ("architecture", "succeeded"), ("architecture_approval", "waiting_approval"),
        ("database", "blocked"), ("database_approval", "blocked"),
    ]
    architecture = body["tasks"][0]
    assert architecture["output"] == {"design_version_id": 101}
    assert architecture["attempts"] == 1 and architecture["execution"]["status"] == "succeeded"
    first_input = script.runs[0].input
    assert first_input["requirement_version_id"] == approved.id
    assert first_input["task_key"] == "architecture" and first_input["workflow_run_id"] == run_id
    assert script.runs[0].created_by == editor

    assert waiting_gate_for(project.id, "architecture", "design_version_id", 101) == gate(run_id, "architecture_approval")
    act(decide_gate, gate(run_id, "architecture_approval"), True, owner)
    assert WorkflowRun.objects.get(pk=run_id).status == "waiting_approval"
    assert statuses(run_id)[2:] == [("database", "succeeded"), ("database_approval", "waiting_approval")]
    assert script.runs[1].input["upstream"]["architecture"] == {"design_version_id": 101}

    act(decide_gate, gate(run_id, "database_approval"), True, owner)
    run = WorkflowRun.objects.get(pk=run_id)
    assert run.status == "succeeded" and run.finished_at is not None
    actions = list(AuditLog.objects.filter(action__startswith="workflow.").order_by("id").values_list("action", flat=True))
    assert actions == [
        "workflow.started", "workflow.waiting_approval", "workflow.gate_approved",
        "workflow.waiting_approval", "workflow.gate_approved", "workflow.succeeded",
    ]


def test_a_temporary_failure_is_retried_once(api_for, project, approved, editor, script, act):
    script.add(ARCH, "temporary", 101)
    run_id = act(start, api_for(editor), project, approved).json()["id"]

    task = gate(run_id, "architecture")
    assert task.status == "succeeded" and task.attempts == 2
    assert len(script.runs) == 2 and script.runs[0].pk != script.runs[1].pk
    assert task.execution_id == script.runs[1].pk
    assert AuditLog.objects.filter(action="workflow.task_retried", details__attempt=2).exists()


def test_the_workflow_fails_after_max_attempts(api_for, project, approved, editor, script, act):
    script.add(ARCH, "temporary", "temporary")
    run_id = act(start, api_for(editor), project, approved).json()["id"]

    run = WorkflowRun.objects.get(pk=run_id)
    assert run.status == "failed"
    assert run.error == "The 'architecture' step failed: The model did not respond in time."
    assert gate(run_id, "architecture").attempts == 2
    assert statuses(run_id)[1:] == [("architecture_approval", "blocked"), ("database", "blocked"), ("database_approval", "blocked")]


def test_a_permanent_failure_is_not_retried_and_resume_continues_the_same_run(api_for, project, approved, editor, script, act):
    script.add(ARCH, "permanent")
    api = api_for(editor)
    run_id = act(start, api, project, approved).json()["id"]
    assert WorkflowRun.objects.get(pk=run_id).status == "failed"
    assert len(script.runs) == 1
    failed_execution = gate(run_id, "architecture").execution_id

    script.add(ARCH, 101)
    response = act(api.post, f"/api/workflows/{run_id}/resume")
    assert response.status_code == 202
    task = gate(run_id, "architecture")
    assert task.status == "succeeded" and task.execution_id == failed_execution
    assert WorkflowRun.objects.get(pk=run_id).status == "waiting_approval"
    assert AuditLog.objects.filter(action="workflow.resumed").count() == 1


def test_rejecting_cancels_and_resume_runs_the_step_fresh(api_for, project, approved, editor, owner, script, act):
    script.add(ARCH, 101)
    api = api_for(editor)
    run_id = act(start, api, project, approved).json()["id"]

    act(decide_gate, gate(run_id, "architecture_approval"), False, owner, "Too complex.")
    run = WorkflowRun.objects.get(pk=run_id)
    assert run.status == "cancelled" and "rejected" in run.error
    assert gate(run_id, "architecture").output == {"design_version_id": 101, "rejected": True}
    with pytest.raises(WorkflowError):
        decide_gate(gate(run_id, "architecture_approval"), True, owner)

    script.add(ARCH, 102)
    act(api.post, f"/api/workflows/{run_id}/resume")
    task = gate(run_id, "architecture")
    assert task.status == "succeeded" and task.output == {"design_version_id": 102}
    assert script.runs[-1].input["fresh"] is True
    assert gate(run_id, "architecture_approval").status == "waiting_approval"


def test_cancel_stops_the_running_step(api_for, project, approved, editor, script, act):
    script.add(ARCH, "hold")
    api = api_for(editor)
    run_id = act(start, api, project, approved).json()["id"]
    assert WorkflowRun.objects.get(pk=run_id).status == "running"

    response = act(api.post, f"/api/workflows/{run_id}/cancel")
    assert response.status_code == 200 and response.json()["status"] == "cancelled"
    assert gate(run_id, "architecture").execution.status == "cancelled"
    assert {s for _, s in statuses(run_id)} == {"cancelled"}
    assert api.post(f"/api/workflows/{run_id}/cancel").status_code == 409


def test_a_step_whose_worker_died_fails_the_workflow(api_for, project, approved, editor, script, act, settings):
    script.add(ARCH, "hold")
    api = api_for(editor)
    run_id = act(start, api, project, approved).json()["id"]
    long_ago = timezone.now() - timedelta(seconds=settings.AGENT_RUN_TIME_LIMIT_SECONDS + 200)
    AgentExecution.objects.filter(pk=gate(run_id, "architecture").execution_id).update(updated_at=long_ago)

    body = api.get(f"/api/workflows/{run_id}").json()
    assert body["status"] == "failed"
    assert body["tasks"][0]["execution"]["status"] == "interrupted"


# --- Rules ----------------------------------------------------------------------------------------


def test_who_can_start_and_see(api_for, project, approved, viewer, outsider, editor, script, act):
    assert start(api_for(viewer), project, approved).status_code == 403
    assert start(api_for(outsider), project, approved).status_code == 404
    script.add(ARCH, 101)
    run_id = act(start, api_for(editor), project, approved).json()["id"]
    assert api_for(outsider).get(f"/api/workflows/{run_id}").status_code == 404
    assert api_for(viewer).post(f"/api/workflows/{run_id}/cancel").status_code == 403
    assert [w["id"] for w in api_for(viewer).get(f"/api/projects/{project.id}/workflows").json()] == [run_id]
    assert api_for(outsider).get(f"/api/projects/{project.id}/workflows").status_code == 404


def test_only_the_latest_approved_version(api_for, project, approved, owner, editor, outsider, script):
    api = api_for(editor)
    newer = new_version(project, owner)
    assert start(api, project, approved).status_code == 409
    draft = new_version(project, owner, approve=False)
    assert start(api, project, draft).status_code == 409
    other = Project.objects.create(name="Other", owner=outsider)
    ProjectMember.objects.create(project=other, user=outsider, role="owner")
    assert start(api, project, new_version(other, outsider)).status_code == 404
    bad = api.post(f"/api/projects/{project.id}/workflows", {"template": "deploy", "requirement_version_id": newer.id})
    assert bad.status_code == 422
    assert not WorkflowRun.objects.exists()


def test_one_workflow_at_a_time_and_not_alongside_an_analysis(api_for, project, approved, editor, script, act):
    api = api_for(editor)
    script.add(ARCH, "hold")
    run_id = act(start, api, project, approved).json()["id"]
    assert start(api, project, approved).status_code == 409

    # An analysis may not start while the workflow runs.
    api.post(f"/api/projects/{project.id}/requirements", {"text": "More made-up text."})
    response = api.post(f"/api/projects/{project.id}/analyses", {})
    assert response.status_code == 409

    act(api.post, f"/api/workflows/{run_id}/cancel")
    AgentExecution.objects.create(project=project, agent="requirement_analysis", status="running")
    assert start(api, project, approved).status_code == 409


def test_archived_project_refuses_workflows(api_for, project, approved, editor):
    Project.objects.filter(pk=project.pk).update(status="archived")
    assert start(api_for(editor), project, approved).status_code == 409


def test_a_workflow_step_is_resumed_only_through_its_workflow(api_for, project, approved, editor, script, act):
    script.add(ARCH, "permanent")
    api = api_for(editor)
    run_id = act(start, api, project, approved).json()["id"]
    execution_id = gate(run_id, "architecture").execution_id
    response = api.post(f"/api/analyses/{execution_id}/resume")
    assert response.status_code == 409
    assert "Resume the workflow" in response.json()["error"]["message"]


def test_an_agent_without_a_runner_fails_the_workflow_readably(api_for, project, approved, editor, act, monkeypatch):
    monkeypatch.delitem(registry.RUNNERS, ARCH, raising=False)
    run_id = act(start, api_for(editor), project, approved).json()["id"]
    run = WorkflowRun.objects.get(pk=run_id)
    assert run.status == "failed"
    assert "not available" in run.error


# --- Approval history ------------------------------------------------------------------------------


def test_approval_history_lists_every_kind(api_for, project, approved, owner, viewer, outsider):
    second = new_version(project, owner)
    body = api_for(viewer).get(f"/api/projects/{project.id}/approvals").json()
    assert [(a["kind"], a["decision"], a["subject_number"], a["user"]["username"]) for a in body] == [
        ("requirement", "approved", 2, "olivia"), ("requirement", "approved", 1, "olivia"),
    ]
    assert body[0]["subject_id"] == second.id
    assert api_for(outsider).get(f"/api/projects/{project.id}/approvals").status_code == 404
