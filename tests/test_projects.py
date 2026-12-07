import pytest

from audit.models import AuditLog
from projects.models import Project, ProjectMember

pytestmark = pytest.mark.django_db

NOT_FOUND = {"error": {"code": "not_found", "message": "Not found."}}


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
def project(api_for, owner, editor, viewer):
    """A project owned by `owner`, with `editor` and `viewer` as members."""
    api = api_for(owner)
    response = api.post("/api/projects", {"name": "Shop", "description": "An online shop"})
    assert response.status_code == 201
    project_id = response.json()["id"]
    assert api.post(f"/api/projects/{project_id}/members", {"username": "eddie", "role": "editor"}).status_code == 201
    assert api.post(f"/api/projects/{project_id}/members", {"username": "vera", "role": "viewer"}).status_code == 201
    return Project.objects.get(pk=project_id)


def url(project, suffix=""):
    return f"/api/projects/{project.id}{suffix}"


# --- Create and list ------------------------------------------------------------------


def test_create_project_makes_creator_owner(api_for, owner):
    response = api_for(owner).post("/api/projects", {"name": "  Shop  ", "description": "Shop"})

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Shop"
    assert body["status"] == "active"
    assert body["role"] == "owner"
    assert body["owner"] == {"id": owner.id, "username": "olivia"}
    project = Project.objects.get(pk=body["id"])
    assert project.owner == owner
    assert ProjectMember.objects.get(project=project, user=owner).role == "owner"


@pytest.mark.parametrize(
    "data",
    [{}, {"name": ""}, {"name": "   "}, {"name": "x" * 201}, {"name": "ok", "description": "x" * 5001}],
    ids=["missing", "empty", "blank", "too-long", "long-description"],
)
def test_create_project_validates_input(api_for, owner, data):
    response = api_for(owner).post("/api/projects", data)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert not Project.objects.exists()


def test_create_project_requires_csrf(owner):
    from django.test import Client

    client = Client(enforce_csrf_checks=True)
    client.force_login(owner)
    response = client.post("/api/projects", {"name": "Shop"}, content_type="application/json")

    assert response.status_code == 403
    assert not Project.objects.exists()


def test_list_shows_only_projects_the_user_belongs_to(api_for, project, viewer, outsider):
    other = api_for(outsider).post("/api/projects", {"name": "Oscar's"}).json()

    viewer_list = api_for(viewer).get("/api/projects").json()
    outsider_list = api_for(outsider).get("/api/projects").json()

    assert [(p["id"], p["role"]) for p in viewer_list] == [(project.id, "viewer")]
    assert [(p["id"], p["role"]) for p in outsider_list] == [(other["id"], "owner")]


def test_list_filters_by_status(api_for, owner, project):
    api = api_for(owner)
    archived = api.post("/api/projects", {"name": "Old"}).json()
    api.patch(f"/api/projects/{archived['id']}", {"status": "archived"})

    assert [p["id"] for p in api.get("/api/projects", status="active").json()] == [project.id]
    assert [p["id"] for p in api.get("/api/projects", status="archived").json()] == [archived["id"]]
    assert len(api.get("/api/projects").json()) == 2
    assert api.get("/api/projects", status="deleted").status_code == 422


# --- Isolation: non-members see nothing -----------------------------------------------


@pytest.mark.parametrize(
    "method,suffix,data",
    [
        ("get", "", None),
        ("patch", "", {"name": "Hacked"}),
        ("patch", "", {"status": "archived"}),
        ("get", "/members", None),
        ("post", "/members", {"username": "oscar", "role": "editor"}),
        ("patch", "/members/{viewer}", {"role": "editor"}),
        ("delete", "/members/{viewer}", None),
    ],
)
def test_outsider_gets_404_for_everything(api_for, project, outsider, viewer, method, suffix, data):
    api = api_for(outsider)
    path = url(project, suffix.format(viewer=viewer.id))
    response = getattr(api, method)(path, data) if data else getattr(api, method)(path)

    assert response.status_code == 404
    assert response.json() == NOT_FOUND
    project.refresh_from_db()
    assert project.name == "Shop" and project.status == "active"
    assert not ProjectMember.objects.filter(project=project, user=outsider).exists()
    assert ProjectMember.objects.get(project=project, user=viewer).role == "viewer"


def test_missing_project_looks_the_same_as_forbidden_one(api_for, project, outsider):
    api = api_for(outsider)

    assert api.get("/api/projects/999999").json() == api.get(url(project)).json() == NOT_FOUND


