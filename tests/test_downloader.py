"""Downloader regression tests. All media is synthesized locally."""

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock
from urllib.parse import urlsplit

import pytest

from core.queue import Job, JobContext, ToolError
from core.settings import SettingsStore
from core.tools_detect import detect_tools
from routers import downloader as dl
from routers._download_media import MissingAudio, compatible_mp4, has_signal, streams


@pytest.fixture
def ctx(tmp_path):
    return JobContext(
        Job("id", "download", tmp_path), SettingsStore(tmp_path), detect_tools()
    )


def media_tools(ctx):
    if not all(ctx.tools.get(tool) for tool in ("ffmpeg", "ffprobe")):
        pytest.skip("Requires FFmpeg and FFprobe")


async def sample(ctx, audio="tone"):
    path = ctx.temp(".mkv")
    cmd = [
        ctx.require("ffmpeg"),
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=160x96:rate=12",
    ]
    if audio:
        source = (
            "sine=frequency=440:sample_rate=48000"
            if audio == "tone"
            else "anullsrc=r=48000"
        )
        cmd += ["-f", "lavfi", "-i", source, "-c:a", "libopus"]
    await ctx.run([*cmd, "-t", "1.5", "-c:v", "libx264", path])
    return path


async def verify_mp4(ctx, path):
    video, audio = await streams(ctx, path)
    assert video["codec_name"] == "h264" and video["pix_fmt"] == "yuv420p"
    assert (
        len(audio) == 1
        and audio[0]["codec_name"] == "aac"
        and audio[0]["profile"] == "LC"
    )
    assert audio[0]["disposition"]["default"] == 1
    assert await has_signal(ctx, path, audio[0])


MANIFEST = b"""<?xml version="1.0" encoding="UTF-8"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" mediaPresentationDuration="PT2S" minBufferTime="PT1S">
<Period duration="PT2S">
<AdaptationSet contentType="video" mimeType="video/mp4" codecs="avc1.64001e">
<Representation id="video" bandwidth="500000" width="160" height="96">
<BaseURL>picture.mp4</BaseURL>
</Representation></AdaptationSet>
<AdaptationSet contentType="audio" mimeType="audio/webm" codecs="opus">
<Representation id="audio" bandwidth="128000" audioSamplingRate="48000">
<BaseURL>sound.webm</BaseURL>
</Representation></AdaptationSet>
</Period></MPD>"""


async def split_streams(ctx):
    video = ctx.temp(".mp4")
    audio = ctx.temp(".webm")
    await ctx.run(
        [
            ctx.require("ffmpeg"),
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=160x96:rate=24",
            "-t",
            "2",
            "-c:v",
            "libx264",
            video,
        ]
    )
    await ctx.run(
        [
            ctx.require("ffmpeg"),
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000",
            "-t",
            "2",
            "-c:a",
            "libopus",
            audio,
        ]
    )
    return {
        "/streams.mpd": ("application/dash+xml", MANIFEST),
        "/picture.mp4": ("video/mp4", video.read_bytes()),
        "/sound.webm": ("audio/webm", audio.read_bytes()),
    }


@pytest.mark.parametrize("filename", ["clip.mkv", "streams.mpd"])
def test_verified_sound_via_real_downloader(ctx, monkeypatch, filename):
    """Supply a generated file to the actual yt-dlp CLI through the job proxy."""
    media_tools(ctx)
    if not ctx.tools.get("yt-dlp"):
        pytest.skip("Requires yt-dlp")

    async def check():
        hits = set()
        if filename == "streams.mpd":
            data = await split_streams(ctx)
        else:
            data = {"/clip.mkv": ("video/x-matroska", (await sample(ctx)).read_bytes())}

        async def serve(reader, writer):
            try:
                request = await reader.readuntil(b"\r\n\r\n")
                key = request.decode().split(" ")[1]
                hits.add(key)
                mime, payload = data[key]
                writer.write(
                    f"HTTP/1.1 200 OK\r\nContent-Type: {mime}\r\nContent-Length: {len(payload)}\r\nConnection: close\r\n\r\n".encode()
                    + payload
                )
                await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()

        async with await asyncio.start_server(serve, "127.0.0.1", 0) as server:

            async def destination(url):
                assert urlsplit(url).hostname == "media.example.invalid"
                return server.sockets[0].getsockname()[:2]

            monkeypatch.setattr(dl, "public", destination)
            await dl.download(
                ctx,
                [],
                {"url": f"http://media.example.invalid/{filename}", "preset": "hd"},
            )
            assert hits == set(data)
            assert ctx.data["download_title"]
            assert ctx.data["download_name"] == ctx.outputs[0].name
            assert len(ctx.outputs) == 1 and ctx.outputs[0].name.endswith(".mp4")
            await verify_mp4(ctx, ctx.outputs[0].path)

    asyncio.run(check())


