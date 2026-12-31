"""Daily-driver regression coverage with synthetic inputs and offline providers."""

import asyncio
import hashlib
import json
import sys
import time
import wave
from contextlib import closing

import httpx
import numpy as np
import pytest
from test_pass1 import client as client
from test_pass1 import finish, make_pdf, make_queue, run, texts

import music_tasks
from core import settings, vault
from core.ai import AIClient
from core.history import source_hash
from core.queue import Job, JobContext, ToolError
from routers import _pages, downloader, scan_read
from routers.media_lab import video_rates


def context(tmp_path):
    q = make_queue(tmp_path)
    key, folder = q.new_folder()
    return q, JobContext(Job(key, "download", folder), q.settings, q.tools)


def test_antialias_and_fallback(tmp_path, monkeypatch):
    t = np.arange(44100) / 44100
    high = np.sin(2 * np.pi * 18000 * t).astype("float32")
    assert np.std(music_tasks.resample(high)[200:-200]) < 0.01
    low = np.sin(2 * np.pi * 220 * t)
    assert np.std(music_tasks.resample(low)) > 0.65

    def fail(_):
        raise RuntimeError("model missing")

    monkeypatch.setattr(music_tasks, "onnx_notes", fail)
    monkeypatch.setattr(music_tasks, "fallback", lambda x: [[0, 57, len(x) / 22050]])
    src = tmp_path / "note.wav"
    with wave.open(str(src), "wb") as handle:
        handle.setparams((1, 2, 44100, 0, "NONE", ""))
        handle.writeframes((low * 20000).astype("<i2").tobytes())
    out = tmp_path / "events.json"
    music_tasks.transcribe(src, out)
    result = json.loads(out.read_text())
    assert result["events"] == [[0, 57]] and result["offsets"] == [1]
    assert "pYIN" in result["engine"] and "model missing" in result["warning"]


def test_stderr_tail(tmp_path, caplog):
    _, ctx = context(tmp_path)
    cmd = "import sys;print('discarded'+'x'*100000,file=sys.stderr);print('token=neverlog',file=sys.stderr);print('Codec unavailable',file=sys.stderr);sys.exit(1)"
    with pytest.raises(ToolError, match="Codec unavailable"):
        asyncio.run(ctx.run([sys.executable, "-c", cmd]))
    assert "Codec unavailable" in caplog.text
    assert "neverlog" not in caplog.text and "discarded" not in caplog.text


def test_queue_lanes_position_and_missing_folder(tmp_path):
    async def check():
        q = make_queue(tmp_path)
        stop = asyncio.Event()

        async def slow(ctx):
            await stop.wait()

        async def instant(ctx):
            pass

        first = q.submit(*q.new_folder(), "unknown", slow)
        second = q.submit(*q.new_folder(), "download", slow)
        utility = q.submit(*q.new_folder(), "rotate", instant)
        await asyncio.wait_for(utility.task, 2)
        assert (
            utility.status == "done"
            and first.status == "running"
            and second.status == "queued"
        )
        assert q.position(second) == 1
        assert q.position(Job("missing", "download", tmp_path)) == 0
        stop.set()
        await asyncio.gather(first.task, second.task)
        first.folder.rmdir()
        first.finished = time.time() - 500
        await q.sweep(100)
        assert first.id not in q.jobs and second.id in q.jobs

    asyncio.run(check())


def test_restart_recovers_retry(tmp_path):
    q, ctx = context(tmp_path)
    ctx.job.retry = {"url": "https://example.invalid/test"}
    q.persist(ctx.job)
    recovered = make_queue(tmp_path).jobs[ctx.job.id]
    assert recovered.status == "error" and "restart" in recovered.error
    assert recovered.retry == ctx.job.retry and "example.invalid" not in json.dumps(
        recovered.public()
    )


