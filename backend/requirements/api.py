"""Requirement input and version endpoints (docs/API.md). Access goes through
projects.access / requirements.access: 404 for non-members, 403 for a role too low."""
import logging

from django.db.models import Count, Q
from django.http import FileResponse, HttpResponse
from django.utils.http import content_disposition_header
from ninja import Router, Status
from ninja.errors import HttpError

from config.schemas import ErrorOut
from projects.access import Role, get_membership
from requirements.access import get_version_for_user
from audit.services import record
from requirements.api_schemas import (
    ApproveIn,
    RequirementFileOut,
    RequirementFileUploadOut,
    RequirementIn,
    RequirementOut,
    SrsOut,
    VersionEditIn,
    VersionOut,
    VersionSummaryOut,
)
from requirements.files import TEXT, FileRejected
from requirements.models import RequirementFile, RequirementVersion
from requirements.services import (
    RequirementError,
    approve_version,
    change_summary,
    edit_version,
    latest_approval,
    stored_file_path,
    submit_requirement,
    upload_requirement_file,
)
from requirements import export

router = Router(tags=["requirements"])
logger = logging.getLogger(__name__)

ERRORS = {401: ErrorOut, 403: ErrorOut, 404: ErrorOut, 409: ErrorOut, 422: ErrorOut}
MAX_ERRORS_SHOWN = 10


def _raise(exc: RequirementError):
    details = [e for e in exc.errors if e != exc.message][:MAX_ERRORS_SHOWN]
    message = exc.message + (" " + "; ".join(details) if details else "")
    raise HttpError(exc.status, message)


def _approval_out(version):
    approval = latest_approval(version)
    if approval is None:
        return None
    return {
        "user": approval.user,
        "decision": approval.decision,
        "comment": approval.comment,
        "created_at": approval.created_at,
    }


def _version_out(version: RequirementVersion) -> dict:
    return {
        "id": version.id,
        "project_id": version.project_id,
        "number": version.number,
        "status": version.status,
        "source_input_id": version.source_input_id,
        "based_on_id": version.based_on_id,
        "approval": _approval_out(version),
        "changes": change_summary(version),
        "content": version.content,
        "items": list(version.items.all()),
        "created_by": version.created_by,
        "created_at": version.created_at,
        "updated_at": version.updated_at,
    }


@router.post("/projects/{int:project_id}/requirements", response={201: RequirementOut, **ERRORS})
def create_requirement(request, project_id: int, data: RequirementIn):
    """Submit raw requirement text (owner or editor)."""
    membership = get_membership(request.auth, project_id, Role.EDITOR)
    try:
        requirement = submit_requirement(membership.project, request.auth, data.text)
    except RequirementError as exc:
        _raise(exc)
    return Status(
        201,
        {
            "id": requirement.id,
            "project_id": requirement.project_id,
            "text": requirement.raw_text,
            "created_by": requirement.created_by,
            "created_at": requirement.created_at,
        },
    )


def _requirement_out(requirement) -> dict:
    return {
        "id": requirement.id,
        "project_id": requirement.project_id,
        "text": requirement.raw_text,
        "created_by": requirement.created_by,
        "created_at": requirement.created_at,
    }


UPLOAD_ERRORS = {**ERRORS, 400: ErrorOut, 413: ErrorOut, 415: ErrorOut}


@router.post("/projects/{int:project_id}/requirement-files", response={201: RequirementFileUploadOut, **UPLOAD_ERRORS})
def upload_requirement_file_view(request, project_id: int):
    """Upload a PDF, DOCX, Markdown or text file (multipart field `file`; owner or editor).

    The type is detected from the bytes. The extracted text is saved as a requirement input,
    ready for analysis, and the original file is kept for download. Rejected files are not stored.
    """
    membership = get_membership(request.auth, project_id, Role.EDITOR)
    project = membership.project
    # An oversized body was already refused by config.middleware.UploadSizeMiddleware.
    try:
        upload = request.FILES.get("file")
        if upload is None:
            raise HttpError(422, "Choose a file to upload (form field 'file').")
        stored = upload_requirement_file(project, request.auth, upload.name or "", upload.read())
    except FileRejected as exc:
        record("requirement.file_rejected", user=request.auth, project=project, reason=exc.reason, status=exc.status)
        raise HttpError(exc.status, exc.message) from None
    except RequirementError as exc:
        _raise(exc)
    return Status(201, {"file": stored, "requirement": _requirement_out(stored.extracted_input)})


