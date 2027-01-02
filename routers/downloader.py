import asyncio
import ipaddress
import json
import os
import re
import shutil
import socket
import sys
from contextlib import asynccontextmanager, nullcontext
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, UploadFile

from core import settings, vault
from core.queue import ToolError
from core.registry import Tool

from ._common import choice, flag, integer, number
from ._download_media import LIMITS, MissingAudio, compatible_mp4
from .pdf_suite import field, select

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
    if settings.IS_WINDOWS:
        content = vault.protect(content.decode("latin1")).encode("ascii")
    import tempfile

    f = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with f:
            f.write(content)
        os.replace(f.name, path)
    except OSError as exc:
        Path(f.name).unlink(missing_ok=True)
        raise HTTPException(
            503, "Could not save cookies. Check file permissions or locks."
        ) from exc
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
            if (
                not ip.is_global
                or ip.is_multicast
                or ip.is_reserved
                or getattr(ip, "ipv4_mapped", None)
            ):
                raise ValueError()
        return next(
            (a[-1][:2] for a in addresses if a[0] == socket.AF_INET),
            addresses[0][-1][:2],
        )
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
            await out.drain()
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
    except (
        ToolError,
        OSError,
        ValueError,
        asyncio.IncompleteReadError,
        asyncio.LimitOverrunError,
    ):
        out.write(b"HTTP/1.1 403 Forbidden\r\n\r\n")
    finally:
        out.close()
        if upstream:
            upstream.close()


presets = {
    "best": "Best MP4 · H.264 + AAC",
    "full": "Up to 1080p MP4 · H.264 + AAC",
    "exact1080": "1080p only · MP4 · H.264 + AAC",
    "low": "360p MP4",
    "sd": "480p MP4",
    "qhd": "1440p MP4",
    "m4a": "M4A audio",
    "hd": "720p MP4 · H.264 + AAC",
    "uhd": "4K MP4 · H.264 + AAC",
    "original": "Original quality · source codecs",
    "mp3": "MP3 320k",
    "opus": "Opus",
    "wav": "Mono WAV 16 kHz",
    "subs": "Subtitles (SRT)",
    "gallery": "Image album",
    "comic": "Manga chapter · CBZ",
}

MIB = 1024**2
DEFAULT_MB, MAX_MB = (8192, 32768) if sys.platform == "win32" else (500, 500)


class DownloadLimit(ToolError):
    pass


@dataclass(frozen=True)
class Budget:
    # Keep the smaller limit for callers outside Universal Downloader.
    mb: int = 500
    used: int = 0

    @property
    def remaining(self):
        return self.mb * MIB - self.used

    def exceeded(self):
        advice = "Choose a lower resolution or split the batch."
        if self.mb < MAX_MB:
            advice += " You can also increase the download limit."
        return DownloadLimit(
            f"Download would exceed the {self.mb} MB batch limit. {advice}"
        )

    def check(self, size):
        if size > self.remaining:
            raise self.exceeded()


def check_space(folder, needed=0):
    if shutil.disk_usage(folder).free < needed + 256 * MIB:
        raise DownloadLimit(
            "Low disk space. Free space on the GPT Hub drive or choose a smaller video."
        )


