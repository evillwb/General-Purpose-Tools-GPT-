"""Offline fixtures for copied links, public sources, retries and queue recovery."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from test_pass1 import make_queue

from core import public_video as video
from routers import downloader as dl


@pytest.mark.parametrize(
    "source,target",
    [
        (
            "https://m.bilibili.com/video/BV1xx411c7mD?p=3&ref=xx",
            "https://www.bilibili.com/video/BV1xx411c7mD?p=3",
        ),
        (
            "https://www.iesdouyin.com/share/video/123456789/",
            "https://www.douyin.com/video/123456789",
        ),
        (
            "https://www.douyin.com/?modal_id=123456789",
            "https://www.douyin.com/video/123456789",
        ),
        (
            "https://mobile.twitter.com/name/status/123/video/2?t=a",
            "https://x.com/i/status/123/video/2",
        ),
        (
            "https://instagram.com/user/reels/Example/",
            "https://www.instagram.com/reel/Example/",
        ),
        (
            "https://m.tiktok.com/@name/video/123?share=x",
            "https://www.tiktok.com/@name/video/123",
        ),
    ],
)
def test_copied_share(source, target):
    assert dl.normalize_link("抖音 分享 " + source + " 复制") == target
    assert video.canonical(target) == target


def test_public_page_sources(monkeypatch):
    url = "https://cdn.example.org/public.mp4?sig=abc"
    page = f'''source720 = "{url}"; file: 'https://localhost/f.mp4';
        source = 'https://127.0.0.1/a.mp4'; file: 'https://user@example.com/f.mp4';
        file: 'https://[::ffff:192.168.1.2]/f.mp4'; hlsUrl: 'http://example.org/video.m3u8' '''
    assert video.public_sources(page) == [url]
    assert video.public_sources(page + '<video controlslist="nodownload">') == []
    assert video.canonical(url) == url
    fake = "https://m.bilibili.com.example.org/video/BV1xx411c7mD"
    assert video.canonical(fake) == fake
    generic = pytest.importorskip("yt_dlp.extractor.generic").GenericIE
    monkeypatch.setattr(generic, "_extract_embeds", lambda *a, **k: [])
    monkeypatch.setattr(generic, "_real_extract", generic._real_extract)
    video.enable_share_links()
    ie = generic()
    assert (
        ie._extract_embeds("https://missav.ws/sample", page)[0]["formats"][0]["url"]
        == url
    )
    assert not ie._extract_embeds("https://missav.ws.example.org/sample", page)


def test_run_next_keeps_running_download(tmp_path):
    async def run():
        q = make_queue(tmp_path)
        gate = asyncio.Event()
        order = []

        async def wait(ctx):
            order.append(ctx.job.id)
            await gate.wait()

        a, b, c, d = [q.submit(*q.new_folder(), "download", wait) for _ in range(4)]
        await asyncio.sleep(0)
        assert order == [a.id] and q.position(d) == 3
        assert not q.promote(a)
        assert q.promote(d) and q.position(d) == 1 and q.position(b) == 2
        q.cancel(c)
        gate.set()
        await asyncio.gather(a.task, b.task, c.task, d.task, return_exceptions=True)
        assert order == [a.id, d.id, b.id]
        assert not q.turns

    asyncio.run(run())


def test_batch_recovery_and_retry(tmp_path, monkeypatch):
    async def run():
        q = make_queue(tmp_path)
        params = {"url": "https://example.org/first\nhttps://example.org/second"}
        seen = []
        delay = AsyncMock()
        monkeypatch.setattr(
            dl,
            "asyncio",
            SimpleNamespace(sleep=delay, CancelledError=asyncio.CancelledError),
        )

        async def fetch(ctx, p, *, scratch, **kwargs):
            seen.append(p["url"])
            if len(seen) < 3:
                raise dl.TemporaryDownload("timeout")
            if len(seen) == 4:
                recovered = make_queue(tmp_path)
                j = recovered.jobs[ctx.job.id]
                assert j.data == {"paused": True, "failed_links": [1]}
                assert j.files[0].path.read_bytes() == b"test"
                assert j.files[0].history_id and j.retry == params
                assert not recovered.history.unseen([{"link": seen[0]}])
            path = scratch / "item.mp4"
            path.write_bytes(b"test")
            return [path]

        monkeypatch.setattr(dl, "fetch", fetch)
        job = q.submit(
            *q.new_folder(),
            "download",
            lambda ctx: dl.download(ctx, [], params),
            params.copy(),
        )
        await job.task
        assert job.status == "done", job.error
        assert len(job.files) == 2 and len(seen) == 4
        assert [c.args[0] for c in delay.await_args_list] == [2, 4]

    asyncio.run(run())