@router.get("/projects/{int:project_id}/requirement-files", response={200: list[RequirementFileOut], **ERRORS})
def list_requirement_files(request, project_id: int):
    """Uploaded files of the project, newest first."""
    get_membership(request.auth, project_id)
    return Status(200, list(RequirementFile.objects.filter(project_id=project_id).select_related("uploaded_by")))


@router.get("/requirement-files/{int:file_id}/download", response={200: None, **ERRORS})
def download_requirement_file(request, file_id: int):
    """The original file, as an attachment. Text and Markdown are sent as text/plain."""
    upload = RequirementFile.objects.filter(pk=file_id).first()
    if upload is None:
        raise HttpError(404, "Not found.")
    get_membership(request.auth, upload.project_id)
    try:
        handle = stored_file_path(upload.storage_path).open("rb")
    except (OSError, ValueError):
        logger.warning("Stored file for requirement file %s is missing", upload.id)
        raise HttpError(404, "The stored file is missing.") from None
    content_type = upload.content_type if upload.content_type.startswith("application/") else f"{TEXT}; charset=utf-8"
    response = FileResponse(handle, as_attachment=True, filename=upload.original_name, content_type=content_type)
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    response["Cache-Control"] = "private, no-store"
    return response


@router.get("/projects/{int:project_id}/versions", response={200: list[VersionSummaryOut], **ERRORS})
def list_versions(request, project_id: int):
    """All versions of the project, newest first."""
    get_membership(request.auth, project_id)
    versions = list(
        RequirementVersion.objects.filter(project_id=project_id)
        .select_related("created_by")
        .annotate(item_count=Count("items", filter=Q(items__status="active")))
        .order_by("-number")
    )
    for version in versions:
        version.approval = _approval_out(version)
    return Status(200, versions)


@router.get("/versions/{int:version_id}", response={200: VersionOut, **ERRORS})
def get_version(request, version_id: int):
    """A version with its items in order. Removed items are included with status 'removed'."""
    return Status(200, _version_out(get_version_for_user(request.auth, version_id)))


@router.patch("/versions/{int:version_id}", response={200: VersionOut, 201: VersionOut, **ERRORS})
def update_version(request, version_id: int, data: VersionEditIn):
    """Edit a version (owner or editor) by sending its full content and items.

    A draft is changed in place (200). An approved version is never changed: the edit is
    saved as a new draft based on it (201). Existing items keep their `code`; items without
    one are new. Items left out are kept with status `removed`.
    """
    version = get_version_for_user(request.auth, version_id, Role.EDITOR)
    try:
        saved, created = edit_version(
            version, {"content": data.content, "items": data.items}, request.auth, data.updated_at
        )
    except RequirementError as exc:
        _raise(exc)
    saved.refresh_from_db()
    return Status(201 if created else 200, _version_out(saved))


@router.post("/versions/{int:version_id}/approve", response={200: VersionOut, **ERRORS})
def approve(request, version_id: int, data: ApproveIn):
    """Approve a draft (owner only). Its SRS is saved and the version becomes read-only."""
    version = get_version_for_user(request.auth, version_id, Role.OWNER)
    try:
        approved = approve_version(version, request.auth, data.comment)
    except RequirementError as exc:
        _raise(exc)
    return Status(200, _version_out(approved))


@router.get("/versions/{int:version_id}/srs", response={200: SrsOut, **ERRORS})
def get_srs(request, version_id: int):
    """SRS markdown: the stored document for an approved version, a fresh render for a draft."""
    version = get_version_for_user(request.auth, version_id)
    markdown = export.srs_markdown(version)
    return Status(
        200, {"version_id": version.id, "number": version.number, "status": version.status, "markdown": markdown}
    )


@router.get("/versions/{int:version_id}/export", response={200: None, **ERRORS})
def export_srs(request, version_id: int, format: str):
    """The SRS as a DOCX or PDF attachment: the frozen SRS of an approved version, or a
    watermarked render of a draft. Built on request and not stored."""
    version = get_version_for_user(request.auth, version_id)
    if format not in export.FORMATS:
        raise HttpError(422, "Choose an export format: docx or pdf.")
    data = export.BUILDERS[format](version)
    draft = export.is_draft(version)
    record(
        "version.exported", user=request.auth, project=version.project,
        version_id=version.id, number=version.number, format=format, draft=draft,
    )
    response = HttpResponse(data, content_type=export.FORMATS[format])
    response["Content-Disposition"] = content_disposition_header(True, export.filename(version, format))
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    response["Cache-Control"] = "private, no-store"
    return response
