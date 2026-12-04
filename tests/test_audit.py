"""Audit logs: what is recorded, what is never recorded, and who can read them."""
import json
from datetime import timedelta

import pytest
from django.db import transaction
from django.test import override_settings
from django.utils import timezone

from agents.models import AgentExecution
from agents.services import stale_after
from ai_models.errors import ModelQuotaExceeded
from ai_models.models import AIModelConfig
from audit.api import PAGE_SIZE
from audit.models import AuditLog
from audit.services import record
from projects.models import Project, ProjectMember
from tests.conftest import PASSWORD

pytestmark = pytest.mark.django_db

SECRET_TEXT = "Made-up shop. Staff password is Hunter2-secret."


def good_output():
    return {
        "overview": "A made-up shop.",
        "modules": [],
        "requirements": [
            {
                "type": "functional",
                "module": "Accounts",
                "title": "Log in",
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
def project(owner, editor, viewer):
    project = Project.objects.create(name="Shop", owner=owner)
    for user, role in [(owner, "owner"), (editor, "editor"), (viewer, "viewer")]:
        ProjectMember.objects.create(project=project, user=user, role=role)
    return project


@pytest.fixture
def config(db):
    return AIModelConfig.objects.create(provider="fake", model="fake-analyst", purpose="requirement_analysis")


@pytest.fixture
def run_tasks(django_capture_on_commit_callbacks):
    return lambda: django_capture_on_commit_callbacks(execute=True)


def actions(**filters):
    return [(log.action, log.user.username if log.user else None) for log in AuditLog.objects.filter(**filters).order_by("id")]


def last(action):
    return AuditLog.objects.filter(action=action).latest("id")


def all_details_text():
    return json.dumps([log.details for log in AuditLog.objects.all()])


# --- Accounts ---------------------------------------------------------------------------


def test_register_login_logout_and_failed_login_are_logged(api_for):
    api = api_for(None)
    assert api.post("/api/auth/register", {"username": "nina", "email": "nina@example.com", "password": PASSWORD}).status_code == 201
    assert api.post("/api/auth/logout").status_code == 204
    assert api.post("/api/auth/login", {"login": "nina", "password": "wrong-password"}).status_code == 401
    assert api.post("/api/auth/login", {"login": "nina@example.com", "password": PASSWORD}).status_code == 200

    assert actions() == [
        ("user.registered", "nina"),
        ("user.logged_out", "nina"),
        ("user.login_failed", None),
        ("user.logged_in", "nina"),
    ]
    assert last("user.login_failed").details == {"login": "nina"}
    assert all(log.project is None for log in AuditLog.objects.all())
    assert PASSWORD not in all_details_text()
    assert "wrong-password" not in all_details_text()


def test_failed_login_identifier_is_cut_short(api_for):
    assert api_for(None).post("/api/auth/login", {"login": "x" * 254, "password": "nope"}).status_code == 401
    assert last("user.login_failed").details == {"login": "x" * 150}


def test_rejected_registration_is_not_logged(api_for, owner):
    api_for(None).post("/api/auth/register", {"username": "olivia", "email": "o2@example.com", "password": PASSWORD})
    assert not AuditLog.objects.exists()


# --- Projects and members -----------------------------------------------------------------


def test_project_create_update_archive_restore_are_logged(api_for, owner):
    api = api_for(owner)
    project_id = api.post("/api/projects", {"name": "Shop"}).json()["id"]
    api.patch(f"/api/projects/{project_id}", {"name": "Shop 2", "description": "New"})
    api.patch(f"/api/projects/{project_id}", {"status": "archived"})
    api.patch(f"/api/projects/{project_id}", {"status": "active"})

    assert actions(project_id=project_id) == [
        ("project.created", "olivia"),
        ("project.updated", "olivia"),
        ("project.archived", "olivia"),
        ("project.restored", "olivia"),
    ]
    assert last("project.updated").details == {"fields": ["description", "name"]}


def test_refused_project_edit_is_not_logged(api_for, project, viewer):
    assert api_for(viewer).patch(f"/api/projects/{project.id}", {"name": "Nope"}).status_code == 403
    assert not AuditLog.objects.exists()


def test_member_changes_are_logged(api_for, project, owner, make_user):
    newcomer = make_user("nina")
    api = api_for(owner)
    api.post(f"/api/projects/{project.id}/members", {"username": "nina", "role": "viewer"})
    api.patch(f"/api/projects/{project.id}/members/{newcomer.id}", {"role": "editor"})
    api.delete(f"/api/projects/{project.id}/members/{newcomer.id}")

    assert actions(project=project) == [
        ("member.added", "olivia"),
        ("member.role_changed", "olivia"),
        ("member.removed", "olivia"),
    ]
    assert last("member.added").details == {"member_id": newcomer.id, "member": "nina", "role": "viewer"}
    assert last("member.role_changed").details == {"member_id": newcomer.id, "member": "nina", "from": "viewer", "to": "editor"}
    assert last("member.removed").details == {"member_id": newcomer.id, "member": "nina", "role": "editor"}


# --- Requirements, analyses and versions --------------------------------------------------


def test_requirement_text_is_never_logged(api_for, project, editor):
    response = api_for(editor).post(f"/api/projects/{project.id}/requirements", {"text": SECRET_TEXT})
    assert response.status_code == 201

    log = last("requirement.submitted")
    assert (log.user, log.project) == (editor, project)
    assert log.details == {"requirement_id": response.json()["id"], "characters": len(SECRET_TEXT)}
    assert "Hunter2" not in all_details_text()


def test_analysis_lifecycle_and_versions_are_logged(api_for, fake_provider, config, project, owner, editor, run_tasks):
    editor_api, owner_api = api_for(editor), api_for(owner)
    editor_api.post(f"/api/projects/{project.id}/requirements", {"text": SECRET_TEXT})

    fake_provider.add_json(good_output())
    with run_tasks():
        run = editor_api.post(f"/api/projects/{project.id}/analyses", {"answers": [{"question_id": "Q1", "answer": "Visa"}]}).json()
    version = editor_api.get(f"/api/versions/{editor_api.get(f'/api/analyses/{run['id']}').json()['version_id']}").json()

    items = [{k: v for k, v in item.items()} for item in version["items"]]
    items[0]["title"] = "Log in securely"
    editor_api.patch(f"/api/versions/{version['id']}", {"content": version["content"], "items": items})
    owner_api.post(f"/api/versions/{version['id']}/approve", {"comment": "Fine"})
    new_draft = editor_api.patch(f"/api/versions/{version['id']}", {"content": version["content"], "items": items}).json()

    assert actions(project=project) == [
        ("requirement.submitted", "eddie"),
        ("analysis.started", "eddie"),
        ("analysis.succeeded", None),
        ("version.edited", "eddie"),
        ("version.approved", "olivia"),
        ("version.draft_created", "eddie"),
    ]
    assert last("analysis.started").details["answers"] == 1
    assert last("analysis.succeeded").details == {"run_id": run["id"], "step": "save", "version_id": version["id"]}
    assert last("version.approved").details == {"version_id": version["id"], "number": 1}
    assert last("version.draft_created").details == {"version_id": new_draft["id"], "number": 2, "based_on_number": 1}
    text = all_details_text()
    assert "Hunter2" not in text and "Log in securely" not in text and "Visa" not in text and "Fine" not in text


@override_settings(AI_MODEL_MAX_RETRIES=0)
def test_failed_cancelled_resumed_runs_are_logged_without_error_text(api_for, fake_provider, config, project, editor, run_tasks):
    api = api_for(editor)
    api.post(f"/api/projects/{project.id}/requirements", {"text": "Made-up shop."})
    fake_provider.add_error(ModelQuotaExceeded("The model account has run out of quota."))
    with run_tasks():
        run = api.post(f"/api/projects/{project.id}/analyses").json()
    assert api.get(f"/api/analyses/{run['id']}").json()["status"] == "failed"

    with run_tasks():
        api.post(f"/api/analyses/{run['id']}/resume")  # no queued output: fails again
    resumed_failed = AgentExecution.objects.get(pk=run["id"])
    assert resumed_failed.status == "failed"

    with transaction.atomic():
        AgentExecution.objects.filter(pk=run["id"]).update(status="pending")
    api.post(f"/api/analyses/{run['id']}/cancel")

    assert actions(project=project) == [
        ("requirement.submitted", "eddie"),
        ("analysis.started", "eddie"),
        ("analysis.failed", None),
        ("analysis.resumed", "eddie"),
        ("analysis.failed", None),
        ("analysis.cancelled", "eddie"),
    ]
    assert last("analysis.resumed").details["previous_status"] == "failed"
    assert "quota" not in all_details_text()


def test_interrupted_run_is_logged_once(api_for, config, project, editor):
    api = api_for(editor)
    api.post(f"/api/projects/{project.id}/requirements", {"text": "Made-up shop."})
    run = AgentExecution.objects.create(project=project, created_by=editor, status="running", step="analyze")
    AgentExecution.objects.filter(pk=run.pk).update(updated_at=timezone.now() - stale_after() - timedelta(seconds=5))

    api.get(f"/api/analyses/{run.pk}")
    api.get(f"/api/analyses/{run.pk}")

    assert actions(action="analysis.interrupted") == [("analysis.interrupted", None)]
    assert last("analysis.interrupted").details == {"run_id": run.pk, "step": "analyze"}


# --- Integrity ------------------------------------------------------------------------------


def test_entries_cannot_be_changed(project, owner):
    log = record("project.created", user=owner, project=project)
    log.action = "something.else"
    with pytest.raises(ValueError):
        log.save()
    assert AuditLog.objects.get(pk=log.pk).action == "project.created"


def test_rolled_back_action_leaves_no_entry(api_for, project, owner, monkeypatch):
    from projects import api as projects_api

    def fail_after_record(*args, **kwargs):
        record(*args, **kwargs)
        raise RuntimeError("boom")

    monkeypatch.setattr(projects_api, "record", fail_after_record)
    assert api_for(owner).patch(f"/api/projects/{project.id}", {"name": "Shop 2"}).status_code == 500

    assert not AuditLog.objects.exists()
    assert Project.objects.get(pk=project.pk).name == "Shop"


def test_anonymous_user_is_stored_as_no_user(project):
    from django.contrib.auth.models import AnonymousUser

    assert record("x.y", user=AnonymousUser(), project=project).user is None


# --- Reading the log ------------------------------------------------------------------------


def test_owner_reads_project_log_newest_first(api_for, project, owner, editor):
    other = Project.objects.create(name="Other", owner=owner)
    record("project.created", user=owner, project=project)
    record("project.updated", user=editor, project=project, fields=["name"])
    record("project.created", user=owner, project=other)
    record("user.logged_in", user=owner)

    body = api_for(owner).get(f"/api/projects/{project.id}/audit").json()

    assert [(e["action"], e["user"]["username"], e["details"]) for e in body["entries"]] == [
        ("project.updated", "eddie", {"fields": ["name"]}),
        ("project.created", "olivia", {}),
    ]
    assert body["next_before"] is None
    assert set(body["entries"][0]) == {"id", "action", "user", "details", "created_at"}


def test_log_pages(api_for, project, owner):
    for i in range(PAGE_SIZE + 5):
        record("project.updated", user=owner, project=project, n=i)
    api = api_for(owner)

    first = api.get(f"/api/projects/{project.id}/audit").json()
    second = api.get(f"/api/projects/{project.id}/audit", before=first["next_before"]).json()

    assert len(first["entries"]) == PAGE_SIZE
    assert first["entries"][0]["details"] == {"n": PAGE_SIZE + 4}
    assert [e["details"]["n"] for e in second["entries"]] == [4, 3, 2, 1, 0]
    assert second["next_before"] is None


def test_only_owners_read_the_log(api_for, project, editor, viewer, make_user):
    path = f"/api/projects/{project.id}/audit"
    assert api_for(editor).get(path).status_code == 403
    assert api_for(viewer).get(path).status_code == 403
    assert api_for(make_user("oscar")).get(path).status_code == 404
    assert api_for(None).get(path).status_code == 401
    assert api_for(editor).get("/api/projects/999999/audit").status_code == 404


def test_bad_page_cursor_is_rejected(api_for, project, owner):
    assert api_for(owner).get(f"/api/projects/{project.id}/audit", before=0).status_code == 422
