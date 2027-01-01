"""PDF, Office, OCR and Sheets suite: tool list and page previews.

Handlers live in _pages.py and _convert.py. The visual workflow builder is the
32nd tile and is served by /api/workflows.
"""
from __future__ import annotations

import os
import re
import shutil
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response, UploadFile

from core.paths import safe_filename
from core.queue import FileRef, ToolError
from core.registry import Tool

from . import _convert as convert
from . import _pages as pages
from ._common import FITZ_LOCK, open_pdf

MAX_UPLOAD = int(os.environ.get("GPT_HUB_MAX_UPLOAD_MB", "500")) * 1024 * 1024
router = APIRouter(prefix="/api/preview", tags=["preview"])


def field(name: str, label: str, kind: str = "text", default: Any = "", **extra: Any) -> dict:
    return {"name": name, "label": label, "type": kind, "default": default, **extra}


def select(name: str, label: str, default: str, **options: str) -> dict:
    """Option names use _ where the real value has a dash; a leading _ is dropped."""
    choices = [[k.lstrip("_").replace("_", "-"), v] for k, v in options.items()]
    return field(name, label, "select", default, options=choices)


def page_field(label: str = "Pages") -> dict:
    return field("pages", label, "text", "all", help="Example: 1-3, 5, 8-last")


PAPER = {"a4": "A4", "letter": "Letter", "fit": "Same size as image"}
ORGANIZE, EDIT, SECURITY = "Organize", "Edit", "Security"
FROM_PDF, TO_PDF, AI = "Convert from PDF", "Convert to PDF", "OCR & AI"