MEDIA = {
    ".mp4",
    ".mkv",
    ".mov",
    ".webm",
    ".avi",
    ".flv",
    ".ts",
    ".m4v",
    ".mpeg",
    ".3gp",
}
AUDIO = {".aac", ".wav", ".mp3", ".opus", ".m4a", ".ogg", ".flac", ".weba"}
IMAGES = {".jpg", ".jpeg", ".webp", ".gif", ".png", ".avif"}
ERRORS = [
    (
        ("tunnel connection failed", "unable to connect to proxy"),
        "The network proxy blocked the connection. Check the network before retrying.",
    ),
    (
        ("tls fingerprint",),
        "The site rejected the downloader connection. Try a direct public video link.",
    ),
    (
        (
            "no video could be found in this tweet",
            "no video found. check if this post",
            "broadcast is no longer available",
        ),
        "No public video found on this post. Check that the original video is still available without signing in.",
    ),
    (
        ("only available for registered users", "only works when logged-in"),
        "This page requires an account. Use a public video link or your authorized desktop cookies.",
    ),
    (
        ("os.pathlike object", "winerror 2", "winerror 193", "no module named"),
        "A downloader helper failed to start. Check the app installation.",
    ),
    (
        ("redirection detected",),
        "The site redirected this video. Check the direct video link and whether it needs a login.",
    ),
    (
        ("phantomjs", "requires browser verification", "verify you are human"),
        "This site requires an interactive browser check. The downloader cannot complete it.",
    ),
    (
        ("use the native media transport",),
        "This stream requires a network transfer that desktop mode does not support.",
    ),
    (
        ("public web destinations only",),
        "The site sent a request to a blocked address or port.",
    ),
    (
        ("http error 412", "precondition failed"),
        "The media server refused the stream request. Check the source page and try a fresh link.",
    ),
    (
        ("unsupported codec", "postprocessing failed"),
        "The downloaded tracks could not be combined. Try Original quality.",
    ),
    (("drm protected", "drm-protected", "has drm"), "This media is DRM-protected."),
    (
        (
            "geo-restricted",
            "not available in your country",
            "unavailable in your country",
            "blocked in your region",
            "not available from your location",
        ),
        "The publisher restricts this video in your region.",
    ),
    (
        ("not a bot", "confirm you are human", "confirm you’re human"),
        "The site requested human verification, even for a public link. This does not necessarily mean an account is required. Try later. Changing the resolution will not fix this.",
    ),
    (
        (
            "login required",
            "log in",
            "sign in",
            "use --cookies",
            "private video",
            "age-restricted",
            "age verification",
            "require login",
            "login is required",
            "not a bot",
            "members only",
            "age restricted",
        ),
        "This site requires account access or verification. Check the page in your browser and use authorized cookies if supported.",
    ),
    (
        ("unsupported url", "no suitable extractor"),
        "Unsupported address. Paste a direct public post or video link instead of a homepage.",
    ),
    (
        ("requested format is not available", "no video formats", "no formats found"),
        "This quality is unavailable. Try Best MP4 or another source.",
    ),
    (
        ("http error 429", "429 too many requests", "too many requests"),
        "The site is rate limiting requests. Try again later.",
    ),
    (
        (
            "http error 403",
            "403 forbidden",
            "http error 401",
            "access denied",
            "captcha",
        ),
        "The site refused this request. Check access in your browser or refresh authorized cookies.",
    ),
    (
        (
            "404 not found",
            "http error 404",
            "video unavailable",
            "video is unavailable",
            "has been removed",
        ),
        "The post is unavailable or removed. Check the link.",
    ),
    (
        ("certificate verify failed", "sslerror"),
        "Could not verify the site's security certificate.",
    ),
    (
        (
            "timed out",
            "network is unreachable",
            "unable to download webpage",
            "connection reset",
            "name resolution",
        ),
        "The site could not be reached. Check your connection or try again.",
    ),
    (
        ("javascript runtime", "challenge solving", "nsig extraction"),
        "This site needs an updated JavaScript extractor. Check Deno and yt-dlp EJS.",
    ),
    (
        ("ffmpeg", "ffprobe", "postprocessing:"),
        "Media processing failed. Check FFmpeg and FFprobe or try another preset.",
    ),
    (
        ("unable to extract", "extractor error"),
        "The site returned an unexpected page. Check the link and downloader version.",
    ),
]


class TemporaryDownload(ToolError):
    """Transient transport failure after the extractor's own retries."""


