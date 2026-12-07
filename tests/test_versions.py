"""Editing, approval, version history and SRS markdown (task 9)."""
import pytest
from django.test import Client

from projects.models import Project, ProjectMember
from requirements.models import Approval, RequirementItem, RequirementVersion, SrsDocument
from requirements.services import create_version, submit_requirement
from requirements.srs import esc

pytestmark = pytest.mark.django_db

NOT_FOUND = {"error": {"code": "not_found", "message": "Not found."}}
CRITERION = "Given a user, when they log in, then they see the dashboard."
CONTENT = {
    "overview": "A made-up shop.",
    "modules": [{"name": "Accounts", "description": "Sign-in"}],
    "dependencies": ["Payment provider"],
    "assumptions": ["Cards only"],
    "clarification_questions": [{"id": "Q1", "question": "Which cards?", "why_it_matters": "Fees differ."}],
}


def item(title="Log in", type="functional", code=None, module="Accounts", criteria=(CRITERION,), **extra):
    data = {
        "type": type, "module": module, "title": title, "description": f"{title} description.",
        "priority": "must", "source": "stated", "acceptance_criteria": list(criteria),
    }
    if type == "non_functional":
        data.update(metric="p95 page load time", target="2", unit="seconds")  # task 15: NFRs are measurable
    data.update(extra)
    if code:
        data["code"] = code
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


@pytest.fixture
def project(owner, editor, viewer):
    project = Project.objects.create(name="Shop", owner=owner)
    for user, role in [(owner, "owner"), (editor, "editor"), (viewer, "viewer")]:
        ProjectMember.objects.create(project=project, user=user, role=role)
    return project


@pytest.fixture
def draft(project, owner):
    source = submit_requirement(project, owner, "Made-up shop text.")
    return create_version(
        project=project, source_input=source, created_by=owner,
        data={"content": CONTENT, "items": [item("Log in"), item("Pay"), item("Fast", type="non_functional", criteria=())]},
    )


def edit(api, version, items, content=CONTENT, **extra):
    return api.patch(f"/api/versions/{version.id}", {"content": content, "items": items, **extra})


def approve(api, version, comment=""):
    return api.post(f"/api/versions/{version.id}/approve", {"comment": comment})


def items_of(version):
    return list(version.items.values_list("code", "title", "status"))


# --- Editing drafts in place ----------------------------------------------------------


def test_editing_a_draft_changes_it_in_place(api_for, draft, editor):
    response = edit(api_for(editor), draft, [
        item("Log in securely", code="FR-001"),
        item("Pay", code="FR-002"),
        item("Fast", type="non_functional", code="NFR-001", criteria=()),
        item("Search"),
    ], content={**CONTENT, "overview": "Edited overview."})

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == draft.id and body["number"] == 1 and body["status"] == "draft"
    assert body["content"]["overview"] == "Edited overview."
    assert [(i["code"], i["title"]) for i in body["items"]] == [
        ("FR-001", "Log in securely"), ("FR-002", "Pay"), ("NFR-001", "Fast"), ("FR-003", "Search"),
    ]
    assert RequirementVersion.objects.count() == 1


def test_items_left_out_are_kept_as_removed(api_for, draft, editor):
    response = edit(api_for(editor), draft, [item("Log in", code="FR-001")])

    assert response.status_code == 200
    draft.refresh_from_db()
    assert items_of(draft) == [
        ("FR-001", "Log in", "active"), ("FR-002", "Pay", "removed"), ("NFR-001", "Fast", "removed"),
    ]


def test_codes_of_items_dropped_from_a_draft_are_never_reused(api_for, draft, editor):
    api = api_for(editor)
    edit(api, draft, [item("Log in", code="FR-001"), item("Pay", code="FR-002"), item("Wishlist")])  # FR-003
    edit(api, draft, [item("Log in", code="FR-001"), item("Pay", code="FR-002")])  # FR-003 left out
    edit(api, draft, [item("Log in", code="FR-001"), item("Pay", code="FR-002"), item("Reviews")])

    draft.refresh_from_db()
    codes = dict((code, (title, status)) for code, title, status in items_of(draft))
    assert codes["FR-003"] == ("Wishlist", "removed")
    assert codes["FR-004"] == ("Reviews", "active")


