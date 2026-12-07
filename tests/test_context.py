"""Task 18 (FR-019): project context, the input assembled for each agent, and input hashes so
unchanged input is not analysed again. Context never crosses projects."""
import pytest

from agents.models import AgentExecution
from ai_models.models import AIModelConfig, AIModelUsage
from audit.models import AuditLog
from context.models import ContextEntry
from context.services import ContextError, build_for, input_hash
from projects.models import Project, ProjectMember
from requirements.models import RequirementVersion
from requirements.services import approve_version, create_version, submit_requirement

pytestmark = pytest.mark.django_db

CONTENT = {"overview": "A made-up shop.", "modules": [{"name": "Accounts", "description": "Sign-in"}]}


def item(title, type="functional"):
    data = {
        "type": type, "module": "Accounts", "title": title, "description": f"{title} description.",
        "priority": "must", "source": "stated", "acceptance_criteria": [f"{title} works."],
    }
    if type == "non_functional":
        data.update(metric="p95 page load time", target="2", unit="seconds")
    return data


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


def make_project(name, owner, **members):
    project = Project.objects.create(name=name, owner=owner)
    ProjectMember.objects.create(project=project, user=owner, role="owner")
    for role, user in members.items():
        ProjectMember.objects.create(project=project, user=user, role=role)
    return project


@pytest.fixture
def project(owner, editor, viewer):
    return make_project("Shop", owner, editor=editor, viewer=viewer)


def approved_version(project, owner, titles=("Log in", "Pay")):
    source = submit_requirement(project, owner, "Made-up shop text.")
    version = create_version(
        project=project, source_input=source, created_by=owner,
        data={"content": CONTENT, "items": [item(t) for t in titles] + [item("Fast", "non_functional")]},
    )
    return approve_version(version, owner)


def add(api, project, kind="standard", title="Naming", content="Use snake_case for tables."):
    return api.post(f"/api/projects/{project.id}/context", {"kind": kind, "title": title, "content": content})


# --- Entries ---------------------------------------------------------------------------------


def test_editor_adds_and_everyone_lists(api_for, project, editor, viewer):
    response = add(api_for(editor), project, kind="technology", title="Backend", content="Django and PostgreSQL.")
    assert response.status_code == 201
    body = response.json()
    assert body["kind"] == "technology" and body["active"] is True
    assert body["created_by"]["username"] == "eddie"
    assert body["source_requirement_version_id"] is None

    listed = api_for(viewer).get(f"/api/projects/{project.id}/context").json()
    assert [e["title"] for e in listed] == ["Backend"]
    assert AuditLog.objects.filter(action="context.added", details__entry_id=body["id"]).exists()


def test_roles_and_access(api_for, project, viewer, outsider, editor):
    assert add(api_for(viewer), project).status_code == 403
    assert add(api_for(outsider), project).status_code == 404
    assert api_for(outsider).get(f"/api/projects/{project.id}/context").status_code == 404
    assert api_for().get(f"/api/projects/{project.id}/context").status_code == 401
    entry = add(api_for(editor), project).json()
    assert api_for(viewer).patch(f"/api/context/{entry['id']}", {"title": "X"}).status_code == 403
    assert api_for(outsider).patch(f"/api/context/{entry['id']}", {"title": "X"}).status_code == 404
    assert api_for(outsider).delete(f"/api/context/{entry['id']}").status_code == 404
    assert api_for(viewer).delete(f"/api/context/{entry['id']}").status_code == 403


def test_only_standard_and_technology_are_added_by_hand(api_for, project, editor):
    for kind in ("requirements", "architecture_decision", "other"):
        assert add(api_for(editor), project, kind=kind).status_code == 422
    assert add(api_for(editor), project, title="   ", content="x").status_code == 422
    assert add(api_for(editor), project, content="x" * 20001).status_code == 422


def test_archived_project_refuses_changes(api_for, project, editor):
    entry = add(api_for(editor), project).json()
    Project.objects.filter(pk=project.pk).update(status="archived")
    assert add(api_for(editor), project).status_code == 409
    assert api_for(editor).patch(f"/api/context/{entry['id']}", {"title": "New"}).status_code == 409


