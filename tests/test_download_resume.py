import asyncio
import json
import threading

from test_pass1 import client as client, finish
from routers import downloader


def test_resume_only_unfinished_links(client, monkeypatch):
    first = "https://youtu.be/ABCDEFGHIJK"
    second = "https://example.invalid/file"
    started = threading.Event()
    attempts = []

    async def transfer(ctx, params, **kwargs):
        attempts.append(params["url"])
        if len(attempts) == 2:
            started.set()
            await asyncio.sleep(30)
        file = kwargs["scratch"] / "sample.mp4"
        file.write_bytes(b"fixture")
        return [file]

    monkeypatch.setattr(downloader, "fetch", transfer)
    params = {"url": first + "\n" + second, "item_presets": ["full", "hd"]}
    job = client.post("/api/tools/download", data={"params": json.dumps(params)}).json()
    assert started.wait(5)
    route = "/api/jobs/" + job["id"]
    paused = client.post(route + "/pause").json()
    assert paused["retryable"] and len(paused["files"]) == 1
    assert paused["data"]["failed_links"] == [1]
    assert client.post(
        "/api/downloader/duplicates",
        json=["https://youtube.com/shorts/ABCDEFGHIJK", second],
    ).json() == [0]
    resumed = finish(client, client.post(route + "/retry"))
    assert resumed["status"] == "done"
    assert attempts == [first, second, second]
