"""Portable settings.db snapshots. Never execute a supplied schema or extract paths."""

import base64
import io
import json
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from core import settings, vault
from core.doc_index import DocIndex
from core.inbox import inbox

from .library import database

router = APIRouter(prefix="/api/backup")
LIMIT = 128 * 1024**2
TABLES = {"settings": 2, "shared": 3, "inbox": 6, "docs": 6, "downloads": 9}
ENTRY = "settings.db.json"


def snapshot(store, password):
    with closing(store._connect()) as db:
        db.execute("BEGIN")
        data = {}
        for table in TABLES:
            rows = []
            for row in db.execute(f"SELECT * FROM {table}"):
                fields = list(row)
                if (
                    table == "settings"
                    and settings.IS_WINDOWS
                    and row[0] in settings.SECRETS
                ):
                    fields[1] = vault.reveal(row[1])
                if table == "inbox":
                    fields[3] = base64.b64encode(row[3]).decode()
                rows.append(fields)
            data[table] = rows
    raw = json.dumps(data, ensure_ascii=False).encode()
    if len(raw) > LIMIT:
        raise HTTPException(413, "Backup exceeds 128 MiB of portable state.")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(ENTRY, raw)
    return vault.encrypt(buf.getvalue(), password)


def unpack(raw, password):
    with zipfile.ZipFile(io.BytesIO(vault.decrypt(raw, password))) as z:
        if z.namelist() != [ENTRY] or z.getinfo(ENTRY).file_size > LIMIT:
            raise ValueError
        data = json.loads(z.read(ENTRY))
    if not isinstance(data, dict) or set(data) != set(TABLES):
        raise ValueError
    for name, count in TABLES.items():
        if not isinstance(data[name], list):
            raise TypeError
        for row in data[name]:
            if not isinstance(row, list) or len(row) != count:
                raise ValueError
            if name == "inbox":
                row[3] = base64.b64decode(row[3], validate=True)
                if len(row[3]) > 8 * 1024**2:
                    raise ValueError
            if name == "shared":
                item = json.loads(row[2])
                if not isinstance(item, dict) or item.get("id") != row[1]:
                    raise ValueError
    if not all(isinstance(k, str) and isinstance(v, str) for k, v in data["settings"]):
        raise TypeError
    settings.validate_update(
        settings.SettingsUpdate.model_validate(dict(data["settings"]))
    )
    for row in data["settings"]:
        if settings.IS_WINDOWS and row[0] in settings.SECRETS and row[1]:
            row[1] = vault.protect(row[1])
    return data


def restore(store, raw, password):
    try:
        data = unpack(raw, password)
    except Exception as exc:
        raise HTTPException(422, "Wrong passphrase or invalid backup.") from exc
    with closing(store._connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        with tempfile.NamedTemporaryFile(
            dir=store.path.parent, prefix="pre-restore-", suffix=".db", delete=False
        ) as f:
            previous = Path(f.name)
        with (
            closing(store._connect()) as reader,
            closing(sqlite3.connect(previous)) as backup,
        ):
            reader.backup(backup)
        try:
            for name, count in TABLES.items():
                db.execute(f"DELETE FROM {name}")
                db.executemany(
                    f"INSERT INTO {name} VALUES({','.join(['?'] * count)})", data[name]
                )
        except (sqlite3.Error, OverflowError) as exc:
            raise HTTPException(422, "Invalid backup rows.") from exc
    return {"ok": True, "previous": previous.name}


def local(request):
    if request.client and request.client.host not in ("127.0.0.1", "::1", "testclient"):
        raise HTTPException(403, "Backups are available on the host only.")
    if request.client and (
        request.url.hostname not in {"127.0.0.1", "localhost", "::1", "testserver"}
        or request.headers.get("tailscale-user-login")
    ):
        raise HTTPException(403, "Open on the host.")
    store = request.app.state.settings
    DocIndex(store)
    with inbox(store):
        pass
    with database(request):
        pass
    return store


@router.post("/export")
async def export_backup(request: Request):
    store = local(request)
    try:
        body = (
            await request.json()
            if "application/json" in request.headers.get("content-type", "")
            else await request.form(max_files=0, max_fields=1)
        )
        password = body.get("passphrase")
        if not isinstance(password, str) or not 8 <= len(password) <= 1024:
            raise ValueError
    except (ValueError, AttributeError) as exc:
        raise HTTPException(422, "Use a passphrase of 8–1024 characters.") from exc
    data = await run_in_threadpool(snapshot, store, password)
    return Response(
        data,
        media_type="application/octet-stream",
        headers={"Content-Disposition": 'attachment; filename="Hub.gpthub"'},
    )


@router.post("/import")
async def import_backup(request: Request):
    store = local(request)
    if any(j.active for j in request.app.state.queue.jobs.values()):
        raise HTTPException(409, "Wait for active jobs before restoring.")
    async with request.form(max_files=1, max_fields=1) as form:
        f = form.get("file")
        if (
            not getattr(f, "filename", "").lower().endswith(".gpthub")
            or (f.size or 0) > LIMIT + 1048576
        ):
            raise HTTPException(422, "Choose a Hub backup.")
        raw = await f.read(LIMIT + 1048577)
        if len(raw) > LIMIT + 1048576:
            raise HTTPException(413, "Backup too large.")
        return await run_in_threadpool(restore, store, raw, form.get("passphrase"))
