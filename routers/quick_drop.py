"""Small, local inbox. Attachments always download as opaque bytes."""

import time
import uuid
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request, Response
from starlette.datastructures import UploadFile

from core.inbox import inbox
from core.paths import safe_filename

router = APIRouter(prefix="/api/quick-drop")
LIMIT = 8 * 1024**2


@router.get("")
def listing(request: Request):
    with inbox(request.app.state.settings) as db:
        return [
            dict(id=i, text=t, name=n, size_bytes=s, created_at=c, expires_at=e)
            for i, t, n, s, c, e in db.execute(
                "SELECT id,text,name,length(data),created,expires FROM inbox ORDER BY created DESC"
            )
        ]


@router.post("")
async def add(request: Request):
    data = b""
    name = ""
    if (
        request.headers.get("content-type", "").split(";")[0].strip().lower()
        == "application/json"
    ):
        try:
            body = await request.json()
        except ValueError as e:
            raise HTTPException(422, "Invalid JSON.") from e
        if not isinstance(body, dict):
            raise HTTPException(422, "Expected an object.")
    else:
        async with request.form(max_files=1, max_fields=4) as body:
            file = body.get("file", body.get("files"))
            if isinstance(file, UploadFile):
                name = safe_filename(file.filename)
                data = await file.read(LIMIT + 1)
    text = body.get("text", "")
    expires = body.get("expire_24h")
    if expires is None:
        expires = False
    if (
        not isinstance(text, str)
        or len(text) > 16000
        or not (text.strip() or data)
        or str(expires).lower() not in ("true", "false", "1", "0")
    ):
        raise HTTPException(422, "Add text or a file and choose a valid expiry.")
    if len(data) > LIMIT:
        raise HTTPException(413, "Maximum 8 MiB per drop.")
    now = time.time()
    end = now + 86400 if str(expires).lower() in ("true", "1") else None
    key = uuid.uuid4().hex
    with inbox(request.app.state.settings) as db:
        count, total = db.execute(
            "SELECT count(*),coalesce(sum(length(data)),0) FROM inbox"
        ).fetchone()
        if count >= 250 or total + len(data) > 128 * 1024**2:
            raise HTTPException(413, "Inbox full. Remove older items.")
        db.execute(
            "INSERT INTO inbox VALUES(?,?,?,?,?,?)", (key, text, name, data, now, end)
        )
    return dict(
        id=key,
        text=text,
        name=name,
        size_bytes=len(data),
        created_at=now,
        expires_at=end,
    )


@router.get("/{id}/file")
def file(request: Request, id: str):
    with inbox(request.app.state.settings) as db:
        row = db.execute(
            "SELECT name,data FROM inbox WHERE id=? AND name!=''", (id,)
        ).fetchone()
    if not row:
        raise HTTPException(404, "File unavailable.")
    return Response(
        row[1],
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": "attachment; filename*=UTF-8''"
            + quote(row[0], safe="")
        },
    )


@router.delete("")
@router.delete("/{id}")
def remove(request: Request, id: str):
    with inbox(request.app.state.settings) as db:
        count = db.execute("DELETE FROM inbox WHERE id=?", (id,)).rowcount
    if not count:
        raise HTTPException(404, "Item unavailable.")
    return {"ok": True}