def test_a_removed_item_can_be_restored(api_for, draft, editor):
    api = api_for(editor)
    edit(api, draft, [item("Log in", code="FR-001")])

    edit(api, draft, [item("Log in", code="FR-001"), item("Pay", code="FR-002")])

    draft.refresh_from_db()
    assert ("FR-002", "Pay", "active") in items_of(draft)


@pytest.mark.parametrize(
    "items",
    [
        [item(criteria=())],
        [item(code="FR-099")],
        [item(code="FR-001"), item(code="FR-001")],
        [item(priority="urgent")],
        [item(status="removed")],
    ],
    ids=["no-criteria", "unknown-code", "duplicate-code", "bad-priority", "new-removed"],
)
def test_invalid_edits_change_nothing(api_for, draft, editor, items):
    before = (items_of(draft), draft.content)

    response = edit(api_for(editor), draft, items)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert "The version data is invalid." in response.json()["error"]["message"]
    draft.refresh_from_db()
    assert (items_of(draft), draft.content) == before


def test_invalid_content_is_rejected(api_for, draft, editor):
    response = edit(api_for(editor), draft, [item(code="FR-001")], content={"overview": "x", "extra": 1})

    assert response.status_code == 422


def test_stale_updated_at_is_a_conflict(api_for, draft, editor):
    api = api_for(editor)
    loaded = api.get(f"/api/versions/{draft.id}").json()["updated_at"]
    assert edit(api, draft, [item(code="FR-001")], updated_at=loaded).status_code == 200

    response = edit(api, draft, [item("Overwrite", code="FR-001")], updated_at=loaded)

    assert response.status_code == 409
    assert "changed by someone else" in response.json()["error"]["message"]
    draft.refresh_from_db()
    assert draft.items.get(code="FR-001").title == "Log in"


def test_current_updated_at_is_accepted(api_for, draft, editor):
    api = api_for(editor)
    current = api.get(f"/api/versions/{draft.id}").json()["updated_at"]

    assert edit(api, draft, [item(code="FR-001")], updated_at=current).status_code == 200


# --- Editing an approved version creates a new draft ----------------------------------------


def test_editing_an_approved_version_creates_a_new_draft(api_for, draft, owner, editor):
    assert approve(api_for(owner), draft).status_code == 200
    approved_items = items_of(draft)
    approved_srs = SrsDocument.objects.get(version=draft).markdown

    response = edit(api_for(editor), draft, [
        item("Log in with 2FA", code="FR-001"),
        item("Fast", type="non_functional", code="NFR-001", criteria=()),
        item("Search"),
    ])

    assert response.status_code == 201
    body = response.json()
    assert body["id"] != draft.id
    assert (body["number"], body["status"], body["based_on_id"]) == (2, "draft", draft.id)
    assert [(i["code"], i["title"], i["status"]) for i in body["items"]] == [
        ("FR-001", "Log in with 2FA", "active"),
        ("NFR-001", "Fast", "active"),
        ("FR-003", "Search", "active"),
        ("FR-002", "Pay", "removed"),
    ]
    assert body["created_by"]["id"] == editor.id
    draft.refresh_from_db()
    assert draft.status == "approved"
    assert items_of(draft) == approved_items
    assert SrsDocument.objects.get(version=draft).markdown == approved_srs


def test_removed_items_of_the_approved_version_are_not_repeated(api_for, draft, owner, editor):
    api = api_for(editor)
    edit(api, draft, [item("Log in", code="FR-001"), item("Fast", type="non_functional", code="NFR-001", criteria=())])
    approve(api_for(owner), draft)

    body = edit(api, draft, [item("Log in", code="FR-001"), item("Fast", type="non_functional", code="NFR-001", criteria=())]).json()

    assert [i["code"] for i in body["items"]] == ["FR-001", "NFR-001"]


# --- Permissions and state ------------------------------------------------------------