@pytest.mark.parametrize(
    "method,path",
    [("get", "/api/projects"), ("post", "/api/projects"), ("get", "/api/projects/1"),
     ("patch", "/api/projects/1"), ("get", "/api/projects/1/members")],
)
def test_anonymous_requests_are_unauthorized(api_for, method, path):
    response = getattr(api_for(None), method)(path)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


# --- Roles ----------------------------------------------------------------------------


def test_every_member_can_view(api_for, project, owner, editor, viewer):
    for user, role in [(owner, "owner"), (editor, "editor"), (viewer, "viewer")]:
        response = api_for(user).get(url(project))
        assert response.status_code == 200
        assert response.json()["role"] == role


def test_viewer_cannot_edit(api_for, project, viewer):
    response = api_for(viewer).patch(url(project), {"name": "Renamed"})

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"
    project.refresh_from_db()
    assert project.name == "Shop"


def test_editor_can_edit_details(api_for, project, editor):
    response = api_for(editor).patch(url(project), {"name": "Shop v2", "description": "New"})

    assert response.status_code == 200
    assert response.json()["name"] == "Shop v2"
    project.refresh_from_db()
    assert (project.name, project.description) == ("Shop v2", "New")


@pytest.mark.parametrize("member", ["editor", "viewer"])
def test_only_owner_can_archive(api_for, project, request, member):
    response = api_for(request.getfixturevalue(member)).patch(url(project), {"status": "archived"})

    assert response.status_code == 403
    project.refresh_from_db()
    assert project.status == "active"


def test_owner_can_archive_and_restore(api_for, project, owner):
    api = api_for(owner)

    assert api.patch(url(project), {"status": "archived"}).json()["status"] == "archived"
    assert api.patch(url(project), {"status": "active"}).json()["status"] == "active"


def test_archived_project_cannot_be_edited(api_for, project, owner, editor):
    api_for(owner).patch(url(project), {"status": "archived"})

    for user in (owner, editor):
        response = api_for(user).patch(url(project), {"name": "Renamed"})
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "conflict"
    project.refresh_from_db()
    assert project.name == "Shop"


def test_archived_project_can_be_restored_and_edited_in_one_request(api_for, project, owner):
    api = api_for(owner)
    api.patch(url(project), {"status": "archived"})

    response = api.patch(url(project), {"status": "active", "name": "Shop again"})

    assert response.status_code == 200
    assert response.json()["name"] == "Shop again"


@pytest.mark.parametrize("data", [{}, {"name": None}, {"name": "  "}, {"status": "deleted"}])
def test_patch_validates_input(api_for, project, owner, data):
    response = api_for(owner).patch(url(project), data)

    assert response.status_code == 422


# --- Members --------------------------------------------------------------------------


def test_members_list_is_visible_to_viewers(api_for, project, viewer):
    response = api_for(viewer).get(url(project, "/members"))

    assert response.status_code == 200
    assert [(m["user"]["username"], m["role"]) for m in response.json()] == [
        ("olivia", "owner"), ("eddie", "editor"), ("vera", "viewer"),
    ]
    assert "email" not in response.content.decode()


@pytest.mark.parametrize("member", ["editor", "viewer"])
def test_only_owner_can_manage_members(api_for, project, request, member, outsider, viewer):
    api = api_for(request.getfixturevalue(member))

    assert api.post(url(project, "/members"), {"username": "oscar", "role": "viewer"}).status_code == 403
    assert api.patch(url(project, f"/members/{viewer.id}"), {"role": "editor"}).status_code == 403
    assert api.delete(url(project, f"/members/{viewer.id}")).status_code == 403
    assert not ProjectMember.objects.filter(project=project, user=outsider).exists()
    assert ProjectMember.objects.get(project=project, user=viewer).role == "viewer"


def test_added_member_gains_access(api_for, project, owner, outsider):
    response = api_for(owner).post(url(project, "/members"), {"username": "OSCAR", "role": "viewer"})

    assert response.status_code == 201
    assert response.json()["user"] == {"id": outsider.id, "username": "oscar"}
    assert api_for(outsider).get(url(project)).json()["role"] == "viewer"


def test_add_member_errors(api_for, project, owner):
    api = api_for(owner)

    assert api.post(url(project, "/members"), {"username": "nobody", "role": "viewer"}).status_code == 404
    duplicate = api.post(url(project, "/members"), {"username": "vera", "role": "editor"})
    assert duplicate.status_code == 409
    assert api.post(url(project, "/members"), {"username": "oscar", "role": "owner"}).status_code == 422