TOOLS = [
    Tool("merge", "Merge PDF", ORGANIZE, "Join PDFs in the order you choose.",
         pages.merge, multiple=True, min_files=2, fields=[
             field("bookmarks", "Add a bookmark for each file", "checkbox", True)]),
    Tool("split", "Split PDF", ORGANIZE, "Separate or extract pages.", pages.split, fields=[
        select("mode", "Split by", "ranges", ranges="One file per range",
               every="Every N pages", extract="Extract into one file"),
        page_field("Ranges"),
        field("every", "Pages per file", "number", 1, min=1)]),
    Tool("compress", "Compress PDF", ORGANIZE, "Make a PDF smaller.", pages.compress, fields=[
        select("target_mb", "Portal PDF", "off", off="Use quality setting",
               _2="Under 2 MB", _5="Under 5 MB"),
        select("level", "Quality", "ebook", screen="Smallest (screen)",
               ebook="Balanced (ebook)", printer="Best quality (printer)")]),
    Tool("organize", "Organize PDF", ORGANIZE, "Reorder, delete or add blank pages.",
         pages.organize, fields=[
             field("order", "Page order", "pages", "all",
                   help="Example: 3, 1, blank, 2. Pages left out are deleted.")]),
    Tool("rotate", "Rotate PDF", ORGANIZE, "Turn pages the right way up.", pages.rotate, fields=[
        select("angle", "Rotate", "90", _90="90° right", _180="180°", _270="90° left"),
        page_field()]),
    Tool("repair", "Repair PDF", ORGANIZE, "Recover pages from a damaged PDF.", pages.repair),
    Tool("compare", "Compare PDF", ORGANIZE, "See text and visual changes between two PDFs.",
         pages.compare, multiple=True, min_files=2, fields=[
             field("dpi", "Detail (DPI)", "number", 100, min=50, max=200)]),

    Tool("crop", "Crop PDF", EDIT, "Trim margins or select an area.", pages.crop, fields=[
        field("boxes", "Draw the area to keep", "canvas", [], mode="crop"),
        field("top", "Top %", "number", 0, min=0, max=90),
        field("bottom", "Bottom %", "number", 0, min=0, max=90),
        field("left", "Left %", "number", 0, min=0, max=90),
        field("right", "Right %", "number", 0, min=0, max=90),
        page_field()]),
    Tool("page-numbers", "Page Numbers", EDIT, "Number the pages.", pages.page_numbers, fields=[
        select("position", "Position", "bottom-center", bottom_center="Bottom centre",
               bottom_right="Bottom right", bottom_left="Bottom left",
               top_center="Top centre", top_right="Top right", top_left="Top left"),
        field("format", "Format", "text", "{n}", help="Example: Page {n} of {total}"),
        field("start", "Start at", "number", 1, min=0),
        field("size", "Size", "number", 11, min=4, max=72),
        field("color", "Colour", "color", "#000000"),
        page_field()]),
    Tool("watermark", "Watermark", EDIT, "Stamp text or an image over pages.",
         pages.watermark, fields=[
             field("text", "Text", "text", "CONFIDENTIAL"),
             field("image", "Image instead of text", "image"),
             field("opacity", "Opacity %", "number", 25, min=1, max=100),
             field("angle", "Angle", "number", 45, min=-180, max=180),
             field("size", "Text size (0 = fit page)", "number", 0, min=0, max=400),
             field("color", "Colour", "color", "#808080"),
             field("tile", "Repeat across the page", "checkbox", False),
             page_field()]),
    Tool("sign", "Sign PDF", EDIT, "Draw your signature and place it.", pages.sign, fields=[
        field("items", "Signature", "canvas", [], mode="sign", required=True)]),
    Tool("edit", "Edit PDF", EDIT, "Add text, drawings, highlights and images.",
         pages.edit, fields=[
             field("items", "Page editor", "canvas", [], mode="edit", required=True)]),
    Tool("forms", "PDF Forms", EDIT, "Detect, fill and flatten form fields.", pages.forms, fields=[
        field("values", "Form fields", "form", {}),
        field("flatten", "Flatten so it can no longer be edited", "checkbox", False)]),

    Tool("redact", "Redact PDF", SECURITY, "Permanently remove text and areas.",
         pages.redact, fields=[
             field("terms", "Text to remove", "textarea", "", help="One phrase per line"),
             field("boxes", "Draw areas to remove", "canvas", [], mode="redact"),
             field("color", "Fill colour", "color", "#000000"),
             page_field("Search these pages")]),
    Tool("unlock", "Unlock PDF", SECURITY, "Remove a password you know.", pages.unlock, fields=[
        field("password", "Current password", "password")]),
    Tool("protect", "Protect PDF", SECURITY, "Encrypt with AES-256.", pages.protect, fields=[
        field("password", "New password", "password"),
        field("allow_print", "Allow printing", "checkbox", True),
        field("allow_copy", "Allow copying text", "checkbox", False),
        field("allow_edit", "Allow editing", "checkbox", False)]),
    Tool("pdf-to-pdfa", "PDF to PDF/A", SECURITY, "Archive format for long-term storage.",
         pages.pdfa, requires=("ghostscript",), fields=[
             select("part", "Version", "2", _1="PDF/A-1b", _2="PDF/A-2b", _3="PDF/A-3b")]),

    Tool("pdf-to-word", "PDF to Word", FROM_PDF, "Editable DOCX.",
         convert.pdf_to_word, fields=[page_field()]),
    Tool("pdf-to-powerpoint", "PDF to PowerPoint", FROM_PDF, "One slide per page.",
         convert.pdf_to_pptx, fields=[
             select("mode", "Slides", "editable", editable="Editable text",
                    image="Exact picture")]),
    Tool("pdf-to-excel", "PDF to Excel", FROM_PDF, "Tables to XLSX, TSV or Google Sheets.",
         convert.pdf_to_excel, fields=[
             page_field(),
             field("google", "Also send to Google Sheets", "checkbox", False),
             field("sheet_link", "Existing sheet link (optional)", "text", "",
                   help="Share that sheet with your service account first"),
             field("share_with", "Share a new sheet with (email)")]),
    Tool("pdf-to-jpg", "PDF to JPG", FROM_PDF, "Save pages as images.",
         convert.pdf_to_jpg, fields=[
             select("format", "Format", "jpg", jpg="JPG", png="PNG"),
             field("dpi", "DPI", "number", 150, min=36, max=600),
             field("quality", "JPG quality", "number", 88, min=10, max=100),
             page_field()]),
    Tool("pdf-to-markdown", "PDF to Markdown", FROM_PDF, "Clean text for notes and AI.",
         convert.pdf_to_markdown, fields=[page_field()]),

    Tool("word-to-pdf", "Word to PDF", TO_PDF, "DOC, DOCX, ODT or RTF.", convert.office_to_pdf,
         accept=(".docx", ".doc", ".odt", ".rtf"), multiple=True, requires=("libreoffice",)),
    Tool("powerpoint-to-pdf", "PowerPoint to PDF", TO_PDF, "PPT, PPTX or ODP.",
         convert.office_to_pdf, accept=(".pptx", ".ppt", ".odp"), multiple=True,
         requires=("libreoffice",)),
    Tool("excel-to-pdf", "Excel to PDF", TO_PDF, "XLS, XLSX, ODS or CSV.",
         convert.office_to_pdf, accept=(".xlsx", ".xls", ".ods", ".csv"), multiple=True,
         requires=("libreoffice",)),
    Tool("jpg-to-pdf", "JPG to PDF", TO_PDF, "Turn images into one PDF.", convert.jpg_to_pdf,
         accept=convert.IMAGE_TYPES, multiple=True, fields=[
             select("paper", "Page size", "fit", **PAPER)]),
    Tool("html-to-pdf", "HTML to PDF", TO_PDF, "Convert an HTML file or web page.",
         convert.html_to_pdf, accept=(".html", ".htm"), min_files=0, fields=[
             field("url", "Or a web address", "text", "", help="https://example.com")]),
    Tool("scan-to-pdf", "Scan to PDF", TO_PDF, "Straighten and clean camera photos.",
         convert.scan_to_pdf, accept=convert.IMAGE_TYPES, multiple=True, fields=[
             select("look", "Look", "color", color="Colour", gray="Greyscale",
                    bw="Black and white", original="Original"),
             select("paper", "Page size", "a4", **PAPER),
             field("ocr", "Clean document photo and run OCR", "checkbox", False),
             field("lang", "OCR languages", "text", "eng"),
             field("straighten", "Find and straighten the page", "checkbox", True)]),

    Tool("ocr", "OCR PDF", AI, "Make scans searchable.", convert.ocr,
         accept=(".pdf", *convert.IMAGE_TYPES), requires=("tesseract",), fields=[
             field("languages", "Languages", "text", "eng"),
             field("force", "Redo pages that already have text", "checkbox", False),
             field("ai_cleanup", "Also save AI-corrected text", "checkbox", False)]),
    Tool("ai-summarize", "AI Summarizer", AI, "Get the key points.",
         convert.ai_summarize, fields=[
             select("length", "Length", "medium", short="Short", medium="Medium", long="Long"),
             field("language", "Language", "text", "English"),
             page_field()]),
    Tool("ai-translate", "AI Translate PDF", AI, "Translate and keep the layout.",
         convert.ai_translate, fields=[
             field("language", "Translate into", "text", "Simplified Chinese"),
             page_field()]),
]