def test_ai_retry_and_reasoning(tmp_path, monkeypatch):
    store = settings.SettingsStore(tmp_path)
    store.update({"ai_model": "fake"})
    calls = []

    async def respond(self, *args, **kwargs):
        calls.append(self)
        if len(calls) < 3:
            return httpx.Response(
                [429, 503][len(calls) - 1], headers={"Retry-After": "0"}
            )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": "<think>hidden</think>answer<think>unfinished"
                        }
                    }
                ]
            },
        )

    monkeypatch.setattr(httpx.AsyncClient, "request", respond)

    async def check():
        async with AIClient(store) as ai:
            assert await ai.chat("", "") == "answer"
            assert await ai.chat("", "") == "answer"

    asyncio.run(check())
    assert len(calls) == 4 and len(set(calls)) == 1 and calls[0].is_closed


def test_settings_and_probe(client, monkeypatch, tmp_path):
    store = settings.SettingsStore(tmp_path)
    store.update({"google_service_account_json": "{"})
    assert not store.public()["google_service_account_email"]

    async def models(self):
        return ["test"]

    monkeypatch.setattr(AIClient, "models", models)
    row = client.post("/api/settings/test-ai").json()
    assert (
        row["ok"]
        and row["latency_ms"] >= 0
        and row["models"] == ["test"]
        and row["error"] is None
    )
    assert (
        client.put("/api/settings", json={"whisper_device": "bad"}).status_code == 422
    )
    assert (
        client.put(
            "/api/settings", json={"whisper_device": "cpu", "whisper_model": "small"}
        ).json()["whisper_model"]
        == "small"
    )


def test_dpapi_migration_and_roundtrip(tmp_path, monkeypatch):
    if sys.platform != "win32":
        monkeypatch.setattr(vault, "transform", lambda data, decrypt=False: data[::-1])
    monkeypatch.setattr(settings, "IS_WINDOWS", False)
    account = '{"client_email":"me@example.invalid"}'
    settings.SettingsStore(tmp_path).update(
        {"ai_api_key": "old", "google_service_account_json": account}
    )
    monkeypatch.setattr(settings, "IS_WINDOWS", True)
    store = settings.SettingsStore(tmp_path)
    assert store.get("ai_api_key") == "old"
    store.update({"ai_api_key": "new"})
    with closing(store._connect()) as db:
        assert all(
            v.startswith("dpapi:") for (v,) in db.execute("SELECT value FROM settings")
        )
    assert (
        store.get("ai_api_key") == "new"
        and store.get("google_service_account_json") == account
    )


def test_url_workflow_and_events(client, monkeypatch):
    made = []

    async def produce(ctx, files, params):
        assert not files and params["url"].startswith("https://")
        path = ctx.output("source.pdf")
        path.write_bytes(make_pdf("input"))
        made.append(path)

    monkeypatch.setattr(client.app.state.registry.tools["download"], "handler", produce)
    steps = [
        dict(tool="download", params={"url": "https://example.invalid"}),
        dict(tool="rotate", params={"angle": "90"}),
    ]
    result = finish(
        client, client.post("/api/workflows", data={"steps": json.dumps(steps)})
    )
    assert result["status"] == "done" and not made[0].exists()
    assert client.get(result["files"][0]["url"]).content.startswith(b"%PDF")
    events = client.get("/api/jobs/" + result["id"] + "/events")
    assert json.loads(events.text.removeprefix("data: "))["status"] == "done"


def test_ocr_languages(client, tmp_path, monkeypatch):
    _, ctx = context(tmp_path)
    monkeypatch.setattr(scan_read, "languages", lambda path: ["eng", "msa"])
    assert client.get("/api/ocr/languages").json() == ["eng", "msa"]
    assert asyncio.run(scan_read.validate_lang(ctx, "eng+msa")) == "eng+msa"
    for bad in ["eng+", "eng;ls", "eng+fra", "../eng", None]:
        with pytest.raises(ToolError):
            asyncio.run(scan_read.validate_lang(ctx, bad))


