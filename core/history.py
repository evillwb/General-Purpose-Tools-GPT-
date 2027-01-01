"""Local download receipts, independent of temporary job retention."""

import hashlib
import re
import time
from contextlib import closing
from datetime import date, datetime
from urllib.parse import parse_qs, urlsplit

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse


def source_hash(url):
    u = urlsplit(url)
    host = u.hostname or ""
    parts = u.path.strip("/").split("/")
    if host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com"):
        key = (
            parts[0]
            if host == "youtu.be"
            else parts[-1]
            if parts[0] in {"embed", "shorts", "live"}
            else parse_qs(u.query).get("v", [""])[0]
        )
        if re.fullmatch(r"[\w-]{11}", key):
            url = "youtube:" + key
    return hashlib.sha256(url.encode()).hexdigest()


class DownloadHistory:
    def __init__(self, store, scratch):
        self.store = store
        self.scratch = scratch.resolve()
        with closing(store._connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS downloads (
                id INTEGER PRIMARY KEY AUTOINCREMENT, job TEXT NOT NULL,
                slot INTEGER NOT NULL, name TEXT NOT NULL, file TEXT NOT NULL,
                bytes INTEGER NOT NULL, completed REAL NOT NULL, day TEXT NOT NULL,
                UNIQUE(job,slot))""")
            db.execute("CREATE INDEX IF NOT EXISTS downloads_day ON downloads(day)")

            if "source" not in {
                r[1] for r in db.execute("PRAGMA table_info(downloads)")
            }:
                db.execute("ALTER TABLE downloads ADD COLUMN source TEXT")
            db.execute(
                "CREATE INDEX IF NOT EXISTS downloads_source ON downloads(source)"
            )

    def unseen(self, items):
        by_hash = {source_hash(item["link"]): item for item in items}
        with closing(self.store._connect()) as db:
            return [
                v
                for k, v in by_hash.items()
                if not db.execute(
                    "SELECT 1 FROM downloads WHERE source=?", (k,)
                ).fetchone()
            ]

    def record(self, job):
        with closing(self.store._connect()) as db, db:
            self.record_files(db, job)

    def record_files(self, db, job):
        """Also used in the startup transaction for interrupted batches."""
        when = time.time()
        day = datetime.fromtimestamp(when).date().isoformat()
        for slot, item in enumerate(job.files):
            if getattr(item, "deleted", False):
                continue
            db.execute(
                """INSERT OR IGNORE INTO downloads(job,slot,name,file,bytes,completed,day,source)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (
                    job.id,
                    slot,
                    item.name,
                    item.path.name,
                    item.path.stat().st_size,
                    when,
                    day,
                    getattr(item, "source_hash", None) or None,
                ),
            )
            item.history_id = db.execute(
                "SELECT id FROM downloads WHERE job=? AND slot=?", (job.id, slot)
            ).fetchone()[0]

    def path(self, row):
        if not re.fullmatch("[0-9a-f]{32}", row["job"]) or not re.fullmatch(
            r"[0-9a-f]{32}\.[a-zA-Z0-9]{1,8}", row["file"]
        ):
            return None
        p = self.scratch / row["job"] / row["file"]
        if p.resolve() != p or not p.is_file():
            return None
        return p

    def rows(self, *, entry=None, day=None, before=None):
        where = []
        values = []
        if day is not None:
            try:
                day = date.fromisoformat(day).isoformat()
            except ValueError:
                raise HTTPException(422, "Select a calendar date.") from None
            where.append("day=?")
            values.append(day)
        if entry is not None:
            where.append("id=?")
            values.append(entry)
        if before is not None:
            where.append("id<=?")
            values.append(before)
        query = "SELECT * FROM downloads"
        if where:
            query += " WHERE " + " AND ".join(where)
        import sqlite3

        with closing(self.store._connect()) as db:
            db.row_factory = sqlite3.Row
            return list(db.execute(query + " ORDER BY id DESC", values))

    def list(self, day=None):
        now = time.time()
        return [
            {
                "id": r["id"],
                "job": r["job"],
                "name": r["name"],
                "size": r["bytes"],
                "completed": r["completed"],
                "day": r["day"],
                "available": now - r["completed"] <= 1800 and self.path(r) is not None,
            }
            for r in self.rows(day=day)
        ]

    def file(self, entry):
        rows = self.rows(entry=entry)
        if (
            not rows
            or time.time() - rows[0]["completed"] > 1800
            or not (p := self.path(rows[0]))
        ):
            raise HTTPException(404, "This temporary file has expired or was removed.")
        return p, rows[0]["name"]

    def remove(self, queue, *, entry=None, day=None, all_dates=False, before=None):
        if sum([entry is not None, day is not None, all_dates]) != 1 or (
            entry is None and before is None
        ):
            raise HTTPException(
                422, "Choose an entry, a date, or explicitly select all dates."
            )
        rows = self.rows(entry=entry, day=day, before=before)
        removed = []
        failed = 0
        with closing(self.store._connect()) as db, db:
            for row in rows:
                try:
                    if path := self.path(row):
                        path.unlink(missing_ok=True)
                except OSError:
                    failed += 1
                    continue
                db.execute("DELETE FROM downloads WHERE id=?", (row["id"],))
                job = queue.jobs.get(row["job"])
                if (
                    job
                    and job.tool in ("download", "anime", "spotify-import")
                    and job.status == "done"
                ):
                    for item in job.files:
                        if item.history_id == row["id"]:
                            item.deleted = True
                    if all(f.deleted for f in job.files):
                        queue.jobs.pop(job.id, None)
                        db.execute("DELETE FROM recent_jobs WHERE id=?", (job.id,))
                removed.append(row["id"])
        return {"removed": removed, "failed": failed}


def routes(queue):
    router = APIRouter(prefix="/api/download-history")
    history = queue.history

    @router.get("")
    def history_list(day: str | None = None):
        return history.list(day)

    @router.get("/{entry}/file")
    def history_file(entry: int):
        path, name = history.file(entry)
        return FileResponse(path, filename=name)

    @router.delete("")
    async def delete_history(
        entry: int | None = None,
        day: str | None = None,
        all_dates: bool = False,
        before: int | None = None,
    ):
        return history.remove(
            queue, entry=entry, day=day, all_dates=all_dates, before=before
        )

    return router
