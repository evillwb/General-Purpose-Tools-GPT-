import asyncio
import ctypes
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from test_downloader import ctx as ctx  # noqa: PLC0414
from test_pass1 import client as client  # noqa: PLC0414

from core import settings, vault
from core.inbox import inbox
from core.queue import ToolError
from routers import downloader as dl
from routers import pdf_suite, scan_read


def test_pointer_signatures(monkeypatch):
    assert vault.protect("") == vault.reveal("") == ""
    dll = Mock()
    monkeypatch.setattr(ctypes, "windll", dll, raising=False)
    assert vault.transform(b"test") == b""
    for fn in (dll.crypt32.CryptProtectData, dll.crypt32.CryptUnprotectData):
        assert fn.argtypes[0] == fn.argtypes[-1] == ctypes.POINTER(vault.Blob)
        assert fn.restype == ctypes.c_int32
    free = dll.kernel32.LocalFree
    assert free.argtypes == [ctypes.c_void_p] and free.restype == ctypes.c_void_p
    free.assert_not_called()


def test_many_links(ctx, monkeypatch):
    async def fetch(ctx, params, **kw):
        item = kw["scratch"] / "result.bin"
        item.write_bytes(b"ok")
        return [item]

    monkeypatch.setattr(dl, "fetch", fetch)
    urls = [f"https://example.com/{n}" for n in range(201)]
    asyncio.run(dl.download(ctx, [], {"url": "\n".join(urls[:-1])}))
    assert len(ctx.outputs) == 200
    with pytest.raises(ToolError, match="200"):
        asyncio.run(dl.download(ctx, [], {"url": "\n".join(urls)}))


def test_mapped_and_drain(monkeypatch):
    with pytest.raises(ToolError):
        asyncio.run(dl.public("https://[::ffff:127.0.0.1]/"))
    reader = Mock(
        readuntil=AsyncMock(return_value=b"CONNECT example.com:443 HTTP/1.1\r\n\r\n")
    )
    writer = Mock(drain=AsyncMock())
    monkeypatch.setattr(dl, "public", AsyncMock(return_value=("93.184.216.34", 443)))
    monkeypatch.setattr(
        asyncio, "open_connection", AsyncMock(return_value=(Mock(), Mock()))
    )

    async def relay(*args):
        writer.drain.assert_awaited_once()

    monkeypatch.setattr(dl, "relay", relay)
    asyncio.run(dl.proxy(reader, writer))
    writer.drain.assert_awaited_once()


def test_encrypted_cookies(ctx, monkeypatch):
    data = b"# Netscape HTTP Cookie File\n# opaque \xff\n"
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(settings=ctx.settings))
    )
    upload = AsyncMock()
    upload.read.return_value = data
    monkeypatch.setattr(settings, "IS_WINDOWS", True)
    monkeypatch.setattr(vault, "transform", lambda raw, *args: raw[::-1])
    cookie = dl.jar(request)
    asyncio.run(dl.save(request, upload))
    encrypted = cookie.read_bytes()
    assert encrypted.startswith(b"dpapi:") and data not in encrypted
    seen = []

    async def fail(args, **kwargs):
        path = Path(args[args.index("--cookies") + 1])
        seen.append(path)
        assert path.read_bytes() == data
        raise ToolError("Simulated error")

    monkeypatch.setattr(dl, "public", AsyncMock())
    ctx.tools.update({"yt-dlp": "yt-dlp", "ffmpeg": "ffmpeg"})
    ctx.run = fail
    with pytest.raises(ToolError):
        asyncio.run(
            dl.download(
                ctx,
                [],
                {"url": "https://example.com/", "preset": "mp3", "cookies": True},
            )
        )
    assert seen and all(not p.exists() for p in seen)
    before = set(cookie.parent.iterdir())
    monkeypatch.setattr(dl.os, "replace", Mock(side_effect=PermissionError))
    with pytest.raises(dl.HTTPException) as err:
        asyncio.run(dl.save(request, upload))
    assert err.value.status_code == 503
    assert cookie.read_bytes() == encrypted and set(cookie.parent.iterdir()) == before


@pytest.mark.parametrize("width,height", [(0, 5), (10, 0)])
def test_bad_pdf(client, monkeypatch, width, height):
    key, folder = client.app.state.queue.new_folder()
    (folder / "source.pdf").touch()

    class PDF(list):
        page_count = 1

    doc = PDF([SimpleNamespace(rect=SimpleNamespace(width=width, height=height))])
    monkeypatch.setattr(pdf_suite, "open_pdf", lambda _: nullcontext(doc))
    response = client.get(f"/api/preview/{key}/1.png")
    assert (
        response.status_code == 422
        and response.json()["detail"] == "Invalid PDF page dimensions."
    )


def test_ocr_cache_and_language(monkeypatch):
    for lang in ["eng++msa", "+eng", "eng+"]:
        with pytest.raises(ToolError, match="Invalid OCR language"):
            asyncio.run(scan_read.validate_lang(None, lang))
    monkeypatch.setattr(scan_read, "monotonic", Mock(side_effect=[120, 179, 181]))
    run = Mock(side_effect=[Mock(stdout="eng"), Mock(stdout="eng\nmsa")])
    monkeypatch.setattr(scan_read.subprocess, "run", run)
    assert scan_read.languages("fake-ocr") == scan_read.languages("fake-ocr") == ["eng"]
    assert scan_read.languages("fake-ocr") == ["eng", "msa"] and run.call_count == 2


def test_drop_expiry(client):
    path = "/api/quick-drop"
    r = client.post(
        path,
        headers={"Content-Type": "Application/JSON; charset=utf-8"},
        json={"text": "note", "expire_24h": None},
    )
    assert r.is_success and r.json()["expires_at"] is None
    drop = client.post(path, files={"file": ("a.txt", b"data")}).json()["id"]
    with inbox(client.app.state.settings) as db:
        db.execute("UPDATE inbox SET expires=1 WHERE id=?", (drop,))
    assert client.get(f"{path}/{drop}/file").status_code == 404
    assert drop not in [item["id"] for item in client.get(path).json()]


def test_index_rollback(client):
    path = "/api/study/index"
    files = [("files", (f"{n}.txt", b"valid")) for n in range(4)]
    assert client.post(path, files=files[:1]).is_success
    before = client.get(path).json()
    assert (
        client.post(path, files=files + [("files", ("empty.txt", b""))]).status_code
        == 422
    )
    assert client.get(path).json() == before
