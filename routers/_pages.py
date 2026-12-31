"""Tools that work on existing PDF pages."""
from __future__ import annotations

import difflib
import io
import re
import secrets
from pathlib import Path
from typing import Any

try:
    import pymupdf as fitz
except ImportError:
    fitz = None
from PIL import Image, ImageChops, ImageCms, ImageFilter
from pypdf import PdfReader, PdfWriter

from core.queue import FileRef, JobContext, ToolError

from ._common import (
    choice,
    color,
    decode_image,
    flag,
    font_for,
    integer,
    number,
    open_pdf,
    out_name,
    parse_groups,
    parse_pages,
    png_bytes,
    put_text,
    render,
    save_pdf,
    to_pil,
    unique_pages,
    upright,
    work,
)

POSITIONS = (
    "bottom-center", "bottom-right", "bottom-left", "top-center", "top-right", "top-left",
)


async def merge(ctx: JobContext, files: list[FileRef], params: dict[str, Any]) -> None:
    out = ctx.output(out_name(files[0], "-merged.pdf"))

    def job() -> None:
        toc: list[list] = []
        with fitz.open() as merged:
            for index, item in enumerate(files):
                ctx.progress(90 * index / len(files), f"Adding {item.name}")
                with open_pdf(item) as doc:
                    start = merged.page_count
                    toc.append([1, Path(item.name).stem, start + 1])
                    for level, title, page in doc.get_toc():
                        toc.append([level + 1, title, start + max(1, page)])
                    merged.insert_pdf(doc)
            if flag(params, "bookmarks", True):
                merged.set_toc(toc)
            save_pdf(merged, out)

    await work(ctx, job)


async def split(ctx: JobContext, files: list[FileRef], params: dict[str, Any]) -> None:
    item = files[0]
    mode = choice(params, "mode", "ranges", ("ranges", "every", "extract"))

    def job() -> None:
        with open_pdf(item) as doc:
            count = doc.page_count
            if mode == "every":
                size = integer(params, "every", 1, 1, 10000)
                groups = [
                    list(range(n, min(n + size, count))) for n in range(0, count, size)
                ]
            elif mode == "extract":
                groups = [parse_pages(params.get("pages"), count)]
            else:
                groups = parse_groups(params.get("pages"), count)
            for index, group in enumerate(groups):
                ctx.progress(95 * index / len(groups), f"Writing part {index + 1}")
                first, last = group[0] + 1, group[-1] + 1
                label = f"p{first}" if len(group) == 1 else f"p{first}-{last}"
                with fitz.open() as part:
                    for page in group:
                        part.insert_pdf(doc, from_page=page, to_page=page, final=0)
                    save_pdf(part, ctx.output(out_name(item, f"-{label}.pdf")))

    await work(ctx, job)


async def compress(ctx: JobContext, files: list[FileRef], params: dict[str, Any]) -> None:
    item = files[0]
    level = choice(params, "level", "ebook", ("screen", "ebook", "printer"))
    out = ctx.output(out_name(item, "-compressed.pdf"))
    await work(ctx, lambda: open_pdf(item).close())
    ctx.progress(10, "Compressing")
    cap = choice(
        {**params, "target_mb": str(params.get("target_mb", "off"))},
        "target_mb",
        "off",
        ("off", "2", "5"),
    )
    if cap != "off":
        target = int(cap) * 1000000

        def fit():
            if item.path.stat().st_size < target:
                import shutil

                shutil.copyfile(item.path, out)
                return
            for step, (dpi, quality) in enumerate(
                ((180, 76), (144, 60), (110, 50), (90, 40), (72, 32), (54, 25))
            ):
                ctx.progress(12 + step * 14, f"Trying {dpi} DPI")
                with open_pdf(item) as doc:
                    doc.rewrite_images(
                        dpi_threshold=dpi + 1, dpi_target=dpi, quality=quality
                    )
                    save_pdf(doc, out, garbage=4, use_objstms=1)
                if out.stat().st_size < target:
                    return
            raise ToolError(
                "Cannot meet the portal limit while preserving text. Split the PDF or choose a larger limit."
            )

        await work(ctx, fit)
    elif ctx.tools.get("ghostscript"):
        await ctx.run([
            ctx.require("ghostscript"), "-dSAFER", "-dBATCH", "-dNOPAUSE", "-dQUIET",
            "-sDEVICE=pdfwrite", f"-dPDFSETTINGS=/{level}",
            f"-sOutputFile={out}", item.path,
        ])
    else:
        dpi, quality = {"screen": (72, 45), "ebook": (150, 65), "printer": (300, 80)}[level]

        def job() -> None:
            with open_pdf(item) as doc:
                doc.rewrite_images(dpi_threshold=dpi + 10, dpi_target=dpi, quality=quality)
                save_pdf(doc, out, garbage=4, use_objstms=1)

        await work(ctx, job)
    before, after = item.path.stat().st_size, out.stat().st_size
    if after >= before:
        out.write_bytes(item.path.read_bytes())
        after = before
        ctx.data["text"] = "This PDF was already compact, so it was left unchanged."
    else:
        ctx.data["text"] = f"{100 * (before - after) / before:.0f}% smaller."
    ctx.data["before"], ctx.data["after"] = before, after


