"""Task 17 (FR-004): SRS export as DOCX and PDF. Approved versions export the frozen SRS, drafts
are watermarked, content is escaped and the PDF renderer loads nothing (docs/SECURITY.md)."""
import io

import docx
import pytest
from pypdf import PdfReader

from audit.models import AuditLog
from projects.models import Project, ProjectMember
from requirements import export
from requirements.export import Run, parse, parse_inline
from requirements.models import RequirementVersion
from requirements.services import create_version, submit_requirement
from requirements.srs import esc

pytestmark = pytest.mark.django_db

HOSTILE = '<script>alert(1)</script> <img src="http://evil.example/x.png"> [x](javascript:alert(1)) **bold** &amp; #'
CONTENT = {
    "overview": "A made-up shop.",
    "modules": [{"name": "Accounts", "description": "Sign-in"}],
    "dependencies": ["Payment provider"],
    "assumptions": [],
    "clarification_questions": [{"id": "Q1", "question": "Which cards?", "why_it_matters": "Fees differ."}],
}


def item(title, type="functional", **extra):
    data = {
        "type": type, "module": "Accounts", "title": title, "description": f"{title} description.",
        "priority": "must", "source": "stated", "acceptance_criteria": [f"{title} works."],
    }
    if type == "non_functional":
        data.update(metric="p95 page load time", target="2", unit="seconds")
    data.update(extra)
    return data


@pytest.fixture
def owner(make_user):
    return make_user("olivia")


@pytest.fixture
def viewer(make_user):
    return make_user("vera")


@pytest.fixture
def outsider(make_user):
    return make_user("oscar")


@pytest.fixture
def project(owner, viewer):
    project = Project.objects.create(name="Shop & Co", owner=owner)
    ProjectMember.objects.create(project=project, user=owner, role="owner")
    ProjectMember.objects.create(project=project, user=viewer, role="viewer")
    return project


def make_draft(project, owner, items=None, content=CONTENT):
    source = submit_requirement(project, owner, "Made-up shop text.")
    return create_version(
        project=project, source_input=source, created_by=owner,
        data={"content": content, "items": items or [item("Log in"), item("Fast", type="non_functional")]},
    )


@pytest.fixture
def draft(project, owner):
    return make_draft(project, owner)


@pytest.fixture
def approved(api_for, draft, owner):
    assert api_for(owner).post(f"/api/versions/{draft.id}/approve", {"comment": "Looks right."}).status_code == 200
    draft.refresh_from_db()
    return draft


def get_export(api, version, fmt):
    return api.get(f"/api/versions/{version.id}/export", format=fmt)


def docx_text(data: bytes) -> tuple[str, str]:
    document = docx.Document(io.BytesIO(data))
    body = "\n".join(p.text for p in document.paragraphs)
    header = "\n".join(p.text for p in document.sections[0].header.paragraphs)
    return body, header


def pdf_text(data: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(data)).pages)


# --- The markdown subset ---------------------------------------------------------------------


def test_inline_markup_and_escapes():
    assert parse_inline("**Priority:** Must") == [Run("Priority:", bold=True), Run(" Must")]
    assert parse_inline("_None._") == [Run("None.", italic=True)]
    assert parse_inline("*needs a target*") == [Run("needs a target", italic=True)]
    assert parse_inline(r"a \*b\* \_c\_ \\ \# &lt;x&gt; &amp;amp;") == [Run(r"a *b* _c_ \ # <x> &amp;")]


def test_escaped_text_comes_back_exactly():
    text = HOSTILE + "\n- not a bullet\n1. not a number\n## not a heading"
    blocks = parse(esc(text))
    assert [b.kind for b in blocks] == ["para"]
    assert blocks[0].text == text
    assert all(not r.bold and not r.italic for r in blocks[0].runs)


def test_block_structure():
    blocks = parse("# Title\n\n## 1. Overview\n\nLine one\nline two\n\n- a\n- **b:** c\n\n1. first\n2. second\n")
    assert [(b.kind, b.level, b.number, b.text) for b in blocks] == [
        ("heading", 1, 0, "Title"),
        ("heading", 2, 0, "1. Overview"),
        ("para", 0, 0, "Line one\nline two"),
        ("bullet", 0, 0, "a"),
        ("bullet", 0, 0, "b: c"),
        ("number", 0, 1, "first"),
        ("number", 0, 2, "second"),
    ]


# --- Endpoint ---------------------------------------------------------------------------------


