import pytest
from django.db import IntegrityError
from django.test import Client, override_settings

from projects.models import Project, ProjectMember
from requirements.models import ProjectRequirement, RequirementItem, RequirementVersion
from requirements.services import RequirementError, create_version, submit_requirement

pytestmark = pytest.mark.django_db

NOT_FOUND = {"error": {"code": "not_found", "message": "Not found."}}
TEXT = "  Made-up shop: customers can log in and pay by card.\n"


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
    ProjectMember.objects.create(project=project, user=owner, role="owner")
    ProjectMember.objects.create(project=project, user=editor, role="editor")
    ProjectMember.objects.create(project=project, user=viewer, role="viewer")
    return project


@pytest.fixture
def source(project, owner):
    return submit_requirement(project, owner, TEXT)


def item(type="functional", title="Log in", code=None, status="active", criteria=("Given a user, when they log in, then they see the dashboard",), **extra):
    data = {
        "type": type,
        "module": "Accounts",
        "title": title,
        "description": f"{title} description",
        "priority": "must",
        "source": "stated",
        "status": status,
        "acceptance_criteria": list(criteria),
        **extra,
    }
    if code is not None:
        data["code"] = code
    return data


CONTENT = {
    "overview": "A made-up online shop.",
    "modules": [{"name": "Accounts", "description": "Sign-in"}],
    "dependencies": ["Payment provider"],
    "assumptions": ["Cards only"],
    "clarification_questions": [{"id": "Q1", "question": "Which cards?", "why_it_matters": "Fees"}],
}


def make_version(project, source, owner, items, base_version=None, content=CONTENT):
    return create_version(
        project=project,
        source_input=source,
        data={"content": content, "items": items},
        created_by=owner,
        base_version=base_version,
    )


def codes(version):
    return list(version.items.values_list("code", flat=True))


# --- Submitting requirement text ------------------------------------------------------


@pytest.mark.parametrize("member", ["owner", "editor"])
def test_owner_and_editor_can_submit_text(api_for, project, request, member):
    user = request.getfixturevalue(member)

    response = api_for(user).post(f"/api/projects/{project.id}/requirements", {"text": TEXT})

    assert response.status_code == 201
    body = response.json()
    assert body["text"] == TEXT
    assert body["created_by"]["id"] == user.id
    stored = ProjectRequirement.objects.get(pk=body["id"])
    assert stored.raw_text == TEXT  # Exactly as sent, whitespace included.
    assert stored.project == project


def test_viewer_cannot_submit_text(api_for, project, viewer):
    response = api_for(viewer).post(f"/api/projects/{project.id}/requirements", {"text": TEXT})

    assert response.status_code == 403
    assert not ProjectRequirement.objects.exists()


def test_outsider_gets_404(api_for, project, outsider):
    response = api_for(outsider).post(f"/api/projects/{project.id}/requirements", {"text": TEXT})

    assert response.status_code == 404
    assert response.json() == NOT_FOUND
    assert not ProjectRequirement.objects.exists()


def test_anonymous_gets_401(api_for, project):
    response = api_for(None).post(f"/api/projects/{project.id}/requirements", {"text": TEXT})

    assert response.status_code == 401


def test_submit_requires_csrf(project, editor):
    client = Client(enforce_csrf_checks=True)
    client.force_login(editor)

    response = client.post(
        f"/api/projects/{project.id}/requirements", {"text": TEXT}, content_type="application/json"
    )

    assert response.status_code == 403
    assert not ProjectRequirement.objects.exists()


@pytest.mark.parametrize("text", ["", "   \n\t "])
def test_blank_text_is_rejected(api_for, project, editor, text):
    response = api_for(editor).post(f"/api/projects/{project.id}/requirements", {"text": text})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


@override_settings(REQUIREMENT_MAX_CHARS=20)
def test_text_size_is_limited(api_for, project, editor):
    api = api_for(editor)

    assert api.post(f"/api/projects/{project.id}/requirements", {"text": "x" * 20}).status_code == 201
    too_long = api.post(f"/api/projects/{project.id}/requirements", {"text": "x" * 21})
    assert too_long.status_code == 422
    assert "20 characters" in too_long.json()["error"]["message"]
    assert ProjectRequirement.objects.count() == 1


def test_missing_text_field_is_rejected(api_for, project, editor):
    assert api_for(editor).post(f"/api/projects/{project.id}/requirements", {}).status_code == 422


def test_archived_project_rejects_text(api_for, project, editor):
    project.status = "archived"
    project.save()

    response = api_for(editor).post(f"/api/projects/{project.id}/requirements", {"text": TEXT})

    assert response.status_code == 409
    assert not ProjectRequirement.objects.exists()