async def organize(ctx: JobContext, files: list[FileRef], params: dict[str, Any]) -> None:
    item = files[0]
    out = ctx.output(out_name(item, "-organized.pdf"))

    def job() -> None:
        with open_pdf(item) as doc:
            text = re.sub(r"\s*-\s*", "-", str(params.get("order") or "all"))
            plan: list[int | None] = []
            for token in re.split(r"[,;\s]+", text.strip().lower()):
                if token == "blank":
                    plan.append(None)
                elif token:
                    plan.extend(parse_pages(token, doc.page_count))
            kept = [page for page in plan if page is not None]
            if not kept:
                raise ToolError("Keep at least one page.")
            doc.select(kept)
            for index, page in enumerate(plan):
                if page is None:
                    size = doc[max(0, index - 1)].rect
                    at = index if index < doc.page_count else -1
                    doc.new_page(at, width=size.width, height=size.height)
            save_pdf(doc, out)

    await work(ctx, job)


async def rotate(ctx: JobContext, files: list[FileRef], params: dict[str, Any]) -> None:
    item = files[0]
    angle = int(choice(params, "angle", "90", ("90", "180", "270")))
    out = ctx.output(out_name(item, "-rotated.pdf"))

    def job() -> None:
        with open_pdf(item) as doc:
            for index in unique_pages(params.get("pages"), doc.page_count):
                page = doc[index]
                page.set_rotation((page.rotation + angle) % 360)
            save_pdf(doc, out)

    await work(ctx, job)


def read_box(box: Any) -> tuple[float, float, float, float]:
    """Validate a box given as fractions of the visible page."""
    if not isinstance(box, dict):
        raise ToolError("A page area is not valid.")
    x, y = number(box, "x", 0, -1, 1), number(box, "y", 0, -1, 1)
    w, h = number(box, "w", 0, 0, 2), number(box, "h", 0, 0, 2)
    x0, y0, x1, y1 = max(0, x), max(0, y), min(1, x + w), min(1, y + h)
    if x1 - x0 < 0.001 or y1 - y0 < 0.001:
        raise ToolError("The selected area is too small.")
    return x0, y0, x1, y1


def scaled(page: fitz.Page, box: tuple[float, float, float, float]) -> fitz.Rect:
    width, height = page.rect.width, page.rect.height
    return fitz.Rect(box[0] * width, box[1] * height, box[2] * width, box[3] * height)


async def crop(ctx: JobContext, files: list[FileRef], params: dict[str, Any]) -> None:
    item = files[0]
    drawn = params.get("boxes") or []
    if drawn:
        box = read_box(drawn[0])
    else:
        left, right = (number(params, k, 0, 0, 90) / 100 for k in ("left", "right"))
        top, bottom = (number(params, k, 0, 0, 90) / 100 for k in ("top", "bottom"))
        if left + right >= 0.95 or top + bottom >= 0.95:
            raise ToolError("These margins would remove the whole page.")
        box = (left, top, 1 - right, 1 - bottom)
    out = ctx.output(out_name(item, "-cropped.pdf"))

    def job() -> None:
        with open_pdf(item) as doc:
            for index in unique_pages(params.get("pages"), doc.page_count):
                page = doc[index]
                area = scaled(page, box) * page.derotation_matrix
                area.normalize()
                shift = page.cropbox_position
                area = fitz.Rect(
                    area.x0 + shift.x, area.y0 + shift.y,
                    area.x1 + shift.x, area.y1 + shift.y,
                )
                page.set_cropbox(area & page.cropbox)
            save_pdf(doc, out)

    await work(ctx, job)