def test_fts_ask_and_delete(client, monkeypatch):
    base = "/api/study/index"
    docs = client.post(
        base,
        files=[
            ("files", ("one.txt", b"first " * 300 + b"bluebell")),
            ("files", ("two.pdf", make_pdf("Bluebell flowers"))),
        ],
    ).json()
    assert docs[0]["chunks"] >= 2 and len(client.get(base).json()) == 2

    async def chat(self, system, user):
        assert "flowers" in user and "first" not in user
        return "Flowers [1]"

    monkeypatch.setattr(AIClient, "chat", chat)
    key = docs[1]["doc_id"]
    row = client.post(
        "/api/study/ask", json={"question": "bluebell", "doc_ids": [key]}
    ).json()
    assert row["answer"] == "Flowers [1]"
    assert row["citations"] == [
        dict(
            doc_id=key,
            filename="two.pdf",
            page_or_section="Page 1",
            snippet="Bluebell flowers",
        )
    ]
    assert client.delete(base + "/" + key).is_success
    assert len(client.get(base).json()) == 1


def test_diff_redact(client, monkeypatch):
    old = make_pdf("secret")
    job = finish(
        client,
        client.post(
            "/api/pdf/diff",
            files={"old_pdf": ("a.pdf", old), "new_pdf": ("b.pdf", make_pdf("public"))},
        ),
    )
    assert job["data"]["revisions"] == [
        dict(page=1, added=["public"], removed=["secret"])
    ]
    _, files = run(client, "redact", [("test.pdf", old)], {"redact_terms": ["secret"]})
    assert "secret" not in texts(files[0])[0]
    monkeypatch.setattr(_pages, "fitz", None)
    summary, files = run(
        client, "compare", [("a.pdf", old), ("b.pdf", make_pdf("public"))]
    )
    assert len(files) == 1 and summary["data"]["revisions"] == job["data"]["revisions"]
    with pytest.raises(ToolError, match="PyMuPDF"):
        asyncio.run(_pages.redact(None, [None], {}))


def test_preset_crud(client):
    path = "/api/workflows/presets"
    payload = {
        "name": "Example",
        "steps": [dict(tool="rotate", params={"angle": "90", "password": "never"})],
    }
    row = client.post(path, json=payload).json()
    assert row["steps"][0]["params"] == {"angle": "90"}
    assert client.get(path).json() == [row]
    assert client.delete(path + "/" + row["id"]).is_success
    assert not client.get(path).json()


def test_manifest_and_watched(client, monkeypatch):
    q = client.app.state.queue
    key, folder = q.new_folder()
    ctx = JobContext(Job(key, "download", folder), q.settings, q.tools)
    ctx.output("track.mp4").write_bytes(b"sample")
    ctx.job.files = ctx.outputs
    ctx.outputs[0].source_hash = source_hash("https://youtu.be/abcdefghijk")
    q.history.record(ctx.job)
    data = client.get("/api/library/sync-manifest").json()
    digest = hashlib.sha256(b"sample").hexdigest()
    assert (
        data["tracks"][0]["sha256"] == digest and data["tracks"][0]["size_bytes"] == 6
    )
    assert client.post(
        "/api/library/playlists", json=dict(name="list", ids=[digest])
    ).is_success
    assert client.get("/api/library/sync-manifest").json()["playlists"][0]["ids"] == [
        digest
    ]
    path = "/api/downloader/watched"
    assert (
        client.post(path, json={"url": "https://localhost/?list=AA"}).status_code == 422
    )
    row = client.post(
        path, json={"url": "https://youtube.com/playlist?list=ABCD"}
    ).json()
    assert client.get(path).json() == [row]

    async def review(ctx, url):
        ctx.data["playlist"] = {
            "items": [
                {"link": "https://www.youtube.com/watch?v=" + video}
                for video in ("abcdefghijk", "01234567890")
            ]
        }

    monkeypatch.setattr(downloader, "review_playlist", review)
    items = client.post(path + "/" + row["id"] + "/sync").json()["items"]
    assert len(items) == 1 and items[0]["link"].endswith("01234567890")