class DownloadReport:
    """Consume CLI output in memory. Only allowlisted messages reach the client."""

    def __init__(self, ctx, budget, mode=None):
        self.mode = mode
        self.budget = budget
        self.ctx = ctx
        self.last_error = False
        self.transient = False
        self.error = None
        self.final_path = None

    def line(self, line):
        if line.startswith("HUB_INFO "):
            try:
                info = json.loads(line[9:])
            except ValueError:
                return
            if not self.mode or not isinstance(info, dict):
                return
            title, name = info.get("title"), info.get("filename")
            if not isinstance(title, str) or not isinstance(name, str):
                return
            clean = r"(?i)https?://\S+|[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]"
            name = re.sub(clean, "", re.split(r"[\\/]", name)[-1])
            if not name or name in (".", ".."):
                return
            if self.mode in LIMITS or self.mode in ("mp3", "wav", "m4a", "opus"):
                ext = "mp4" if self.mode in LIMITS else self.mode
                name = str(Path(name).with_suffix("." + ext))
            self.ctx.data.update(
                download_title=re.sub(clean, " ", title).strip()[:200],
                download_name=name[:240],
            )
        elif line.startswith("HUB_FILE "):
            try:
                value = json.loads(line[9:])
                if isinstance(value, str):
                    self.final_path = Path(value)
            except ValueError:
                pass
        elif line.startswith("HUB_PROGRESS "):
            values = line.split()
            if len(values) == 5 and all(
                re.fullmatch(r"[0-9.eE+-]+|NA", v) for v in values[1:]
            ):
                try:
                    done, total, speed, estimate = (
                        float(v) if v != "NA" else 0 for v in values[1:]
                    )
                    self.budget.check(max(total, done))
                    check_space(self.ctx.job.folder, max(total - done, 0))
                    # HLS estimates can overshoot substantially early in a stream.
                    total = total or estimate
                    fraction = min(1, done / total) if total else 0
                    detail = f"{fraction:.0%}" if total else f"{done / 1048576:.1f} MB"
                    if speed > 0:
                        detail += f" · {speed / 1048576:.1f} MB/s"
                        if total > done:
                            detail += f" · {round((total - done) / speed)}s left"
                    self.ctx.progress(8 + 60 * fraction, "Downloading " + detail)
                except (ValueError, OverflowError):
                    pass
        else:
            lower = line.lower()
            if "larger than max-filesize" in lower:
                raise self.budget.exceeded()
            if (
                "no space left on device" in lower
                or "not enough space on the disk" in lower
            ):
                raise DownloadLimit("Free space on the GPT Hub drive and try again.")
            fatal = lower.startswith(("error:", "typeerror:"))
            if self.last_error and not fatal:
                return
            if not fatal and not lower.startswith(("warning:", "[download]")):
                return
            self.last_error = fatal
            if fatal:
                self.transient = any(
                    t in lower
                    for t in (
                        "http error 502",
                        "http error 503",
                        "http error 504",
                        "connection reset",
                        "timed out",
                        "temporary failure",
                        "network is unreachable",
                    )
                ) and not any(
                    t in lower
                    for t in (
                        "403",
                        "429",
                        "sign in",
                        "login",
                        "private",
                        "verification",
                    )
                )
            for keys, message in ERRORS:
                if any(key in lower for key in keys):
                    self.error = message
                    break


def normalize_link(raw):
    from core.public_video import canonical

    url = str(raw or "").strip()
    if re.search(r"\s", url) and not re.match(r"^https?://\S+\s+https?://", url):
        matches = re.findall(r'https://[^\s<>"\x27，。！？、]+', url)
        if len(matches) == 1 and not url.startswith(("http://", "https://")):
            url = matches[0]
    if re.match(r"^(?:[\w-]+\.)+[a-zA-Z]{2,}(?:/|$)", url):
        url = "https://" + url
    url = canonical(url)
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError as exc:
        raise ToolError("Enter a valid public URL.") from exc
    if re.search(r"(?:^|\.)pornhub\.(com|org|net)$", host):
        page = urlsplit(url)
        if page.path in ("", "/"):
            raise ToolError(
                "Paste a specific video page. The site homepage has no single video."
            )
        if page.path in ("/view_video.php", "/video/show"):
            # The extractor expects viewkey before tracking or sharing parameters.
            parts = page.query.replace("&amp;", "&").split("&")
            key = next(
                (part for part in parts if re.fullmatch("viewkey=[a-z0-9]+", part)),
                None,
            )
            if not key:
                raise ToolError(
                    "The video link is missing a valid viewkey. Copy the complete video page URL."
                )
            parts.remove(key)
            url = page._replace(query="&".join([key, *parts])).geturl()
    return url


def check_results(files, budget):
    if not files:
        raise ToolError(
            "No downloadable media found. Check the link and selected preset."
        )
    if len(files) > 200:
        raise ToolError("Choose at most 200 files per batch.")
    budget.check(sum(f.stat().st_size for f in files))
    return files


