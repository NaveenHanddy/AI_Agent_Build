"""Task 27: approval subjects, gates that find their subject generically, start checks per
template. A test-only subject type (backed by requirement versions) stands in for the subjects
later tasks add, such as change sets and push requests."""
import pytest
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.utils import timezone

from audit.models import AuditLog
from projects.models import Project, ProjectMember
from requirements.models import Approval
from requirements.services import approve_version, create_version, submit_requirement
from workflows import templates
from workflows.models import AgentTask, WorkflowRun
from workflows.services import WorkflowError, advance, decide_gate, resume_workflow, start_workflow, waiting_gate_for
from workflows.subjects import SubjectType, get_subject, register_subject, unregister_subject

pytestmark = pytest.mark.django_db

TEST_SUBJECT = "test_version"


@pytest.fixture
def owner(make_user):
    return make_user("olivia")


@pytest.fixture
def project(owner):
    project = Project.objects.create(name="Shop", owner=owner)
    ProjectMember.objects.create(project=project, user=owner, role="owner")
    return project


def version(project, owner, approve=False):
    source = submit_requirement(project, owner, "Made-up shop text.")
    made = create_version(project=project, source_input=source, created_by=owner, data={
        "content": {"overview": "A shop."},
        "items": [{"type": "functional", "module": "Accounts", "title": "Log in", "description": "Log in.",
                   "priority": "must", "source": "stated", "acceptance_criteria": ["Logging in works."]}],
    })
    return approve_version(made, owner) if approve else made


@pytest.fixture
def test_subject():
    """A subject type with no Approval column, like one a later task would add."""
    register_subject(SubjectType(
        name=TEST_SUBJECT, model="requirements.RequirementVersion", output_key="checked_id",
        is_approved=lambda v: v.status == "approved", label=lambda v: None,
    ))
    yield get_subject(TEST_SUBJECT)
    unregister_subject(TEST_SUBJECT)


def gated_run(project, owner, output: dict) -> WorkflowRun:
    """A running workflow whose first step has finished with `output` and whose gate waits on it."""
    run = WorkflowRun.objects.create(project=project, template="design", status="running", created_by=owner)
    AgentTask.objects.create(workflow_run=run, key="check", position=0, kind="agent", agent="x", status="succeeded",
                             output=output)
    AgentTask.objects.create(workflow_run=run, key="check_approval", position=1, kind="approval_gate",
                             depends_on=["check"], subject={"type": TEST_SUBJECT})
    return run


def gate_of(run):
    return run.tasks.get(key="check_approval")


# --- Generic gates ------------------------------------------------------------------------------


def test_a_gate_waits_on_its_subject_and_is_found_by_it(project, owner, test_subject):
    draft = version(project, owner)
    run = gated_run(project, owner, {"checked_id": draft.id})

    run = advance(run.id)

    gate = gate_of(run)
    assert (run.status, gate.status) == ("waiting_approval", "waiting_approval")
    assert gate.subject == {"type": TEST_SUBJECT, "id": draft.id}
    assert waiting_gate_for(project.id, TEST_SUBJECT, draft.id) == gate
    assert waiting_gate_for(project.id, TEST_SUBJECT, draft.id + 1) is None
    assert waiting_gate_for(project.id, "design_version", draft.id) is None


def test_approving_a_generic_gate_lets_the_workflow_finish(project, owner, test_subject, django_capture_on_commit_callbacks):
    run = gated_run(project, owner, {"checked_id": version(project, owner).id})
    advance(run.id)

    with django_capture_on_commit_callbacks(execute=True):
        decide_gate(gate_of(run), True, owner)

    run.refresh_from_db()
    assert (run.status, gate_of(run).status) == ("succeeded", "succeeded")
    assert AuditLog.objects.filter(action="workflow.gate_approved", details__task="check_approval").exists()


def test_rejecting_a_generic_gate_cancels_and_resume_waits_again(project, owner, test_subject, django_capture_on_commit_callbacks):
    draft = version(project, owner)
    run = gated_run(project, owner, {"checked_id": draft.id})
    advance(run.id)

    decide_gate(gate_of(run), False, owner)
    run.refresh_from_db()
    assert run.status == "cancelled"
    assert gate_of(run).status == "cancelled"

    # The step before the gate was rejected, so it runs again; until then the gate has no subject.
    run.tasks.filter(key="check").update(status="succeeded", output={"checked_id": draft.id})
    run.tasks.filter(key="check_approval").update(status="cancelled")
    with django_capture_on_commit_callbacks(execute=False):
        resume_workflow(run, owner)
    assert gate_of(run).subject == {"type": TEST_SUBJECT}
    advance(run.id)
    assert gate_of(run).subject == {"type": TEST_SUBJECT, "id": draft.id}


def test_a_gate_passes_at_once_when_its_subject_is_already_approved(project, owner, test_subject):
    approved = version(project, owner, approve=True)
    run = gated_run(project, owner, {"checked_id": approved.id})

    run = advance(run.id)

    assert (run.status, gate_of(run).status) == ("succeeded", "succeeded")
    assert AuditLog.objects.filter(action="workflow.gate_skipped", details__task="check_approval").exists()


