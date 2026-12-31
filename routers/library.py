"""Shared workflow definitions, explicit playlist publication and review-only checks."""

import functools
import hashlib
import json
import shutil
import time
from contextlib import closing, contextmanager

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from core.queue import Job, JobContext, ToolError
from core.workflow import parse_steps

from . import downloader

router = APIRouter(prefix="/api")


@contextmanager
def database(request):
    with closing(request.app.state.settings._connect()) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS shared(kind TEXT,id TEXT,body TEXT,PRIMARY KEY(kind,id))"
        )
        yield db


def entries(request, kind):
    with database(request) as db:
        return [
            json.loads(s)
            for (s,) in db.execute(
                "SELECT body FROM shared WHERE kind=? ORDER BY id", (kind,)
            )
        ]


def save(request, kind, item):
    body = json.dumps(item)
    if len(body) > 256000:
        raise HTTPException(413, "Entry too large.")
    with database(request) as db:
        db.execute(
            "INSERT OR REPLACE INTO shared VALUES(?,?,?)", (kind, item["id"], body)
        )
    return item


def remove(request, kind, key):
    with database(request) as db:
        if not db.execute(
            "DELETE FROM shared WHERE kind=? AND id=?", (kind, key)
        ).rowcount:
            raise HTTPException(404, "Unknown entry.")
    return {"ok": True}


class Preset(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    steps: list[dict] = Field(max_length=12)


@router.get("/workflows/presets")
def presets(request: Request):
    return entries(request, "workflow")


@router.post("/workflows/presets")
def preset(request: Request, body: Preset):
    name = body.name.strip()
    if not name:
        raise HTTPException(422, "Enter a name.")
    try:
        steps = parse_steps(request.app.state.registry, body.steps)
    except ToolError as e:
        raise HTTPException(422, str(e)) from e
    safe = []
    for tool, params in steps:
        allowed = {f["name"] for f in tool.fields if f["type"] != "password"}
        safe.append(
            dict(
                tool=tool.id,
                params={k: v for k, v in params.items() if k in allowed or k == "lang"},
            )
        )
    return save(
        request,
        "workflow",
        dict(id=hashlib.sha256(name.encode()).hexdigest(), name=name, steps=safe),
    )


@router.delete("/workflows/presets/{id}")
@router.delete("/workflows/presets")
def delete_preset(request: Request, id: str):
    return remove(request, "workflow", id)


class Watch(BaseModel):
    url: str = Field(max_length=2048)
    name: str = Field(default="", max_length=120)


@router.post("/downloader/watched")
def watch(request: Request, body: Watch):
    try:
        key = downloader.playlist_key(body.url)
    except ToolError as e:
        raise HTTPException(422, str(e)) from e
    return save(
        request,
        "watch",
        dict(
            id=key,
            name=body.name.strip() or key,
            url="https://www.youtube.com/playlist?list=" + key,
        ),
    )


@router.get("/downloader/watched")
def watched(request: Request):
    return entries(request, "watch")


@router.delete("/downloader/watched/{id}")
def unwatch(request: Request, id: str):
    return remove(request, "watch", id)


@router.post("/downloader/watched/{id}/sync")
async def sync(request: Request, id: str):
    watch = next((w for w in watched(request) if w["id"] == id), None)
    if not watch:
        raise HTTPException(404, "Playlist not found.")
    q = request.app.state.queue
    async with q.heavy_slot:
        key, folder = q.new_folder()
        ctx = JobContext(Job(key, "download", folder), q.settings, q.tools)
        try:
            await downloader.review_playlist(ctx, watch["url"])
            data = ctx.data["playlist"]
            return {**data, "items": q.history.unseen(data["items"])}
        except ToolError as e:
            raise HTTPException(422, str(e)) from e
        finally:
            shutil.rmtree(folder, ignore_errors=True)


class Playlist(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    ids: list[str] = Field(max_length=3000)


@router.post("/library/playlists")
def publish(request: Request, body: Playlist):
    import re

    if not all(re.fullmatch("[0-9a-f]{64}", x) for x in body.ids):
        raise HTTPException(422, "Invalid track digest.")
    return save(
        request,
        "playlist",
        dict(
            id=hashlib.sha256(body.name.encode()).hexdigest(),
            name=body.name,
            ids=body.ids,
        ),
    )


@router.delete("/library/playlists/{id}")
def retract(request: Request, id: str):
    return remove(request, "playlist", id)


@functools.lru_cache(maxsize=512)
def file_digest(path, mtime_ns, size):
    # Changed files get a new key. Do not persist fingerprints after deletion.
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


@router.get("/library/sync-manifest")
def manifest(request: Request):
    history = request.app.state.queue.history
    tracks = []
    for row in history.rows():
        if time.time() - row["completed"] > 1800:
            continue
        try:
            path = history.path(row)
            if path is None:
                continue
            stat = path.stat()
            digest = file_digest(path, stat.st_mtime_ns, stat.st_size)
            tracks.append(
                dict(
                    track_id=row["id"],
                    title=row["name"],
                    sha256=digest,
                    size_bytes=stat.st_size,
                    updated_at=stat.st_mtime,
                    job=row["job"],
                )
            )
        except OSError:
            continue
    return dict(playlists=entries(request, "playlist"), tracks=tracks)