def test_missing_track_recovered(ctx, monkeypatch):
    media_tools(ctx)

    async def check():
        video = await sample(ctx, None)
        audio = await sample(ctx)
        monkeypatch.setattr(dl, "public", AsyncMock())
        retry = AsyncMock(side_effect=[[video], [audio]])
        monkeypatch.setattr(dl, "retrieve", retry)
        await dl.download(ctx, [], {"url": "https://example.org/test"})
        assert retry.await_count == 2 and retry.await_args.kwargs["audio_retry"]
        await verify_mp4(ctx, ctx.outputs[0].path)

    asyncio.run(check())


def test_silent_track_rejected(ctx):
    media_tools(ctx)

    async def check():
        with pytest.raises(MissingAudio):
            await compatible_mp4(ctx, await sample(ctx, "silent"), "best")

    asyncio.run(check())


def test_download_link_normalization():
    link = dl.normalize_link("www.pornhub.com/view_video.php?share=1&viewkey=abc123")
    assert link == "https://www.pornhub.com/view_video.php?viewkey=abc123&share=1"
    with pytest.raises(ToolError, match="specific video"):
        dl.normalize_link("pornhub.com")
    assert dl.normalize_link("youtu.be/example") == "https://youtu.be/example"
    assert (
        dl.normalize_link("https://example.com/a?k=1&k=2")
        == "https://example.com/a?k=1&k=2"
    )


def test_extractor_matches_share_link():
    ph = pytest.importorskip("yt_dlp.extractor.pornhub")
    assert ph.PornHubIE.suitable(
        dl.normalize_link("www.pornhub.com/view_video.php?share=1&viewkey=abc123")
    )


def test_403_redacted_and_cookies_cleaned(ctx, monkeypatch):
    monkeypatch.setattr(dl, "public", AsyncMock())
    ctx.tools.update({"yt-dlp": "yt-dlp", "ffmpeg": "ffmpeg"})
    cookie = ctx.settings.path.with_name("cookies.txt")
    cookie.write_text("fake")
    copies = []

    async def fail(args, **kwargs):
        copies.append(Path(args[args.index("--cookies") + 1]))
        kwargs["on_line"](
            "ERROR: HTTP Error 403: Forbidden https://example.invalid/?token=secret"
        )
        raise ToolError("secret")

    ctx.run = fail
    with pytest.raises(ToolError, match="refused") as error:
        asyncio.run(
            dl.download(
                ctx,
                [],
                {"url": "https://example.invalid/", "preset": "mp3", "cookies": True},
            )
        )
    assert "secret" not in str(error.value)
    assert cookie.exists() and not copies[0].exists()


def test_batch_partial_success(ctx, monkeypatch):
    clip = ctx.temp(".mp3")
    clip.write_bytes(b"ok")
    mock = AsyncMock(side_effect=[[clip], ToolError("Unavailable")])
    monkeypatch.setattr(dl, "fetch", mock)
    asyncio.run(
        dl.download(
            ctx,
            [],
            {
                "url": "https://a.invalid\nhttps://b.invalid\nhttps://a.invalid",
                "item_presets": ["hd", "m4a"],
            },
        )
    )
    assert len(ctx.outputs) == 1 and mock.await_count == 2
    assert [call.args[1]["preset"] for call in mock.await_args_list] == ["hd", "m4a"]
    with pytest.raises(ToolError, match="format for each"):
        asyncio.run(
            dl.download(ctx, [], {"url": "https://a.invalid", "item_presets": ["bad"]})
        )
    assert "Link 2" in ctx.data["text"] and "Unavailable" in ctx.data["text"]


def test_progress_limit(ctx):
    report = dl.DownloadReport(ctx, dl.Budget(500))
    report.line("HUB_PROGRESS 50 100 100 NA")
    assert "50%" in ctx.job.message
    with pytest.raises(ToolError, match="500 MB"):
        report.line("HUB_PROGRESS 600000000 NA NA NA")


def test_download_size_estimate_is_advisory(ctx):
    report = dl.DownloadReport(ctx, dl.Budget(1))
    report.line("HUB_PROGRESS 524288 NA 512 2097152")
    assert "25%" in ctx.job.message
    report.line("HUB_PROGRESS 1048576 1048576 NA NA")
    with pytest.raises(dl.DownloadLimit, match="1 MB"):
        report.line("HUB_PROGRESS 512 1048577 NA NA")
    with pytest.raises(dl.DownloadLimit, match="1 MB"):
        report.line(
            "\r[download] File is larger than max-filesize (1048577 bytes > 1048576 bytes). Aborting."
        )


