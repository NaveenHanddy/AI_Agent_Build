"""Task 16 (AR-09): uploading PDF, DOCX, Markdown and text files. Every file is made-up content
built here. Files are untrusted data: type from the bytes, only text read (docs/SECURITY.md)."""
import io
import zipfile
from pathlib import Path

import docx
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from pypdf import PdfReader, PdfWriter

from ai_models.models import AIModelConfig
from audit.models import AuditLog
from projects.models import Project, ProjectMember
from requirements.files import display_name
from requirements.models import ProjectRequirement, RequirementFile, RequirementVersion

pytestmark = pytest.mark.django_db

DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@pytest.fixture(autouse=True)
def media(tmp_path, settings):
    settings.MEDIA_ROOT = str(tmp_path / "media")
    return tmp_path / "media"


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


def upload(api, project, name, data):
    return api.client.post(
        f"/api/projects/{project.id}/requirement-files",
        {"file": SimpleUploadedFile(name, data, content_type="application/octet-stream")},
        headers=api._headers(),
    )


def stored_files(media: Path) -> list[Path]:
    return [p for p in media.rglob("*") if p.is_file()] if media.exists() else []


# --- Building made-up files -------------------------------------------------------------------


def text_pdf(*lines: str) -> bytes:
    """A one-page PDF with real text, written by hand."""
    content = "BT /F1 12 Tf 72 720 Td " + " ".join(f"({line}) Tj 0 -16 Td" for line in lines) + " ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1"))
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        out.write(f"{offset:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


def blank_pdf(pages=1) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=612, height=792)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def encrypted_pdf(user_password: str) -> bytes:
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(text_pdf("Secret plan"))))
    writer.encrypt(user_password=user_password, owner_password="owner-pass-1", algorithm="RC4-128")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def word_file() -> bytes:
    document = docx.Document()
    document.sections[0].header.paragraphs[0].text = "HEADER TEXT NOT WANTED"
    document.sections[0].footer.paragraphs[0].text = "FOOTER TEXT NOT WANTED"
    document.add_heading("Tea shop", level=1)
    document.add_paragraph("Customers browse teas and pay by card.")
    document.add_heading("Accounts", level=2)
    document.add_paragraph("Customers can register.", style="List Bullet")
    document.add_paragraph("Contact sam@example.com for questions.", style="List Bullet")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Role", "Can do"
    table.cell(1, 0).text, table.cell(1, 1).text = "Admin", "Edit teas"
    document.add_paragraph("Last paragraph after the table.")
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def rezip(data: bytes, replace: dict[str, bytes] = None, add: dict[str, bytes] = None) -> bytes:
    replace, add = replace or {}, add or {}
    source = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            target.writestr(info.filename, replace.get(info.filename, source.read(info.filename)))
        for name, content in add.items():
            target.writestr(name, content)
    return out.getvalue()