def test_submitted_text_is_never_edited(source):
    source.raw_text = "changed"

    with pytest.raises(ValueError):
        source.save()

    source.refresh_from_db()
    assert source.raw_text == TEXT


# --- Creating versions ----------------------------------------------------------------


def test_first_version_gets_number_one_and_codes_by_type(project, source, owner):
    version = make_version(project, source, owner, [
        item(title="Log in"),
        item(type="non_functional", title="Fast pages", criteria=()),
        item(title="Pay by card"),
        item(type="business_rule", title="No refunds after 30 days", criteria=()),
        item(type="technical", title="PostgreSQL", criteria=()),
    ])

    assert version.number == 1
    assert version.status == "draft"
    assert version.created_by == owner
    assert version.source_input == source
    assert codes(version) == ["FR-001", "NFR-001", "FR-002", "BR-001", "TR-001"]
    assert [i.position for i in version.items.all()] == [1, 2, 3, 4, 5]
    assert version.content == CONTENT


def test_item_fields_are_saved(project, source, owner):
    version = make_version(project, source, owner, [item(title="  Log in  ", source="inferred", priority="should")])

    saved = version.items.get()
    assert (saved.title, saved.source, saved.priority, saved.status, saved.module) == (
        "Log in", "inferred", "should", "active", "Accounts",
    )
    assert saved.acceptance_criteria == ["Given a user, when they log in, then they see the dashboard"]


def test_version_numbers_increase(project, source, owner):
    first = make_version(project, source, owner, [item()])
    second = make_version(project, source, owner, [item()])

    assert (first.number, second.number) == (1, 2)


def test_version_numbers_are_per_project(project, source, owner):
    other = Project.objects.create(name="Other", owner=owner)
    other_source = submit_requirement(other, owner, "Made-up other text")

    make_version(project, source, owner, [item()])
    other_version = make_version(other, other_source, owner, [item()])

    assert other_version.number == 1
    assert codes(other_version) == ["FR-001"]


def test_codes_are_kept_across_versions(project, source, owner):
    v1 = make_version(project, source, owner, [item(title="Log in"), item(title="Pay")])

    v2 = make_version(project, source, owner, [
        item(title="Pay by card", code="FR-002"),
        item(title="Log in", code="FR-001", type="technical", criteria=()),
        item(title="Search"),
    ], base_version=v1)

    assert codes(v2) == ["FR-002", "FR-001", "FR-003"]
    assert v2.items.get(code="FR-001").type == "technical"  # The code stays even if the type changes.


def test_codes_are_never_reused_after_removal(project, source, owner):
    v1 = make_version(project, source, owner, [item(title="Log in"), item(title="Wishlist")])
    v2 = make_version(project, source, owner, [
        item(title="Log in", code="FR-001"),
        item(title="Wishlist", code="FR-002", status="removed"),
    ], base_version=v1)
    v3 = make_version(project, source, owner, [item(title="Log in", code="FR-001"), item(title="Reviews")], base_version=v2)

    assert v2.items.get(code="FR-002").status == "removed"
    assert codes(v3) == ["FR-001", "FR-003"]


def test_carried_codes_are_normalised(project, source, owner):
    v1 = make_version(project, source, owner, [item()])

    v2 = make_version(project, source, owner, [item(code=" fr-001 ")], base_version=v1)

    assert codes(v2) == ["FR-001"]


def test_codes_beyond_999_keep_counting(project, source, owner):
    v1 = make_version(project, source, owner, [item()])
    RequirementItem.objects.filter(version=v1).update(code="FR-999")

    v2 = make_version(project, source, owner, [item()])

    assert codes(v2) == ["FR-1000"]


@pytest.mark.parametrize(
    "items,message",
    [
        ([item(code="FR-007")], "has not been assigned"),
        ([item(code="FR-001"), item(code="FR-001")], "more than once"),
        ([item(status="removed")], "cannot be marked removed"),
    ],
    ids=["unknown-code", "duplicate-code", "new-removed-item"],
)
def test_code_rules_are_enforced(project, source, owner, items, message):
    make_version(project, source, owner, [item()])

    with pytest.raises(RequirementError) as info:
        make_version(project, source, owner, items)

    assert any(message in e for e in info.value.errors)
    assert RequirementVersion.objects.count() == 1


def test_code_from_another_project_is_rejected(project, source, owner):
    other = Project.objects.create(name="Other", owner=owner)
    other_source = submit_requirement(other, owner, "Made-up other text")
    make_version(other, other_source, owner, [item()])

    with pytest.raises(RequirementError):
        make_version(project, source, owner, [item(code="FR-001")])