async def page_numbers(
    ctx: JobContext, files: list[FileRef], params: dict[str, Any]
) -> None:
    item = files[0]
    position = choice(params, "position", "bottom-center", POSITIONS)
    pattern = str(params.get("format") or "{n}")[:100]
    start = integer(params, "start", 1, 0, 1_000_000)
    size = number(params, "size", 11, 4, 72)
    margin = number(params, "margin", 28, 0, 300)
    rgb = color(params.get("color"))
    out = ctx.output(out_name(item, "-numbered.pdf"))

    def job() -> None:
        with open_pdf(item) as doc:
            pages = unique_pages(params.get("pages"), doc.page_count)
            final = start + len(pages) - 1
            for offset, index in enumerate(pages):
                page = doc[index]
                upright(page)
                text = pattern.replace("{n}", str(start + offset))
                text = text.replace("{total}", str(final))
                width = font_for(text).text_length(text, size)
                vertical, horizontal = position.split("-")
                x = {
                    "left": margin,
                    "center": (page.rect.width - width) / 2,
                    "right": page.rect.width - margin - width,
                }[horizontal]
                y = margin + size if vertical == "top" else page.rect.height - margin
                put_text(page, x, y, text, size, rgb)
            save_pdf(doc, out)

    await work(ctx, job)


async def watermark(ctx: JobContext, files: list[FileRef], params: dict[str, Any]) -> None:
    item = files[0]
    text = str(params.get("text") or "").strip()[:200]
    picture = decode_image(params["image"]) if params.get("image") else None
    if not text and picture is None:
        raise ToolError("Enter watermark text or choose an image.")
    opacity = number(params, "opacity", 25, 1, 100) / 100
    angle = number(params, "angle", 45, -180, 180)
    size = number(params, "size", 0, 0, 400)
    tile = flag(params, "tile")
    rgb = color(params.get("color"), "#808080")
    if picture is not None:
        picture.putalpha(picture.getchannel("A").point(lambda a: int(a * opacity)))
        picture = picture.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)
    stamp = png_bytes(picture) if picture is not None else b""
    out = ctx.output(out_name(item, "-watermarked.pdf"))

    def job() -> None:
        with open_pdf(item) as doc:
            pages = unique_pages(params.get("pages"), doc.page_count)
            image_ref = 0
            for done, index in enumerate(pages):
                ctx.progress(90 * done / len(pages))
                page = doc[index]
                upright(page)
                width, height = page.rect.width, page.rect.height
                if tile:
                    spots = [
                        (width * (col + 0.5) / 3, height * (row + 0.5) / 4)
                        for row in range(4)
                        for col in range(3)
                    ]
                else:
                    spots = [(width / 2, height / 2)]
                room = min(width, height) * (0.28 if tile else 0.7)
                for x, y in spots:
                    if picture is not None:
                        half = room / 2
                        area = fitz.Rect(x - half, y - half, x + half, y + half)
                        if image_ref:
                            page.insert_image(area, xref=image_ref)
                        else:
                            image_ref = page.insert_image(area, stream=stamp)
                    else:
                        unit = font_for(text).text_length(text, 1)
                        points = size or min(room / max(unit, 0.1), 200)
                        left, base = x - unit * points / 2, y + points * 0.35
                        put_text(
                            page, left, base, text, points, rgb, opacity,
                            (fitz.Point(x, y), fitz.Matrix(angle)),
                        )
            save_pdf(doc, out)

    await work(ctx, job)


