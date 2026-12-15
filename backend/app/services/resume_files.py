"""Bounded text extraction and single-column, selectable document exports."""
from base64 import b64encode
from io import BytesIO
from pathlib import Path
from threading import Lock
from xml.sax.saxutils import escape
from zipfile import ZipFile
import re

import pypdfium2 as pdfium
from docx import Document
from docx.shared import Mm, Pt, RGBColor
from docx.table import Table
from fastapi import HTTPException
from PIL import Image, ImageOps
import reportlab
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph

from app.services.resume_analysis import heading, BULLET
from app.services.resume_ai import Provider, providers, transcribe
from app.services.resume_limits import MAX_FILE, MAX_TEXT
# PDFium isn't thread-safe, even across separate documents.
_read_lock = Lock()
_fonts = Path(reportlab.__file__).parent / "fonts"
for face, filename in (("Vera", "Vera.ttf"), ("VeraBold", "VeraBd.ttf")):
    pdfmetrics.registerFont(TTFont(face, str(_fonts / filename)))


def _jpeg(image: Image.Image) -> str:
    if image.width * image.height > 16000000:
        raise HTTPException(413, "Choose an image under 16 megapixels.")
    rgba = ImageOps.exif_transpose(image).convert("RGBA")
    rgba.thumbnail((2000, 2000))
    rgb = Image.new("RGB", rgba.size, "white")
    rgb.paste(rgba, mask=rgba.getchannel("A"))
    buffer = BytesIO()
    rgb.save(buffer, format="JPEG", quality=88)
    return b64encode(buffer.getvalue()).decode("ascii")


def _read(data: bytes, render: bool) -> tuple[list[str], dict[int, str]]:
    if data.startswith(b"%PDF-"):
        pages = []
        scans = {}
        with pdfium.PdfDocument(data) as pdf:
            if len(pdf) > 20:
                raise HTTPException(413, "Choose a PDF with up to 20 pages.")
            for page in pdf:
                text = page.get_textpage().get_text_bounded()
                if len(text.strip()) < 15:
                    if len(scans) >= 5:
                        raise HTTPException(413, "Choose a PDF with up to five scanned pages.")
                    scale = min(2.5, 2000 / max(page.get_size()))
                    scans[len(pages)] = _jpeg(page.render(scale=scale).to_pil()) if render else ""
                pages.append(text)
                page.close()
        return pages, scans
    if data.startswith(b"PK"):
        with ZipFile(BytesIO(data)) as archive:
            if len(archive.filelist) > 1000 or sum(x.file_size for x in archive.filelist) > MAX_FILE * 4:
                raise HTTPException(413, "This DOCX expands beyond the import limit.")
        document = Document(BytesIO(data))
        lines = []
        for part in document.iter_inner_content():
            if isinstance(part, Table):
                for row in part.rows:
                    lines.append(" | ".join(cell.text for cell in row.cells))
            else:
                lines.append(part.text)
        return lines, {}
    with Image.open(BytesIO(data), formats=("JPEG", "PNG")) as image:
        if image.width * image.height > 16000000:
            raise HTTPException(413, "Choose an image under 16 megapixels.")
        return [""], {0: _jpeg(image) if render else ""}


def read_resume(data: bytes, provider: Provider | None = None,
                model: str | None = None, effort: str | None = None) -> dict:
    if not data or len(data) > MAX_FILE:
        raise HTTPException(413, "Choose a non-empty document up to 10 MB.")
    try:
        with _read_lock:
            lines, scans = _read(data, render=provider is not None)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, "Could not read the file. Use an unlocked PDF, DOCX, PNG or JPEG, or paste the text.") from exc
    if scans:
        if provider is None:
            return {"scanPages": len(scans), "providers": providers()}
        for index, content in zip(scans, transcribe(provider, list(scans.values()), model, effort), strict=True):
            lines[index] = content
    text = "\n".join(lines).replace("\r", "").strip()
    if len(text) < 15:
        raise HTTPException(422, "No readable text found. Paste your resume instead.")
    if len(text) > MAX_TEXT:
        raise HTTPException(413, "Resume exceeds 40,000 characters. Paste a shorter version.")
    return {"text": text, "scanned": bool(scans)}


def export_document(text: str, template: str, fmt: str, *, pages: list[str] | None = None) -> bytes:
    out = BytesIO()
    classic = template == "classic"
    accent = "202738" if classic else "096451"
    lines = [s.strip() for s in re.sub(r"[\x00-\x09\x0b-\x1f]", " ", text).splitlines() if s.strip()]
    if not lines:
        raise HTTPException(422, "Enter some text before exporting.")
    word = Document() if fmt == "docx" else None
    if word:
        section = word.sections[0]
        section.page_width, section.page_height = Mm(210), Mm(297)
        section.left_margin = section.right_margin = section.top_margin = section.bottom_margin = Mm(18)
    flow = []
    letter = lines[0].lower().startswith(("dear ", "olá,", "prezad"))
    for index, line in enumerate(lines):
        title = index == 0 and len(line) <= 80 and not heading(line) and not letter
        section_title = bool(heading(line))
        bullet = bool(BULLET.match(line))
        bold = title or section_title
        color = accent if bold else "222936"
        size = 20 if title else 11 if section_title else 10
        spacing = 11 if section_title else 0
        after = 12 if letter else 7 if title else 4
        if section_title:
            line = line.upper()
        if bullet:
            line = "• " + BULLET.sub("", line)
        if word:
            paragraph = word.add_paragraph()
            style = paragraph.paragraph_format
            style.keep_with_next = bold
            style.space_before = Pt(spacing)
            style.space_after = Pt(after)
            style.line_spacing = 1.14
            if bullet:
                style.left_indent, style.first_line_indent = Pt(12), Pt(-12)
            font = paragraph.add_run(line).font
            font.bold, font.size = bold, Pt(size)
            font.name = "Cambria" if classic else "Calibri"
            font.color.rgb = RGBColor.from_string(color)
        else:
            face = ("Times-Bold" if bold else "Times-Roman") if classic else ("VeraBold" if bold else "Vera")
            style = ParagraphStyle("row", fontName=face, fontSize=size, leading=size*1.4,
                                   textColor="#" + color, spaceBefore=spacing, spaceAfter=after,
                                   keepWithNext=bold, leftIndent=12 if bullet else 0,
                                   firstLineIndent=-12 if bullet else 0)
            flow.append(Paragraph(escape(line), style))
    if word:
        word.save(out)
    else:
        pdf = SimpleDocTemplate(out, pagesize=A4, leftMargin=46, rightMargin=46, topMargin=44, bottomMargin=44)
        if pages is not None:
            # Record the actual paragraph (or wrapped continuation) at each page start.
            def record_start(item):
                if isinstance(item, Paragraph) and pdf.page > len(pages):
                    pages.append(item.getPlainText()[:100])

            pdf.afterFlowable = record_start
        pdf.build(flow)
    return out.getvalue()
