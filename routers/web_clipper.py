"""Read later. Export only escaped text, never the remote DOM or its assets."""

import asyncio
import io
import re
import uuid
import zipfile
from datetime import UTC, datetime
from html import escape
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from core import webpage
from core.doc_index import DocIndex
from core.paths import safe_filename

router = APIRouter(prefix="/api/clipper")


class Clip(BaseModel):
    url: str = Field(max_length=4096)
    format: Literal["markdown", "html", "pdf", "epub"] = "markdown"
    index_in_study: bool = False


def article(text):
    doc = webpage.parse(text)

    def first(path):
        return " ".join(str(next(iter(doc.xpath(path)), "")).split())[:300]

    title = (
        first('//meta[@property="og:title"]/@content')
        or first("//h1//text()")
        or first("//title/text()")
        or "Article"
    )
    author = first('//meta[@name="author"]/@content | //*[@rel="author"]//text()')
    date = first(
        '//meta[@property="article:published_time" or @name="date"]/@content | //time/@datetime'
    ) or first("//time/text()")
    bad = re.compile(
        r"(?:^|[\s_-])(ads?|advertisement|advert|promotion|popup|modal|newsletter|cookie|sidebar|social|share|navigation|comments|sponsored)(?:$|[\s_-])",
        re.IGNORECASE,
    )
    for node in list(doc.iterdescendants()):
        if (
            node.tag
            in {
                "script",
                "style",
                "nav",
                "aside",
                "form",
                "footer",
                "header",
                "iframe",
                "svg",
                "noscript",
                "dialog",
                "template",
                "button",
            }
            or node.get("hidden") is not None
            or node.get("role") in ("navigation", "dialog", "banner")
            or bad.search(node.get("id", "") + " " + node.get("class", ""))
        ):
            node.drop_tree()
    roots = doc.xpath("//article") or doc.xpath("//main") or [doc]
    root = max(roots, key=lambda x: len(x.text_content()))
    blocks = root.xpath(
        ".//p | .//h2 | .//h3 | .//li[not(.//p)] | .//pre | .//blockquote[not(.//p)]"
    )
    paragraphs = [" ".join(n.text_content().split()) for n in blocks or [root]]
    paragraphs = [p for p in paragraphs if p and p != title]
    if not paragraphs:
        raise HTTPException(422, "No readable article found.")
    return title, [x for x in (author, date) if x] + paragraphs


def pdf(markup):
    try:
        import pymupdf as fitz
    except ImportError as exc:
        raise HTTPException(422, "Install PyMuPDF to export PDF.") from exc
    from ._common import FITZ_LOCK

    with FITZ_LOCK:
        out = io.BytesIO()
        writer = fitz.DocumentWriter(out)
        try:
            story = fitz.Story(markup)
            rect = fitz.paper_rect("a4")
            for _ in range(300):
                more, _ = story.place(rect + (42, 42, -42, -42))
                story.draw(writer.begin_page(rect))
                writer.end_page()
                if not more:
                    break
            else:
                raise HTTPException(413, "Article exceeds 300 pages.")
        finally:
            writer.close()
        return out.getvalue()


def epub(title, markup):
    out = io.BytesIO()
    modified = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr(
            "META-INF/container.xml",
            '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
        )
        z.writestr(
            "book.opf",
            f"""<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">
        <metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="uid">urn:uuid:{uuid.uuid4()}</dc:identifier><dc:title>{title}</dc:title><dc:language>und</dc:language><meta property="dcterms:modified">{modified}</meta></metadata>
        <manifest><item id="main" href="article.xhtml" media-type="application/xhtml+xml"/><item id="nav" href="nav.xhtml" properties="nav" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="main"/></spine></package>""",
        )
        z.writestr("article.xhtml", markup)
        z.writestr(
            "nav.xhtml",
            f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><title>Contents</title></head><body><nav epub:type="toc"><ol><li><a href="article.xhtml">{title}</a></li></ol></nav></body></html>',
        )
    return out.getvalue()


def export(store, body, text):
    title, paragraphs = article(text)
    plain = "\n\n".join([title] + paragraphs)
    heading = escape(title)
    markup = (
        f'<html xmlns="http://www.w3.org/1999/xhtml"><head><meta charset="utf-8"/><title>{heading}</title></head><body><h1>{heading}</h1>'
        + "".join(f"<p>{escape(p)}</p>" for p in paragraphs)
        + "</body></html>"
    )
    if body.format == "pdf":
        data, mime, ext = pdf(markup), "application/pdf", "pdf"
    elif body.format == "epub":
        data, mime, ext = epub(heading, markup), "application/epub+zip", "epub"
    elif body.format == "html":
        data, mime, ext = markup.encode(), "text/html", "html"
    else:
        data, mime, ext = (
            (
                "# " + re.sub(r"([\\\[\]*_\x60])", r"\\\1", escape(plain, quote=False))
            ).encode(),
            "text/markdown",
            "md",
        )
    headers = {"Content-Disposition": f'attachment; filename="article.{ext}"'}
    if body.index_in_study:
        headers["X-Document-Id"] = DocIndex(store).add(
            safe_filename(title[:90] + ".txt"), plain.encode()
        )["doc_id"]
    return Response(data, media_type=mime, headers=headers)


@router.post("/clip")
async def clip(request: Request, body: Clip):
    async with request.app.state.queue.light_slot:
        _, text = await webpage.fetch(body.url)
        return await asyncio.to_thread(export, request.app.state.settings, body, text)