def test_batch_remaining_bytes_and_cleanup(ctx, monkeypatch):
    monkeypatch.setenv("GPT_HUB_DESKTOP", "1")
    monkeypatch.setattr(dl, "public", AsyncMock())
    ctx.tools.update({"yt-dlp": "yt-dlp", "ffmpeg": "ffmpeg"})
    sizes = []
    dirs = []

    async def run(args, **kwargs):
        sizes.append(int(args[args.index("--max-filesize") + 1]))
        folder = Path(args[args.index("-o") + 1]).parent
        dirs.append(folder)
        with (folder / "test.mp4").open("wb") as f:
            f.truncate(600 * 1024)

    monkeypatch.setattr(ctx, "run", run)
    asyncio.run(
        dl.download(
            ctx,
            [],
            {
                "url": "https://a.invalid\nhttps://b.invalid",
                "max_mb": "1",
                "preset": "original",
            },
        )
    )
    assert sizes == [dl.MIB, dl.MIB - 600 * 1024]
    assert len(ctx.outputs) == 1 and ctx.outputs[0].path.is_file()
    assert "1 MB batch limit" in ctx.data["text"]
    assert all(not folder.exists() for folder in dirs)


def test_download_limits_and_low_space(ctx, monkeypatch):
    import sys
    from types import SimpleNamespace

    field = next(item for item in dl.TOOLS[0].fields if item["name"] == "max_mb")
    if sys.platform == "win32":
        assert field["default"] == 8192 and field["max"] == 32768
    else:
        assert field["default"] == field["max"] == 500
    with pytest.raises(ToolError, match="max_mb"):
        asyncio.run(
            dl.download(ctx, [], {"url": "https://a.invalid", "max_mb": dl.MAX_MB + 1})
        )
    monkeypatch.setattr(dl.shutil, "disk_usage", lambda _: SimpleNamespace(free=12345))
    with pytest.raises(dl.DownloadLimit, match="Low disk space"):
        asyncio.run(dl.download(ctx, [], {"url": "https://a.invalid"}))


def test_downloader_program_paths_are_absolute(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def relative(tool, **kwargs):
        return "./" + tool if tool in ("deno", "ffmpeg", "ffprobe") else None

    monkeypatch.setattr("core.tools_detect.shutil.which", relative)
    paths = detect_tools()
    for tool in ("deno", "ffmpeg", "ffprobe"):
        assert Path(paths[tool]) == tmp_path / tool


@pytest.mark.parametrize(
    "command",
    [
        r'"C:\GPT Hub\bin\ffmpeg.exe" -version',
        r"ffprobe.exe -version",
        ["ffmpeg", "-version"],
    ],
)
def test_windows_implicit_executable(command):
    from direct_media import guard

    guard("subprocess.Popen", (None, command, None, {}))
    with pytest.raises(PermissionError, match="native media transport"):
        guard(
            "subprocess.Popen",
            (
                None,
                command + ["https://media.invalid/clip"]
                if isinstance(command, list)
                else command + " https://media.invalid/clip",
                None,
                {},
            ),
        )
    guard("subprocess.Popen", (None, r'"C:\GPT Hub\deno.exe" --version', None, {}))


def test_windows_real_helper_startup():
    import subprocess
    import sys

    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys,subprocess,direct_media;sys.addaudithook(direct_media.guard);subprocess.run([sys.executable,'--version'],check=True)",
        ],
        check=True,
        timeout=20,
    )


def test_extractor_messages(ctx):
    for raw, expected in [
        (
            "[PornHub] Redirection detected; the video may be deleted or require login",
            "redirected",
        ),
        ("[PornHub] Unable to download webpage: HTTP Error 404: Not Found", "removed"),
        ("[youtube] Sign in to confirm you are not a bot", "account"),
        (
            "argument should be a str or an os.PathLike object where __fspath__ returns a str, not 'NoneType'",
            "helper",
        ),
    ]:
        report = dl.DownloadReport(ctx, dl.Budget(500))
        report.line("ERROR: " + raw + " ?token=private")
        report.line("WARNING: ffmpeg")
        assert expected in report.error and "private" not in report.error
    assert (
        dl.normalize_link("de.pornhub.com/view_video.php?share=1&amp;viewkey=abc")
        == "https://de.pornhub.com/view_video.php?viewkey=abc&share=1"
    )
    with pytest.raises(ToolError, match="viewkey"):
        dl.normalize_link("https://www.pornhub.com/view_video.php?share=1")