def draw_item(page: fitz.Page, item: dict[str, Any]) -> None:
    """Draw one canvas item. Positions are fractions of the visible page."""
    kind = choice(item, "type", "", ("text", "ink", "rect", "image"))
    width, height = page.rect.width, page.rect.height
    if kind == "text":
        size = number(item, "size", 14, 2, 400)
        x = number(item, "x", 0, -1, 2) * width
        y = number(item, "y", 0, -1, 2) * height
        lines = str(item.get("text") or "")[:5000].splitlines()
        for row, line in enumerate(lines):
            if line.strip():
                put_text(page, x, y + size * (1 + 1.2 * row), line, size, color(item.get("color")))
    elif kind == "ink":
        points = item.get("points")
        if not isinstance(points, list) or not 2 <= len(points) <= 20000:
            raise ToolError("A drawn line is not valid.")
        try:
            path = [fitz.Point(float(p[0]) * width, float(p[1]) * height) for p in points]
        except (TypeError, ValueError, IndexError) as exc:
            raise ToolError("A drawn line is not valid.") from exc
        shape = page.new_shape()
        shape.draw_polyline(path)
        shape.finish(
            color=color(item.get("color")),
            width=number(item, "width", 2, 0.1, 100),
            lineCap=1,
            lineJoin=1,
            closePath=False,
        )
        shape.commit()
    elif kind == "rect":
        shape = page.new_shape()
        shape.draw_rect(scaled(page, read_box(item)))
        shape.finish(
            color=None,
            fill=color(item.get("color"), "#ffff00"),
            fill_opacity=number(item, "opacity", 1, 0, 1),
        )
        shape.commit()
    else:
        picture = png_bytes(decode_image(item.get("image")))
        page.insert_image(scaled(page, read_box(item)), stream=picture)


async def bake_items(
    ctx: JobContext, item: FileRef, items: Any, ending: str
) -> None:
    if not isinstance(items, list) or not items:
        raise ToolError("Place at least one item on the page first.")
    out = ctx.output(out_name(item, ending))

    def job() -> None:
        with open_pdf(item) as doc:
            ready: set[int] = set()
            for entry in items:
                if not isinstance(entry, dict):
                    raise ToolError("An item on the page is not valid.")
                index = integer(entry, "page", 1, 1, doc.page_count) - 1
                page = doc[index]
                if index not in ready:
                    upright(page)
                    ready.add(index)
                draw_item(page, entry)
            save_pdf(doc, out)

    await work(ctx, job)


async def sign(ctx: JobContext, files: list[FileRef], params: dict[str, Any]) -> None:
    items = params.get("items")
    if not isinstance(items, list) or not any(
        isinstance(entry, dict) and entry.get("type") == "image" for entry in items
    ):
        raise ToolError("Draw a signature and place it on the page first.")
    await bake_items(ctx, files[0], items, "-signed.pdf")


async def edit(ctx: JobContext, files: list[FileRef], params: dict[str, Any]) -> None:
    await bake_items(ctx, files[0], params.get("items"), "-edited.pdf")


def list_fields(doc: fitz.Document) -> list[dict[str, Any]]:
    fields: dict[str, dict[str, Any]] = {}
    for page in doc:
        for widget in page.widgets():
            name = widget.field_name or ""
            kind = widget.field_type_string
            if kind in {"Button", "Signature", "Unknown"} or not name:
                continue
            entry = fields.setdefault(name, {
                "name": name,
                "label": widget.field_label or name,
                "type": kind,
                "value": "",
                "options": [],
                "page": page.number + 1,
            })
            if kind == "RadioButton":
                state = str(widget.on_state())
                entry["options"].append(state)
                if str(widget.field_value) == state:
                    entry["value"] = state
            elif kind == "CheckBox":
                entry["value"] = str(widget.field_value) not in {"Off", "False", "None", ""}
            else:
                entry["value"] = widget.field_value or ""
                entry["options"] = [
                    c[0] if isinstance(c, (list, tuple)) else c
                    for c in widget.choice_values or []
                ]
    return list(fields.values())


async def forms(ctx: JobContext, files: list[FileRef], params: dict[str, Any]) -> None:
    item = files[0]
    values = params.get("values") or {}
    if not isinstance(values, dict):
        raise ToolError("The form values are not valid.")
    flatten = flag(params, "flatten")
    out = ctx.output(out_name(item, "-filled.pdf"))

    def job() -> list[dict[str, Any]]:
        with open_pdf(item) as doc:
            known = {field["name"] for field in list_fields(doc)}
            if not known:
                raise ToolError("This PDF has no fillable form fields.")
            unknown = set(values) - known
            if unknown:
                raise ToolError(f"Unknown form fields: {', '.join(sorted(unknown)[:5])}")
            for page in doc:
                for widget in page.widgets():
                    if widget.field_name not in values:
                        continue
                    value = values[widget.field_name]
                    kind = widget.field_type_string
                    if kind == "CheckBox":
                        widget.field_value = flag({"v": value}, "v")
                    elif kind == "RadioButton":
                        if str(widget.on_state()) != str(value):
                            continue
                        widget.field_value = True
                    else:
                        widget.field_value = str(value)
                    widget.update()
            fields = list_fields(doc)
            if flatten:
                doc.bake(annots=False, widgets=True)
            save_pdf(doc, out)
            return fields

    ctx.data["fields"] = await work(ctx, job)