def video_selector(mode):
    height = LIMITS.get(mode)
    if not height:
        return "bv*+ba/b/bv"

    # A portrait stream is classified by its width. Keep strict mode free
    # of unrestricted fallbacks, including when dimensions are unknown.
    exact = [
        f"[height={height}][width>=?{height}]",
        f"[width={height}][height>{height}]",
    ]
    selectors = [f"bv*{rule}+ba/b{rule}" for rule in exact]
    if mode == "exact1080":
        return "/".join(selectors + [f"bv{rule}" for rule in exact])
    # yt-dlp's res sort compares the shorter edge (including vertical Shorts).
    limit = f"[height<={height}]"
    portrait = f"[width<={height}][height>{height}]"
    selectors.extend(
        [
            f"bv*{portrait}+ba/b{portrait}",
            f"bv*{limit}+ba/b{limit}/bv{limit}",
            "bv*+ba/b",
        ]
    )
    return "/".join(selectors)


async def retrieve(
    ctx, url, mode, p, budget, scratch, *, audio_retry=False, publisher=None
):
    if scratch is None:
        folder = ctx.temp_dir()
    else:
        folder = scratch / uuid4().hex
        folder.mkdir()
    gallery = mode == "gallery"
    report = DownloadReport(ctx, budget, None if audio_retry else mode)
    if gallery:
        cmd = [ctx.require("gallery-dl"), "--config-ignore", "--no-part", "-D", folder]
        if p.get("rate_kib"):
            cmd += ["--limit-rate", str(integer(p, "rate_kib", 0, 1, 16384)) + "K"]
    else:
        cmd = [
            ctx.require("yt-dlp"),
            "--ignore-config",
            "--no-playlist",
            "--playlist-items",
            "1",
            "--no-simulate",
            "--no-cache-dir",
            "--no-colors",
            "--encoding",
            "utf-8",
            "--max-filesize",
            str(budget.remaining),
            "--socket-timeout",
            "25",
            "--retries",
            "3",
            "--extractor-retries",
            "3",
            "--retry-sleep",
            "http:exp=1:8",
            "--retry-sleep",
            "fragment:exp=1:8",
            "--fragment-retries",
            "3",
            "--abort-on-unavailable-fragments",
            "--ffmpeg-location",
            os.path.dirname(ctx.require("ffmpeg")),
            "--progress",
            "--newline",
            "--progress-delta",
            "0.5",
            "--progress-template",
            "download:HUB_PROGRESS %(progress.downloaded_bytes)s %(progress.total_bytes)s %(progress.speed)s %(progress.total_bytes_estimate)s",
            "--print",
            "before_dl:HUB_INFO %(.{title,filename})j",
            "--print",
            "after_move:HUB_FILE %(filepath)j",
            "--windows-filenames",
            "-o",
            str(folder / "%(title).80B [%(id).24B].%(ext)s"),
        ]
        if p.get("rate_kib"):
            cmd += ["--limit-rate", str(integer(p, "rate_kib", 0, 1, 16384)) + "K"]
        if (
            mode in LIMITS
            and mode != "exact1080"
            and re.fullmatch(
                r"(?:[a-z0-9-]+\.)*(?:youtube\.com|youtu\.be|pornhub\.(?:net|org|com)|xhamster\d*\.(?:com|one|desi)|xvideos\.com|vimeo\.com|dailymotion\.com)",
                urlsplit(url).hostname or "",
            )
        ):
            cmd += ["--check-formats"]
        if publisher:
            # Recheck the publisher against the full metadata before any transfer.
            cmd += [
                "--match-filters",
                f"channel_id='{publisher}' & availability=public & duration>=300 & duration<=5400 & !is_live",
            ]
        if ctx.tools.get("deno"):
            cmd += ["--js-runtimes", "deno:" + ctx.tools["deno"]]
        if audio_retry:
            cmd += ["-f", "ba/b"]
        elif mode in ("mp3", "m4a", "opus", "wav"):
            cmd += ["-f", "ba/b", "-x", "--audio-format", mode]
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
        else:
            selector = video_selector(mode)
            cmd += ["-f", selector, "--merge-output-format", "mkv"]
            if mode in LIMITS:
                cmd += ["-S", "res,vcodec:h264,acodec:aac"]
    start, end = [number(p, k, 0, 0, 86400) for k in ("start", "end")]
    desktop = os.getenv("GPT_HUB_DESKTOP") == "1"
    video = mode in LIMITS or mode == "original"
    smart = integer(p, "fit_mb", 0, 0, MAX_MB) if video and not audio_retry else 0
    captions = video and not audio_retry and flag(p, "subtitles") and not (start or end)
    if not gallery:
        if not p.get("rate_kib") and flag(p, "parallel", True):
            cmd += [
                "--concurrent-fragments",
                "2" if os.getenv("GPT_HUB_LIGHT") == "1" else "4",
            ]
        if captions:
            language = choice(
                p,
                "caption_lang",
                "en",
                ("en", "zh", "ja", "ko", "ms", "es", "fr", "de", "id"),
            )
            cmd += [
                "--write-subs",
                "--write-auto-subs",
                "--sub-langs",
                language + ".*",
                "--convert-subs",
                "srt",
            ]
    if smart and not desktop:
        raise ToolError(
            "Smart video size requires the packaged desktop or Android app."
        )
    if start or end:
        if end <= start or gallery or mode == "subs":
            raise ToolError("Choose a valid clip ending after its start.")
        if not desktop:
            cmd += ["--download-sections", f"*{start}-{end}"]
    cookie = ctx.settings.path.with_name("cookies.txt")
    temp = None
    try:
        if flag(p, "cookies"):
            if not cookie.is_file():
                raise ToolError(
                    "Add an authorized cookies.txt in Settings or turn off saved cookies."
                )
            temp = ctx.temp(".txt")
            content = cookie.read_bytes()
            if content.startswith(b"dpapi:"):
                try:
                    content = vault.reveal(content.decode("ascii")).encode("latin1")
                except (ValueError, OSError, AttributeError) as exc:
                    raise ToolError(
                        "Cannot unlock saved cookies. Upload cookies.txt again."
                    ) from exc
            temp.write_bytes(content)
            cmd += ["--cookies", temp]
        async with nullcontext() if desktop else job_proxy() as srv:
            if desktop:
                helper = Path(__file__).resolve().parents[1] / "direct_media.py"
                cmd = [
                    sys.executable,
                    "-B",
                    helper,
                    "gallery_dl" if gallery else "yt_dlp",
                    *(
                        ["--hub-fit", str(min(smart * MIB, budget.remaining))]
                        if smart
                        else []
                    ),
                    *(
                        [
                            "--hub-update",
                            str(ctx.settings.path.with_name("video-engine")),
                        ]
                        if not gallery and flag(p, "update_engine")
                        else []
                    ),
                    *cmd[1:],
                ]
                if not gallery:
                    cmd += [
                        "--proxy",
                        "",
                        "--downloader",
                        "native",
                        "--no-remote-components",
                    ]
            else:
                cmd += [
                    "--proxy",
                    f"http://127.0.0.1:{srv.sockets[0].getsockname()[1]}",
                ]
            try:
                await ctx.run(
                    [
                        *cmd,
                        "--",
                        url,
                    ],
                    timeout=21600 if budget.mb > 500 else 1800,
                    on_line=report.line,
                )
            except ToolError as exc:
                if isinstance(exc, DownloadLimit) or "did not finish" in str(exc):
                    raise
                host = urlsplit(url).hostname or ""
                label = (
                    "YouTube"
                    if re.search(r"(?:^|\.)(?:youtube\.com|youtu\.be)$", host)
                    else "Pornhub"
                    if re.search(r"(?:^|\.)pornhub\.(?:com|org|net)$", host)
                    else "Downloader"
                )
                reason = report.error or (
                    str(exc).split("). ", 1)[-1]
                    if " failed (exit " in str(exc)
                    else "Media extraction failed. Try a direct video link or select a different format."
                )
                error = TemporaryDownload if report.transient else ToolError
                raise error(f"{label} · {reason}") from None
    finally:
        if temp:
            temp.unlink(missing_ok=True)

    extensions = (
        IMAGES
        if gallery
        else {".srt"}
        if mode == "subs"
        else MEDIA | AUDIO
        if audio_retry
        else MEDIA
        if mode in LIMITS or mode == "original"
        else {"." + mode}
    )
    paths = sorted(
        f
        for f in folder.rglob("*")
        if f.is_file()
        and f.stat().st_size
        and f.suffix.lower() in extensions
        and not f.is_symlink()
        and f.resolve().is_relative_to(folder.resolve())
    )
    if not paths and report.error:
        raise ToolError(report.error)
    if publisher and mode != "subs" and not paths:
        raise ToolError(
            "The public episode or publisher could not be verified. Try a different release."
        )
    if mode == "subs" and not paths:
        raise ToolError(
            "No separate subtitles found. Captions may be part of the picture. Try a video preset."
        )
    if not gallery and mode != "subs":
        if report.final_path:
            paths = [f for f in paths if f == report.final_path]
        elif len(paths) > 1:
            raise ToolError(
                "The downloader returned separate files without completing the merge."
            )
    check_results(paths, budget)
    if desktop and end:
        source = paths[0]
        clipped = ctx.temp(source.suffix)
        await ctx.run(
            [
                ctx.require("ffmpeg"),
                "-nostdin",
                "-y",
                "-protocol_whitelist",
                "file,pipe",
                "-ss",
                str(start),
                "-i",
                source,
                "-t",
                str(end - start),
                "-c",
                "copy",
                clipped,
            ]
        )
        clipped.replace(source)
    if captions:
        paths += sorted(
            f
            for f in folder.glob("*.srt")
            if f.is_file() and not f.is_symlink() and f.stat().st_size
        )
    if smart and paths and paths[0].stat().st_size > smart * MIB:
        raise ToolError(
            "Final video exceeds the smart size limit. Choose a smaller resolution."
        )
    return check_results(paths, budget)


