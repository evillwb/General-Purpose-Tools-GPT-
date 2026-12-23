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
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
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
from core.workflow import parse_steps, run_workflow

VERSION = "3.0.0"
STATIC_DIR = BASE_DIR / "static"
MAX_UPLOAD = int(os.environ.get("GPT_HUB_MAX_UPLOAD_MB", "500")) * 1024 * 1024
MAX_FILES = 200
CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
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


def create_app(data_dir: Path | None = None, scratch_dir: Path | None = None) -> FastAPI:
    store = SettingsStore(data_dir or settings_module.default_data_dir())
    tools = detect_tools()
    queue = JobQueue(scratch_dir or settings_module.default_scratch_dir(), store, tools)
    registry = Registry()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        from routers.shuttle import cleanup
        shelf = asyncio.create_task(cleanup(store))
        sweeper = asyncio.create_task(queue.sweep_forever())
        try:
            yield
        finally:
            shelf.cancel()
            await asyncio.gather(shelf,return_exceptions=True)
            sweeper.cancel()
            with suppress(asyncio.CancelledError):
                await sweeper
            await queue.shutdown()

    app = FastAPI(title="GPT // General Purpose Tools", version=VERSION, lifespan=lifespan)
    app.state.settings = store
    app.state.queue = queue
    app.state.registry = registry
    app.include_router(settings_module.router)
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
            if request.headers.get("tailscale-user-login","").casefold() != login:
                return JSONResponse({"detail":"Private device access only."},403)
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
            response.headers.setdefault("Content-Security-Policy", CSP)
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
                files = await save_uploads(form, folder)
            tool.check_files(files)
        except ToolError as exc:
            shutil.rmtree(folder, ignore_errors=True)
            raise HTTPException(422, str(exc)) from exc
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise

        async def runner(context: JobContext) -> None:
            await tool.handler(context, files, params)

        return describe(queue.submit(job_id, folder, tool.id, runner))

    @app.post("/api/workflows", status_code=202)
    async def start_workflow(request: Request) -> dict:
        job_id, folder = queue.new_folder()
        try:
            async with request.form(max_files=MAX_FILES) as form:
                steps = parse_steps(registry, await read_json_part(form, "steps", []))
                files = await save_uploads(form, folder)
            if not files:
                raise ToolError("Add at least one file.")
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
        if not is_inside(job.folder, item.path) or not item.path.is_file():
            raise HTTPException(404, "File not found.")
        return FileResponse(item.path, filename=item.name)

    @app.get("/api/jobs/{job_id}/zip")
    async def download_zip(job_id: str) -> FileResponse:
        job = find_job(job_id)
        if not job.files or not all(is_inside(job.folder, item.path) and item.path.is_file() for item in job.files):
            raise HTTPException(404, "This job has no files to download.")
        target = unique_path(job.folder, ".zip")
        await asyncio.to_thread(build_zip, job.files, target)
        return FileResponse(target, filename=f"{job.tool}.zip", background=BackgroundTask(target.unlink, missing_ok=True))

    @app.get("/icon-{size}.png", include_in_schema=False)
    def icon(size: int) -> Response:
        if size not in SIZES:
            raise HTTPException(404, "Unknown icon size.")
        return Response(icon_png(size), media_type="image/png")

    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True, check_dir=False), name="static")
    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=os.environ.get("GPT_HUB_HOST", "127.0.0.1"),
        port=int(os.environ.get("GPT_HUB_PORT", "8765")),
    )
