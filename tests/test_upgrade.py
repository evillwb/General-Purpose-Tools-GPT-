"""Host upgrades, with all third-party responses simulated."""

import asyncio
import io
import sys
import time
import zipfile
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import urlsplit

import httpx
import numpy as np
import pymupdf
import pytest
from fastapi import HTTPException
from test_pass1 import client as client  # noqa: PLC0414
from test_pass1 import data_url, make_pdf, make_queue, run

import music_tasks
from core import vault, webpage
from core.doc_index import DocIndex
from core.queue import Job
from core.spotify import spotify_id
from routers import downloader, lan_share


def test_international_links():
    key = "a" * 22
    assert spotify_id("https://open.spotify.com/intl-en/playlist/" + key) == key
    with pytest.raises(HTTPException):
        spotify_id("https://open.spotify.com.evil.org/intl-en/playlist/" + key)


def test_mono_and_dtype(monkeypatch):
    assert music_tasks.resample(np.ones(1000)).dtype == np.float32

    class Stereo(Exception):
        pass

    class Tensor:
        shape = (1, 256)

        def repeat(self, channels, reps):
            assert (channels, reps) == (2, 1)
            raise Stereo

    fake = SimpleNamespace(
        read=lambda *a, **k: (np.zeros((256, 1)), 44100),
        get_model=lambda n: SimpleNamespace(eval=lambda: None),
        set_num_threads=lambda n: None,
        from_numpy=lambda x: Tensor(),
        apply_model=None,
    )
    for key in ("soundfile", "torch", "demucs.apply", "demucs.pretrained"):
        monkeypatch.setitem(sys.modules, key, fake)
    with pytest.raises(Stereo):
        music_tasks.separate("test")


def test_disconnect(client):
    async def check():
        q = client.app.state.queue
        job = Job("a" * 32, "test", q.scratch)
        q.jobs[job.id] = job
        try:
            request = SimpleNamespace(is_disconnected=AsyncMock(return_value=True))
            endpoint = next(
                r.endpoint
                for r in client.app.routes
                if getattr(r, "name", None) == "events"
            )
            stream = await endpoint(job.id, request)
            assert [x async for x in stream.body_iterator] == []
        finally:
            q.jobs.pop(job.id)

    asyncio.run(check())


def test_corrupt_recent_and_search(tmp_path):
    q = make_queue(tmp_path)
    with closing(q.settings._connect()) as db, db:
        db.execute("INSERT INTO recent_jobs VALUES(?,?,?)", ("a" * 32, "{bad", 1))
    assert not make_queue(tmp_path).jobs
    index = DocIndex(q.settings)
    index.add("notes.md", "The café is open".encode("cp1252"))
    index.add("notes.txt", "京都市の図書館".encode())
    index.add("book.txt", "这是我的图书馆".encode("gb18030"))
    assert index.search("where is the café")[0]["filename"] == "notes.md"
    assert "京都市" in index.search("京都")[0]["snippet"]
    assert "我的图书馆" in index.search("图书馆")[0]["snippet"]


def test_stamps_and_backup(client):
    path = "/api/pdf/stamps"
    item = client.post(path, json={"name": "Test", "image": data_url()}).json()
    assert item in client.get(path).json()
    stamp = {
        "type": "image",
        "page": 1,
        "x": 0.1,
        "y": 0.2,
        "w": 0.3,
        "h": 0.1,
        "image": item["image"],
    }
    _, [data] = run(client, "sign", [("doc.pdf", make_pdf("Test"))], {"items": [stamp]})
    with pymupdf.open(stream=data, filetype="pdf") as signed:
        assert signed[0].get_images()
    store = client.app.state.settings
    store.update({"ai_api_key": "test-secret"})
    index = DocIndex(store)
    doc = index.add("backup.txt", b"study notes")
    drop = client.post("/api/quick-drop", files={"file": ("test.txt", b"file")}).json()
    password = "example passphrase"
    assert (
        client.post("/api/backup/export", json={"passphrase": "x"}).status_code == 422
    )
    result = client.post("/api/backup/export", json={"passphrase": password})
    assert (
        result.content.startswith(vault.MAGIC) and b"test-secret" not in result.content
    )
    store.update({"ai_api_key": ""})
    assert client.delete(path + "/" + item["id"]).is_success
    assert client.delete("/api/quick-drop/" + drop["id"]).is_success
    index.delete(doc["doc_id"])

    def restore(key, raw=result.content):
        return client.post(
            "/api/backup/import",
            data={"passphrase": key},
            files={"file": ("test.gpthub", raw)},
        )

    assert restore("incorrect key").status_code == 422
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("../settings.db", b"bad")
    assert restore(password, vault.encrypt(buf.getvalue(), password)).status_code == 422
    assert not client.get(path).json()
    response = restore(password)
    assert response.is_success, response.text
    assert (store.path.parent / response.json()["previous"]).is_file()
    assert store.get("ai_api_key") == "test-secret"
    assert item in client.get(path).json()
    assert index.search("study notes")
    assert client.get("/api/quick-drop/" + drop["id"] + "/file").content == b"file"


