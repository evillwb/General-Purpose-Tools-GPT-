import asyncio
import json
from zipfile import ZipFile
from unittest.mock import AsyncMock
import pytest
from core import comic
from core.public_video import bind_page
from core.queue import ToolError
from routers import downloader as dl
from test_downloader import ctx as ctx


def test_chapter_order(tmp_path, monkeypatch):
    url = "https://mangafire.to/read/series/chapter-3"
    images = {
        "https://mangafire.to/2": b"\xff\xd8\xff2",
        "https://mangafire.to/1": b"\xff\xd8\xff1",
    }
    page = b'<img src="/logo"><div class="reader"><img data-src="/2"><img src="/1"><img src="/1"></div>'
    monkeypatch.setattr(
        comic,
        "fetch",
        lambda link, *args, **kwargs: (page if link == url else images[link], link),
    )
    out = tmp_path / "chapter.cbz"
    events = []
    comic.archive(url, out, 10000, 0, lambda i, n: events.append((i, n)))
    with ZipFile(out) as z:
        assert z.namelist() == ["0001.jpg", "0002.jpg"]
        assert z.read("0001.jpg") == images["https://mangafire.to/2"]
    assert events == [(1, 2), (2, 2)]


def test_gallery_and_no_partial(tmp_path, monkeypatch):
    metadata = json.dumps(
        {"id": 123, "media_id": "456", "images": {"pages": [{"t": "p"}, {"t": "w"}]}}
    ).encode()
    url = "https://nhentai.net/g/123/"
    monkeypatch.setattr(
        comic,
        "fetch",
        lambda link, *args, **kwargs: (
            metadata if "/api/" in link else b"<html>denied</html>",
            link,
        ),
    )
    assert comic.pages(url, 0) == [
        "https://i.nhentai.net/galleries/456/1.png",
        "https://i.nhentai.net/galleries/456/2.webp",
    ]
    with pytest.raises(comic.ComicError, match="supported image"):
        comic.archive(url, tmp_path / "out.cbz", 10000, 0, lambda *_: None)
    assert not list(tmp_path.iterdir())
    with pytest.raises(comic.ComicError, match="size limit"):
        comic.archive(url, tmp_path / "out.cbz", 100, 0, lambda *_: None)


def test_reader_restrictions():
    for link in (
        "http://example.org/",
        "file:///a",
        "https://name@host.com",
        "https://example.org:8443/",
    ):
        with pytest.raises(comic.ComicError):
            comic.checked(link)
    for ip in ("::1", "127.0.0.1", "10.0.0.1", "169.254.169.254", "::ffff:127.0.0.1"):
        with pytest.raises(PermissionError):
            comic.guard("socket.connect", (None, (ip, 443)))


def test_desktop_download(ctx, monkeypatch):
    monkeypatch.setattr(dl, "public", AsyncMock())

    async def fake(cmd, timeout, on_line):
        assert cmd[2].name == "comic.py" and cmd[3] == "https://nhentai.net/g/123/"
        assert cmd[4].suffix == ".cbz"
        cmd[4].write_bytes(b"test")
        on_line("PAGE 1 1")

    monkeypatch.setattr(ctx, "run", fake)
    asyncio.run(
        dl.download(
            ctx,
            [],
            {
                "url": "https://nhentai.net/g/123/",
                "start": "0",
                "end": "0",
                "cookies": False,
            },
        )
    )
    assert ctx.outputs[0].name == "Chapter-g-123.cbz"
    with pytest.raises(ToolError, match="cookies"):
        asyncio.run(
            dl.fetch(ctx, {"url": "https://nhentai.net/g/123/", "cookies": True})
        )


def test_regional_page(monkeypatch):
    ie = pytest.importorskip("yt_dlp.extractor.pornhub").PornHubIE
    monkeypatch.setattr(ie, "_download_webpage_handle", lambda self, url, *args: url)
    url = "https://de.pornhub.com/view_video.php?viewkey=abc"
    bind_page(url)
    assert ie()._download_webpage_handle(url.replace("de.", "www."), "abc") == url
    other = "https://other.example/"
    assert ie()._download_webpage_handle(other, "abc") == other


def test_video_hosts_do_not_become_playlist_hosts():
    with pytest.raises(ToolError, match="YouTube"):
        dl.playlist_key("https://xhamster.com/videos/test-123?list=abc")


@pytest.mark.parametrize("fallback", [False, True])
def test_gallery_v2(tmp_path, monkeypatch, fallback):
    gallery = "https://nhentai.net/g/123/"
    endpoint = "/api/v2/galleries/123"
    data = json.dumps(
        {
            "id": 123,
            "media_id": "456",
            "num_pages": 2,
            "pages": [{"number": i, "path": f"galleries/456/{i}.webp"} for i in [1, 2]],
        }
    )
    wrapper = json.dumps({"status": 200, "body": data})
    page = f'<script type="application/json" data-sveltekit-fetched data-url="{endpoint}?include=related">{wrapper}</script>'
    calls = []

    def fetch(url, limit, rate, **kwargs):
        calls.append(url)
        if url == "https://nhentai.net" + endpoint:
            if fallback:
                raise comic.ReaderHTTPError(403)
            return data.encode(), url
        if url == gallery:
            return page.encode(), url
        assert kwargs["gallery"] == gallery
        return b"RIFF0000WEBP", url

    monkeypatch.setattr(comic, "fetch", fetch)
    out = tmp_path / "book.cbz"
    comic.archive(gallery + "?tracking=private", out, 10000, 0, lambda *_: None)
    assert calls[0] == "https://nhentai.net" + endpoint
    assert (gallery in calls) == fallback
    assert calls[-2:] == [
        f"https://i.nhentai.net/galleries/456/{n}.webp" for n in (1, 2)
    ]
    with ZipFile(out) as z:
        assert z.namelist() == ["0001.webp", "0002.webp"]


@pytest.mark.parametrize(
    "bad",
    [
        "https://localhost/1.jpg",
        "galleries/456/1t.jpg",
        "galleries/456/2.jpg",
        "galleries/999/1.jpg",
    ],
)
def test_untrusted_gallery_paths(bad):
    with pytest.raises(ValueError):
        comic.gallery_links(
            {"id": 123, "media_id": "456", "pages": [{"number": 1, "path": bad}]}, "123"
        )


def test_gallery_image_denied(tmp_path, monkeypatch):
    monkeypatch.setattr(
        comic, "pages", lambda *_: ["https://i.nhentai.net/galleries/456/1.webp"]
    )

    def denied(*args, **kwargs):
        raise comic.ReaderHTTPError(403)

    monkeypatch.setattr(comic, "fetch", denied)
    with pytest.raises(comic.ComicError, match="Image 1 of 1 refused .*403"):
        comic.archive(
            "https://nhentai.net/g/123/",
            tmp_path / "book.cbz",
            10000,
            0,
            lambda *_: None,
        )
    assert not list(tmp_path.iterdir())