async def chapter(ctx, url, p, budget, scratch):
    from core.comic import checked, ComicError

    try:
        page = checked(url)
    except ComicError as exc:
        raise ToolError(str(exc)) from exc
    if any(number(p, key, 0, 0, 86400) for key in ("start", "end")) or flag(
        p, "cookies"
    ):
        raise ToolError("Turn off cookies and clip times for public chapters.")
    slug = re.sub("[^a-zA-Z0-9.-]+", "-", page.path).strip("-")[-48:] or "pages"
    output = (scratch or ctx.temp_dir()) / f"Chapter-{slug}.cbz"
    helper = Path(__file__).resolve().parents[1] / "core" / "comic.py"
    problem = None

    def line(message):
        nonlocal problem
        if message.startswith("READER "):
            problem = message[7:][:200]
        match = re.fullmatch(r"PAGE (\d+) (\d+)", message)
        if match:
            current, total = map(int, match.groups())
            ctx.progress(5 + 90 * current / total, f"Saving page {current} of {total}")

    try:
        await ctx.run(
            [
                sys.executable,
                "-B",
                helper,
                url,
                output,
                budget.remaining,
                integer(p, "rate_kib", 0, 0, 16384),
            ],
            timeout=21600,
            on_line=line,
        )
    except ToolError as exc:
        if problem:
            raise ToolError(problem) from exc
        raise
    if not output.is_file():
        raise ToolError("No chapter archive was created.")
    budget.check(output.stat().st_size)
    return [output]