@router.post("")
def create_preview(file: UploadFile, request: Request) -> dict:
    """Store a PDF for the page editors. The scratch sweeper deletes it later."""
    preview_id, folder = request.app.state.queue.new_folder()
    item = FileRef(folder / "source.pdf", safe_filename(file.filename))
    try:
        size = 0
        with item.path.open("wb") as handle:
            while chunk := file.file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, "The upload is too large.")
                handle.write(chunk)
        with FITZ_LOCK, open_pdf(item) as doc:
            return {
                "id": preview_id,
                "pages": [[page.rect.width, page.rect.height] for page in doc],
                "fields": pages.list_fields(doc),
            }
    except ToolError as exc:
        shutil.rmtree(folder, ignore_errors=True)
        raise HTTPException(422, str(exc)) from exc
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise


@router.get("/{preview_id}/{page}.png")
def preview_page(preview_id: str, page: int, request: Request, width: int = 900) -> Response:
    path = request.app.state.queue.scratch / preview_id / "source.pdf"
    if not re.fullmatch(r"[0-9a-f]{32}", preview_id) or not path.is_file():
        raise HTTPException(404, "This preview has expired. Choose the file again.")
    with FITZ_LOCK, open_pdf(FileRef(path, "preview")) as doc:
        if not 1 <= page <= doc.page_count:
            raise HTTPException(404, "Page not found.")
        source = doc[page - 1]
        if source.rect.width <= 0 or source.rect.height <= 0:
            raise HTTPException(422, "Invalid PDF page dimensions.")
        scale = min(1600, max(60, width)) / source.rect.width
        scale = min(scale, 4000 / source.rect.height)
        image = source.get_pixmap(matrix=pages.fitz.Matrix(scale, scale)).tobytes("png")
    return Response(image, media_type="image/png", headers={"Cache-Control": "private, max-age=1800"})
