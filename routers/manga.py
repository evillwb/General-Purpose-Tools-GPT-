"""Watch public series pages for static chapter links."""

import asyncio
import re
import time
import uuid
from types import SimpleNamespace
from urllib.parse import urldefrag, urljoin

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from core import comic, webpage

from . import downloader
from .library import entries, remove, save

router = APIRouter(prefix="/api/manga/watched")


class Series(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    url: str = Field(max_length=4096)
    last_chapter: str = Field(
        default="",
        pattern=r"^(?:[0-9]{1,7}(?:\.[0-9]{1,4})?)?$",
        coerce_numbers_to_str=True,
    )
    auto_cbz: bool = False


def chapters(url, text):
    host = comic.checked(url).hostname
    items = {}
    for a in webpage.parse(text).xpath("//a[@href]"):
        try:
            link = urldefrag(urljoin(url, a.get("href")))[0]
            parsed = comic.checked(link)
        except (comic.ComicError, ValueError):
            continue
        if parsed.hostname != host or len(link) > 4096:
            continue
        match = re.search(
            r"\bch(?:apter)?[\s._:#/-]*(\d{1,7}(?:\.\d{1,4})?)\b",
            a.text_content() + " " + parsed.path,
            re.IGNORECASE,
        )
        if match:
            number = match.group(1)
            items.setdefault(float(number), {"link": link, "chapter": number})
        if len(items) >= 3000:
            break
    return [items[k] for k in sorted(items)]


class SeriesLink(BaseModel):
    url: str = Field(max_length=4096)


@router.post("/latest")
async def latest(request: Request, body: SeriesLink):
    try:
        comic.checked(body.url)
        async with request.app.state.queue.light_slot:
            url, text = await webpage.fetch(body.url)
            found = await asyncio.to_thread(chapters, url, text)
    except comic.ComicError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not found:
        raise HTTPException(422, "No numbered chapters found.")
    return found[-1]


@router.get("")
async def listing(request: Request):
    return entries(request, "manga")


@router.post("")
async def add(request: Request, body: Series):
    try:
        comic.checked(body.url)
    except comic.ComicError as exc:
        raise HTTPException(422, str(exc)) from exc
    await webpage.validate(body.url)
    rows = await listing(request)
    if len(rows) >= 100 or any(row["url"] == body.url for row in rows):
        raise HTTPException(409, "Already watched or watch limit reached.")
    return save(
        request,
        "manga",
        dict(
            id=uuid.uuid4().hex,
            last_checked_at=None,
            baseline=body.last_chapter,
            new_count=0,
            **body.model_dump(),
        ),
    )


@router.delete("/{id}")
async def delete(request: Request, id: str):
    return remove(request, "manga", id)


async def check(request, row, download=False):
    q = request.app.state.queue
    async with q.light_slot:
        url, text = await webpage.fetch(row["url"])
        try:
            found = await asyncio.to_thread(chapters, url, text)
        except comic.ComicError as exc:
            raise HTTPException(422, str(exc)) from exc
    if not found:
        raise HTTPException(
            422, "No public chapter links found. This reader may require JavaScript."
        )
    # Re-read after network I/O. Do not resurrect a removed series.
    if not any(r["id"] == row["id"] for r in await listing(request)):
        raise HTTPException(404, "Series removed.")
    pending = {
        link
        for j in q.jobs.values()
        if j.active
        for link in str(j.retry.get("url", "")).splitlines()
    }
    unseen = q.history.unseen(
        [
            c
            for c in found
            if float(c["chapter"]) > float(row["baseline"] or -1)
            and c["link"] not in pending
        ]
    )
    jobs = []
    if unseen and (row["auto_cbz"] or download):
        params = {"url": "\n".join(c["link"] for c in unseen[:10]), "preset": "comic"}
        job = q.submit(
            *q.new_folder(),
            "download",
            lambda ctx: downloader.download(ctx, [], params),
            params,
        )
        jobs.append(job.id)
    row.pop("error", None)
    row.update(
        last_checked_at=time.time(),
        last_chapter=found[-1]["chapter"],
        new_count=len(unseen) - (min(10, len(unseen)) if jobs else 0),
    )
    save(request, "manga", row)
    return dict(**row, job_ids=jobs, queued=min(10, len(unseen)) if jobs else 0)


@router.post("/{id}/sync")
async def sync(request: Request, id: str, download: bool = False):
    for row in await listing(request):
        if row["id"] == id:
            return await check(request, row, download)
    raise HTTPException(404, "Unknown series.")


@router.post("/sync-all")
async def sync_all(request: Request, automatic: bool = False):
    results = []
    for row in await listing(request):
        if automatic and (
            not row["auto_cbz"] or time.time() - (row["last_checked_at"] or 0) < 21600
        ):
            continue
        try:
            results.append(await check(request, row))
        except HTTPException as exc:
            if any(item["id"] == row["id"] for item in await listing(request)):
                row.update(last_checked_at=time.time(), error=exc.detail)
                save(request, "manga", row)
            results.append({"id": row["id"], "error": exc.detail})
    return results


async def watcher(app):
    import logging

    while True:
        await asyncio.sleep(600)
        try:
            await sync_all(SimpleNamespace(app=app), True)
        except Exception:
            logging.getLogger(__name__).exception("Manga check failed")