def test_viewer_cannot_edit(api_for, draft, viewer):
    assert edit(api_for(viewer), draft, [item(code="FR-001")]).status_code == 403


def test_outsider_gets_404_everywhere(api_for, draft, outsider):
    api = api_for(outsider)

    assert edit(api, draft, [item(code="FR-001")]).json() == NOT_FOUND
    assert approve(api, draft).json() == NOT_FOUND
    assert api.get(f"/api/versions/{draft.id}/srs").json() == NOT_FOUND
    draft.refresh_from_db()
    assert draft.status == "draft"


@pytest.mark.parametrize("member", ["editor", "viewer"])
def test_only_owner_can_approve(api_for, draft, request, member):
    response = approve(api_for(request.getfixturevalue(member)), draft)

    assert response.status_code == 403
    draft.refresh_from_db()
    assert draft.status == "draft"
    assert not Approval.objects.exists()


def test_anonymous_cannot_edit_approve_or_read(api_for, draft):
    api = api_for(None)

    assert edit(api, draft, [item(code="FR-001")]).status_code == 401
    assert approve(api, draft).status_code == 401
    assert api.get(f"/api/versions/{draft.id}/srs").status_code == 401


@pytest.mark.parametrize("path,method", [("", "patch"), ("/approve", "post")])
def test_writes_require_csrf(draft, owner, path, method):
    client = Client(enforce_csrf_checks=True)
    client.force_login(owner)

    response = getattr(client, method)(f"/api/versions/{draft.id}{path}", {}, content_type="application/json")

    assert response.status_code == 403


def test_archived_project_refuses_edits_and_approval(api_for, draft, project, owner):
    project.status = "archived"
    project.save()
    api = api_for(owner)

    assert edit(api, draft, [item(code="FR-001")]).status_code == 409
    assert approve(api, draft).status_code == 409


# --- Approval -------------------------------------------------------------------------


def test_approve_records_approval_and_freezes_srs(api_for, draft, owner):
    response = approve(api_for(owner), draft, comment="  Looks right.  ")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "approved"
    assert body["approval"]["user"] == {"id": owner.id, "username": "olivia"}
    assert (body["approval"]["decision"], body["approval"]["comment"]) == ("approved", "Looks right.")
    approval = Approval.objects.get()
    assert (approval.kind, approval.requirement_version, approval.user, approval.decision) == (
        "requirement", draft, owner, "approved"
    )
    srs = SrsDocument.objects.get(version=draft)
    assert "Approved by olivia" in srs.markdown
    assert "Looks right." in srs.markdown


def test_approving_twice_is_a_conflict(api_for, draft, owner):
    api = api_for(owner)
    approve(api, draft)

    response = approve(api, draft)

    assert response.status_code == 409
    assert Approval.objects.count() == 1


def test_version_without_active_items_cannot_be_approved(api_for, draft, owner, editor):
    RequirementItem.objects.filter(version=draft).update(status="removed")

    response = approve(api_for(owner), draft)

    assert response.status_code == 422
    draft.refresh_from_db()
    assert draft.status == "draft"


def test_approved_srs_never_changes(api_for, draft, owner, editor):
    approve(api_for(owner), draft)
    stored = api_for(owner).get(f"/api/versions/{draft.id}/srs").json()["markdown"]
    project = draft.project
    project.name = "Renamed shop"
    project.save()
    edit(api_for(editor), draft, [item("Changed", code="FR-001")])

    assert api_for(owner).get(f"/api/versions/{draft.id}/srs").json()["markdown"] == stored


# --- SRS markdown ---------------------------------------------------------------------


def test_draft_srs_is_rendered_and_marked_draft(api_for, draft, viewer):
    response = api_for(viewer).get(f"/api/versions/{draft.id}/srs")

    assert response.status_code == 200
    body = response.json()
    assert (body["version_id"], body["number"], body["status"]) == (draft.id, 1, "draft")
    assert "**Status:** Draft (not approved)" in body["markdown"]
    assert not SrsDocument.objects.exists()