def zip_of(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return out.getvalue()


# --- Accepted files ---------------------------------------------------------------------------------


def test_docx_text_is_extracted_in_order_without_headers_and_footers(api_for, project, editor, media):
    data = word_file()
    response = upload(api_for(editor), project, "Tea shop SRS.docx", data)

    assert response.status_code == 201, response.json()
    body = response.json()
    text = body["requirement"]["text"]
    assert text.index("# Tea shop") < text.index("Customers browse") < text.index("## Accounts")
    assert "- Customers can register." in text
    assert "Role | Can do\nAdmin | Edit teas" in text
    assert text.index("Admin | Edit teas") < text.index("Last paragraph after the table.")
    assert "HEADER TEXT" not in text and "FOOTER TEXT" not in text
    file = body["file"]
    assert (file["name"], file["content_type"], file["characters"]) == ("Tea shop SRS.docx", DOCX_TYPE, len(text))
    assert file["requirement_id"] == body["requirement"]["id"]
    assert file["uploaded_by"] == {"id": editor.id, "username": "eddie"}
    stored = RequirementFile.objects.get()
    assert stored.extracted_input.raw_text == text
    assert stored.storage_path.startswith(f"{project.id}/") and ".." not in stored.storage_path
    assert (media / stored.storage_path).read_bytes() == data
    assert stored.size_bytes == len(data)
    assert oct((media / stored.storage_path).stat().st_mode & 0o777) == "0o600"


def test_pdf_text_is_extracted(api_for, project, editor):
    response = upload(api_for(editor), project, "brief.pdf", text_pdf("Customers order tea online.", "Orders ship in two days."))

    assert response.status_code == 201, response.json()
    text = response.json()["requirement"]["text"]
    assert "Customers order tea online." in text and "Orders ship in two days." in text
    assert response.json()["file"]["content_type"] == "application/pdf"


def test_pdf_encrypted_only_against_editing_is_read(api_for, project, editor):
    response = upload(api_for(editor), project, "locked.pdf", encrypted_pdf(user_password=""))
    assert response.status_code == 201, response.json()
    assert "Secret plan" in response.json()["requirement"]["text"]


@pytest.mark.parametrize("name,expected_type", [("notes.md", "text/markdown"), ("notes.txt", "text/plain"), ("notes", "text/plain")])
def test_text_and_markdown_are_decoded_and_cleaned(api_for, project, editor, name, expected_type):
    data = "\ufeff# Notes\r\n\r\nCaf\u00e9 orders.\x07\r\n\n\n\nDone.  \n".encode("utf-8")

    response = upload(api_for(editor), project, name, data)

    assert response.status_code == 201
    assert response.json()["requirement"]["text"] == "# Notes\n\nCaf\u00e9 orders.\n\nDone."
    assert response.json()["file"]["content_type"] == expected_type


def test_the_upload_becomes_the_input_analysed_next(api_for, project, editor, fake_provider, django_capture_on_commit_callbacks):
    from tests.test_analyses import good_output

    AIModelConfig.objects.create(provider="fake", model="fake-analyst", purpose="requirement_analysis")
    fake_provider.add_json(good_output())
    api = api_for(editor)
    requirement_id = upload(api, project, "srs.docx", word_file()).json()["requirement"]["id"]

    with django_capture_on_commit_callbacks(execute=True):
        run = api.post(f"/api/projects/{project.id}/analyses").json()

    assert run["source_input_id"] == requirement_id
    assert RequirementVersion.objects.get().source_input_id == requirement_id
    sent = "\n".join(m.content for m in fake_provider.calls[0].messages)
    assert "Customers can register." in sent
    assert "sam@example.com" not in sent  # masked like pasted text
    assert "<requirements>" in sent


# --- Rejected files ---------------------------------------------------------------------------------


@pytest.mark.parametrize("name,data,status,message", [
    ("setup.pdf", b"MZ\x90\x00\x03\x00\x00\x00\x04\x00", 415, "Only PDF, Word"),
    ("photo.txt", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR", 415, "Only PDF, Word"),
    ("latin1.txt", "Caf\u00e9".encode("latin-1"), 415, "UTF-8"),
    ("sheet.docx", zip_of({"[Content_Types].xml": b"<Types>spreadsheetml.sheet.main+xml</Types>", "xl/workbook.xml": b"<x/>"}), 415, "Only PDF, Word"),
    ("fake.docx", zip_of({"[Content_Types].xml": b"<Types/>", "word/document.xml": b"<x/>"}), 415, "Only PDF, Word"),
    ("broken.docx", b"PK\x03\x04not really a zip", 415, "Only PDF, Word"),
    ("macro.docx", zip_of({"[Content_Types].xml": b"<Types>application/vnd.ms-word.document.macroEnabled.main+xml</Types>", "word/document.xml": b"<x/>"}), 415, "Macro-enabled"),
    ("scan.pdf", blank_pdf(), 422, "Scanned PDFs"),
    ("broken.pdf", b"%PDF-1.4\nnot a real pdf", 422, "could not be read"),
    ("empty.txt", b"   \n\n ", 422, "No text"),
    ("locked.pdf", encrypted_pdf(user_password="user-pass-1"), 422, "password-protected"),
], ids=["exe-as-pdf", "png-as-txt", "not-utf8", "xlsx-as-docx", "zip-without-word-type", "bad-zip", "docm", "scanned-pdf", "broken-pdf", "empty-text", "encrypted-pdf"])
def test_bad_files_are_rejected_and_not_stored(api_for, project, editor, media, name, data, status, message):
    response = upload(api_for(editor), project, name, data)

    assert response.status_code == status
    assert message in response.json()["error"]["message"]
    assert response.json()["error"]["code"] == {415: "unsupported_type", 422: "validation_error"}[status]
    assert not RequirementFile.objects.exists() and not ProjectRequirement.objects.exists()
    assert stored_files(media) == []
    log = AuditLog.objects.get(action="requirement.file_rejected")
    assert log.details["status"] == status


def test_size_limit(api_for, project, editor, media):
    with override_settings(REQUIREMENT_FILE_MAX_BYTES=1000):
        response = upload(api_for(editor), project, "big.txt", b"a" * 1001)
        assert upload(api_for(editor), project, "ok.txt", b"a" * 1000).status_code == 201

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "too_large"
    assert RequirementFile.objects.count() == 1


def test_oversized_body_is_refused_before_it_is_read(api_for, project, editor, monkeypatch):
    from django.http import HttpRequest

    read = []
    monkeypatch.setattr(HttpRequest, "_load_post_and_files", lambda self: read.append(1))
    with override_settings(REQUIREMENT_FILE_MAX_BYTES=10 * 1024 * 1024):
        response = upload(api_for(editor), project, "huge.txt", b"a" * (10 * 1024 * 1024 + 100 * 1024))

    assert response.status_code == 413
    assert response.json()["error"] == {"code": "too_large", "message": "The file is larger than 10 MB."}
    assert read == []


def test_malformed_multipart_is_a_400(api_for, project, editor):
    api = api_for(editor)
    response = api.client.post(
        f"/api/projects/{project.id}/requirement-files", b"x" * 20_000,
        content_type="multipart/form-data; boundary=xyz", headers=api._headers(),
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "bad_request"
    assert not ProjectRequirement.objects.exists()


def test_text_over_the_character_limit_is_rejected(api_for, project, editor):
    with override_settings(REQUIREMENT_MAX_CHARS=100):
        response = upload(api_for(editor), project, "long.md", b"word " * 30)
    assert response.status_code == 422
    assert "longer than 100 characters" in response.json()["error"]["message"]


def test_pdf_page_limit(api_for, project, editor):
    with override_settings(REQUIREMENT_FILE_MAX_PAGES=2):
        response = upload(api_for(editor), project, "long.pdf", blank_pdf(pages=3))
    assert response.status_code == 422
    assert "3 pages; at most 2" in response.json()["error"]["message"]


def test_zip_bomb_is_rejected_before_parsing(api_for, project, editor):
    bomb = rezip(word_file(), add={"word/media/huge.bin": b"\x00" * (51 * 1024 * 1024)})
    assert len(bomb) < 1024 * 1024

    response = upload(api_for(editor), project, "bomb.docx", bomb)

    assert response.status_code == 422
    assert "too large when unpacked" in response.json()["error"]["message"]


def test_docx_external_entities_are_never_resolved(api_for, project, editor, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP-SECRET-FILE-CONTENT")
    original = zipfile.ZipFile(io.BytesIO(word_file())).read("word/document.xml").decode()
    doctype = f'<!DOCTYPE w:document [<!ENTITY xxe SYSTEM "file://{secret}">]>'
    evil = original.replace("?>", "?>" + doctype, 1).replace("Customers browse teas", "&xxe; Customers browse teas", 1)
    data = rezip(word_file(), replace={"word/document.xml": evil.encode()})

    response = upload(api_for(editor), project, "evil.docx", data)

    # Parsed with the entity left unresolved (its paragraph is skipped): the rest of the text
    # is there, and the referenced file never is.
    assert response.status_code == 201
    assert "Customers can register." in response.json()["requirement"]["text"]
    assert "TOP-SECRET" not in response.content.decode()
    assert not ProjectRequirement.objects.filter(raw_text__contains="TOP-SECRET").exists()


def test_missing_file_field(api_for, project, editor):
    api = api_for(editor)
    response = api.client.post(f"/api/projects/{project.id}/requirement-files", {"other": "x"}, headers=api._headers())
    assert response.status_code == 422
    assert "Choose a file" in response.json()["error"]["message"]


# --- Names and storage --------------------------------------------------------------------------


@pytest.mark.parametrize("name,expected", [
    ("../../etc/passwd.md", "passwd.md"),
    ("C:\\Users\\sam\\brief.txt", "brief.txt"),
    ("evil\x00name\u202e.txt", "evilname.txt"),
    ("..", "upload"),
    ("", "upload"),
    ("a" * 400 + ".txt", "a" * 255),
])
def test_display_names_are_never_paths(name, expected):
    assert display_name(name) == expected


def test_path_like_names_are_stored_under_a_generated_path(api_for, project, editor, media):
    response = upload(api_for(editor), project, "../../../outside.md", b"# Made-up text")

    assert response.status_code == 201
    assert response.json()["file"]["name"] == "outside.md"
    (stored,) = stored_files(media)
    assert stored.parent == media / str(project.id) and stored.name != "outside.md"


def test_failed_save_leaves_no_file_behind(api_for, project, editor, media, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("database down")

    monkeypatch.setattr(RequirementFile.objects, "create", fail)

    response = upload(api_for(editor), project, "notes.txt", b"Made-up text")

    assert response.status_code == 500
    assert stored_files(media) == [] and not ProjectRequirement.objects.exists()


def test_deleting_the_project_removes_its_files(api_for, project, editor, media, django_capture_on_commit_callbacks):
    upload(api_for(editor), project, "notes.txt", b"Made-up text")
    assert len(stored_files(media)) == 1

    with django_capture_on_commit_callbacks(execute=True):
        project.delete()

    assert stored_files(media) == [] and not RequirementFile.objects.exists()


# --- Listing and downloading -----------------------------------------------------------------------


def test_list_and_download(api_for, project, editor, viewer):
    upload(api_for(editor), project, "first.txt", b"First made-up text")
    data = word_file()
    upload(api_for(editor), project, "brief.docx", data)

    files = api_for(viewer).get(f"/api/projects/{project.id}/requirement-files").json()
    assert [f["name"] for f in files] == ["brief.docx", "first.txt"]

    response = api_for(viewer).get(f"/api/requirement-files/{files[0]['id']}/download")
    assert response.status_code == 200
    assert b"".join(response.streaming_content) == data
    assert response["Content-Type"] == DOCX_TYPE
    assert response["Content-Disposition"].startswith("attachment;") and "brief.docx" in response["Content-Disposition"]
    assert response["X-Content-Type-Options"] == "nosniff"


def test_html_disguised_as_text_is_downloaded_as_plain_text(api_for, project, editor, viewer):
    file_id = upload(api_for(editor), project, "page.txt", b"<html><script>alert(1)</script></html>").json()["file"]["id"]

    response = api_for(viewer).get(f"/api/requirement-files/{file_id}/download")

    assert response["Content-Type"] == "text/plain; charset=utf-8"
    assert response["Content-Disposition"].startswith("attachment;")
    assert "sandbox" in response["Content-Security-Policy"]


def test_missing_stored_file_is_a_404(api_for, project, editor, viewer, media):
    file_id = upload(api_for(editor), project, "notes.txt", b"Made-up text").json()["file"]["id"]
    for path in stored_files(media):
        path.unlink()

    assert api_for(viewer).get(f"/api/requirement-files/{file_id}/download").status_code == 404


def test_upload_is_audited_without_its_content(api_for, project, editor):
    upload(api_for(editor), project, "notes.txt", b"Made-up confidential plan")

    log = AuditLog.objects.get(action="requirement.file_uploaded")
    assert log.details["name"] == "notes.txt" and log.details["characters"] == 25
    assert "confidential" not in str(log.details)


# --- Access ---------------------------------------------------------------------------------------------


def test_access_rules(api_for, project, editor, viewer, outsider):
    file_id = upload(api_for(editor), project, "notes.txt", b"Made-up text").json()["file"]["id"]

    assert upload(api_for(viewer), project, "x.txt", b"x").status_code == 403
    for path in (f"/api/projects/{project.id}/requirement-files", f"/api/requirement-files/{file_id}/download"):
        assert api_for(outsider).get(path).status_code == 404
        assert api_for(None).get(path).status_code == 401
    assert upload(api_for(outsider), project, "x.txt", b"x").status_code == 404
    assert api_for(viewer).get("/api/requirement-files/999999/download").status_code == 404


def test_archived_projects_take_no_uploads(api_for, project, editor, media):
    project.status = Project.Status.ARCHIVED
    project.save()

    response = upload(api_for(editor), project, "notes.txt", b"Made-up text")

    assert response.status_code == 409
    assert stored_files(media) == []


def test_upload_needs_the_csrf_token(project, editor):
    from django.test import Client

    client = Client(enforce_csrf_checks=True)
    client.force_login(editor)
    response = client.post(f"/api/projects/{project.id}/requirement-files", {"file": SimpleUploadedFile("a.txt", b"x")})
    assert response.status_code == 403


# --- Settings -----------------------------------------------------------------------------------------


def test_media_root_setting(monkeypatch, tmp_path):
    from django.core.exceptions import ImproperlyConfigured

    from tests.test_settings import BASE_ENV, _load_settings

    monkeypatch.delenv("DJANGO_MEDIA_ROOT", raising=False)
    assert _load_settings(monkeypatch, tmp_path, **BASE_ENV, DJANGO_MEDIA_ROOT="")["MEDIA_ROOT"].endswith("/media")
    assert _load_settings(monkeypatch, tmp_path, **BASE_ENV, DJANGO_MEDIA_ROOT="/srv/x/media")["MEDIA_ROOT"] == "/srv/x/media"
    with pytest.raises(ImproperlyConfigured, match="absolute"):
        _load_settings(monkeypatch, tmp_path, **BASE_ENV, DJANGO_MEDIA_ROOT="media")


def test_the_service_cleans_names_itself(project, editor, media):
    # Django already strips folders from multipart names; the service must not rely on that.
    from requirements.services import upload_requirement_file

    stored = upload_requirement_file(project, editor, "../../evil‮/notes.md", b"# Made-up text")

    assert stored.original_name == "notes.md"
    assert (media / stored.storage_path).is_file()