async def redact(ctx: JobContext, files: list[FileRef], params: dict[str, Any]) -> None:
    item = files[0]
    if not fitz:
        raise ToolError("Install PyMuPDF for permanent redaction.")
    raw = params.get("redact_terms", params.get("terms") or "")
    if isinstance(raw, str):
        raw = raw.splitlines()
    if not isinstance(raw, list) or not all(isinstance(t, str) for t in raw):
        raise ToolError("Invalid redaction terms.")
    terms = [t.strip() for t in raw if t.strip()]
    boxes = params.get("boxes") or []
    if not isinstance(boxes, list) or not (terms or boxes):
        raise ToolError("Enter text to redact or draw a box on the page.")
    fill = color(params.get("color"))
    out = ctx.output(out_name(item, "-redacted.pdf"))

    def job() -> int:
        with open_pdf(item) as doc:
            # Form values and comments become page content so they are removed too.
            doc.bake(annots=True, widgets=True)
            chosen = set(unique_pages(params.get("pages"), doc.page_count))
            by_page: dict[int, list[tuple]] = {}
            for box in boxes:
                area = read_box(box)
                index = integer(box, "page", 1, 1, doc.page_count) - 1
                by_page.setdefault(index, []).append(area)
            total = 0
            for page in doc:
                upright(page)
                marks = 0
                for area in by_page.get(page.number, []):
                    page.add_redact_annot(scaled(page, area), fill=fill)
                    marks += 1
                if page.number in chosen:
                    for term in terms:
                        for quad in page.search_for(term, quads=True):
                            page.add_redact_annot(quad, fill=fill)
                            marks += 1
                if marks:
                    page.apply_redactions(
                        images=fitz.PDF_REDACT_IMAGE_PIXELS,
                        graphics=fitz.PDF_REDACT_LINE_ART_REMOVE_IF_TOUCHED,
                    )
                total += marks
            if not total:
                raise ToolError("None of that text was found. A scan needs OCR first.")
            toc = doc.get_toc()
            lowered = [term.lower() for term in terms]
            for entry in toc:
                if any(term in entry[1].lower() for term in lowered):
                    entry[1] = "[redacted]"
            if toc:
                doc.set_toc(toc)
            doc.set_metadata({})
            doc.del_xml_metadata()
            for name in doc.embfile_names():
                doc.embfile_del(name)
            save_pdf(doc, out, garbage=4)
        with fitz.open(str(out)) as check:
            for index in chosen:
                if any(check[index].search_for(term) for term in terms):
                    raise ToolError("Some text could not be removed, so no file was kept.")
        return total

    count = await work(ctx, job)
    ctx.data["text"] = f"{count} area(s) permanently removed."