def test_target_rates_and_portal(client):
    for size in (8, 25):
        rate, audio = video_rates(size * 1000000, 120)
        assert 0 < (rate + audio) * 120 / 8 < size * 1000000
    for size in (2, 5):
        _, files = run(
            client, "compress", [("file.pdf", make_pdf("text"))], {"target_mb": size}
        )
        assert len(files[0]) < size * 1000000 and texts(files[0]) == ["text"]


def test_quick_drop(client):
    path = "/api/quick-drop"
    text = client.post(path, json={"text": "hello"}).json()
    row = client.post(
        path, data={"expire_24h": "true"}, files={"file": ("../image.png", b"bytes")}
    ).json()
    assert row["name"] == "image.png" and row["expires_at"] - row["created_at"] == 86400
    url = path + "/" + row["id"] + "/file"
    assert client.get(url).content == b"bytes"
    with closing(client.app.state.settings._connect()) as db, db:
        db.execute("UPDATE inbox SET expires=1 WHERE id=?", (row["id"],))
    assert client.get(path).json() == [text] and client.get(url).status_code == 404
    assert client.delete(path, params={"id": text["id"]}).is_success
    assert client.get(path).json() == []


def test_bilingual_captions_preserve_timing(client, monkeypatch):
    from routers import media_lab

    async def transcribe(ctx, kind, src, targets, **opts):
        assert kind == "whisper" and opts["model"] and opts["device"]
        targets[0].write_text(
            "1\n00:00:00,000 --> 00:00:01,000\nHello\n\n", encoding="utf8"
        )
        targets[1].write_text("[00:00.00]Hello", encoding="utf8")

    async def translate(self, system, user):
        return "Bonjour"

    async def convert(ctx, path, *args):
        args[-1].write_bytes(b"test")

    monkeypatch.setattr(media_lab, "compute", transcribe)
    monkeypatch.setattr(media_lab, "ff", convert)
    monkeypatch.setattr(AIClient, "chat", translate)
    job, files = run(
        client,
        "subtitles",
        [("video.mp4", b"test")],
        dict(translate="French", burn=True),
    )
    assert files[2].decode().splitlines()[:4] == [
        "1",
        "00:00:00,000 --> 00:00:01,000",
        "Hello",
        "Bonjour",
    ]
    assert (
        job["files"][3]["name"] == "bilingual.ass"
        and job["files"][4]["name"] == "captioned.mp4"
    )


def test_portal_compression_real_image(client):
    import io

    import pymupdf
    from PIL import Image

    pixels = np.random.default_rng(42).integers(0, 256, (1200, 1200, 3), dtype=np.uint8)
    raw = io.BytesIO()
    Image.fromarray(pixels).save(raw, format="PNG")
    with pymupdf.open() as doc:
        page = doc.new_page(width=360, height=400)
        page.insert_text((12, 18), "Keep text")
        page.insert_image(pymupdf.Rect(0, 40, 360, 400), stream=raw.getvalue())
        data = doc.tobytes()
    assert len(data) > 2000000
    _, files = run(client, "compress", [("large.pdf", data)], {"target_mb": "2"})
    assert len(files[0]) < 2000000 and texts(files[0]) == ["Keep text"]


def test_light_limits_and_disk(tmp_path, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setenv("GPT_HUB_LIGHT", "1")
    q = make_queue(tmp_path)
    assert q.light_slot._value == 1 and q.lane("not-registered") is q.heavy_slot

    async def check():
        async def fail(ctx):
            pytest.fail("should have failed before running")

        with monkeypatch.context() as patch:
            patch.setattr(
                "core.queue.shutil.disk_usage", lambda path: SimpleNamespace(free=0)
            )
            job = q.submit(*q.new_folder(), "video-compress", fail)
            await job.task
            assert job.status == "error" and "disk space" in job.error

    asyncio.run(check())
