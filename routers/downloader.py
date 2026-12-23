from contextlib import asynccontextmanager
import asyncio, ipaddress, socket, os, re
from urllib.parse import urlsplit
from fastapi import APIRouter, Request, UploadFile, HTTPException
from core.queue import ToolError
from core.registry import Tool
from .pdf_suite import field, select
from ._common import number, choice

router = APIRouter(prefix="/api/settings/cookies")


def jar(request):
    return request.app.state.settings.path.with_name("cookies.txt")


@router.get("")
def status(request: Request):
    return {"saved": jar(request).is_file()}


@router.delete("")
def clear(request: Request):
    jar(request).unlink(missing_ok=True)
    return status(request)


@router.put("")
async def save(request: Request, file: UploadFile):
    content = await file.read(1048577)
    if len(content) > 1048576 or not content.startswith(
        (b"# Netscape HTTP Cookie File", b"# HTTP Cookie File")
    ):
        raise HTTPException(422, "Use Netscape cookies.txt under 1 MB.")
    path = jar(request)
    import tempfile

    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(content)
    os.replace(f.name, path)
    return status(request)


async def public(url):
    try:
        u = urlsplit(url)
        if (
            u.scheme not in ("https", "http")
            or not u.hostname
            or u.username is not None
            or u.port not in (None, 443, 80)
            or "\\" in url
            or re.search(r"[\s\x00-\x1f]", url)
        ):
            raise ValueError()
        addresses = await asyncio.wait_for(
            asyncio.get_running_loop().getaddrinfo(
                u.hostname,
                u.port or (443 if u.scheme == "https" else 80),
                type=socket.SOCK_STREAM,
            ),
            10,
        )
        for *_, addr in addresses:
            ip = ipaddress.ip_address(addr[0])
            if not ip.is_global or ip.is_multicast or ip.is_reserved:
                raise ValueError()
        return addresses[0][-1][:2]
    except (ValueError, OSError, IndexError) as e:
        raise ToolError("Enter a public HTTP or HTTPS address.") from e


async def relay(reader, writer):
    while data := await reader.read(65536):
        writer.write(data)
        await writer.drain()


@asynccontextmanager
async def job_proxy():
    clients = {}

    def accept(reader, writer):
        task = asyncio.create_task(proxy(reader, writer))
        clients[task] = writer
        task.add_done_callback(lambda t: clients.pop(t, None))

    server = await asyncio.start_server(accept, "127.0.0.1", 0)
    try:
        yield server
    finally:
        server.close()
        tasks = list(clients)
        for task in tasks:
            clients[task].transport.abort()
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.wait_for(server.wait_closed(), 5)


async def proxy(client, out):
    upstream = None
    try:
        head = await asyncio.wait_for(client.readuntil(b"\r\n\r\n"), 10)
        first, rest = head.split(b"\r\n", 1)
        method, target, version = first.decode("ascii").split()
        tunnel = method == "CONNECT"
        url = "https://" + target if tunnel else target
        host, port = await public(url)
        remote, upstream = await asyncio.wait_for(
            asyncio.open_connection(host, port), 15
        )
        if tunnel:
            out.write(b"HTTP/1.1 200 OK\r\n\r\n")
        else:
            u = urlsplit(url)
            path = u._replace(
                scheme="", netloc="", fragment="", path=u.path or "/"
            ).geturl()
            upstream.write(f"{method} {path} {version}\r\n".encode() + rest)
        tasks = [
            asyncio.create_task(relay(client, upstream)),
            asyncio.create_task(relay(remote, out)),
        ]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    except Exception:
        out.write(b"HTTP/1.1 403 Forbidden\r\n\r\n")
    finally:
        out.close()
        if upstream:
            upstream.close()


presets = dict(
    best="Best MP4",
    full="1080p MP4",
    hd="720p MP4",
    mp3="MP3 320k",
    opus="Opus",
    wav="Mono WAV 16 kHz",
    subs="Subtitles (SRT)",
    gallery="Image album",
)