def test_inactive_user_cannot_be_added(api_for, project, owner, outsider):
    outsider.is_active = False
    outsider.save()

    response = api_for(owner).post(url(project, "/members"), {"username": "oscar", "role": "viewer"})

    assert response.status_code == 404


def test_role_change_takes_effect(api_for, project, owner, viewer):
    response = api_for(owner).patch(url(project, f"/members/{viewer.id}"), {"role": "editor"})

    assert response.status_code == 200
    assert response.json()["role"] == "editor"
    assert api_for(viewer).patch(url(project), {"name": "Edited by Vera"}).status_code == 200


def test_removed_member_loses_access(api_for, project, owner, viewer):
    response = api_for(owner).delete(url(project, f"/members/{viewer.id}"))

    assert response.status_code == 204
    assert api_for(viewer).get(url(project)).status_code == 404
    assert api_for(viewer).get("/api/projects").json() == []


def test_owner_cannot_be_demoted_or_removed(api_for, project, owner):
    api = api_for(owner)

    assert api.patch(url(project, f"/members/{owner.id}"), {"role": "viewer"}).status_code == 409
    assert api.delete(url(project, f"/members/{owner.id}")).status_code == 409
    assert ProjectMember.objects.get(project=project, user=owner).role == "owner"


def test_member_of_another_project_cannot_be_changed_through_this_one(api_for, project, owner, outsider):
    other = api_for(outsider).post("/api/projects", {"name": "Oscar's"}).json()
    api_for(outsider).post(f"/api/projects/{other['id']}/members", {"username": "vera", "role": "viewer"})

    response = api_for(owner).patch(url(project, f"/members/{outsider.id}"), {"role": "viewer"})

    assert response.status_code == 404
    assert ProjectMember.objects.get(project_id=other["id"], user=outsider).role == "owner"


# --- Mode and major-change thresholds (task 27) ---------------------------------------------------


def test_new_projects_have_the_default_mode_and_thresholds(api_for, owner):
    body = api_for(owner).post("/api/projects", {"name": "New"}).json()

    assert (body["mode"], body["major_change_files"], body["major_change_lines"]) == ("test_existing", 10, 300)


def test_editor_can_set_the_mode_but_not_the_thresholds(api_for, project, editor):
    api = api_for(editor)

    assert api.patch(url(project), {"mode": "test_existing"}).status_code == 200
    for change in ({"major_change_files": 5}, {"major_change_lines": 50}, {"mode": "test_existing", "major_change_files": 5}):
        assert api.patch(url(project), change).status_code == 403
    project.refresh_from_db()
    assert (project.major_change_files, project.major_change_lines) == (10, 300)


def test_owner_sets_the_thresholds_and_the_change_is_audited(api_for, project, owner):
    response = api_for(owner).patch(url(project), {"major_change_files": 5, "major_change_lines": 120})

    assert response.status_code == 200
    assert (response.json()["major_change_files"], response.json()["major_change_lines"]) == (5, 120)
    entry = AuditLog.objects.filter(action="project.updated").latest("id")
    assert entry.details == {"fields": ["major_change_files", "major_change_lines"]}


@pytest.mark.parametrize("change", [
    {"mode": "build_new"}, {"mode": "anything"},
    {"major_change_files": 0}, {"major_change_files": 1001}, {"major_change_lines": 0}, {"major_change_lines": 100001},
    {"major_change_files": None},
])
def test_invalid_mode_or_thresholds_are_refused(api_for, project, owner, change):
    response = api_for(owner).patch(url(project), change)

    assert response.status_code == 422
    project.refresh_from_db()
    assert (project.mode, project.major_change_files, project.major_change_lines) == ("test_existing", 10, 300)


def test_the_database_keeps_the_thresholds_in_range(project):
    from django.db import IntegrityError, transaction

    for field in ("major_change_files", "major_change_lines"):
        with pytest.raises(IntegrityError), transaction.atomic():
            Project.objects.filter(pk=project.pk).update(**{field: 0})


def test_settings_of_an_archived_project_cannot_be_changed(api_for, project, owner):
    api = api_for(owner)
    api.patch(url(project), {"status": "archived"})

    assert api.patch(url(project), {"major_change_files": 5}).status_code == 409
    assert api.patch(url(project), {"status": "active", "major_change_files": 5}).status_code == 200