def test_edit_and_deactivate(api_for, project, editor):
    api = api_for(editor)
    entry = add(api, project).json()

    response = api.patch(f"/api/context/{entry['id']}", {"content": "Use lower_snake_case."})
    assert response.status_code == 200
    assert response.json()["content"] == "Use lower_snake_case."
    assert AuditLog.objects.get(action="context.updated").details["fields"] == ["content"]

    response = api.delete(f"/api/context/{entry['id']}")
    assert response.status_code == 200 and response.json()["active"] is False
    assert AuditLog.objects.filter(action="context.deactivated").count() == 1
    assert api.get(f"/api/projects/{project.id}/context").json() == []
    all_entries = api.get(f"/api/projects/{project.id}/context", include_inactive="true").json()
    assert [e["id"] for e in all_entries] == [entry["id"]]

    assert api.patch(f"/api/context/{entry['id']}", {"active": True}).json()["active"] is True


# --- Automatic requirements entry ----------------------------------------------------------


def test_approval_writes_the_requirements_entry(api_for, project, owner, viewer):
    first = approved_version(project, owner)
    entry = ContextEntry.objects.get(project=project, kind="requirements")
    assert entry.title == "Approved requirements v1"
    assert entry.source_requirement_version == first and entry.created_by == owner
    assert "FR-001 (must): Log in" in entry.content
    assert "NFR-001 (must): Fast [target: p95 page load time 2 seconds]" in entry.content
    assert "Modules: Accounts" in entry.content

    second = approved_version(project, owner, titles=("Search",))
    entries = ContextEntry.objects.filter(project=project, kind="requirements")
    assert [(e.source_requirement_version_id, e.active) for e in entries.order_by("id")] == [
        (first.id, False), (second.id, True),
    ]


def test_editing_an_automatic_entry_leaves_its_version_alone(api_for, project, owner):
    version = approved_version(project, owner)
    entry = ContextEntry.objects.get(project=project, kind="requirements")
    api_for(owner).patch(f"/api/context/{entry.id}", {"content": "Shortened."})
    version.refresh_from_db()
    assert version.status == "approved"
    assert version.items.filter(code="FR-001", title="Log in").exists()
    assert version.srs_document.markdown.count("Log in") >= 1


# --- Agent input -------------------------------------------------------------------------------


def test_build_for_uses_the_latest_approved_version_and_active_context(api_for, project, owner, editor):
    approved_version(project, owner, titles=("Old",))
    latest = approved_version(project, owner, titles=("Log in",))
    api = api_for(editor)
    add(api, project, kind="technology", title="Backend", content="Django.")
    gone = add(api, project, title="Old rule", content="Tabs.").json()
    api.delete(f"/api/context/{gone['id']}")

    data = build_for("architecture_design", project)

    assert data["requirements"]["id"] == latest.id
    assert [i["code"] for i in data["requirements"]["items"]] == ["FR-002", "NFR-002"]
    assert data["requirements"]["items"][0]["acceptance_criteria"] == ["Log in works."]
    # The requirements entry is left out (the version is sent in full), and so are inactive entries.
    assert [(c["kind"], c["title"]) for c in data["context"]] == [("technology", "Backend")]


def test_build_for_never_crosses_projects(api_for, project, owner, outsider):
    other = make_project("Other", outsider)
    other_version = approved_version(other, outsider)
    ContextEntry.objects.create(project=other, kind="standard", title="Secret rule", content="Other project only.")
    mine = approved_version(project, owner)

    data = build_for("architecture_design", project)
    assert data["requirements"]["id"] == mine.id
    assert all(c["title"] != "Secret rule" for c in data["context"])

    with pytest.raises(ContextError):
        build_for("architecture_design", project, {"requirement_version_id": other_version.id})


def test_build_for_needs_an_approved_version(project, owner):
    with pytest.raises(ContextError) as caught:
        build_for("architecture_design", project)
    assert caught.value.status == 409
    source = submit_requirement(project, owner, "Text.")
    draft = create_version(project=project, source_input=source, created_by=owner,
                           data={"content": CONTENT, "items": [item("Log in")]})
    with pytest.raises(ContextError):
        build_for("architecture_design", project, {"requirement_version_id": draft.id})


def test_input_hash_depends_on_input_prompt_and_model():
    data = {"a": 1, "b": [1, 2]}
    base = input_hash(data, "p-v1", "fake/m")
    assert base == input_hash({"b": [1, 2], "a": 1}, "p-v1", "fake/m")
    assert len(base) == 64
    assert base != input_hash({"a": 2, "b": [1, 2]}, "p-v1", "fake/m")
    assert base != input_hash(data, "p-v2", "fake/m")
    assert base != input_hash(data, "p-v1", "fake/other")


