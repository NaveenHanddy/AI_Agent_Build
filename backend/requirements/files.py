"""Uploaded requirement files (task 16, AR-09): type detection from the bytes and text extraction.

Files are untrusted data (AR-05, docs/SECURITY.md). Nothing in them is executed or followed:
only text is read. The file name and the browser's claimed type are never trusted; the type
comes from the bytes, and the name is used for display only.
"""
import io
import logging
import re
import unicodedata
import zipfile

from django.conf import settings

logger = logging.getLogger(__name__)

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MARKDOWN = "text/markdown"
TEXT = "text/plain"
LABELS = {PDF: "PDF", DOCX: "Word (DOCX)", MARKDOWN: "Markdown", TEXT: "Text"}

# ZIP-bomb guard for DOCX (python-docx loads every part into memory).
DOCX_MAX_UNCOMPRESSED = 50 * 1024 * 1024
DOCX_MAX_ENTRIES = 2000
DOCX_MAX_RATIO = 100  # for parts over 1 MB
_WORD_MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
_WORD_MACRO = "application/vnd.ms-word.document.macroEnabled.main+xml"

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_UNSUPPORTED = "Only PDF, Word (DOCX), Markdown and plain text files are accepted."


class FileRejected(Exception):
    """The file can't be used. `status` is the HTTP status: 413, 415 or 422."""

    def __init__(self, message: str, status: int = 422, reason: str = "") -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.reason = reason or message


def display_name(name: str) -> str:
    """A safe name for display and downloads: no folders, control or format characters."""
    name = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(c for c in name if unicodedata.category(c)[0] != "C").strip().strip(".")
    return name[:255] or "upload"


def detect_type(data: bytes, name: str) -> str:
    if data.startswith(b"%PDF-"):
        return PDF
    if data.startswith(b"PK\x03\x04"):
        return _detect_zip(data)
    if b"\x00" in data:
        raise FileRejected(_UNSUPPORTED, 415, "binary")
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        raise FileRejected(_UNSUPPORTED + " Text files must be UTF-8.", 415, "not utf-8") from None
    return MARKDOWN if name.lower().endswith((".md", ".markdown")) else TEXT


def _detect_zip(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = set(archive.namelist())
            if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                raise FileRejected(_UNSUPPORTED, 415, "zip, not docx")
            info = archive.getinfo("[Content_Types].xml")
            if info.file_size > 1024 * 1024:
                raise FileRejected(_UNSUPPORTED, 415, "oversized content types")
            types = archive.read(info).decode("utf-8", "replace")
    except zipfile.BadZipFile:
        raise FileRejected(_UNSUPPORTED, 415, "bad zip") from None
    if _WORD_MACRO in types:
        raise FileRejected("Macro-enabled Word files aren't accepted. Save it as a .docx first.", 415, "docm")
    if _WORD_MAIN not in types:
        raise FileRejected(_UNSUPPORTED, 415, "zip, not a word document")
    return DOCX


def extract_text(data: bytes, content_type: str) -> str:
    """The file's text, cleaned. Raises FileRejected (422) when there is no usable text."""
    if content_type == PDF:
        text = _pdf_text(data)
    elif content_type == DOCX:
        text = _docx_text(data)
    else:
        text = data.decode("utf-8-sig")
    text = _CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(line.rstrip() for line in text.split("\n"))).strip()
    if not text:
        hint = " Scanned PDFs (images of text) aren't supported." if content_type == PDF else ""
        raise FileRejected(f"No text was found in the file.{hint}", 422, "no text")
    if len(text) > settings.REQUIREMENT_MAX_CHARS:
        raise _too_long()
    return text


def _too_long() -> FileRejected:
    limit = settings.REQUIREMENT_MAX_CHARS
    return FileRejected(
        f"The file's text is longer than {limit} characters. Split it, or upload the relevant part.", 422, "too long"
    )


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader
    from pypdf.errors import DependencyError, FileNotDecryptedError

    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            # Many PDFs are encrypted only to restrict printing, with an empty password.
            try:
                if not reader.decrypt(""):
                    raise FileNotDecryptedError("password needed")
            except (FileNotDecryptedError, DependencyError, NotImplementedError):
                raise FileRejected(
                    "The PDF is password-protected. Remove the password and upload it again.", 422, "encrypted"
                ) from None
        pages = len(reader.pages)
        limit = settings.REQUIREMENT_FILE_MAX_PAGES
        if pages > limit:
            raise FileRejected(f"The PDF has {pages} pages; at most {limit} are accepted.", 422, "too many pages")
        parts, total = [], 0
        for page in reader.pages:
            text = page.extract_text() or ""
            total += len(text)
            if total > settings.REQUIREMENT_MAX_CHARS * 2:  # stop early; the exact check comes later
                raise _too_long()
            parts.append(text)
    except FileRejected:
        raise
    except Exception as exc:  # any parser failure is a bad file
        logger.info("PDF could not be read: %s", type(exc).__name__)
        raise FileRejected("The PDF could not be read. It may be damaged.", 422, "unreadable pdf") from None
    return "\n\n".join(parts)


def _docx_text(data: bytes) -> str:
    _check_zip_limits(data)
    import docx
    from docx.table import Table

    try:
        document = docx.Document(io.BytesIO(data))
        lines: list[str] = []
        # Body only, in order: headers, footers, comments, images and embedded objects are ignored.
        for block in document.iter_inner_content():
            if isinstance(block, Table):
                lines.append("")
                for row in block.rows:
                    cells: list[str] = []
                    for cell in row.cells:
                        text = " ".join(cell.text.split())
                        if not cells or cells[-1] != text:  # merged cells repeat
                            cells.append(text)
                    lines.append(" | ".join(cells))
                lines.append("")
                continue
            text = block.text.strip()
            if not text:
                lines.append("")
                continue
            style = (block.style.name if block.style is not None else "") or ""
            match = re.match(r"Heading (\d)", style)
            if match:
                lines += ["", "#" * min(int(match.group(1)), 6) + " " + text, ""]
            elif style == "Title":
                lines += ["# " + text, ""]
            elif style.startswith("List"):
                lines.append("- " + text)
            else:
                lines.append(text)
            if sum(len(line) for line in lines) > settings.REQUIREMENT_MAX_CHARS * 2:
                raise _too_long()
    except FileRejected:
        raise
    except Exception as exc:  # any parser failure is a bad file
        logger.info("DOCX could not be read: %s", type(exc).__name__)
        raise FileRejected("The Word file could not be read. It may be damaged.", 422, "unreadable docx") from None
    return "\n".join(lines)


def _check_zip_limits(data: bytes) -> None:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        infos = archive.infolist()
    total = sum(info.file_size for info in infos)
    oversized = any(
        info.file_size > 1024 * 1024 and info.file_size > DOCX_MAX_RATIO * max(info.compress_size, 1) for info in infos
    )
    if len(infos) > DOCX_MAX_ENTRIES or total > DOCX_MAX_UNCOMPRESSED or oversized:
        raise FileRejected("The Word file is too large when unpacked.", 422, "zip bomb")
