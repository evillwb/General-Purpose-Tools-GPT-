"""GPT // General Purpose Tools: application entry point."""

from __future__ import annotations

import asyncio
import json
import os
import platform
import shutil
import zipfile
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from starlette.datastructures import FormData, UploadFile

from core import settings as settings_module
from core.ai import AIClient
from core.icons import SIZES, icon_png
from core.paths import is_inside, safe_filename, safe_suffix, unique_path
from core.queue import FileRef, Job, JobContext, JobQueue, ToolError
from core.registry import Registry
from core.settings import BASE_DIR, SettingsStore
from core.tools_detect import detect_tools
from core.version import VERSION
from core.workflow import parse_steps, run_workflow

STATIC_DIR = BASE_DIR / "static"
MAX_UPLOAD = int(os.environ.get("GPT_HUB_MAX_UPLOAD_MB", "500")) * 1024 * 1024
MAX_FILES = 200
CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; "
    "object-src 'none'; base-uri 'none'; frame-ancestors 'self'"
)


async def read_json_part(form: FormData, key: str, default: Any) -> Any:
    """Read JSON sent as a text field, or as a file part when it is large."""
    value = form.get(key)
    if value is None or value == "":
        return default
    raw = await value.read() if isinstance(value, UploadFile) else value
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise HTTPException(422, f"'{key}' is not valid JSON.") from exc


async def save_uploads(form: FormData, folder: Path) -> list[FileRef]:
    saved: list[FileRef] = []
    total = 0
    for upload in form.getlist("files"):
        if not isinstance(upload, UploadFile):
            raise HTTPException(422, "'files' must contain file uploads.")
        name = safe_filename(upload.filename)
        path = unique_path(folder, safe_suffix(name))
        with path.open("wb") as handle:
            while chunk := await upload.read(1024 * 1024):
                total += len(chunk)
                if total > MAX_UPLOAD:
                    raise HTTPException(413, "The upload is too large.")
                await asyncio.to_thread(handle.write, chunk)
        saved.append(FileRef(path, name))
    return saved


def build_zip(files: list[FileRef], target: Path) -> None:
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for item in files:
            archive.write(item.path, item.name)


