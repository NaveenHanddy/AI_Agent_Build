"""SRS export as DOCX and PDF (FR-004, task 17).

An approved version exports its frozen SRS markdown (srs_documents); a draft is rendered fresh
and its export is watermarked. Exports are built on request and never stored.

The markdown is the subset requirements/srs.py writes, in which every piece of user or model
text is escaped. It is read by the small parser below, not by a markdown library: headings,
bullets, numbered items, paragraphs, bold and italic are the only structure; everything else
stays literal text. Backslash escapes and HTML entities are undone into plain text, and that
text is escaped again for the PDF's HTML. WeasyPrint is given no base URL and a fetcher that
refuses every URL, so rendering cannot reach the network or the file system (docs/SECURITY.md).
"""
import html
import io
import re
from dataclasses import dataclass, field

from requirements.models import RequirementVersion, SrsDocument

DOCX = "docx"
PDF = "pdf"
FORMATS = {
    DOCX: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    PDF: "application/pdf",
}
DRAFT_NOTICE = "DRAFT: not approved"

_HEADING = re.compile(r"^(#{1,4}) (.*)$")
_BULLET = re.compile(r"^- (.*)$")
_NUMBER = re.compile(r"^(\d+)\. (.*)$")


@dataclass
class Run:
    text: str
    bold: bool = False
    italic: bool = False


@dataclass
class Block:
    kind: str  # heading, bullet, number, para
    runs: list[Run] = field(default_factory=list)
    level: int = 0  # heading level
    number: int = 0  # numbered item

    @property
    def text(self) -> str:
        return "".join(r.text for r in self.runs)


def srs_markdown(version: RequirementVersion) -> str:
    """The stored SRS of an approved version, or a fresh render of a draft."""
    from requirements.srs import build_srs

    stored = SrsDocument.objects.filter(version=version).first()
    return stored.markdown if stored else build_srs(version)


def is_draft(version: RequirementVersion) -> bool:
    return version.status != RequirementVersion.Status.APPROVED


def parse_inline(text: str) -> list[Run]:
    """Split escaped markdown into runs. `\\x` is a literal x; ** toggles bold, * and _ italic."""
    runs: list[Run] = []
    buf: list[str] = []
    bold = italic = False

    def flush():
        if buf:
            runs.append(Run(html.unescape("".join(buf)), bold, italic))
            buf.clear()

    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            buf.append(text[i + 1])
            i += 2
            continue
        if text.startswith("**", i):
            flush()
            bold = not bold
            i += 2
            continue
        if ch in "*_":
            flush()
            italic = not italic
            i += 1
            continue
        buf.append(ch)
        i += 1
    flush()
    return runs


def parse(markdown: str) -> list[Block]:
    blocks: list[Block] = []
    para: list[str] = []

    def end_para():
        if para:
            runs: list[Run] = []
            for n, line in enumerate(para):
                if n:
                    runs.append(Run("\n"))
                runs += parse_inline(line)
            blocks.append(Block("para", runs))
            para.clear()

    for line in markdown.splitlines():
        if not line.strip():
            end_para()
        elif m := _HEADING.match(line):
            end_para()
            blocks.append(Block("heading", parse_inline(m.group(2)), level=len(m.group(1))))
        elif m := _BULLET.match(line):
            end_para()
            blocks.append(Block("bullet", parse_inline(m.group(1))))
        elif m := _NUMBER.match(line):
            end_para()
            blocks.append(Block("number", parse_inline(m.group(2)), number=int(m.group(1))))
        else:
            para.append(line)
    end_para()
    return blocks


def document_title(version: RequirementVersion) -> str:
    return f"SRS: {version.project.name} v{version.number}"


def filename(version: RequirementVersion, fmt: str) -> str:
    name = re.sub(r"[^\w-]+", "_", version.project.name).strip("_") or "project"
    return f"{name}-SRS-v{version.number}{'-draft' if is_draft(version) else ''}.{fmt}"


# --- DOCX ------------------------------------------------------------------------------------