async def fetch(ctx, p):
    url = str(p.get("url", "")).strip()
    await public(url)
    mode = choice(p, "preset", "best", tuple(presets))
    folder = ctx.temp_dir()
    gallery = mode == "gallery"
    cmd = (
        [ctx.require("gallery-dl"), "--config-ignore", "--no-part", "-D", folder]
        if gallery
        else [
            ctx.require("yt-dlp"),
            "--ignore-config",
            "--no-playlist",
            "--no-progress",
            "--max-filesize",
            "500M",
            "--ffmpeg-location",
            os.path.dirname(ctx.require("ffmpeg")),
            "-o",
            str(folder / "%(autonumber)s.%(ext)s"),
        ]
    )
    if mode in ("mp3", "opus", "wav"):
        cmd += ["-x", "--audio-format", mode]
        if mode == "mp3":
            cmd += ["--audio-quality", "320K"]
        if mode == "wav":
            cmd += ["--postprocessor-args", "ExtractAudio+ffmpeg_o:-ar 16000 -ac 1"]
    elif mode == "subs":
        cmd += [
            "--skip-download",
            "--write-subs",
            "--write-auto-subs",
            "--convert-subs",
            "srt",
        ]
    elif not gallery:
        limit = {"full": "[height<=1080]", "hd": "[height<=720]"}.get(mode, "")
        cmd += [
            "-f",
            "bv*" + limit + "+ba/b" + limit,
            "--merge-output-format",
            "mp4",
            "--recode-video",
            "mp4",
        ]
    start, end = [number(p, k, 0, 0, 86400) for k in ("start", "end")]
    if start or end:
        if end <= start or gallery or mode == "subs":
            raise ToolError("Choose a valid clip ending after its start.")
        cmd += ["--download-sections", f"*{start}-{end}"]
    cookie = ctx.settings.path.with_name("cookies.txt")
    if p.get("cookies") and cookie.exists():
        temp = ctx.temp(".txt")
        temp.write_bytes(cookie.read_bytes())
        cmd += ["--cookies", temp]
    ctx.progress(10, "Downloading")
    async with job_proxy() as srv:
        try:
            await ctx.run(
                [
                    *cmd,
                    "--proxy",
                    f"http://127.0.0.1:{srv.sockets[0].getsockname()[1]}",
                    "--",
                    url,
                ],
                timeout=1800,
            )
        except ToolError:
            raise ToolError(
                "Download failed. Check URL, format, installed tools and site availability."
            ) from None
        finally:
            if "--cookies" in cmd:
                temp.unlink(missing_ok=True)
    results = [
        f
        for f in folder.rglob("*")
        if f.is_file()
        and f.resolve().is_relative_to(folder.resolve())
        and not f.is_symlink()
        and f.suffix.lower()
        in (
            ".jpg",
            ".jpeg",
            ".webp",
            ".gif",
            ".png",
            ".mp4",
            ".wav",
            ".mp3",
            ".opus",
            ".srt",
        )
    ]
    if (
        not results
        or len(results) > 200
        or sum(f.stat().st_size for f in results) > 524288000
    ):
        raise ToolError("No supported outputs or download limit exceeded.")
    return sorted(results)


async def download(ctx, files, p):
    if files:
        raise ToolError("Enter a URL only.")
    for f in await fetch(ctx, p):
        f.replace(ctx.output(f.name))


TOOLS = [
    Tool(
        "download",
        "Universal Downloader",
        "Download",
        "Public media, clips, subtitles and albums.",
        download,
        accept=(),
        min_files=0,
        fields=[
            field("url", "Public URL"),
            select("preset", "Format", "best", **presets),
            field("start", "Start seconds", "number", 0),
            field("end", "End seconds (0 for entire file)", "number", 0),
            field("cookies", "Use saved cookies", "checkbox", False),
        ],
    )
]