def create_app(
    data_dir: Path | None = None, scratch_dir: Path | None = None
) -> FastAPI:
    store = SettingsStore(data_dir or settings_module.default_data_dir())
    tools = detect_tools()
    queue = JobQueue(scratch_dir or settings_module.default_scratch_dir(), store, tools)
    registry = Registry()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        from routers.shuttle import cleanup
        from routers.manga import watcher

        manga_task = asyncio.create_task(watcher(app))

        shelf = asyncio.create_task(cleanup(store))
        sweeper = asyncio.create_task(queue.sweep_forever())
        try:
            yield
        finally:
            shelf.cancel()
            manga_task.cancel()
            await asyncio.gather(manga_task, return_exceptions=True)
            await app.state.shares.stop()
            await asyncio.gather(shelf, return_exceptions=True)
            sweeper.cancel()
            with suppress(asyncio.CancelledError):
                await sweeper
            await queue.shutdown()

    app = FastAPI(
        title="GPT // General Purpose Tools", version=VERSION, lifespan=lifespan
    )
    app.state.settings = store
    from routers.lan_share import Shares

    app.state.shares = Shares()
    app.state.queue = queue
    app.state.registry = registry
    app.include_router(settings_module.router)
    from core.history import routes

    app.include_router(routes(queue))
    registry.load(app)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, exc: RequestValidationError):
        if request.url.path.startswith(("/api/settings", "/api/shuttle")):
            return JSONResponse({"detail": "Invalid field or value."}, 422)
        from fastapi.exception_handlers import request_validation_exception_handler

        return await request_validation_exception_handler(request, exc)

    @app.middleware("http")
    async def security(request: Request, call_next):
        # Other websites open in the same browser must not be able to start jobs.
        login = os.getenv("GPT_HUB_TAILSCALE_LOGIN", "").strip().casefold()
        host = request.url.hostname
        if login and host not in {"localhost", "127.0.0.1", "::1"}:
            if request.headers.get("tailscale-user-login", "").casefold() != login:
                return JSONResponse({"detail": "Private device access only."}, 403)
        if request.url.path.startswith("/api/share"):
            local = not request.client or (
                request.client.host in {"127.0.0.1", "::1", "testclient"}
                and host in {"127.0.0.1", "::1", "localhost", "testserver"}
            )
            paired = getattr(request.state, "hub_paired", False)
            via_serve = (
                login
                and request.headers.get("tailscale-user-login", "").casefold() == login
            )
            if not (local or paired or via_serve):
                return JSONResponse(
                    {"detail": "Manage shares on the host or an authenticated device."},
                    403,
                )
        origin = request.headers.get("origin")
        if (
            origin
            and request.method not in {"GET", "HEAD", "OPTIONS"}
            and urlsplit(origin).netloc != request.headers.get("host")
        ):
            return JSONResponse({"detail": "Cross-site request blocked."}, 403)
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        if not request.url.path.startswith(("/docs", "/redoc")):
            policy = CSP
            if request.url.path in {
                "/book-worker.js",
                "/speech-worker.js",
                "/bubble-worker.js",
            }:
                policy = CSP.replace(
                    "script-src 'self' 'unsafe-inline'",
                    "script-src 'self' 'wasm-unsafe-eval'",
                )
            response.headers.setdefault("Content-Security-Policy", policy)
        return response

    def find_job(job_id: str) -> Job:
        job = queue.jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "This job does not exist or has expired.")
        return job

    def describe(job: Job) -> dict:
        return {**job.public(), "position": queue.position(job)}

    @app.get("/api/health")
    def health() -> dict:
        return {
            "status": "degraded" if registry.errors else "ok",
            "version": VERSION,
            "platform": f"{platform.system()} {platform.machine()}",
            "tools": {k: {"available": bool(v), "path": v} for k, v in tools.items()},
            "queue": queue.stats(),
            "tool_count": len(registry.tools),
            "module_errors": registry.errors,
        }

    @app.get("/api/ai/models")
    async def ai_models() -> dict:
        try:
            return {"models": await AIClient(store).models()}
        except ToolError as exc:
            raise HTTPException(502, str(exc)) from exc

    @app.get("/api/tools")
    def list_tools() -> list[dict]:
        return [tool.public(tools) for tool in registry.tools.values()]

    @app.post("/api/tools/{tool_id}", status_code=202)
    async def start_tool(tool_id: str, request: Request) -> dict:
        tool = registry.tools.get(tool_id)
        if tool is None:
            raise HTTPException(404, "Unknown tool.")
        job_id, folder = queue.new_folder()
        try:
            async with request.form(max_files=MAX_FILES) as form:
                params = await read_json_part(form, "params", {})
                if not isinstance(params, dict):
                    raise HTTPException(422, "'params' must be a JSON object.")
                if tool.id == "compare" and ("old_pdf" in form or "new_pdf" in form):
                    form = FormData(
                        [("files", form.get(key)) for key in ("old_pdf", "new_pdf")]
                    )
                files = await save_uploads(form, folder)
            if tool.id == "download":
                import time

                for key, limit in (
                    ("rate_kib", 16384),
                    ("start_at", int(time.time() * 1000) + 30 * 86400000),
                ):
                    if key in params and params[key] is None:
                        params[key] = 0
                    value = params.get(key, 0)
                    if type(value) is not int or not 0 <= value <= limit:
                        raise ToolError(
                            "Choose a valid speed limit and start time within 30 days."
                        )
            tool.check_files(files)
        except ToolError as exc:
            shutil.rmtree(folder, ignore_errors=True)
            raise HTTPException(422, str(exc)) from exc
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise

        async def runner(context: JobContext) -> None:
            await tool.handler(context, files, params)

        retry = (
            {
                k: v
                for k, v in params.items()
                if k
                in {
                    "url",
                    "preset",
                    "item_presets",
                    "max_mb",
                    "rate_kib",
                    "start_at",
                    "start",
                    "end",
                    "subtitles",
                    "fit_mb",
                    "parallel",
                    "caption_lang",
                    "update_engine",
                    "gpu",
                    "cookies",
                }
            }
            if tool.id == "download" and not params.get("playlist_preview")
            else {}
        )
        return describe(queue.submit(job_id, folder, tool.id, runner, retry))

    @app.post("/api/pdf/diff", status_code=202)
    async def pdf_diff(request: Request):
        return await start_tool("compare", request)

    @app.post("/api/workflows", status_code=202)
    async def start_workflow(request: Request) -> dict:
        job_id, folder = queue.new_folder()
        try:
            async with request.form(max_files=MAX_FILES) as form:
                steps = parse_steps(registry, await read_json_part(form, "steps", []))
                files = await save_uploads(form, folder)
            if not files:
                steps[0][0].check_files(files)
        except ToolError as exc:
            shutil.rmtree(folder, ignore_errors=True)
            raise HTTPException(422, str(exc)) from exc
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise

        async def runner(context: JobContext) -> None:
            await run_workflow(context, files, steps)

        return describe(queue.submit(job_id, folder, "workflow", runner))

    @app.get("/api/jobs")
    async def list_jobs() -> list[dict]:
        recent = sorted(queue.jobs.values(), key=lambda j: j.created, reverse=True)
        return [describe(job) for job in recent[:30]]

    @app.get("/api/jobs/{job_id}")
    async def read_job(job_id: str) -> dict:
        return describe(find_job(job_id))

    @app.get("/api/jobs/{job_id}/events")
    async def events(job_id: str, request: Request):
        from fastapi.responses import StreamingResponse

        job = find_job(job_id)

        async def stream():
            previous = None
            clock = asyncio.get_running_loop().time
            last = clock()
            while not await request.is_disconnected():
                state = describe(job)
                if state != previous:
                    yield "data: " + json.dumps(state) + "\n\n"
                    previous = state
                    last = clock()
                elif clock() - last >= 15:
                    yield ": keepalive\n\n"
                    last = clock()
                if not job.active:
                    break
                await asyncio.sleep(0.4)

        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.post("/api/reader/translate")
    async def translate_bubble(body: dict):
        import httpx

        source, target, q = body.get("from"), body.get("to"), body.get("q")
        if (
            source not in ("ja", "zh", "en")
            or target not in ("zh", "en", "ms", "ja", "es")
            or not isinstance(q, str)
            or not 0 < len(q.encode()) <= 500
        ):
            raise HTTPException(422, "Check languages and selection.")
        async with httpx.AsyncClient(trust_env=False, timeout=12) as client:
            try:
                async with client.stream(
                    "GET",
                    "https://api.mymemory.translated.net/get",
                    params={"q": q, "langpair": source + "|" + target},
                ) as response:
                    response.raise_for_status()
                    data = bytearray()
                    async for part in response.aiter_bytes():
                        data.extend(part)
                        if len(data) > 65536:
                            raise ValueError()
                    doc = json.loads(data)
                    if doc["responseStatus"] != 200:
                        raise ValueError()
                    return {"text": doc["responseData"]["translatedText"]}
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
                raise HTTPException(502, "Translation unavailable.") from exc

    @app.post("/api/downloader/check")
    async def compatibility(body: dict):
        from routers.downloader import normalize_link, public
        from core.comic import GALLERY, READER
        from urllib.parse import urlsplit

        raw = body.get("url")
        if not isinstance(raw, str) or len(raw) > 4096 or "\n" in raw:
            raise HTTPException(422, "Enter one public link.")
        try:
            url = normalize_link(raw)
            await public(url)
        except ToolError as e:
            raise HTTPException(422, str(e)) from e
        host = urlsplit(url).hostname
        if host in GALLERY | READER:
            return {"site": host, "engine": "Chapter reader"}

        def detect():
            try:
                from yt_dlp.extractor import gen_extractor_classes
            except ImportError:
                return "External downloader · format check unavailable"
            return next(
                (
                    ie.ie_key()
                    for ie in gen_extractor_classes()
                    if ie.suitable(url) and ie.ie_key() != "Generic"
                ),
                "Generic · requires an exposed media link",
            )

        return {"site": host, "engine": await asyncio.to_thread(detect)}

    @app.post("/api/downloader/duplicates")
    def duplicates(links: list[str]):
        from core.history import source_hash

        if len(links) > 200 or any(len(url) > 4096 for url in links):
            raise HTTPException(422, "Check the batch size or link length.")
        try:
            fresh = queue.history.unseen([{"link": url} for url in links])
            keys = {source_hash(row["link"]) for row in fresh}
            return [i for i, url in enumerate(links) if source_hash(url) not in keys]
        except ValueError as exc:
            raise HTTPException(422, "Invalid link.") from exc

    @app.post("/api/jobs/{job_id}/next")
    async def promote_download(job_id: str):
        job = find_job(job_id)
        if not queue.promote(job):
            raise HTTPException(409, "Choose a waiting download.")
        return describe(job)

    @app.post("/api/jobs/{job_id}/pause")
    async def pause_download(job_id: str):
        job = find_job(job_id)
        if (
            job.tool != "download"
            or not job.retry
            or not job.active
            or job.data.get("paused")
        ):
            raise HTTPException(409, "Download is no longer running.")
        job.data["paused"] = True
        queue.cancel(job)
        if job.task:
            await asyncio.gather(job.task, return_exceptions=True)
        return describe(job)

    @app.post("/api/jobs/{job_id}/retry", status_code=202)
    async def retry_download(job_id: str):
        job = find_job(job_id)
        if not job.retry or job.active:
            raise HTTPException(409, "No retry available.")
        params = job.retry.copy()
        params.pop("start_at", None)
        failed = job.data.get("failed_links")
        if failed:
            links = list(
                dict.fromkeys(
                    s.strip() for s in str(params["url"]).splitlines() if s.strip()
                )
            )
            if not isinstance(failed, list) or not all(
                type(i) is int and 0 <= i < len(links) for i in failed
            ):
                raise HTTPException(409, "Invalid retry selection.")
            params["url"] = "\n".join(links[i] for i in failed)
            choices = params.get("item_presets")
            if choices is not None and (
                not isinstance(choices, list) or len(choices) != len(links)
            ):
                raise HTTPException(
                    409, "Retry formats changed. Review the links again."
                )
            if choices:
                params["item_presets"] = [params["item_presets"][i] for i in failed]
        key, folder = queue.new_folder()
        return describe(
            queue.submit(
                key,
                folder,
                "download",
                lambda ctx: registry.tools["download"].handler(ctx, [], params),
                params,
            )
        )

    @app.delete("/api/jobs/{job_id}")
    async def cancel_job(job_id: str) -> dict:
        job = find_job(job_id)
        queue.cancel(job)
        return describe(job)

    @app.get("/api/jobs/{job_id}/files/{index}")
    async def download(job_id: str, index: int) -> FileResponse:
        job = find_job(job_id)
        if not 0 <= index < len(job.files):
            raise HTTPException(404, "File not found.")
        item = job.files[index]
        if (
            item.deleted
            or not is_inside(job.folder, item.path)
            or not item.path.is_file()
        ):
            raise HTTPException(404, "File not found.")
        return FileResponse(item.path, filename=item.name)

    @app.get("/api/jobs/{job_id}/zip")
    async def download_zip(job_id: str) -> FileResponse:
        job = find_job(job_id)
        files = [f for f in job.files if not f.deleted]
        if not files or not all(
            is_inside(job.folder, item.path) and item.path.is_file() for item in files
        ):
            raise HTTPException(404, "This job has no files to download.")
        target = unique_path(job.folder, ".zip")
        await asyncio.to_thread(build_zip, files, target)
        return FileResponse(
            target,
            filename=f"{job.tool}.zip",
            background=BackgroundTask(target.unlink, missing_ok=True),
        )

    @app.get("/icon-{size}.png", include_in_schema=False)
    def icon(size: int) -> Response:
        if size not in SIZES:
            raise HTTPException(404, "Unknown icon size.")
        return Response(icon_png(size), media_type="image/png")

    app.mount(
        "/",
        StaticFiles(directory=STATIC_DIR, html=True, check_dir=False),
        name="static",
    )
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=os.environ.get("GPT_HUB_HOST", "127.0.0.1"),
        port=int(os.environ.get("GPT_HUB_PORT", "8765")),
    )