def test_manga(client, monkeypatch):
    path = "/api/manga/watched"
    link = "https://reader.example/books/one"
    monkeypatch.setattr(webpage, "validate", AsyncMock())
    monkeypatch.setattr(
        webpage,
        "fetch",
        AsyncMock(
            return_value=(
                link,
                '<a href="/chapter-2">Chapter 2</a><a href="/chapter-1">Chapter 1</a><a href="https://others.example/chapter-4">Chapter 4</a>',
            )
        ),
    )
    seen = []

    async def fetch(ctx, p, **kwargs):
        seen.append(p["url"])
        f = kwargs["scratch"] / "test.cbz"
        f.write_bytes(b"CBZ")
        return [f]

    monkeypatch.setattr(downloader, "fetch", fetch)
    item = client.post(
        path, json={"title": "Test", "url": link, "last_chapter": "1", "auto_cbz": True}
    ).json()
    assert item in client.get(path).json()
    url = path + "/" + item["id"]
    first = client.post(url + "/sync").json()
    assert first["queued"] == 1
    for _ in range(100):
        job = client.get("/api/jobs/" + first["job_ids"][0]).json()
        if job["status"] == "done":
            break
        time.sleep(0.02)
    assert job["status"] == "done", job
    assert client.post(path + "/sync-all").json()[0]["queued"] == 0
    assert seen == ["https://reader.example/chapter-2"]
    assert client.delete(url).is_success and not client.get(path).json()


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1",
        "https://192.168.1.33",
        "file:///etc/passwd",
        "http://[::1]/",
        "http://169.254.169.254/",
        "http://localhost/",
        "http://10.1.2.3/",
    ],
)
def test_local_urls(client, url):
    assert client.post("/api/clipper/clip", json={"url": url}).status_code == 422


def test_clipper(client, monkeypatch):
    html = '<title>A title</title><meta name="author" content="Author"><nav>Home</nav><article><p>Rare eucalyptus forest.</p><script>steal()</script><p class="ad">Secret</p></article>'
    monkeypatch.setattr(
        webpage, "fetch", AsyncMock(return_value=("https://example.com", html))
    )
    for fmt in ("markdown", "html", "pdf", "epub"):
        r = client.post(
            "/api/clipper/clip",
            json={
                "url": "https://example.com",
                "format": fmt,
                "index_in_study": fmt == "markdown",
            },
        )
        assert r.is_success
        if fmt == "markdown":
            assert r.text == "# A title\n\nAuthor\n\nRare eucalyptus forest."
            assert (
                DocIndex(client.app.state.settings).search("eucalyptus")[0]["doc_id"]
                == r.headers["x-document-id"]
            )
        elif fmt == "pdf":
            assert r.content.startswith(b"%PDF")
        elif fmt == "epub":
            assert zipfile.is_zipfile(io.BytesIO(r.content))
        else:
            assert "script" not in r.text


def test_share(client, monkeypatch):
    monkeypatch.setattr(lan_share, "address", lambda: "127.0.0.1")
    monkeypatch.setattr(lan_share, "lan", lambda ip: ip == "127.0.0.1")
    path = "/api/share"

    def create(**data):
        r = client.post(
            path + "/create", data=data, files={"file": ("test.txt", b"test")}
        )
        assert r.is_success, r.text
        item = r.json()
        assert item["qr_svg_or_png"].startswith("data:image/png;base64,")
        return item

    item = create()
    with httpx.Client(
        trust_env=False, base_url=item["url"].split("/share/")[0]
    ) as guest:
        assert guest.get("/api/settings").status_code == 404
        assert guest.get("/openapi.json").status_code == 404
        assert guest.get(item["url"]).content == b"test"
        assert guest.get(item["url"]).status_code == 404
    item = create(pin="0123", max_downloads="2")
    url = urlsplit(item["url"]).path
    assert "<form" in client.get(url).text
    assert client.post(url, data={"pin": "0123"}).content == b"test"
    for i in range(5):
        assert client.post(url, data={"pin": "1234"}).status_code == (
            403 if i < 4 else 429
        )
    assert client.post(url, data={"pin": "0123"}).status_code == 404
    item = create()
    client.app.state.shares.items[item["token"]].expires_at = 0
    assert client.get(urlsplit(item["url"]).path).status_code == 404
    item = create()
    assert client.delete(path + "/" + item["token"]).is_success
    assert not client.get(path).json()
    assert client.get(urlsplit(item["url"]).path).status_code == 404


