"""Task 22 (AR-04): change requests. Approving a new requirement version marks only the affected
sections of the approved designs stale; the design_update workflow redoes just those, checks that
nothing else changed, and makes new drafts. Approved designs are never overwritten."""
import copy

import pytest

from ai_models.models import AIModelConfig
from audit.models import AuditLog
from designs.models import DesignVersion
from designs.stale import code_changes
from projects.models import Project, ProjectMember
from requirements.services import approve_version, create_version, edit_version, submit_requirement
from workflows.models import AgentTask, WorkflowRun

from tests.test_architecture_agent import architecture
from tests.test_database_agent import database

pytestmark = pytest.mark.django_db


def item(title, type="functional", code=None, description=None):
    data = {
        "type": type, "module": "Shop", "title": title, "description": description or f"{title} description.",
        "priority": "must", "source": "stated", "acceptance_criteria": [f"{title} works."],
    }
    if code:
        data["code"] = code
    if type == "non_functional":
        data.update(metric="p95 page load time", target="2", unit="seconds")
    return data


V1_ITEMS = [item("Log in"), item("Pay"), item("Fast", "non_functional"), item("Refunds in 14 days", "business_rule")]


@pytest.fixture
def owner(make_user):
    return make_user("olivia")


@pytest.fixture
def editor(make_user):
    return make_user("eddie")


@pytest.fixture
def project(owner, editor):
    project = Project.objects.create(name="Shop", owner=owner)
    ProjectMember.objects.create(project=project, user=owner, role="owner")
    ProjectMember.objects.create(project=project, user=editor, role="editor")
    return project


@pytest.fixture(autouse=True)
def configs(db):
    AIModelConfig.objects.create(provider="fake", model="fake-designer", purpose="requirement_analysis")


@pytest.fixture
def act(django_capture_on_commit_callbacks):
    def run(action, *args, **kwargs):
        with django_capture_on_commit_callbacks(execute=True):
            return action(*args, **kwargs)

    return run


def workflow(api, project, version, template="design"):
    return api.post(f"/api/projects/{project.id}/workflows", {"template": template, "requirement_version_id": version.id})


def produced(run_id, key):
    return DesignVersion.objects.get(pk=AgentTask.objects.get(workflow_run_id=run_id, key=key).output["design_version_id"])


@pytest.fixture
def designed(project, owner, editor, api_for, fake_provider, act):
    """Requirements v1 and both designs approved from it."""
    source = submit_requirement(project, owner, "Made-up shop text.")
    v1 = approve_version(create_version(project=project, source_input=source, created_by=owner,
                                        data={"content": {"overview": "A shop."}, "items": V1_ITEMS}), owner)
    fake_provider.add_json(architecture()).add_json(database())
    run_id = act(workflow, api_for(editor), project, v1).json()["id"]
    act(api_for(owner).post, f"/api/designs/{produced(run_id, 'architecture').id}/approve", {})
    act(api_for(owner).post, f"/api/designs/{produced(run_id, 'database').id}/approve", {})
    assert WorkflowRun.objects.get(pk=run_id).status == "succeeded"
    fake_provider.calls.clear()
    return v1


def new_requirements(v1, owner, items):
    draft, _ = edit_version(v1, {"content": {"overview": "A shop."}, "items": items}, owner)
    return approve_version(draft, owner)


def v1_items_with(**changes):
    items = [item("Log in", code="FR-001"), item("Pay", code="FR-002"), item("Fast", "non_functional", code="NFR-001"),
             item("Refunds in 14 days", "business_rule", code="BR-001")]
    for code, description in changes.items():
        next(i for i in items if i["code"] == code.replace("_", "-"))["description"] = description
    return items


def approved(kind):
    return DesignVersion.objects.filter(kind=kind, status="approved").order_by("-number").first()


# --- Marking stale ---------------------------------------------------------------------------------


def test_only_affected_sections_are_marked_stale(designed, owner):
    arch_before = copy.deepcopy(approved("architecture").content)
    v2 = new_requirements(designed, owner, v1_items_with(FR_002="Pay by card or wallet.") + [item("Search")])

    assert code_changes(designed, v2) == {"changed": ["FR-002"], "removed": [], "added": ["FR-003"]}
    arch = approved("architecture")
    assert {e["section"] for e in arch.stale_sections} == {"CMP-002", "CMP-003", "INT-001", "document"}
    assert next(e for e in arch.stale_sections if e["section"] == "CMP-002")["requirement_codes"] == ["FR-002"]
    assert next(e for e in arch.stale_sections if e["section"] == "document") == {
        "section": "document", "scope": "additions", "reason": "New requirements to design: FR-003.",
        "requirement_codes": ["FR-003"],
    }
    assert arch.content == arch_before and arch.status == "approved"

    db = approved("database")
    sections = {e["section"] for e in db.stale_sections}
    assert {"ENT-002", "ENT-003", "ENT-004", "TBL-002", "TBL-003", "TBL-004"} <= sections
    assert "TBL-001" not in sections and "ENT-001" not in sections
    assert any(e.get("scope") == "all" for e in db.stale_sections)  # Its architecture is out of date.
    assert AuditLog.objects.filter(action="design.marked_stale").count() == 2


def test_stale_markers_are_shown_and_block_nothing_approved(api_for, designed, owner):
    new_requirements(designed, owner, v1_items_with(FR_001="Log in with a code."))
    body = api_for(owner).get(f"/api/designs/{approved('architecture').id}").json()
    assert body["status"] == "approved"
    assert [e["section"] for e in body["stale_sections"]] == ["CMP-001", "CMP-002"]