async def compare(ctx: JobContext, files: list[FileRef], params: dict[str, Any]) -> None:
    if len(files) != 2:
        raise ToolError("Compare PDF needs exactly two files.")
    dpi = integer(params, "dpi", 100, 50, 200)
    visual = ctx.output("comparison.pdf") if fitz else None
    textual = ctx.output("text-changes.txt")

    def job() -> dict[str, Any]:
        from contextlib import ExitStack

        changed: list[int] = []
        diff = []
        revisions = []
        with ExitStack() as stack:
            if fitz:
                old, new = [stack.enter_context(open_pdf(f)) for f in files]
                report = stack.enter_context(fitz.open())
            else:
                try:
                    old, new = [
                        PdfReader(stack.enter_context(f.path.open("rb"))).pages
                        for f in files
                    ]
                except Exception as exc:
                    raise ToolError("Cannot read these PDF revisions.") from exc
            count = max(len(old), len(new))
            for index in range(count):

                def lines(doc):
                    if index >= len(doc):
                        return []
                    page = doc[index]
                    return (
                        page.get_text() if fitz else page.extract_text()
                    ).splitlines()

                changes = list(
                    difflib.unified_diff(
                        lines(old), lines(new), "old_pdf", "new_pdf", lineterm="", n=1
                    )
                )
                if changes:
                    diff.extend([f"## Page {index + 1}", "~~~diff", *changes, "~~~"])
                    revisions.append(
                        dict(
                            page=index + 1,
                            added=[x[1:] for x in changes[2:] if x.startswith("+")],
                            removed=[x[1:] for x in changes[2:] if x.startswith("-")],
                        )
                    )
                if not fitz:
                    if changes:
                        changed.append(index + 1)
                    continue
                ctx.progress(95 * index / count, f"Comparing page {index + 1} of {count}")
                sides = [
                    to_pil(render(doc[index], dpi)) if index < doc.page_count else None
                    for doc in (old, new)
                ]
                width = max(s.width for s in sides if s)
                height = max(s.height for s in sides if s)
                full = []
                for side in sides:
                    canvas = Image.new("RGB", (width, height), "white")
                    if side:
                        canvas.paste(side, (0, 0))
                    full.append(canvas)
                delta = ImageChops.difference(full[0], full[1]).convert("L")
                mask = delta.point(lambda v: 130 if v > 40 else 0)
                if mask.getbbox() or None in sides:
                    changed.append(index + 1)
                mask = mask.filter(ImageFilter.MaxFilter(5))
                full[1].paste(Image.new("RGB", (width, height), "#ff2040"), (0, 0), mask)
                sheet = Image.new("RGB", (width * 2 + 20, height), "#444444")
                sheet.paste(full[0], (0, 0))
                sheet.paste(full[1], (width + 20, 0))
                buffer = io.BytesIO()
                sheet.save(buffer, "JPEG", quality=82)
                page = report.new_page(
                    width=sheet.width * 72 / dpi, height=sheet.height * 72 / dpi
                )
                page.insert_image(page.rect, stream=buffer.getvalue())
            if fitz:
                save_pdf(report, visual)
        textual.write_text("\n".join(diff) or "No text changes.", encoding="utf-8")
        return {
            "changed_pages": changed,
            "revisions": revisions,
            "added": sum(len(r["added"]) for r in revisions),
            "removed": sum(len(r["removed"]) for r in revisions),
        }

    result = await work(ctx, job)
    ctx.data.update(result)
    pages = ", ".join(map(str, result["changed_pages"])) or "none"
    ctx.data["text"] = (
        f"Pages that look different: {pages}. "
        if fitz
        else f"Text-only comparison. Changed pages: {pages}. "
    ) + f"Text lines added: {result['added']}, removed: {result['removed']}."


def page_total(path: Path) -> int:
    try:
        with fitz.open(str(path), filetype="pdf") as doc:
            return 0 if doc.needs_pass else doc.page_count
    except Exception:
        return 0


async def repair(ctx: JobContext, files: list[FileRef], params: dict[str, Any]) -> None:
    item = files[0]
    out = ctx.output(out_name(item, "-repaired.pdf"))

    def with_mupdf() -> None:
        with fitz.open(str(item.path), filetype="pdf") as doc:
            if doc.needs_pass:
                raise ToolError("This PDF is password protected. Use Unlock PDF first.")
            save_pdf(doc, out, garbage=4, clean=True)

    def with_pypdf() -> None:
        writer = PdfWriter()
        for page in PdfReader(str(item.path), strict=False).pages:
            writer.add_page(page)
        with out.open("wb") as handle:
            writer.write(handle)

    async def with_qpdf() -> None:
        await ctx.run([ctx.require("qpdf"), item.path, out], ok=(0, 3))

    async def with_ghostscript() -> None:
        await ctx.run([
            ctx.require("ghostscript"), "-dSAFER", "-dBATCH", "-dNOPAUSE", "-dQUIET",
            "-sDEVICE=pdfwrite", f"-sOutputFile={out}", item.path,
        ])

    attempts = [
        ("MuPDF", lambda: work(ctx, with_mupdf)),
        ("qpdf", with_qpdf),
        ("Ghostscript", with_ghostscript),
        ("pypdf", lambda: work(ctx, with_pypdf)),
    ]
    for index, (name, attempt) in enumerate(attempts):
        ctx.progress(20 * index, f"Trying {name}")
        out.unlink(missing_ok=True)
        try:
            await attempt()
        except Exception as exc:
            if isinstance(exc, ToolError) and "password" in str(exc):
                raise
            continue
        pages = await work(ctx, page_total, out) if out.is_file() else 0
        if pages:
            ctx.data["text"] = f"Recovered {pages} page(s) with {name}."
            return
    raise ToolError("This file is too damaged to recover any pages.")


