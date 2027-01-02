"""Offline regression tests for smart downloads and reading tools."""

import hashlib
import io
import json
import zipfile
from unittest.mock import AsyncMock

import pytest
from test_pass1 import client as client

from core import video_options as engine
from routers import downloader


def test_fitting_video_reserves_audio_and_rejects_unknown_size():
    def combine(ctx):
        *audio, video = ctx["formats"]
        if audio:
            yield (video["height"], audio[-1]["filesize"])

    audio = [{"filesize": n, "vcodec": "none"} for n in (12, 30)]
    video = [
        {"height": h, "filesize_approx": n, "acodec": "none"}
        for h, n in ((480, 50), (720, 80), (1080, 95), (1440, None))
    ]
    formats = audio + video + [dict(height=2160, filesize=50, has_drm=True)]
    assert list(engine.fit(combine, 100)({"formats": formats})) == [(720, 12)]
    assert not list(engine.fit(combine, 50)({"formats": formats}))


def test_automatic_engine_check_hash_and_origin(tmp_path, monkeypatch):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("yt_dlp/__init__.py", b"")
        z.writestr("yt_dlp-2027.1.1.data/share/NOTICE", b"")
    raw = buf.getvalue()
    filename = "yt_dlp-2027.1.1-py3-none-any.whl"
    entry = dict(
        filename=filename,
        url="https://files.pythonhosted.org/packages/ab/01/" + filename,
        yanked=False,
        digests={"sha256": "0" * 64},
    )

    def get(host, path, limit):
        if host == "pypi.org":
            return json.dumps({"info": {"version": "2027.1.1"}, "urls": [entry]})
        assert host == "files.pythonhosted.org"
        return raw

    monkeypatch.setattr(engine, "read_https", get)
    with pytest.raises(ValueError, match="checksum"):
        engine.refresh(tmp_path, "2026.12.12")
    assert not list(tmp_path.iterdir())
    entry["digests"]["sha256"] = hashlib.sha256(raw).hexdigest()
    engine.refresh(tmp_path, "2026.12.12")
    assert next(tmp_path.glob("*.zip")).read_bytes() == raw
    entry["url"] = entry["url"].replace(".org/", ".org.example/")
    with pytest.raises(ValueError, match="origin"):
        engine.refresh(tmp_path, "2026.12.12")


def test_check_site(client, monkeypatch):
    path = "/api/downloader/check"
    assert (
        client.post(path, json={"url": "http://127.0.0.1/private"}).status_code == 422
    )
    assert client.post(path, json={"url": "file:///tmp"}).status_code == 422
    monkeypatch.setattr(downloader, "public", AsyncMock(return_value=("8.8.8.8", 443)))
    assert (
        client.post(path, json={"url": "https://nhentai.net/g/123/"}).json()["engine"]
        == "Chapter reader"
    )
    pytest.importorskip("yt_dlp")
    assert (
        "Youtube"
        in client.post(
            path, json={"url": "https://www.youtube.com/shorts/abcde123456"}
        ).json()["engine"]
    )


def test_translation_boundaries(client):
    for body in [
        {"from": "ja", "to": "en", "q": "字" * 170},
        {"from": "ja", "to": "http://example.org", "q": "test"},
    ]:
        assert client.post("/api/reader/translate", json=body).status_code == 422
    assert (
        "wasm-unsafe-eval"
        in client.get("/book-worker.js").headers["content-security-policy"]
    )
    assert "wasm-unsafe-eval" not in client.get("/").headers["content-security-policy"]