# --- Unchanged input is not analysed again ------------------------------------------------------


def good_output(title="Log in"):
    return {
        "overview": "A made-up shop.",
        "modules": [{"name": "Accounts", "description": "Sign-in"}],
        "requirements": [
            {"code": "", "type": "functional", "module": "Accounts", "title": title, "description": "Users log in.",
             "priority": "must", "source": "stated", "acceptance_criteria": ["Given a user, they log in."],
             "metric": "", "target": "", "unit": ""},
        ],
        "dependencies": [], "assumptions": [], "clarification_questions": [],
    }


@pytest.fixture
def model_config(db):
    return AIModelConfig.objects.create(provider="fake", model="fake-analyst", purpose="requirement_analysis")


@pytest.fixture
def analyse(django_capture_on_commit_callbacks):
    """Start an analysis, run its queued task, and return the finished run."""

    def run(api, project, **data):
        with django_capture_on_commit_callbacks(execute=True):
            response = api.post(f"/api/projects/{project.id}/analyses", data)
        assert response.status_code == 202, response.content
        return api.get(f"/api/analyses/{response.json()['id']}").json()

    return run


def test_unchanged_input_reuses_the_earlier_result(api_for, project, editor, fake_provider, model_config, analyse):
    api = api_for(editor)
    api.post(f"/api/projects/{project.id}/requirements", {"text": "Made-up: users log in."})
    fake_provider.add_json(good_output())
    first = analyse(api, project)
    assert first["status"] == "succeeded" and first["reused_from_run_id"] is None
    assert len(first["input_hash"]) == 64

    second = analyse(api, project)

    assert second["status"] == "succeeded"
    assert second["version_id"] == first["version_id"]
    assert second["reused_from_run_id"] == first["id"]
    assert second["input_hash"] == first["input_hash"]
    assert second["model_calls"] == 0
    assert len(fake_provider.calls) == 1
    assert RequirementVersion.objects.filter(project=project).count() == 1


def test_fresh_run_and_changed_input_call_the_model(api_for, project, editor, fake_provider, model_config, analyse):
    api = api_for(editor)
    api.post(f"/api/projects/{project.id}/requirements", {"text": "Made-up: users log in."})
    fake_provider.add_json(good_output()).add_json(good_output("Sign in")).add_json(good_output("Search"))
    first = analyse(api, project)

    fresh = analyse(api, project, fresh=True)
    assert fresh["reused_from_run_id"] is None and fresh["model_calls"] == 1
    assert fresh["version_id"] != first["version_id"]

    api.post(f"/api/projects/{project.id}/requirements", {"text": "Made-up: users search products."})
    changed = analyse(api, project)
    assert changed["reused_from_run_id"] is None and changed["input_hash"] != first["input_hash"]
    assert len(fake_provider.calls) == 3


def test_a_changed_model_is_analysed_again(api_for, project, editor, fake_provider, model_config, analyse):
    api = api_for(editor)
    api.post(f"/api/projects/{project.id}/requirements", {"text": "Made-up: users log in."})
    fake_provider.add_json(good_output()).add_json(good_output())
    analyse(api, project)
    AIModelConfig.objects.filter(pk=model_config.pk).update(model="fake-analyst-2")

    second = analyse(api, project)
    assert second["reused_from_run_id"] is None and second["model"] == "fake/fake-analyst-2"


def test_reuse_never_crosses_projects(api_for, project, editor, owner, fake_provider, model_config, analyse):
    other = make_project("Other", owner, editor=editor)
    api = api_for(editor)
    fake_provider.add_json(good_output()).add_json(good_output())
    for p in (project, other):
        api.post(f"/api/projects/{p.id}/requirements", {"text": "Made-up: users log in."})
    first = analyse(api, project)
    second = analyse(api, other)

    assert second["input_hash"] == first["input_hash"]
    assert second["reused_from_run_id"] is None
    assert RequirementVersion.objects.get(pk=second["version_id"]).project == other
    assert AIModelUsage.objects.filter(execution_id=second["id"]).count() == 1
    assert AgentExecution.objects.filter(input_hash=first["input_hash"]).count() == 2
