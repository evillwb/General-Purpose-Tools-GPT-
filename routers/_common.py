"""Helpers shared by the PDF tools. Leading underscore: not loaded as a plugin."""
from __future__ import annotations

import base64
import os
import binascii
import io
import re
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pymupdf as fitz
from PIL import Image

from core.queue import FileRef, JobContext, ToolError

# MuPDF is not thread-safe, so jobs and previews take turns.
FITZ_LOCK = threading.Lock()
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_PIXELS = int(os.getenv("GPT_HUB_IMAGE_PIXELS","100000000"))


async def work(ctx: JobContext, func: Callable, *args: Any) -> Any:
    """Run blocking PDF work in a thread while holding the MuPDF lock."""

    def locked() -> Any:
        with FITZ_LOCK:
            return func(*args)

    return await ctx.thread(locked)


def open_pdf(item: FileRef, password: str = "") -> fitz.Document:
    try:
        doc = fitz.open(str(item.path), filetype="pdf")
    except Exception as exc:
        raise ToolError(f"{item.name} is not a readable PDF. Try Repair PDF.") from exc
    if doc.needs_pass and not doc.authenticate(password):
        doc.close()
        raise ToolError(
            f"The password for {item.name} is wrong."
            if password
            else f"{item.name} is password protected. Use Unlock PDF first."
        )
    if doc.page_count == 0:
        doc.close()
        raise ToolError(f"{item.name} has no pages.")
    return doc


def save_pdf(doc: fitz.Document, path: Path, **options: Any) -> None:
    doc.save(str(path), **{"garbage": 3, "deflate": True, **options})


def out_name(item: FileRef, ending: str) -> str:
    return Path(item.name).stem[:90] + ending


def number(params: dict, key: str, default: float, low: float, high: float) -> float:
    raw = params.get(key, default)
    if raw is None or raw == "":
        raw = default
    try:
        value = float(raw)
    except (TypeError, ValueError) as exc:
        raise ToolError(f"'{key}' must be a number.") from exc
    if not low <= value <= high:
        raise ToolError(f"'{key}' must be between {low:g} and {high:g}.")
    return value


def integer(params: dict, key: str, default: int, low: int, high: int) -> int:
    return int(number(params, key, default, low, high))


def choice(params: dict, key: str, default: str, allowed: tuple[str, ...]) -> str:
    value = str(params.get(key) or default)
    if value not in allowed:
        raise ToolError(f"'{key}' must be one of: {', '.join(allowed)}.")
    return value


def flag(params: dict, key: str, default: bool = False) -> bool:
    value = params.get(key, default)
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def color(value: Any, default: str = "#000000") -> tuple[float, float, float]:
    text = str(value or default)
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", text):
        raise ToolError("Colours must look like #1a2b3c.")
    return tuple(int(text[i : i + 2], 16) / 255 for i in (1, 3, 5))


def parse_groups(spec: Any, count: int) -> list[list[int]]:
    """Turn '1-3, 5, 8-last' into zero-based page lists, one per comma group."""
    text = str(spec or "all").strip().lower() or "all"
    if text == "all":
        return [list(range(count))]
    groups = []
    for token in re.split(r"[,;\s]+", re.sub(r"\s*-\s*", "-", text)):
        if not token:
            continue
        match = re.fullmatch(r"(\d+|last)?(-)?(\d+|last)?", token)
        if not match or not (match[1] or match[3]):
            raise ToolError(f"'{token}' is not a valid page or range.")
        first = count if match[1] == "last" else int(match[1] or 1)
        if not match[2]:
            final = first
        else:
            final = count if match[3] in (None, "last") else int(match[3])
        if not (1 <= first <= count and 1 <= final <= count):
            raise ToolError(f"'{token}' is outside this PDF, which has {count} page(s).")
        step = 1 if final >= first else -1
        groups.append([n - 1 for n in range(first, final + step, step)])
    if not groups:
        raise ToolError("Choose at least one page.")
    return groups


def parse_pages(spec: Any, count: int) -> list[int]:
    return [page for group in parse_groups(spec, count) for page in group]


def unique_pages(spec: Any, count: int) -> list[int]:
    return sorted(set(parse_pages(spec, count)))


def upright(page: fitz.Page) -> None:
    """Make page coordinates match what the reader sees."""
    if page.rotation:
        page.remove_rotation()
    page.wrap_contents()


def font_for(text: str) -> fitz.Font:
    return fitz.Font("helv" if all(ord(ch) < 256 for ch in text) else "cjk")


def put_text(
    page: fitz.Page,
    x: float,
    y: float,
    text: str,
    size: float,
    rgb: tuple[float, float, float],
    opacity: float = 1.0,
    morph: tuple | None = None,
) -> None:
    writer = fitz.TextWriter(page.rect)
    writer.append(fitz.Point(x, y), text, font=font_for(text), fontsize=size)
    writer.write_text(page, color=rgb, opacity=opacity, morph=morph)


def decode_image(value: Any) -> Image.Image:
    """Read a data: URL sent by the browser."""
    match = re.fullmatch(
        r"data:image/(?:png|jpeg|webp);base64,([A-Za-z0-9+/=\s]+)", str(value or "")
    )
    if not match:
        raise ToolError("The image must be a PNG, JPEG or WebP.")
    if len(match[1]) > MAX_IMAGE_BYTES * 4 // 3:
        raise ToolError("The image is too large.")
    try:
        image = Image.open(io.BytesIO(base64.b64decode(match[1])))
        if image.width * image.height > MAX_PIXELS: raise ToolError("Image exceeds the server pixel limit.")
        return image.convert("RGBA")
    except (binascii.Error, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ToolError("The image could not be read.") from exc


def png_bytes(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def render(page: fitz.Page, dpi: float, alpha: bool = False) -> fitz.Pixmap:
    """Render a page, lowering the resolution if the image would be enormous."""
    scale = dpi / 72
    pixels = page.rect.width * page.rect.height * scale * scale
    if pixels > MAX_PIXELS:
        scale *= (MAX_PIXELS / pixels) ** 0.5
    return page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=alpha)


def to_pil(pix: fitz.Pixmap) -> Image.Image:
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