def test_a_gate_with_nothing_to_approve_fails_the_run(project, owner, test_subject):
    run = gated_run(project, owner, {"something_else": 1})

    run = advance(run.id)

    assert run.status == "failed"
    assert "produced nothing to approve" in run.error
    assert gate_of(run).status == "failed"


def test_a_subject_name_is_registered_once():
    with pytest.raises(ValueError, match="already registered"):
        register_subject(SubjectType(name="design_version", model="x.Y", output_key="id",
                                     is_approved=lambda v: True, label=lambda v: None))
    with pytest.raises(ValueError, match="Unknown approval subject"):
        get_subject("nothing")


# --- Approvals ----------------------------------------------------------------------------------


def test_approvals_know_their_subject_type(project, owner, api_for):
    approved = version(project, owner, approve=True)
    approval = approved.approvals.get()

    assert approval.subject_type.name == "requirement_version"
    assert approval.subject == approved
    body = api_for(owner).get(f"/api/projects/{project.id}/approvals").json()
    assert [(a["subject_type"], a["subject_id"], a["subject_number"]) for a in body] == [
        ("requirement_version", approved.id, 1),
    ]


def test_the_database_still_refuses_a_subject_that_does_not_match_the_kind(project, owner):
    draft = version(project, owner)
    with pytest.raises(IntegrityError), transaction.atomic():
        Approval.objects.create(kind="architecture", requirement_version=draft, user=owner, decision="approved")
    with pytest.raises(IntegrityError), transaction.atomic():
        Approval.objects.create(kind="requirement", user=owner, decision="approved")


# --- Start checks per template ------------------------------------------------------------------


def test_a_template_runs_its_own_start_check(project, owner, monkeypatch):
    seen = []

    def check(checked_project, run_input):
        seen.append((checked_project.id, run_input))
        return {**run_input, "checked": True}

    monkeypatch.setitem(templates.TEMPLATES, "design", templates.Template("design", [], check))

    run = start_workflow(project, owner, "design", {"requirement_version_id": 5})

    assert seen == [(project.id, {"requirement_version_id": 5})]
    assert run.input == {"requirement_version_id": 5, "checked": True}


def test_a_template_refuses_a_mode_it_does_not_allow(project, owner, monkeypatch):
    monkeypatch.setitem(templates.TEMPLATES, "design", templates.Template("design", [], lambda p, i: i, modes=()))

    with pytest.raises(WorkflowError, match="not available for projects in mode 'test_existing'"):
        start_workflow(project, owner, "design", {})
    assert not WorkflowRun.objects.exists()


def test_a_failed_start_check_starts_nothing(project, owner):
    with pytest.raises(WorkflowError, match="latest approved requirement version"):
        start_workflow(project, owner, "design", {"requirement_version_id": version(project, owner).id})
    with pytest.raises(WorkflowError, match="no approved architecture"):
        start_workflow(project, owner, "design_update", {"requirement_version_id": version(project, owner, True).id})
    assert not WorkflowRun.objects.exists()


def test_an_unknown_template_is_refused(project, owner):
    with pytest.raises(WorkflowError) as error:
        start_workflow(project, owner, "build_new", {})
    assert error.value.status == 422


def test_design_gates_are_created_with_their_subject_type(project, owner, django_capture_on_commit_callbacks):
    approved = version(project, owner, approve=True)
    with django_capture_on_commit_callbacks(execute=False):
        run = start_workflow(project, owner, "design", {"requirement_version_id": approved.id})

    assert {t.key: t.subject for t in run.tasks.all()} == {
        "architecture": {}, "architecture_approval": {"type": "design_version"},
        "database": {}, "database_approval": {"type": "design_version"},
    }


# --- Migration ----------------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_the_migration_gives_existing_gates_their_subject(make_user):
    executor = MigrationExecutor(connection)
    before = [("workflows", "0001_initial")]
    executor.migrate(before)
    old = executor.loader.project_state(before).apps
    # Users and projects are untouched by this migration; the workflow rows use the old models.
    user = make_user("olivia")
    project = Project.objects.create(name="Shop", owner=user)
    Run, Task = old.get_model("workflows", "WorkflowRun"), old.get_model("workflows", "AgentTask")
    now = timezone.now()
    run = Run.objects.create(project_id=project.id, template="design", status="waiting_approval", created_by_id=user.id,
                             created_at=now, updated_at=now)
    for key, kind, position, status, depends_on, output in [
        ("architecture", "agent", 0, "succeeded", [], {"design_version_id": 42}),
        ("architecture_approval", "approval_gate", 1, "waiting_approval", ["architecture"], {}),
        ("database_approval", "approval_gate", 3, "blocked", ["database"], {}),
    ]:
        Task.objects.create(workflow_run=run, key=key, kind=kind, position=position, status=status,
                            depends_on=depends_on, output=output, created_at=now, updated_at=now)

    executor = MigrationExecutor(connection)
    executor.migrate(executor.loader.graph.leaf_nodes())

    subjects = {t.key: t.subject for t in AgentTask.objects.filter(workflow_run_id=run.id)}
    assert subjects == {
        "architecture": {},
        "architecture_approval": {"type": "design_version", "id": 42},
        "database_approval": {"type": "design_version"},
    }
    assert waiting_gate_for(project.id, "design_version", 42).key == "architecture_approval"