def test_srs_structure(api_for, project, owner, viewer):
    source = submit_requirement(project, owner, "Made-up text.")
    version = create_version(project=project, source_input=source, created_by=owner, data={
        "content": CONTENT,
        "items": [
            item("Pay", module="Payments"),
            item("Log in", module="Accounts"),
            item("Refund", module="Payments", source="inferred"),
            item("Fast pages", type="non_functional", module="", criteria=()),
            item("No refunds after 30 days", type="business_rule", criteria=()),
            item("PostgreSQL", type="technical", criteria=()),
        ],
    })

    md = api_for(viewer).get(f"/api/versions/{version.id}/srs").json()["markdown"]

    headings = [line for line in md.splitlines() if line.startswith("#")]
    assert headings[0] == "# Software Requirements Specification: Shop"
    assert [h for h in headings if h.startswith("## ")] == [
        "## 1. Overview", "## 2. Modules", "## 3. Functional requirements", "## 4. Non-functional requirements",
        "## 5. Business rules", "## 6. Technical requirements", "## 7. Dependencies", "## 8. Assumptions",
        "## 9. Open questions",
    ]
    functional = md[md.index("## 3."):md.index("## 4.")]
    assert functional.index("### Payments") < functional.index("#### FR-001: Pay") < functional.index("#### FR-003: Refund")
    assert functional.index("#### FR-003: Refund") < functional.index("### Accounts") < functional.index("#### FR-002: Log in")
    assert "Inferred (not stated in the original text)" in functional
    assert f"1. {esc(CRITERION)}" in functional
    assert "#### NFR-001: Fast pages" in md
    assert "#### BR-001: No refunds after 30 days" in md
    assert "#### TR-001: PostgreSQL" in md
    assert "**Q1\\.** Which cards?" in md or "**Q1.** Which cards?" in md
    assert "- Payment provider" in md


def test_srs_lists_removed_items_separately(api_for, draft, editor):
    edit(api_for(editor), draft, [item("Log in", code="FR-001"), item("Fast", type="non_functional", code="NFR-001", criteria=())])

    md = api_for(editor).get(f"/api/versions/{draft.id}/srs").json()["markdown"]

    appendix = md[md.index("## Appendix: Removed in this version"):]
    assert "- FR-002: Pay" in appendix
    assert "FR-002" not in md[:md.index("## Appendix")]


def test_srs_escapes_html_and_markdown_from_content(api_for, project, owner):
    source = submit_requirement(project, owner, "Made-up text.")
    hostile = item(
        "<script>alert(1)</script>",
        criteria=("[click](javascript:alert(1))",),
        description="# Not a heading\n- not a list\n![img](http://x/y.png) <b>bold</b>",
    )
    version = create_version(project=project, source_input=source, created_by=owner, data={
        "content": {**CONTENT, "overview": "<img src=x onerror=alert(1)>", "assumptions": ["**bold** _it_"]},
        "items": [hostile],
    })

    md = api_for(owner).get(f"/api/versions/{version.id}/srs").json()["markdown"]

    assert "<script>" not in md and "<img" not in md and "<b>" not in md
    assert "&lt;script&gt;" in md
    assert "](javascript:" not in md and "\\[click\\]\\(javascript:alert\\(1\\)\\)" in md
    assert "![img](" not in md
    assert "\n# Not a heading" not in md and "\\# Not a heading" in md
    assert "\n- not a list" not in md
    assert "\\*\\*bold\\*\\*" in md


# --- History --------------------------------------------------------------------------


def test_version_history_shows_lineage_approval_and_changes(api_for, draft, owner, editor, viewer):
    approve(api_for(owner), draft, comment="v1 ok")
    v2 = edit(api_for(editor), draft, [
        item("Log in with 2FA", code="FR-001"),
        item("Fast", type="non_functional", code="NFR-001", criteria=()),
        item("Search"),
    ]).json()

    history = api_for(viewer).get(f"/api/projects/{draft.project_id}/versions").json()
    detail = api_for(viewer).get(f"/api/versions/{v2['id']}").json()

    assert [(v["number"], v["status"], v["based_on_id"]) for v in history] == [(2, "draft", draft.id), (1, "approved", None)]
    assert history[1]["approval"]["comment"] == "v1 ok"
    assert history[0]["approval"] is None
    assert detail["changes"] == {"based_on_number": 1, "added": ["FR-003"], "removed": ["FR-002"], "changed": ["FR-001"]}