async def fetch(ctx, p, *, budget=Budget(), scratch=None, publisher=None):
    url = normalize_link(p.get("url"))
    await public(url)
    mode = choice(p, "preset", "full", tuple(presets))
    if urlsplit(url).hostname in ("onlyfans.com", "www.onlyfans.com") and urlsplit(
        url
    ).path in ("", "/"):
        raise ToolError(
            "OnlyFans homepages are not videos. Use a direct public file. Subscription posts are unsupported."
        )
    from core.comic import GALLERY, READER

    if publisher is None and (
        mode == "comic"
        or (
            urlsplit(url).hostname in GALLERY | READER
            and not urlsplit(url).path.lower().endswith((".zip", ".cbz", ".pdf"))
        )
    ):
        return await chapter(ctx, url, p, budget, scratch)
    if mode in LIMITS:
        ctx.require("ffprobe")
    ctx.progress(5, "Finding formats")
    files = await retrieve(ctx, url, mode, p, budget, scratch, publisher=publisher)
    if mode not in LIMITS:
        return files
    source = files[0]
    check_space(source.parent, source.stat().st_size)
    gpu = flag(p, "gpu")
    try:
        target = await compatible_mp4(ctx, source, mode, gpu)
    except MissingAudio:
        ctx.progress(93, "Retrying with a separate audio stream")
        try:
            audio = (
                await retrieve(
                    ctx,
                    url,
                    mode,
                    p,
                    budget,
                    scratch,
                    audio_retry=True,
                    publisher=publisher,
                )
            )[0]
            target = await compatible_mp4(ctx, source, mode, gpu, audio)
        except DownloadLimit:
            raise
        except ToolError as exc:
            raise ToolError(
                "No usable audio after retry. For a silent source choose Original quality. "
                + str(exc)
            ) from None
    result = source.with_suffix(".mp4")
    target.replace(result)
    cap = integer(p, "fit_mb", 0, 0, MAX_MB) * MIB
    if cap and result.stat().st_size > cap:
        raise ToolError(
            "Converted video exceeds the smart size limit. Choose a smaller resolution."
        )
    return check_results([result, *files[1:]], budget)