def build_docx(version: RequirementVersion) -> bytes:
    import docx
    from docx.shared import Pt, RGBColor

    draft = is_draft(version)
    document = docx.Document()
    document.core_properties.title = document_title(version)
    document.core_properties.author = ""
    if draft:
        header = document.sections[0].header.paragraphs[0]
        run = header.add_run(DRAFT_NOTICE)
        run.bold = True
        run.font.color.rgb = RGBColor(0xB0, 0x00, 0x20)

    for n, block in enumerate(parse(srs_markdown(version))):
        if block.kind == "heading":
            paragraph = document.add_heading(level=0 if block.level == 1 else block.level - 1)
        elif block.kind == "bullet":
            paragraph = document.add_paragraph(style="List Bullet")
        elif block.kind == "number":
            paragraph = document.add_paragraph(style="List")
            paragraph.add_run(f"{block.number}. ")
        else:
            paragraph = document.add_paragraph()
        for part in block.runs:
            lines = part.text.split("\n")
            for k, line in enumerate(lines):
                run = paragraph.add_run(line)
                run.bold = part.bold or None
                run.italic = part.italic or None
                if k < len(lines) - 1:
                    run.add_break()
        if draft and n == 0:
            banner = document.add_paragraph().add_run(f"{DRAFT_NOTICE}. This export is not an approved SRS.")
            banner.bold = True
            banner.font.size = Pt(12)
            banner.font.color.rgb = RGBColor(0xB0, 0x00, 0x20)

    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


# --- PDF -------------------------------------------------------------------------------------

_CSS = """
@page { size: A4; margin: 2cm; @bottom-center { content: counter(page) " / " counter(pages); font-size: 9pt; color: #666; } }
body { font-family: sans-serif; font-size: 10.5pt; line-height: 1.4; color: #111; }
h1 { font-size: 20pt; } h2 { font-size: 15pt; margin-top: 1.2em; } h3 { font-size: 12.5pt; } h4 { font-size: 11pt; }
ul, ol { margin: 0.2em 0 0.6em; } p { margin: 0.3em 0 0.6em; }
.banner { color: #b00020; font-weight: bold; border: 1px solid #b00020; padding: 0.4em; }
.watermark { position: fixed; top: 40%; left: 0; width: 100%; text-align: center; transform: rotate(-35deg);
  font-size: 90pt; font-weight: bold; color: rgba(176, 0, 32, 0.12); z-index: -1; }
"""


def _runs_html(runs: list[Run]) -> str:
    out = []
    for run in runs:
        text = html.escape(run.text).replace("\n", "<br>")
        if run.italic:
            text = f"<em>{text}</em>"
        if run.bold:
            text = f"<strong>{text}</strong>"
        out.append(text)
    return "".join(out)


def build_html(version: RequirementVersion) -> str:
    draft = is_draft(version)
    body: list[str] = []
    if draft:
        body.append('<div class="watermark">DRAFT</div>')
    open_list = None
    for n, block in enumerate(parse(srs_markdown(version))):
        tag = {"bullet": "ul", "number": "ol"}.get(block.kind)
        if open_list and open_list != tag:
            body.append(f"</{open_list}>")
            open_list = None
        if tag and not open_list:
            body.append(f"<{tag}>")
            open_list = tag
        content = _runs_html(block.runs)
        if block.kind == "heading":
            body.append(f"<h{block.level}>{content}</h{block.level}>")
        elif block.kind == "bullet":
            body.append(f"<li>{content}</li>")
        elif block.kind == "number":
            body.append(f'<li value="{block.number}">{content}</li>')
        else:
            body.append(f"<p>{content}</p>")
        if draft and n == 0:
            body.append(f'<p class="banner">{DRAFT_NOTICE}. This export is not an approved SRS.</p>')
    if open_list:
        body.append(f"</{open_list}>")
    title = html.escape(document_title(version))
    return (
        f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{title}</title>'
        f"<style>{_CSS}</style></head><body>{''.join(body)}</body></html>"
    )


def refusing_fetcher():
    """A WeasyPrint URL fetcher that loads nothing: every fetch fails and the resource is skipped."""
    from weasyprint.urls import URLFetcher

    class RefusingFetcher(URLFetcher):
        def fetch(self, url, headers=None):
            raise ValueError("Exports may not load any resource.")

    return RefusingFetcher(allowed_protocols=())


def build_pdf(version: RequirementVersion) -> bytes:
    from weasyprint import HTML

    return HTML(string=build_html(version), url_fetcher=refusing_fetcher()).write_pdf()


BUILDERS = {DOCX: build_docx, PDF: build_pdf}
