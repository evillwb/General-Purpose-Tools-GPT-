"""Two-lane job queue with progress, cancellation and cleanup."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import signal
import sys
import time
import uuid
from collections.abc import Awaitable, Callable, Sequence
from contextlib import closing, asynccontextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from .diagnostics import clean, tail
from .history import DownloadHistory
from .paths import safe_filename, unique_path
from .settings import SettingsStore

LIGHT = {
    "rotate",
    "organize",
    "page-numbers",
    "merge",
    "split",
    "photo-size",
    "forms",
    "watermark",
}
LARGE = {
    "download",
    "spotify-import",
    "anime",
    "trim",
    "video-compress",
    "animation",
    "normalize",
    "guitar",
    "subtitles",
    "workflow",
    "scrub",
    "file-converter",
    "images",
    "cutout",
}

log = logging.getLogger("gpt_hub.queue")
MAX_AGE_SECONDS = 30 * 60
_JOB_DIR = re.compile(r"[0-9a-f]{32}")


class ToolError(Exception):
    """A problem that can be shown to the user as written."""


@dataclass
class FileRef:
    path: Path
    name: str
    history_id: int | None = None
    deleted: bool = False
    source_hash: str = ""


@dataclass
class Job:
    id: str
    tool: str
    folder: Path
    status: str = "queued"
    progress: int = 0
    message: str = "Waiting in queue"
    error: str | None = None
    files: list[FileRef] = field(default_factory=list)
    data: dict[str, Any] = field(default_factory=dict)
    created: float = field(default_factory=time.time)
    finished: float | None = None
    task: asyncio.Task | None = None
    retry: dict = field(default_factory=dict)

    @property
    def active(self) -> bool:
        return self.status in {"queued", "running"}

    def public(self) -> dict:
        return {
            "id": self.id,
            "tool": self.tool,
            "status": self.status,
            "retryable": bool(
                self.retry
                and (
                    self.status in {"error", "cancelled"}
                    or self.data.get("failed_links")
                )
            ),
            "progress": self.progress,
            "message": self.message,
            "error": self.error,
            "created": self.created,
            "finished": self.finished,
            "data": self.data,
            "files": [
                {
                    "name": item.name,
                    **({"history_id": item.history_id} if item.history_id else {}),
                    "size": item.path.stat().st_size if item.path.exists() else 0,
                    "url": f"/api/jobs/{self.id}/files/{index}",
                }
                for index, item in enumerate(self.files)
                if not item.deleted
            ],
        }


async def _kill_tree(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is not None:
        return
    try:
        if sys.platform == "win32":
            killer = await asyncio.create_subprocess_exec(
                "taskkill",
                "/PID",
                str(proc.pid),
                "/T",
                "/F",
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await killer.wait()
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        pass
    if proc.returncode is None:
        try:
            proc.kill()
        except ProcessLookupError:
            pass
    # Drain any remaining output so the pipe cannot block shutdown.
    if proc.stdout:
        while await proc.stdout.read(65536):
            pass
    if proc.stderr:
        await tail(proc.stderr)
    await proc.wait()


class JobContext:
    """Everything a tool handler needs while its job is running."""

    def __init__(
        self, job: Job, settings: SettingsStore, tools: dict[str, str | None]
    ) -> None:
        self.job = job
        self.settings = settings
        self.tools = tools
        self.outputs: list[FileRef] = []
        self.checkpoint = None
        self._low, self._high = 0.0, 100.0

    @property
    def data(self) -> dict[str, Any]:
        return self.job.data

    def set_range(self, low: float, high: float) -> None:
        """Map this step's 0-100 progress onto part of the whole job."""
        self._low, self._high = low, high

    def progress(self, percent: float, message: str | None = None) -> None:
        share = min(100.0, max(0.0, percent)) / 100
        value = int(self._low + (self._high - self._low) * share)
        self.job.progress = min(99, max(self.job.progress, value))
        if message:
            self.job.message = message

    def temp(self, suffix: str) -> Path:
        return unique_path(self.job.folder, suffix)

    def temp_dir(self) -> Path:
        folder = unique_path(self.job.folder, "")
        folder.mkdir()
        return folder

    def output(self, name: str) -> Path:
        """Reserve an output file and return the path to write to."""
        clean = safe_filename(name, "output")
        taken = {item.name.lower() for item in self.outputs}
        stem, suffix = Path(clean).stem, Path(clean).suffix
        number = 2
        while clean.lower() in taken:
            clean = f"{stem} ({number}){suffix}"
            number += 1
        path = self.temp(suffix)
        self.outputs.append(FileRef(path, clean))
        return path

    def require(self, tool: str) -> str:
        path = self.tools.get(tool)
        if not path:
            raise ToolError(f"{tool} is not installed on this computer.")
        return path

    async def thread(self, func: Callable, *args: Any) -> Any:
        """Run blocking work without giving up the queue slot early."""
        future = asyncio.ensure_future(asyncio.to_thread(func, *args))
        try:
            return await asyncio.shield(future)
        except asyncio.CancelledError:
            await asyncio.wait([future])
            if not future.cancelled():
                future.exception()
            raise

    async def run(
        self,
        args: Sequence[str | Path],
        *,
        timeout: float = 900,
        ok: tuple[int, ...] = (0,),
        on_line: Callable[[str], None] | None = None,
    ) -> str:
        """Run a program from an argument list. A shell is never involved."""
        argv = [str(arg) for arg in args]
        extra = {} if sys.platform == "win32" else {"start_new_session": True}
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT if on_line else asyncio.subprocess.PIPE,
            cwd=str(self.job.folder),
            **extra,
        )
        name = Path(argv[0]).stem

        error = ""

        async def collect() -> bytes:
            nonlocal error
            if on_line is None:
                out, error = await asyncio.gather(proc.stdout.read(), tail(proc.stderr))
                await proc.wait()
                return out
            # Bound memory even when an external program writes a very long line.
            pending = b""
            assert proc.stdout is not None
            while chunk := await proc.stdout.read(16384):
                error = (error + chunk.decode("utf8", "replace"))[-4096:]
                *lines, remaining = chunk.split(b"\n")
                for line in lines:
                    on_line(
                        (pending + line)[:16384].decode("utf-8", "replace").rstrip("\r")
                    )
                    pending = b""
                pending = (pending + remaining)[:16384]
            if pending:
                on_line(pending.decode("utf-8", "replace"))
            await proc.wait()
            return b""

        try:
            out = await asyncio.wait_for(collect(), timeout)
        except TimeoutError as exc:
            await _kill_tree(proc)
            raise ToolError(f"{name} did not finish within {timeout:.0f} s.") from exc
        except (asyncio.CancelledError, Exception):
            await _kill_tree(proc)
            raise
        stdout = out.decode("utf-8", "replace")
        if proc.returncode not in ok:
            lines = error.replace("\r\n", "\n").split("\n")
            reason = clean(
                "\n".join(
                    part
                    for line in lines
                    for part in line.split("\r")
                    if not re.search(
                        r"^\s*(?:frame=|size=|\[download\]\s+\d|.*\d(?:\.\d+)?%\s*(?:\||$|of |ETA))",
                        part,
                    )
                )
            )
            log.warning("%s failed: %s", name, reason)
            detail = (
                reason.splitlines()[-1][:200]
                if reason
                else "Check file type, options and dependencies."
            )
            raise ToolError(f"{name} failed (exit {proc.returncode}). {detail}")
        return stdout