def playlist_key(raw):
    try:
        page = urlsplit(raw)
        key = parse_qs(page.query).get("list", [""])[0]
        valid = (
            page.scheme == "https"
            and page.port in (None, 443)
            and page.username is None
            and re.fullmatch(
                r"(?:[a-z0-9-]+\.)*(?:youtube\.com|youtu\.be)",
                page.hostname or "",
            )
            and re.fullmatch(r"[a-zA-Z0-9_-]{2,100}", key)
        )
    except ValueError:
        valid = False
    if not valid:
        raise ToolError("Paste a public YouTube playlist URL.")
    return key


async def review_playlist(ctx, raw):
    key = playlist_key(raw)
    rows = {}
    count = 0

    def line(value):
        nonlocal count
        if not value.startswith("HUB_ITEM "):
            return
        count += 1
        if count > 200:
            return
        try:
            entry = json.loads(value[9:])
        except ValueError:
            return
        video = entry.get("id", "")
        title = entry.get("title") or video
        if (
            re.fullmatch(r"[A-Za-z0-9_-]{11}", video)
            and entry.get("availability") in (None, "public", "unlisted")
            and title not in ("[Private video]", "[Deleted video]")
        ):
            rows[video] = {
                "title": title[:140],
                "link": "https://www.youtube.com/watch?v=" + video,
            }

    desktop = os.getenv("GPT_HUB_DESKTOP") == "1"
    async with nullcontext() if desktop else job_proxy() as srv:
        cmd = (
            [
                sys.executable,
                "-B",
                Path(__file__).resolve().parents[1] / "direct_media.py",
                "yt_dlp",
            ]
            if desktop
            else [ctx.require("yt-dlp")]
        )
        cmd += [
            "--ignore-config",
            "--no-remote-components",
            "--proxy",
            "" if desktop else f"http://127.0.0.1:{srv.sockets[0].getsockname()[1]}",
            "--encoding",
            "utf-8",
            "--flat-playlist",
            "--playlist-end",
            "201",
            "--skip-download",
            "--print",
            "HUB_ITEM %(.{id,title,availability})j",
            "--",
            "https://www.youtube.com/playlist?list=" + key,
        ]
        await ctx.run(cmd, timeout=120, on_line=line)
    if not rows:
        raise ToolError("No accessible videos found in that playlist.")
    ctx.data["playlist"] = {
        "items": list(rows.values()),
        "capped": count > 200,
        "skipped": min(count, 200) - len(rows),
    }