@pytest.mark.parametrize(
    "items,content",
    [
        ([item(criteria=())], CONTENT),
        ([item(criteria=("  ",))], CONTENT),
        ([item(title="   ")], CONTENT),
        ([item(type="feature")], CONTENT),
        ([item(priority="urgent")], CONTENT),
        ([item(source="guessed")], CONTENT),
        ([item(status="deleted")], CONTENT),
        ([item(unexpected="field")], CONTENT),
        ([item()], {**CONTENT, "unexpected": "field"}),
        ([item()], {**CONTENT, "modules": [{"description": "no name"}]}),
    ],
    ids=["functional-no-criteria", "blank-criterion", "blank-title", "bad-type", "bad-priority",
         "bad-source", "bad-status", "extra-item-field", "extra-content-field", "module-without-name"],
)
def test_invalid_data_is_never_saved(project, source, owner, items, content):
    with pytest.raises(RequirementError) as info:
        make_version(project, source, owner, items, content=content)

    assert info.value.errors
    assert not RequirementVersion.objects.exists()
    assert not RequirementItem.objects.exists()


def test_removed_functional_item_needs_no_criteria(project, source, owner):
    v1 = make_version(project, source, owner, [item()])

    v2 = make_version(project, source, owner, [item(code="FR-001", status="removed", criteria=())], base_version=v1)

    assert v2.items.get().status == "removed"


def test_inputs_from_another_project_are_rejected(project, source, owner):
    other = Project.objects.create(name="Other", owner=owner)
    other_source = submit_requirement(other, owner, "Made-up other text")
    other_version = make_version(other, other_source, owner, [item()])

    with pytest.raises(RequirementError):
        make_version(project, other_source, owner, [item()])
    with pytest.raises(RequirementError):
        make_version(project, source, owner, [item()], base_version=other_version)
    assert not RequirementVersion.objects.filter(project=project).exists()


def test_version_number_is_unique_per_project(project, source, owner):
    make_version(project, source, owner, [item()])

    with pytest.raises(IntegrityError):
        RequirementVersion.objects.create(project=project, number=1, source_input=source, created_by=owner)


# --- Reading versions -----------------------------------------------------------------


def test_list_versions_newest_first(api_for, project, source, owner, viewer):
    v1 = make_version(project, source, owner, [item(), item(title="Pay")])
    make_version(project, source, owner, [item(code="FR-001"), item(code="FR-002", status="removed")], base_version=v1)

    response = api_for(viewer).get(f"/api/projects/{project.id}/versions")

    assert response.status_code == 200
    body = response.json()
    assert [(v["number"], v["status"], v["item_count"]) for v in body] == [(2, "draft", 1), (1, "draft", 2)]
    assert body[0]["created_by"] == {"id": owner.id, "username": "olivia"}
    assert body[0]["source_input_id"] == source.id


def test_list_versions_empty(api_for, project, viewer):
    assert api_for(viewer).get(f"/api/projects/{project.id}/versions").json() == []


def test_get_version_with_items(api_for, project, source, owner, viewer):
    version = make_version(project, source, owner, [item(title="Log in"), item(type="technical", title="PostgreSQL", criteria=())])

    response = api_for(viewer).get(f"/api/versions/{version.id}")

    assert response.status_code == 200
    body = response.json()
    assert (body["id"], body["project_id"], body["number"], body["status"]) == (version.id, project.id, 1, "draft")
    assert body["content"] == CONTENT
    assert [(i["code"], i["title"], i["status"]) for i in body["items"]] == [
        ("FR-001", "Log in", "active"), ("TR-001", "PostgreSQL", "active"),
    ]
    assert body["items"][0]["acceptance_criteria"] == ["Given a user, when they log in, then they see the dashboard"]


def test_outsider_cannot_read_versions(api_for, project, source, owner, outsider):
    version = make_version(project, source, owner, [item()])
    api = api_for(outsider)

    assert api.get(f"/api/projects/{project.id}/versions").json() == NOT_FOUND
    assert api.get(f"/api/versions/{version.id}").json() == NOT_FOUND
    assert api.get("/api/versions/999999").json() == NOT_FOUND


def test_member_of_one_project_cannot_read_another_projects_version(api_for, project, viewer, outsider):
    other = Project.objects.create(name="Oscar's", owner=outsider)
    ProjectMember.objects.create(project=other, user=outsider, role="owner")
    other_source = submit_requirement(other, outsider, "Made-up other text")
    other_version = make_version(other, other_source, outsider, [item()])

    response = api_for(viewer).get(f"/api/versions/{other_version.id}")

    assert response.status_code == 404
    assert response.json() == NOT_FOUND


@pytest.mark.parametrize("path", ["/api/projects/1/versions", "/api/versions/1"])
def test_anonymous_cannot_read_versions(api_for, path):
    assert api_for(None).get(path).status_code == 401