def test_approved_docx_is_the_frozen_srs_without_watermark(api_for, approved, viewer):
    response = get_export(api_for(viewer), approved, "docx")
    assert response.status_code == 200
    assert response["Content-Type"] == export.FORMATS["docx"]
    assert response["Content-Disposition"] == 'attachment; filename="Shop_Co-SRS-v1.docx"'
    assert response["Cache-Control"] == "private, no-store"
    assert response["Content-Security-Policy"] == "default-src 'none'; sandbox"
    body, header = docx_text(response.content)
    assert "Software Requirements Specification: Shop & Co" in body
    assert "Approved by olivia" in body
    assert "FR-001: Log in" in body and "NFR-001: Fast" in body
    assert "Target: p95 page load time: 2 seconds" in body
    assert "1. Log in works." in body
    assert "DRAFT" not in body and "DRAFT" not in header
    assert docx.Document(io.BytesIO(response.content)).core_properties.title == "SRS: Shop & Co v1"


def test_approved_export_uses_the_stored_srs(api_for, approved, owner):
    approved.items.filter(code="FR-001").update(title="Changed behind the scenes")
    approved.project.name = "Renamed"
    approved.project.save()
    body, _ = docx_text(get_export(api_for(owner), approved, "docx").content)
    assert "FR-001: Log in" in body
    assert "Changed behind the scenes" not in body
    assert "Specification: Shop & Co" in body


def test_draft_exports_are_watermarked(api_for, draft, viewer):
    api = api_for(viewer)
    response = get_export(api, draft, "docx")
    assert response.status_code == 200
    assert response["Content-Disposition"] == 'attachment; filename="Shop_Co-SRS-v1-draft.docx"'
    body, header = docx_text(response.content)
    assert export.DRAFT_NOTICE in header
    assert "This export is not an approved SRS." in body
    assert "Draft (not approved)" in body

    response = get_export(api, draft, "pdf")
    assert response.status_code == 200
    assert response["Content-Disposition"] == 'attachment; filename="Shop_Co-SRS-v1-draft.pdf"'
    text = pdf_text(response.content)
    assert "DRAFT" in text
    assert "This export is not an approved SRS." in text


def test_approved_pdf(api_for, approved, viewer):
    response = get_export(api_for(viewer), approved, "pdf")
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")
    text = pdf_text(response.content)
    assert "FR-001: Log in" in text and "NFR-001: Fast" in text
    assert "DRAFT" not in text
    assert PdfReader(io.BytesIO(response.content)).metadata.title == "SRS: Shop & Co v1"


def test_hostile_content_is_literal_text_and_nothing_is_fetched(api_for, project, owner, monkeypatch):
    fetched = []
    real = export.refusing_fetcher

    def spy():
        fetcher = real()
        original = fetcher.fetch

        def fetch(url, headers=None):
            fetched.append(url)
            return original(url, headers)

        fetcher.fetch = fetch
        return fetcher

    monkeypatch.setattr(export, "refusing_fetcher", spy)
    version = make_draft(project, owner, items=[item(HOSTILE, description=HOSTILE)], content={**CONTENT, "overview": HOSTILE})
    html_doc = export.build_html(version)
    assert "<script" not in html_doc and "<img" not in html_doc and "<a" not in html_doc
    assert "href=" not in html_doc and "src=" not in html_doc.replace("&lt;img src=", "")
    assert "&lt;script&gt;" in html_doc

    api = api_for(owner)
    body, _ = docx_text(get_export(api, version, "docx").content)
    assert HOSTILE in body
    response = get_export(api, version, "pdf")
    assert response.status_code == 200
    assert "<script>alert(1)</script>" in pdf_text(response.content)
    assert fetched == []


def test_fetcher_refuses_every_url():
    fetcher = export.refusing_fetcher()
    for url in ("http://evil.example/x.png", "file:///etc/passwd", "data:text/plain,hi"):
        with pytest.raises(ValueError):
            fetcher(url)


def test_export_is_audited(api_for, draft, viewer):
    get_export(api_for(viewer), draft, "pdf")
    entry = AuditLog.objects.get(action="version.exported")
    assert entry.user == viewer and entry.project == draft.project
    assert entry.details == {"version_id": draft.id, "number": 1, "format": "pdf", "draft": True}


def test_unknown_format_is_422(api_for, draft, viewer):
    response = get_export(api_for(viewer), draft, "html")
    assert response.status_code == 422
    assert not AuditLog.objects.filter(action="version.exported").exists()


def test_missing_format_is_422(api_for, draft, viewer):
    assert api_for(viewer).get(f"/api/versions/{draft.id}/export").status_code == 422


def test_outsider_and_anonymous_cannot_export(api_for, draft, outsider):
    assert get_export(api_for(outsider), draft, "docx").status_code == 404
    assert get_export(api_for(), draft, "docx").status_code == 401
    assert api_for(outsider).get("/api/versions/999999/export", format="pdf").status_code == 404
    assert RequirementVersion.objects.count() == 1