async def download(ctx, files, p, *, publisher=None):
    if files:
        raise ToolError("Enter a URL only.")
    urls = list(
        dict.fromkeys(
            line.strip() for line in str(p.get("url", "")).splitlines() if line.strip()
        )
    )
    if publisher is None and flag(p, "playlist_preview"):
        if len(urls) != 1:
            raise ToolError("Paste one playlist URL.")
        return await review_playlist(ctx, urls[0])
    if not 1 <= len(urls) <= 200:
        raise ToolError("Enter one to 200 media URLs, one per line.")
    selections = p.get("item_presets")
    if selections is not None and (
        not isinstance(selections, list)
        or len(selections) != len(urls)
        or any(not isinstance(mode, str) or mode not in presets for mode in selections)
    ):
        raise ToolError("Choose a valid format for each selected link.")
    results = []
    errors = []
    total = 0
    limit_mb = integer(p, "max_mb", DEFAULT_MB, 1, MAX_MB)
    for i, url in enumerate(urls):
        ctx.data.pop("download_title", None)
        ctx.data.pop("download_name", None)
        ctx.set_range(100 * i / len(urls), 100 * (i + 1) / len(urls))
        try:
            budget = Budget(limit_mb, total)
            budget.check(1)
            check_space(ctx.job.folder)
            # Discard partial streams and intermediate copies after each link.
            with TemporaryDirectory(
                dir=ctx.job.folder, ignore_cleanup_errors=True
            ) as scratch:
                params = {**p, "url": url}
                if selections is not None:
                    params["preset"] = selections[i]
                for attempt in range(3):
                    try:
                        items = await fetch(
                            ctx,
                            params,
                            budget=budget,
                            scratch=Path(scratch),
                            publisher=publisher[url]
                            if isinstance(publisher, dict)
                            else publisher,
                        )
                        break
                    except TemporaryDownload:
                        if attempt == 2:
                            raise
                        delay = 2 ** (attempt + 1)
                        ctx.progress(
                            0, f"Link {i + 1} · Retrying in {delay}s ({attempt + 1}/2)"
                        )
                        await asyncio.sleep(delay)
                size = sum(f.stat().st_size for f in items)
                budget.check(size)
                if len(ctx.outputs) + len(items) > 200:
                    raise ToolError("Choose at most 200 files per batch.")
                total += size
                for f in items:
                    f.replace(ctx.output(f.name))
                    if f == items[0] and "download_title" in ctx.data:
                        ctx.data["download_name"] = ctx.outputs[-1].name
                    from core.history import source_hash

                    ctx.outputs[-1].source_hash = source_hash(url)
            if len(urls) > 1:
                results.append(f"Link {i + 1} · {len(items)} saved")
                if i + 1 < len(urls) and ctx.checkpoint:
                    ctx.checkpoint(
                        ctx.data.get("failed_links", []) + list(range(i + 1, len(urls)))
                    )
        except asyncio.CancelledError:
            if not ctx.data.get("paused"):
                raise
            # Completed items are already in ctx.outputs. Commit those and
            # carry only interrupted, pending and previously failed links forward.
            ctx.data.setdefault("failed_links", []).extend(range(i, len(urls)))
            return
        except ToolError as exc:
            if len(urls) == 1:
                raise
            ctx.data.setdefault("failed_links", []).append(i)
            errors.append(f"Link {i + 1} · {exc}")
    if errors and not results:
        raise ToolError("\n".join(errors))
    if len(urls) > 1:
        ctx.data["text"] = "\n".join(results + errors)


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
            field(
                "url", "Public link, YouTube playlist or up to 200 links", "textarea"
            ),
            select("preset", "Format", "full", **presets),
            field(
                "max_mb",
                f"Download limit per batch (MB, up to {MAX_MB})",
                "number",
                DEFAULT_MB,
                min=1,
                max=MAX_MB,
            ),
            *(
                [
                    field(
                        "fit_mb",
                        "Smart video size per file (MB, 0 disables)",
                        "number",
                        0,
                        min=0,
                        max=MAX_MB,
                    ),
                    field(
                        "update_engine",
                        "Update yt-dlp from PyPI daily on use (installs separate code)",
                        "checkbox",
                        False,
                    ),
                ]
                if os.getenv("GPT_HUB_DESKTOP") == "1"
                else []
            ),
            field("parallel", "Accelerate segmented downloads", "checkbox", True),
            field(
                "subtitles", "Save available SRT beside full videos", "checkbox", False
            ),
            select(
                "caption_lang",
                "Subtitle language",
                "en",
                en="English",
                zh="Chinese",
                ja="Japanese",
                ko="Korean",
                ms="Malay",
                es="Spanish",
                fr="French",
                de="German",
                id="Indonesian",
            ),
            field("start", "Start seconds", "number", 0),
            field("end", "End seconds (0 for entire file)", "number", 0),
            field(
                "gpu",
                "Use NVIDIA graphics for video conversion when available",
                "checkbox",
                False,
            ),
            field("cookies", "Use saved cookies", "checkbox", False),
        ],
    )
]