Runner = Callable[[JobContext], Awaitable[None]]


class JobQueue:
    def __init__(
        self, scratch: Path, settings: SettingsStore, tools: dict[str, str | None]
    ) -> None:
        self.history = DownloadHistory(settings, scratch)
        self.scratch = scratch
        self.settings = settings
        self.tools = tools
        self.jobs: dict[str, Job] = {}
        self.heavy_slot = asyncio.Semaphore(1)
        self.turns: dict[str, asyncio.Event] = {}
        self.light_slot = asyncio.Semaphore(
            1 if os.getenv("GPT_HUB_LIGHT") == "1" else 2
        )
        scratch.mkdir(parents=True, exist_ok=True)

        with closing(settings._connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS recent_jobs(id TEXT PRIMARY KEY, payload TEXT, stamp REAL)"
            )
            db.execute(
                "DELETE FROM recent_jobs WHERE stamp<? AND json_valid(payload) AND json_extract(payload,'$.finished') IS NOT NULL",
                (time.time() - MAX_AGE_SECONDS,),
            )
            for key, raw in db.execute(
                "SELECT id,payload FROM recent_jobs ORDER BY stamp"
            ):
                if not _JOB_DIR.fullmatch(key):
                    continue
                try:
                    info = json.loads(raw)
                except (json.JSONDecodeError, TypeError, UnicodeError):
                    continue
                if not isinstance(info, dict) or not isinstance(
                    info.get("files"), list
                ):
                    continue
                folder = scratch / key
                if folder.is_symlink():
                    continue
                try:
                    files = [
                        FileRef(folder / name, label, hid)
                        for name, label, hid in info.pop("files")
                        if re.fullmatch(r"[a-f0-9]{32}(?:\.[a-zA-Z0-9]{1,8})?", name)
                    ]
                    j = Job(key, folder=folder, files=files, **info)
                except (TypeError, ValueError):
                    continue
                for f in files:
                    f.deleted = not f.path.is_file() or f.path.is_symlink()
                self.jobs[key] = j
                if j.active and j.tool == "download" and j.data.get("paused") and files:
                    # An unfinished checkpoint has no expiry until the first restart.
                    hashes = j.data.pop("sources", [])
                    for f, digest in zip(files, hashes):
                        f.source_hash = digest
                    self.history.record_files(db, j)
                    j.status, j.finished = "done", time.time()
                    self._save(j, db)
                elif j.active:
                    j.status, j.message, j.error, j.finished = (
                        "error",
                        "Interrupted",
                        "Interrupted by restart.",
                        time.time(),
                    )
                    self._save(j, db)

    def _save(self, j, db):
        info = {
            k: getattr(j, k)
            for k in (
                "tool",
                "status",
                "progress",
                "message",
                "error",
                "created",
                "finished",
                "retry",
            )
        }
        info["files"] = [(f.path.name, f.name, f.history_id) for f in j.files]
        info["data"] = {
            k: j.data[k]
            for k in ("failed_links", "retry_episodes", "paused", "sources")
            if k in j.data
        }
        db.execute(
            "INSERT OR REPLACE INTO recent_jobs VALUES(?,?,?)",
            (j.id, json.dumps(info), j.finished or time.time()),
        )

    def persist(self, j):
        with closing(self.settings._connect()) as db, db:
            self._save(j, db)

    def lane(self, tool):
        return self.light_slot if tool in LIGHT else self.heavy_slot

    def new_folder(self) -> tuple[str, Path]:
        job_id = uuid.uuid4().hex
        folder = self.scratch / job_id
        folder.mkdir()
        return job_id, folder

    def submit(
        self, job_id: str, folder: Path, tool: str, runner: Runner, retry=None
    ) -> Job:
        job = Job(id=job_id, tool=tool, folder=folder)
        job.retry = retry or {}
        self.persist(job)
        self.jobs[job_id] = job
        job.task = asyncio.create_task(self._run(job, runner))
        return job

    @asynccontextmanager
    async def turn(self, job):
        lane = self.lane(job.tool)
        if lane is self.light_slot:
            async with lane:
                yield
            return
        # Only the head competes for the semaphore. Its owner is never preempted.
        event = self.turns[job.id] = asyncio.Event()
        if len(self.turns) == 1:
            event.set()
        try:
            await event.wait()
            async with lane:
                yield
        finally:
            self.turns.pop(job.id, None)
            if self.turns:
                next(iter(self.turns.values())).set()

    def promote(self, job):
        order = list(self.turns)
        if job.tool != "download" or job.status != "queued" or job.id not in order[1:]:
            return False
        order.remove(job.id)
        order.insert(1, job.id)
        self.turns = {key: self.turns[key] for key in order}
        return True

    def checkpoint(self, ctx, remaining):
        # A restart can recover finished files and retry just the outstanding URLs.
        # Live UI state stays separate until the whole job exits.
        snap = replace(
            ctx.job,
            files=list(ctx.outputs),
            status="running",
            finished=None,
            message="Interrupted · Resume unfinished links",
            data={
                "paused": True,
                "failed_links": remaining,
                "sources": [f.source_hash for f in ctx.outputs],
            },
        )
        self.persist(snap)

    async def _run(self, job: Job, runner: Runner) -> None:
        try:
            if (
                job.tool == "download"
                and (delay := (job.retry.get("start_at") or 0) / 1000 - time.time()) > 0
            ):
                job.message = "Scheduled · " + time.strftime(
                    "%Y-%m-%d %H:%M %Z", time.localtime(time.time() + delay)
                )
                await asyncio.sleep(delay)
            async with self.turn(job):
                job.status, job.message = "running", "Working"
                self.persist(job)
                if (
                    job.tool in LARGE
                    and shutil.disk_usage(job.folder).free < 512 * 1024**2
                ):
                    raise ToolError(
                        "Low disk space. Free at least 512 MiB before starting this job."
                    )
                context = JobContext(job, self.settings, self.tools)
                if job.tool == "download" and job.retry:
                    context.checkpoint = lambda remaining: self.checkpoint(
                        context, remaining
                    )
                await runner(context)
                missing = [f.name for f in context.outputs if not f.path.is_file()]
                if missing:
                    raise ToolError(f"No output was produced for {', '.join(missing)}.")
                job.files = list(context.outputs)
                if job.tool in ("download", "anime", "spotify-import") and job.files:
                    self.history.record(job)
                if not job.data.get("failed_links"):
                    job.retry.clear()
                job.status, job.progress, job.message = "done", 100, "Done"
        except asyncio.CancelledError:
            job.status, job.message = "cancelled", "Cancelled"
        except ToolError as exc:
            job.status, job.message, job.error = "error", "Failed", str(exc)
        except Exception as exc:
            log.error("Job %s (%s) failed: %s", job.id, job.tool, type(exc).__name__)
            job.status, job.message = "error", "Failed"
            job.error = f"{type(exc).__name__}: Processing failed. Check the input and installed dependencies."
        finally:
            if job.data.get("paused") and job.retry:
                job.message = "Paused · Resume restarts the unfinished link"
            job.finished = time.time()
            self.persist(job)

    def cancel(self, job: Job) -> None:
        if not job.active or job.task is None:
            return
        if job.status == "queued":
            job.status, job.message = "cancelled", "Cancelled"
            if job.data.get("paused") and job.retry:
                job.message = "Paused · Resume restarts the unfinished link"
            job.finished = time.time()
            self.persist(job)
        else:
            job.message = "Cancelling"
        job.task.cancel()

    def position(self, job: Job) -> int:
        if job.status != "queued":
            return 0
        order = list(self.turns)
        if job.id in order:
            return order.index(job.id)
        ahead = 0
        for item in list(self.jobs.values()):
            if item.id == job.id:
                return ahead
            if (
                item.status == "queued"
                and item.retry.get("start_at", 0) > time.time() * 1000
            ):
                continue
            if item.active and self.lane(item.tool) is self.lane(job.tool):
                ahead += 1
        return 0

    def stats(self) -> dict[str, int]:
        states = [job.status for job in list(self.jobs.values())]
        return {"running": states.count("running"), "queued": states.count("queued")}

    async def sweep(self, max_age: float = MAX_AGE_SECONDS) -> int:
        """Delete expired job folders. Anything we did not create is left alone."""
        from .inbox import cleanup

        await asyncio.to_thread(cleanup, self.settings)
        cutoff = time.time() - max_age
        removed = 0
        for folder in list(self.scratch.iterdir()):
            if not _JOB_DIR.fullmatch(folder.name) or not folder.is_dir():
                continue
            job = self.jobs.get(folder.name)
            if job and job.active:
                continue
            try:
                stamp = job.finished if job and job.finished else folder.stat().st_mtime
            except FileNotFoundError:
                continue
            if stamp > cutoff:
                continue
            await asyncio.to_thread(shutil.rmtree, folder, True)
            if folder.exists():
                continue
            self.jobs.pop(folder.name, None)
            removed += 1
        for key, j in list(self.jobs.items()):
            if (
                not j.active
                and j.finished is not None
                and j.finished <= cutoff
                and not j.folder.exists()
            ):
                self.jobs.pop(key, None)
                removed += 1
        with closing(self.settings._connect()) as db, db:
            db.execute(
                "DELETE FROM recent_jobs WHERE stamp<=? AND json_extract(payload,'$.finished') IS NOT NULL",
                (cutoff,),
            )
        return removed

    async def sweep_forever(self, interval: float = 60) -> None:
        while True:
            try:
                await self.sweep()
            except OSError:
                log.exception("Scratch cleanup failed")
            await asyncio.sleep(interval)

    async def shutdown(self) -> None:
        for job in self.jobs.values():
            if job.active and job.tool == "download" and job.retry:
                job.data["paused"] = True
        tasks = [job.task for job in self.jobs.values() if job.active and job.task]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