def test_update_is_refused_when_nothing_is_out_of_date(api_for, project, designed, editor):
    response = workflow(api_for(editor), project, designed, "design_update")
    assert response.status_code == 409 and "already up to date" in response.json()["error"]["message"]


def test_update_needs_an_approved_architecture(api_for, project, owner, editor):
    source = submit_requirement(project, owner, "Made-up shop text.")
    v1 = approve_version(create_version(project=project, source_input=source, created_by=owner,
                                        data={"content": {}, "items": V1_ITEMS}), owner)
    response = workflow(api_for(editor), project, v1, "design_update")
    assert response.status_code == 409 and "Run the design workflow first" in response.json()["error"]["message"]


# --- The update workflow --------------------------------------------------------------------------------


def updated_architecture():
    output = architecture()
    output["components"][1]["responsibility"] = "Business logic, including wallets."
    output["components"].append({"id": "", "name": "Search index", "type": "other", "responsibility": "Finds products.",
                                 "interfaces": [], "requirement_codes": ["FR-003"]})
    return output


def test_the_update_changes_only_stale_sections_in_a_new_draft(api_for, project, designed, owner, editor, fake_provider, act):
    v2 = new_requirements(designed, owner, v1_items_with(FR_002="Pay by card or wallet.") + [item("Search")])
    arch_v1 = approved("architecture")

    touched = updated_architecture()
    touched["components"][0]["responsibility"] = "Pages, rewritten."  # Web app is not stale.
    db_update = database(uncovered_requirements=[{"code": "FR-003", "reason": "Search uses an external index."}])
    fake_provider.add_json(touched).add_json(updated_architecture()).add_json(db_update)
    run_id = act(workflow, api_for(editor), project, v2, "design_update").json()["id"]

    _, user = fake_provider.calls[0].messages
    assert "<design>" in user.content and "<changes>" in user.content and '"CMP-002"' in user.content
    assert "change request" in fake_provider.calls[0].messages[0].content
    retry = fake_provider.calls[1].messages[-1].content
    assert "components: Web app (CMP-001) is not out of date and must come back unchanged." in retry

    arch_v2 = produced(run_id, "architecture")
    assert (arch_v2.number, arch_v2.status, arch_v2.based_on_id, arch_v2.requirement_version_id) == (2, "draft", arch_v1.id, v2.id)
    assert arch_v2.execution.prompt_version == "architecture-design-v1+design-update-v1"
    assert {c["name"]: c["id"] for c in arch_v2.content["components"]} == {
        "Web app": "CMP-001", "API": "CMP-002", "Database": "CMP-003", "Search index": "CMP-004",
    }
    arch_v1.refresh_from_db()
    assert arch_v1.status == "approved" and arch_v1.content["components"][1]["responsibility"] == "Business logic."

    act(api_for(owner).post, f"/api/designs/{arch_v2.id}/approve", {})
    db_v2 = produced(run_id, "database")
    assert db_v2.based_on_id == approved("database").id and db_v2.architecture_version_id == arch_v2.id
    assert "design-update-v1" in db_v2.execution.prompt_version
    act(api_for(owner).post, f"/api/designs/{db_v2.id}/approve", {})
    assert WorkflowRun.objects.get(pk=run_id).status == "succeeded"
    assert len(fake_provider.calls) == 3


def test_a_design_nothing_changed_for_is_carried_over_without_the_model(api_for, project, designed, owner, editor, fake_provider, act):
    v2 = new_requirements(designed, owner, v1_items_with(BR_001="Refunds in 30 days."))
    assert approved("architecture").stale_sections == [] and approved("database").stale_sections == []

    run_id = act(workflow, api_for(editor), project, v2, "design_update").json()["id"]
    arch_v2 = produced(run_id, "architecture")
    assert arch_v2.status == "draft" and arch_v2.requirement_version_id == v2.id
    assert arch_v2.content == approved("architecture").content
    act(api_for(owner).post, f"/api/designs/{arch_v2.id}/approve", {})

    db_v2 = produced(run_id, "database")
    assert db_v2.content == approved("database").content and db_v2.requirement_version_id == v2.id
    act(api_for(owner).post, f"/api/designs/{db_v2.id}/approve", {})
    assert WorkflowRun.objects.get(pk=run_id).status == "succeeded"
    assert fake_provider.calls == []


def test_an_up_to_date_design_is_kept_and_its_gate_passes(api_for, project, designed, owner, editor, fake_provider, act):
    """The architecture was already updated by hand for the new version; only the database is redone."""
    v2 = new_requirements(designed, owner, v1_items_with(BR_001="Refunds in 30 days."))
    arch = approved("architecture")
    content = copy.deepcopy(arch.content)
    new_arch = api_for(editor).patch(f"/api/designs/{arch.id}", {"content": content}).json()
    DesignVersion.objects.filter(pk=new_arch["id"]).update(requirement_version=v2)
    act(api_for(owner).post, f"/api/designs/{new_arch['id']}/approve", {})

    run_id = act(workflow, api_for(editor), project, v2, "design_update").json()["id"]
    tasks = dict(AgentTask.objects.filter(workflow_run_id=run_id).values_list("key", "status"))
    assert tasks["architecture"] == "succeeded" and tasks["architecture_approval"] == "succeeded"
    assert produced(run_id, "architecture").id == new_arch["id"]
    assert tasks["database_approval"] == "waiting_approval"
    assert AuditLog.objects.filter(action="workflow.gate_skipped").exists()
    assert fake_provider.calls == []
