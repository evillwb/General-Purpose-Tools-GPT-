import asyncio, pytest
from routers.downloader import public, download
from core.queue import ToolError


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "file:///x",
        "https://[::1]",
        "http://100.82.84.11",
        "http://user@host/",
    ],
)
def test_private(url):
    with pytest.raises(ToolError):
        asyncio.run(public(url))


def test_download(tmp_path, monkeypatch):
    from unittest.mock import AsyncMock
    from core.queue import JobContext, Job
    from core.settings import SettingsStore
    from pathlib import Path

    monkeypatch.setattr("routers.downloader.public", AsyncMock())
    ctx = JobContext(
        Job("x", "download", tmp_path),
        SettingsStore(tmp_path),
        {"ffmpeg": "bin/ffmpeg", "yt-dlp": "yt-dlp"},
    )

    async def run(cmd, **kwargs):
        assert "--proxy" in cmd and cmd[-2] == "--" and "--audio-quality" in cmd
        Path(cmd[cmd.index("-o") + 1]).with_name("demo.mp3").write_bytes(b"x")

    ctx.run = run
    asyncio.run(download(ctx, [], {"url": "https://example.org", "preset": "mp3"}))
    assert ctx.outputs[0].path.read_bytes() == b"x"


def test_proxy_releases_idle_connections():
    from routers.downloader import job_proxy

    async def scenario():
        async with job_proxy() as srv:
            reader, writer = await asyncio.open_connection(
                "127.0.0.1", srv.sockets[0].getsockname()[1]
            )
            await asyncio.sleep(0.05)
        writer.close()
        try:
            await writer.wait_closed()
        except ConnectionError:
            pass

    asyncio.run(asyncio.wait_for(scenario(), 3))
