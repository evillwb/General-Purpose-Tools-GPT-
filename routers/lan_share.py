"""Ephemeral, single-file shares. The LAN app never mounts the Hub router."""

import asyncio
import base64
import io
import ipaddress
import os
import secrets
import socket
import time
from contextlib import nullcontext
from dataclasses import dataclass
from urllib.parse import quote

import uvicorn
from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field, ValidationError
from starlette.datastructures import UploadFile

from core.inbox import inbox
from core.paths import is_inside, safe_filename

router = APIRouter()
public = APIRouter()
LIMIT = (16 if os.getenv("GPT_HUB_LIGHT") == "1" else 64) * 1024**2
NETWORKS = tuple(
    map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
)
HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; form-action 'self'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


def lan(ip):
    return any(ipaddress.ip_address(ip) in network for network in NETWORKS)


def address():
    # Route lookup only. No packet is sent.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))
            ip = probe.getsockname()[0]
            if lan(ip):
                return ip
        except OSError:
            pass
    for *_, addr in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
        if lan(addr[0]):
            return addr[0]
    raise OSError("No LAN address")


def qr(url):
    import qrcode

    out = io.BytesIO()
    qrcode.make(url).save(out, format="PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


@dataclass
class Share:
    name: str
    data: bytes
    expires_at: float
    remaining: int
    pin: str
    failures: int = 0


class Server(uvicorn.Server):
    def capture_signals(self):
        return nullcontext()

    def install_signal_handlers(self):
        pass


class Transfer(Response):
    """Let a started transfer finish even after consuming its last token."""

    async def __call__(self, scope, receive, send):
        manager = scope["app"].state.shares
        manager.transfers += 1
        try:
            await super().__call__(scope, receive, send)
        finally:
            manager.transfers -= 1


class Shares:
    def __init__(self):
        self.items = {}
        self.transfers = 0
        self.lock = asyncio.Lock()
        self.task = None
        self.timer = None

    def prune(self):
        for key, item in list(self.items.items()):
            if item.expires_at <= time.time() or not item.remaining:
                del self.items[key]

    async def expire(self):
        while True:
            await asyncio.sleep(1)
            async with self.lock:
                self.prune()
                if not self.items and not self.transfers:
                    await self.stop()
                    return

    async def stop(self):
        self.items.clear()
        if self.timer and self.timer != asyncio.current_task():
            self.timer.cancel()
            await asyncio.gather(self.timer, return_exceptions=True)
        if self.task:
            self.server.should_exit = True
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None

    async def start(self):
        if self.task and not self.task.done():
            return
        mini = FastAPI(
            docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False
        )
        mini.state.shares = self
        mini.include_router(public)

        @mini.middleware("http")
        async def local(request, call_next):
            if not lan(request.client.host):
                return Response(status_code=403)
            return await call_next(request)

        sock = socket.socket()
        try:
            sock.bind((await asyncio.to_thread(address), 0))
            host, port = sock.getsockname()
            self.base = f"http://{host}:{port}/share/"
            config = uvicorn.Config(
                mini,
                access_log=False,
                log_config=None,
                proxy_headers=False,
                lifespan="off",
                ws="none",
                timeout_graceful_shutdown=3,
                limit_concurrency=12,
            )
            self.server = Server(config)
            self.task = asyncio.create_task(self.server.serve(sockets=[sock]))
            for _ in range(200):
                if self.server.started:
                    break
                if self.task.done():
                    raise OSError
                await asyncio.sleep(0.01)
            if not self.server.started:
                raise OSError
            self.timer = asyncio.create_task(self.expire())
        except BaseException:
            sock.close()
            await self.stop()
            raise


class Options(BaseModel):
    ttl_minutes: int = Field(default=15, ge=5, le=60)
    max_downloads: int = Field(default=1, ge=1, le=100)
    pin: str = Field(default="", pattern=r"^(?:[0-9]{4,6})?$")
    job_id: str | None = Field(default=None, pattern="^[0-9a-f]{32}$")
    file_index: int = Field(default=0, ge=0)
    drop_id: str | None = Field(default=None, pattern="^[0-9a-f]{32}$")


async def read(request, body):
    try:
        args = Options.model_validate({"ttl_minutes": body.get("ttl", 15), **body})
    except (TypeError, AttributeError, ValidationError) as exc:
        raise HTTPException(
            422, "Check the file, minutes, download count and PIN."
        ) from exc
    f = body.get("file")
    if sum((bool(args.job_id), bool(args.drop_id), isinstance(f, UploadFile))) != 1:
        raise HTTPException(422, "Choose one file.")
    state = request.app.state
    if args.job_id:
        job = state.queue.jobs.get(args.job_id)
        if not job or job.status != "done" or args.file_index >= len(job.files):
            raise HTTPException(404, "Unknown output.")
        item = job.files[args.file_index]
        if (
            item.deleted
            or item.path.is_symlink()
            or not is_inside(state.queue.scratch, job.folder)
            or not is_inside(job.folder, item.path)
            or not item.path.is_file()
        ):
            raise HTTPException(404, "Output removed.")
        name = item.name
        with item.path.open("rb") as stream:
            data = await asyncio.to_thread(stream.read, LIMIT + 1)
    elif args.drop_id:
        with inbox(state.settings) as db:
            row = db.execute(
                "SELECT name,data,text FROM inbox WHERE id=?", (args.drop_id,)
            ).fetchone()
        if not row:
            raise HTTPException(404, "Unknown drop.")
        name, data, text = row
        if not name:
            name, data = "note.txt", text.encode()
    else:
        name, data = f.filename, await f.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise HTTPException(413, f"Limit is {LIMIT // 1024**2} MiB per share.")
    return Share(
        safe_filename(name),
        data,
        time.time() + args.ttl_minutes * 60,
        args.max_downloads,
        args.pin,
    )


def info(manager, key, item):
    return {
        "token": key,
        "url": manager.base + key,
        "name": item.name,
        "expires_at": item.expires_at,
        "pin_required": bool(item.pin),
        "remaining": item.remaining,
    }


@router.post("/api/share/create")
async def create(request: Request):
    if "application/json" in request.headers.get("content-type", ""):
        try:
            body = await request.json()
        except ValueError as exc:
            raise HTTPException(422, "Invalid share.") from exc
        item = await read(request, body)
    else:
        async with request.form(max_files=1, max_fields=8) as form:
            item = await read(request, form)
    manager = request.app.state.shares
    async with manager.lock:
        manager.prune()
        if (
            len(manager.items) >= 16
            or sum(len(s.data) for s in manager.items.values()) + len(item.data)
            > 2 * LIMIT
        ):
            raise HTTPException(413, "Revoke a share first.")
        try:
            await manager.start()
        except OSError as exc:
            raise HTTPException(503, "Connect the host to a private IPv4 LAN.") from exc
        key = secrets.token_urlsafe(32)
        result = info(manager, key, item)
        result["qr_svg_or_png"] = await asyncio.to_thread(qr, result["url"])
        manager.items[key] = item
        return result


@router.get("/api/share")
async def listing(request: Request):
    manager = request.app.state.shares
    manager.prune()
    return [info(manager, k, s) for k, s in manager.items.items()]


@router.delete("/api/share/{token}")
async def revoke(request: Request, token: str):
    if not request.app.state.shares.items.pop(token, None):
        raise HTTPException(404, "Share expired.")
    return {"ok": True}


@public.get("/share/{token}")
@public.post("/share/{token}")
async def receive(request: Request, token: str):
    if token not in request.app.state.shares.items:
        return Response(status_code=404, headers=HEADERS)
    pin = ""
    if request.method == "POST":
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > 128:
                return Response(status_code=413)
            raw.extend(chunk)
        import json
        from urllib.parse import parse_qs

        try:
            pin = (
                json.loads(raw).get("pin", "")
                if "application/json" in request.headers.get("content-type", "")
                else parse_qs(raw.decode()).get("pin", [""])[0]
            )
        except (ValueError, AttributeError):
            pin = ""
    # No await between checking and consuming the token.
    manager = request.app.state.shares
    manager.prune()
    item = manager.items.get(token)
    if not item:
        return Response(status_code=404, headers=HEADERS)
    if item.pin:
        if request.method == "GET":
            return HTMLResponse(
                '<meta name="viewport" content="width=device-width"><title>GPT Hub</title><form method="post"><label>Share PIN <input type="password" inputmode="numeric" name="pin" maxlength="6" required></label><button>Download file</button></form>',
                headers=HEADERS,
            )
        if (
            not isinstance(pin, str)
            or not pin.isascii()
            or not secrets.compare_digest(item.pin, pin)
        ):
            item.failures += 1
            if item.failures >= 5:
                del manager.items[token]
                return Response("Share revoked.", 429, headers=HEADERS)
            await asyncio.sleep(0.15 * item.failures)
            return Response(
                "Incorrect PIN. Go back and try again.", 403, headers=HEADERS
            )
    item.remaining -= 1
    manager.prune()
    return Transfer(
        item.data,
        media_type="application/octet-stream",
        headers={
            **HEADERS,
            "Content-Disposition": "attachment; filename*=UTF-8''"
            + quote(item.name, safe=""),
        },
    )


router.include_router(public)