def test_pornhub_public_format_extraction(monkeypatch):
    from types import SimpleNamespace

    ytdlp = pytest.importorskip("yt_dlp")
    ph = pytest.importorskip("yt_dlp.extractor.pornhub")
    url = dl.normalize_link("www.pornhub.com/view_video.php?share=1&amp;viewkey=abc123")
    media = "https://example.invalid/sample_720p_1200k.mp4"
    html = '<h1 class="title">Example</h1><script>var flashvars_1 = {"mediaDefinitions":[{"quality":"720","videoUrl":"https://example.invalid/sample_720p_1200k.mp4"}]};</script>'
    with ytdlp.YoutubeDL({"quiet": True, "no_warnings": True}) as client:
        extractor = ph.PornHubIE(client)
        monkeypatch.setattr(
            extractor,
            "_download_webpage_handle",
            lambda *a, **kw: (html, SimpleNamespace(url=url)),
        )
        monkeypatch.setattr(
            client,
            "urlopen",
            lambda *a, **kw: pytest.fail("Unexpected external request"),
        )
        info = extractor.extract(url)
        assert info["id"] == "abc123"
        assert any(
            fmt["url"] == media and fmt["height"] == 720 for fmt in info["formats"]
        )


def test_playlist_preview_is_bounded_metadata_only(ctx, monkeypatch):
    monkeypatch.setenv("GPT_HUB_DESKTOP", "1")

    async def fake(argv, *, timeout, on_line):
        assert "--flat-playlist" in argv and "--skip-download" in argv
        assert "--cookies" not in argv
        assert argv[-1] == "https://www.youtube.com/playlist?list=PLfixture"
        for i in range(201):
            on_line('HUB_ITEM {"id":"%011d","title":"Synthetic"}' % i)

    ctx.run = fake
    asyncio.run(
        dl.download(
            ctx,
            [],
            dict(
                url="https://youtube.com/playlist?list=PLfixture&extra=yes",
                playlist_preview=True,
            ),
        )
    )
    review = ctx.data["playlist"]
    assert review["capped"] and len(review["items"]) == 200 and not ctx.outputs
    assert review["items"][0]["link"] == "https://www.youtube.com/watch?v=00000000000"
    for url in [
        "https://youtube.com.invalid/?list=foo",
        "https://user@youtube.com/?list=test",
        "https://youtube.com/?list=%2F",
    ]:
        with pytest.raises(ToolError):
            asyncio.run(dl.review_playlist(ctx, url))


def test_strict_1080_selection():
    yt_dlp = pytest.importorskip("yt_dlp")
    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True}) as client:

        def choose(dimensions, mode="exact1080"):
            sources = [
                dict(
                    format_id=str(i),
                    width=w,
                    height=h,
                    vcodec="h264",
                    acodec="aac",
                    ext="mp4",
                    url=f"https://example.invalid/{i}",
                )
                for i, (w, h) in enumerate(dimensions)
            ]
            selector = client.build_format_selector(dl.video_selector(mode))
            return client._select_formats(sources, selector)

        for wh in [(1920, 1080), (1080, 1920)]:
            result = choose([(1280, 720), wh, (3840, 2160)])
            assert (result[0]["width"], result[0]["height"]) == wh
        assert not choose([(720, 1080), (3840, 2160)])
        assert choose([(1280, 720)], "full")[0]["height"] == 720


def test_strict_1080_validates_downloaded_file(ctx):
    media_tools(ctx)

    async def check():
        with pytest.raises(ToolError, match="1080p unavailable"):
            await compatible_mp4(ctx, await sample(ctx), "exact1080")

    asyncio.run(check())


def test_paused_batch_preserves_completed_links(ctx, monkeypatch):
    clip = ctx.temp(".mp4")
    clip.write_bytes(b"ok")
    ctx.data["paused"] = True
    mock = AsyncMock(side_effect=[[clip], asyncio.CancelledError()])
    monkeypatch.setattr(dl, "fetch", mock)
    asyncio.run(
        dl.download(
            ctx, [], {"url": "https://a.invalid\nhttps://b.invalid\nhttps://c.invalid"}
        )
    )
    assert ctx.data["failed_links"] == [1, 2]
    assert ctx.outputs[0].path.read_bytes() == b"ok"


def test_live_download_identity(ctx):
    report = dl.DownloadReport(ctx, dl.Budget(), "hd")
    report.line('HUB_INFO {"title":"Demo 🎬","filename":"C:\\\\temp\\\\demo.webm"}')
    assert ctx.data["download_title"] == "Demo 🎬"
    assert ctx.data["download_name"] == "demo.mp4"
    report.line("HUB_INFO invalid")
    assert ctx.data["download_name"] == "demo.mp4"


def test_phone_download_identity(tmp_path, monkeypatch):
    import json
    import runpy

    engine = runpy.run_path("media/android/engine.py")
    monkeypatch.chdir(tmp_path)
    info = {"title": "测试 / demo", "ext": "webm"}
    engine["progress"]({"status": "downloading", "info_dict": info}, "1080")
    live = json.loads((tmp_path / "identity").read_text())
    assert live == engine["identity"](info, "mp4")
    assert live["name"] == "测试 _ demo.mp4"
