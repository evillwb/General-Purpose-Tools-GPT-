"""Offline fixtures for playlist metadata, lyrics and user-supplied audio."""

import hashlib
import io
import json
import wave

import httpx
import pytest
from test_pass1 import client as client
from test_pass1 import finish

from core.spotify import score

base = "/api/library/"
spotify = base + "import/spotify/"
track = "a" * 64
csv = b"\xef\xbb\xbfTrack Name,Artist Name(s),Album Name,Duration (ms)\r\nSignal,Test Artist,Room,123400\r\nNew,Example,Room,60000\r\n"


def test_lyrics_crud(client):
    path = base + "lyrics/"
    for bad in ["A" * 64, "x", "a" * 65]:
        assert client.put(path + bad, json={"lrc": "line"}).status_code == 422
    url = path + track
    assert client.get(url).status_code == 404
    body = {
        "lrc": "1\r\n01:02:03,450 --> 01:02:04,000\r\nFirst\r\nSecond",
        "offset_ms": 12000,
    }
    data = client.put(url, json=body).json()
    assert data["lrc"] == "[62:03.450]First\n[62:03.450]Second"
    assert data["offset_ms"] == 10000 and client.get(url).json() == data
    assert (
        client.put(url, json={**body, "offset_ms": -10001}).json()["offset_ms"]
        == -10000
    )
    assert client.delete(url).is_success and client.get(url).status_code == 404


@pytest.mark.parametrize("code", [200, 404, 0])
def test_lookup(client, monkeypatch, code):
    async def get(self, url, params):
        assert url == "https://lrclib.net/api/get" and params["artist_name"] == "Artist"
        if not code:
            raise httpx.ReadTimeout("offline")
        return httpx.Response(
            code, json={"syncedLyrics": "[00:01]First", "plainLyrics": "First"}
        )

    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    result = client.post(
        base + "lyrics/lookup",
        json=dict(track_name="Test", artist_name="Artist", duration=70),
    ).json()
    assert result == (
        {"found": True, "synced_lyrics": "[00:01]First", "plain_lyrics": "First"}
        if code == 200
        else {"found": False}
    )


def test_csv_preview_and_run(client):
    library = [
        dict(track_id=track, title="SIG-NAL", artist="Test artist", duration_sec=124)
    ]
    data = client.post(
        spotify + "preview",
        files={"file": ("test.csv", csv)},
        data={"options": json.dumps({"library": library})},
    ).json()
    assert data["name"] == "test"
    matched, missing = data["tracks"]
    assert matched["status"] == "in_library" and matched["track_id"] == track
    assert matched["duration_sec"] == 123.4 and missing["status"] == "ready_to_fetch"
    result = finish(
        client,
        client.post(
            spotify + "run",
            json=dict(name="Chosen", tracks=[matched, {**missing, "selected": False}]),
        ),
    )
    assert result["data"]["playlist"]["ids"] == [track] and not result["files"]
    assert (
        client.post(
            spotify + "run", json=dict(name="Empty", tracks=[missing])
        ).status_code
        == 422
    )


def test_local_tagging_manifest(client, monkeypatch):
    from starlette.datastructures import UploadFile

    seek = UploadFile.seek

    async def chunked(self, *args):
        if self.filename == "art.png":
            self.size = None
        return await seek(self, *args)

    monkeypatch.setattr(UploadFile, "seek", chunked)

    from PIL import Image

    cover = io.BytesIO()
    Image.new("RGB", (10, 10), "blue").save(cover, "PNG")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as audio:
        audio.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        audio.writeframes(bytes(32000))
    playlist = dict(
        name="Tagged",
        tracks=[dict(title="Silence", artist="Test", album="Album", upload=0)],
    )
    job = finish(
        client,
        client.post(
            spotify + "run",
            data={"playlist": json.dumps(playlist)},
            files={
                "files": ("test.wav", buf.getvalue()),
                "cover": ("art.png", cover.getvalue()),
            },
        ),
    )
    assert job["status"] == "done", job["error"]
    raw = client.get(job["files"][0]["url"]).content
    assert b"APIC" in raw
    assert b"Silence" in raw and b"Album" in raw
    digest = hashlib.sha256(raw).hexdigest()
    assert job["data"]["playlist"]["ids"] == [digest]

    def item():
        return next(
            t
            for t in client.get(base + "sync-manifest").json()["tracks"]
            if t["sha256"] == digest
        )

    assert not item()["has_lyrics"]
    data = client.put(
        base + "lyrics/" + digest, json=dict(lrc="[00:00.00]Start")
    ).json()
    assert item()["has_lyrics"] and item()["lyrics_updated_at"] == data["updated_at"]