def test_redirect_is_checked_before_second_connection(client, monkeypatch):
    import socket
    from contextlib import asynccontextmanager

    real = asyncio.BaseEventLoop.getaddrinfo

    async def dns(self, host, port, **kwargs):
        if host == "reader.example":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
        return await real(self, host, port, **kwargs)

    calls = []

    @asynccontextmanager
    async def redirect(self, method, url, **kwargs):
        calls.append(url.host)
        assert url.host == "93.184.216.34"
        assert kwargs["headers"]["Host"] == "reader.example"
        assert kwargs["extensions"]["sni_hostname"] == "reader.example"
        yield httpx.Response(302, headers={"location": "http://127.0.0.1/admin"})

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", dns)
    monkeypatch.setattr(httpx.AsyncClient, "stream", redirect)
    assert (
        client.post(
            "/api/clipper/clip", json={"url": "https://reader.example/story"}
        ).status_code
        == 422
    )
    assert len(calls) == 1


def test_share_references_and_access(client, monkeypatch):
    monkeypatch.setattr(lan_share, "address", lambda: "127.0.0.1")
    assert (
        client.get("/api/share", headers={"Host": "other.example"}).status_code == 403
    )
    assert (
        client.post(
            "/api/backup/export",
            headers={"Host": "other.example"},
            json={"passphrase": "untrusted"},
        ).status_code
        == 403
    )
    assert client.get("/openapi.json").is_success
    drop = client.post("/api/quick-drop", json={"text": "private note"}).json()
    job, [body] = run(
        client, "rotate", [("sample.pdf", make_pdf("abc"))], {"angle": 90}
    )
    for ref, content in (
        ({"drop_id": drop["id"]}, b"private note"),
        ({"job_id": job["id"], "file_index": 0}, body),
    ):
        response = client.post("/api/share/create", json=ref)
        assert response.is_success, response.text
        assert client.get(urlsplit(response.json()["url"]).path).content == content
    for invalid in (
        {"ttl_minutes": 4},
        {"max_downloads": 0},
        {"pin": "123"},
        {"pin": "abcd"},
    ):
        assert (
            client.post(
                "/api/share/create", json={"drop_id": drop["id"], **invalid}
            ).status_code
            == 422
        )


def test_download_guardrails(client, monkeypatch):
    seen = []

    async def handler(context, files, params):
        seen.append((params["rate_kib"], params["start_at"]))

    monkeypatch.setattr(client.app.state.registry.tools["download"], "handler", handler)
    job, _ = run(
        client,
        "download",
        [],
        {"url": "https://example.com", "rate_kib": None, "start_at": None},
    )
    assert seen == [(0, 0)]
    saved = client.app.state.queue.jobs[job["id"]]
    saved.data["failed_links"] = [1]
    for invalid in (["video"], {"1": "video"}):
        saved.retry = {
            "url": "https://example.com/a\nhttps://example.com/b",
            "item_presets": invalid,
        }
        assert client.post("/api/jobs/" + saved.id + "/retry").status_code == 409


def test_progress_does_not_hide_error(tmp_path):
    from core.queue import JobContext, ToolError

    q = make_queue(tmp_path)
    ctx = JobContext(Job("a" * 32, "test", q.scratch), q.settings, {})
    cmd = r"import sys;sys.stderr.write('Decoder failed\r[download] 42% of 4MiB\rframe= 70');sys.exit(1)"
    with pytest.raises(ToolError, match="Decoder failed$"):
        asyncio.run(ctx.run([sys.executable, "-c", cmd]))


def test_spotify_rejected_token_falls_back(client, monkeypatch):
    settings = client.app.state.settings
    settings.update({"spotify_client_id": "id", "spotify_client_secret": "secret"})

    async def denied(self, url, **kw):
        return httpx.Response(
            403, request=httpx.Request("POST", url), json={"access_token": "rejected"}
        )

    async def public(self, url, **kw):
        assert "/embed/playlist/" in url
        return httpx.Response(404, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", denied)
    monkeypatch.setattr(httpx.AsyncClient, "get", public)
    r = client.post(
        "/api/library/import/spotify/preview",
        json={"url": "https://open.spotify.com/intl-en/playlist/" + "a" * 22},
    )
    assert r.status_code == 422