PDFA_DEF = """%!
[/_objdef {icc_PDFA} /type /stream /OBJ pdfmark
[{icc_PDFA} <</N 3>> /PUT pdfmark
[{icc_PDFA} (@ICC@) (r) file /PUT pdfmark
[/_objdef {OutputIntent_PDFA} /type /dict /OBJ pdfmark
[{OutputIntent_PDFA} <<
  /Type /OutputIntent /S /GTS_PDFA1 /DestOutputProfile {icc_PDFA}
  /OutputConditionIdentifier (sRGB)
>> /PUT pdfmark
[{Catalog} <</OutputIntents [ {OutputIntent_PDFA} ]>> /PUT pdfmark
"""


async def pdfa(ctx: JobContext, files: list[FileRef], params: dict[str, Any]) -> None:
    item = files[0]
    part = choice(params, "part", "2", ("1", "2", "3"))
    ghostscript = ctx.require("ghostscript")
    await work(ctx, lambda: open_pdf(item).close())
    out = ctx.output(out_name(item, "-pdfa.pdf"))
    icc, definition = ctx.temp(".icc"), ctx.temp(".ps")
    icc.write_bytes(ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
    # Programs run inside the job folder, so the bare file name is enough.
    definition.write_text(PDFA_DEF.replace("@ICC@", icc.name), encoding="ascii")
    ctx.progress(15, "Converting to PDF/A")
    await ctx.run([
        ghostscript, "-dSAFER", "-dBATCH", "-dNOPAUSE", "-dQUIET",
        f"--permit-file-read={icc.name}", f"-dPDFA={part}",
        "-dPDFACompatibilityPolicy=1", "-sColorConversionStrategy=RGB",
        "-sDEVICE=pdfwrite", f"-sOutputFile={out}", definition.name, item.path,
    ])

    def labelled() -> bool:
        with fitz.open(str(out)) as doc:
            return "pdfaid" in doc.get_xml_metadata()

    if not await work(ctx, labelled):
        raise ToolError("Ghostscript could not make this file PDF/A compliant.")
    ctx.data["text"] = f"Saved as PDF/A-{part}b. For legal archives, confirm with veraPDF."


async def unlock(ctx: JobContext, files: list[FileRef], params: dict[str, Any]) -> None:
    item = files[0]
    out = ctx.output(out_name(item, "-unlocked.pdf"))

    def job() -> None:
        with open_pdf(item, str(params.get("password") or "")) as doc:
            save_pdf(doc, out, encryption=fitz.PDF_ENCRYPT_NONE)

    await work(ctx, job)


async def protect(ctx: JobContext, files: list[FileRef], params: dict[str, Any]) -> None:
    item = files[0]
    password = str(params.get("password") or "")
    if not password:
        raise ToolError("Enter a password.")
    if len(password.encode("utf-8")) > 40:
        raise ToolError("The password can be at most 40 bytes long.")
    allowed = fitz.PDF_PERM_ACCESSIBILITY
    if flag(params, "allow_print", True):
        allowed |= fitz.PDF_PERM_PRINT | fitz.PDF_PERM_PRINT_HQ
    if flag(params, "allow_copy"):
        allowed |= fitz.PDF_PERM_COPY
    if flag(params, "allow_edit"):
        allowed |= (
            fitz.PDF_PERM_MODIFY | fitz.PDF_PERM_ANNOTATE
            | fitz.PDF_PERM_FORM | fitz.PDF_PERM_ASSEMBLE
        )
    out = ctx.output(out_name(item, "-protected.pdf"))

    def job() -> None:
        with open_pdf(item) as doc:
            save_pdf(
                doc, out,
                encryption=fitz.PDF_ENCRYPT_AES_256,
                user_pw=password,
                owner_pw=secrets.token_urlsafe(24),
                permissions=allowed,
            )

    await work(ctx, job)