def test_public_url(client, monkeypatch):
    key = "B" * 22
    url = "https://open.spotify.com/playlist/" + key

    async def get(self, path):
        assert path == "https://open.spotify.com/embed/playlist/" + key
        entity = dict(
            title="Demo",
            trackList=[dict(title="Song", subtitle="Performer", duration=100000)],
        )
        payload = json.dumps(
            dict(props=dict(pageProps=dict(state=dict(data=dict(entity=entity)))))
        )
        return httpx.Response(
            200,
            request=httpx.Request("GET", path),
            text='<script id="__NEXT_DATA__">' + payload + "</script>",
        )

    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    for bad in [
        url + "/extra",
        url.replace("com", "com.evil"),
        url.replace("https", "http"),
        url[:-1],
    ]:
        assert client.post(spotify + "preview", json={"url": bad}).status_code == 422
    data = client.post(spotify + "preview", json={"url": url + "?si=abc"}).json()
    assert data["name"] == "Demo" and data["tracks"][0]["duration_sec"] == 100


def test_score():
    song = dict(title="Signal", artist="Example", duration_sec=90)
    assert score(song, song) > score(song, {**song, "duration_sec": 110})
    for suffix in (" Live", " Cover", " Remix"):
        assert score(song, song) > score(song, {**song, "title": "Signal" + suffix})


def test_generate_lyrics_and_pi_guard(client, monkeypatch):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as audio:
        audio.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        audio.writeframes(bytes(32000))
    data = buf.getvalue()
    digest = hashlib.sha256(data).hexdigest()

    async def compute(ctx, kind, source, targets, **options):
        assert kind == "whisper" and source.stat().st_size
        targets[1].write_text("[00:00.00]Test", encoding="utf8")

    monkeypatch.setattr("core.compute.compute", compute)
    monkeypatch.setenv("GPT_HUB_LIGHT", "1")

    def submit(key, isolate):
        return client.post(
            base + "lyrics/generate",
            data={"track_id": key, "isolate_vocals": str(isolate)},
            files={"file": ("sample.wav", data)},
        )

    assert submit(digest, True).status_code == 422
    assert submit(track, False).status_code == 422
    job = finish(client, submit(digest, False))
    assert job["status"] == "done", job["error"]
    assert client.get(base + "lyrics/" + digest).json()["source"] == "whisper"


def test_lyric_translation_boundaries(client, monkeypatch):
    from core.ai import AIClient

    path = base + "lyrics/translate"
    body = {"target": "Malay", "lines": ["Hello", "Thank you"]}

    async def chat(self, system, user, timeout):
        assert "Malay" in system and json.loads(user) == body["lines"]
        return '\x60\x60\x60json\n["Hai","Terima kasih"]\n\x60\x60\x60'

    monkeypatch.setattr(AIClient, "chat", chat)
    assert client.post(path, json=body).json() == {"lines": ["Hai", "Terima kasih"]}
    for invalid in ({"lines": []}, {"lines": ["x"] * 31}, {"target": "invalid"}):
        assert client.post(path, json={**body, **invalid}).status_code == 422

    async def malformed(*args, **kwargs):
        return '["[01:35]Injection", "extra"]'

    monkeypatch.setattr(AIClient, "chat", malformed)
    assert client.post(path, json=body).status_code == 422


def test_scheduled_download_yields_lane(tmp_path):
    import asyncio
    import time

    from test_pass1 import make_queue

    async def scenario():
        queue = make_queue(tmp_path)
        seen = []

        async def work(ctx):
            seen.append(True)

        later = queue.submit(
            *queue.new_folder(),
            "download",
            work,
            {"start_at": int(time.time() * 1000) + 60000},
        )
        now = queue.submit(*queue.new_folder(), "download", work)
        assert queue.position(now) == 0
        await asyncio.wait_for(now.task, 2)
        assert seen == [True] and later.message.startswith("Scheduled")
        later.task.cancel()
        await asyncio.gather(later.task, return_exceptions=True)

    asyncio.run(scenario())
