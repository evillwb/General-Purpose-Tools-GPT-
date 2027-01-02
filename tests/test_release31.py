"""Public link handling shared by the phone and desktop workers."""

import pytest

from core import comic, public_video
from routers.downloader import normalize_link


@pytest.mark.parametrize(
    "source, target",
    [
        ("vimeo.com/76979871?share=copy", "player.vimeo.com/video/76979871"),
        ("mobile.x.com/name/status/123/video/2", "x.com/i/status/123/video/2"),
        ("www.twitter.com/statuses/123", "x.com/i/status/123"),
        ("m.facebook.com/watch?ref=share&v=12", "www.facebook.com/watch/?v=12"),
        ("facebook.com/reels/12", "www.facebook.com/reel/12"),
        ("m.facebook.com/name/videos/demo/12", "www.facebook.com/name/videos/12/"),
        ("www.tiktok.com/player/v1/123", "www.tiktok.com/embed/123"),
        ("m.tiktok.com/v/123.html", "www.tiktok.com/embed/123"),
        ("youtu.be/abcde123456?si=share", "www.youtube.com/watch?v=abcde123456"),
    ],
)
def test_public_video_routes(source, target):
    url = "https://" + target
    assert normalize_link(source) == url
    assert public_video.canonical("https://" + source) == url
    assert public_video.canonical(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "https://vimeo.com/123/secret",
        "https://vimeo.com/123?h=hash",
        "https://vimeo.com.example.org/123",
        "https://vimeo.com:4321/123",
        "https://user@vimeo.com/123",
        "https://facebook.com/watch?v=123&v=456",
        "https://youtu.be/abcde123456?list=xyz",
    ],
)
def test_preserve_other_routes(url):
    assert public_video.canonical(url) == url


def test_lazy_chapter(monkeypatch):
    url = "https://mangafire.to/title/demo/chapter-1"
    html = b"""<div class="reader-pages">
    <img data-srcset="/1.jpg 500w, /1-large.jpg 1000w">
    <img data-lazy="/2.jpg"><img class="banner" src="/ad.jpg"></div>"""
    monkeypatch.setattr(comic, "fetch", lambda *_: (html, url))
    assert comic.pages(url, 0) == [
        "https://mangafire.to/1-large.jpg",
        "https://mangafire.to/2.jpg",
    ]


def test_manga_redirect(monkeypatch):
    monkeypatch.setattr(
        comic, "fetch", lambda *_: (b"", "https://mangafire.to/title/demo")
    )
    with pytest.raises(comic.ComicError, match="series page"):
        comic.pages("https://mangafire.to/read/demo/en/chapter-1", 0)