def test_analysis_versions_have_no_change_summary(api_for, draft, viewer):
    body = api_for(viewer).get(f"/api/versions/{draft.id}").json()

    assert body["based_on_id"] is None and body["changes"] is None and body["approval"] is None


# --- Measurable NFR targets (task 15, AR-10) --------------------------------------------------


def nfr(title="Fast", code=None, **targets):
    data = item(title, type="non_functional", code=code, criteria=())
    for field in ("metric", "target", "unit"):
        data.pop(field)
    return {**data, **targets}


def test_nfr_targets_are_saved_shown_and_put_in_the_srs(api_for, draft, editor, owner):
    body = edit(api_for(editor), draft, [
        item("Log in", code="FR-001"),
        nfr(code="NFR-001", metric="  p95   page load time ", target="2", unit="seconds"),
        nfr("Uptime", metric="monthly availability", target="99.9", unit="%"),
    ]).json()

    fast, uptime = [i for i in body["items"] if i["type"] == "non_functional"]
    assert (fast["metric"], fast["target"], fast["unit"]) == ("p95 page load time", "2", "seconds")
    assert approve(api_for(owner), draft).status_code == 200
    md = api_for(owner).get(f"/api/versions/{draft.id}/srs").json()["markdown"]
    assert "- **Target:** p95 page load time: 2 seconds" in md
    assert "- **Target:** monthly availability: 99.9 %" in md


@pytest.mark.parametrize("targets", [
    {"metric": "p95 page load time"},
    {"target": "2", "unit": "seconds"},
    {"metric": "   ", "target": "2"},
    {"metric": "x" * 201, "target": "2"},
], ids=["metric-only", "target-only", "blank-metric", "metric-too-long"])
def test_half_a_target_is_rejected(api_for, draft, editor, targets):
    before = items_of(draft)

    response = edit(api_for(editor), draft, [item("Log in", code="FR-001"), nfr(code="NFR-001", **targets)])

    assert response.status_code == 422
    draft.refresh_from_db()
    assert items_of(draft) == before


def test_targets_are_dropped_from_other_types(api_for, draft, editor):
    body = edit(api_for(editor), draft, [
        item("Log in", code="FR-001", metric="logins per second", target="50", unit="/s"),
        nfr(code="NFR-001", metric="page load time", target="2"),
    ]).json()

    login = body["items"][0]
    assert (login["metric"], login["target"], login["unit"]) == ("", "", "")


def test_nfr_without_a_target_can_be_saved_but_not_approved(api_for, draft, editor, owner):
    response = edit(api_for(editor), draft, [
        item("Log in", code="FR-001"),
        nfr(code="NFR-001"),
        nfr("Uptime"),
        nfr("Removed one", status="removed", code="FR-002", type="non_functional"),
    ])
    assert response.status_code == 200, response.json()

    md = api_for(owner).get(f"/api/versions/{draft.id}/srs").json()["markdown"]
    assert "*needs a measurable target*" in md

    response = approve(api_for(owner), draft)
    assert response.status_code == 422
    message = response.json()["error"]["message"]
    assert "need a measurable target: NFR-001, NFR-002." in message
    draft.refresh_from_db()
    assert draft.status == "draft" and not Approval.objects.exists()


def test_target_changes_count_in_the_change_summary(api_for, draft, owner, editor):
    approve(api_for(owner), draft)
    v2 = edit(api_for(editor), draft, [
        item("Log in", code="FR-001"),
        item("Pay", code="FR-002"),
        item("Fast", type="non_functional", code="NFR-001", criteria=(), target="1"),
    ]).json()

    detail = api_for(owner).get(f"/api/versions/{v2['id']}").json()
    assert detail["changes"]["changed"] == ["NFR-001"]
