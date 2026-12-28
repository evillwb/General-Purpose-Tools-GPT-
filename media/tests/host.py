"""Test pairing and range responses against the existing Hub routes in this checkout."""

import sqlite3
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))
sys.path.insert(0, str(root / "packaging"))
from core.history import DownloadHistory, routes
from wifi import enable_phone

with TemporaryDirectory() as folder:
    tmp = Path(folder)
    store = SimpleNamespace(_connect=lambda: sqlite3.connect(tmp / "history.db"))
    history = DownloadHistory(store, tmp)
    job = "a" * 32
    (tmp / job).mkdir()
    path = tmp / job / ("b" * 32 + ".wav")
    path.write_bytes(bytes(range(100)))
    history.record(
        SimpleNamespace(id=job, files=[SimpleNamespace(name="test.wav", path=path)])
    )
    app = FastAPI()
    app.include_router(routes(SimpleNamespace(history=history)))
    enable_phone(app, "192.168.1.6", 43210, "012345678901")
    with TestClient(
        app, base_url="http://192.168.1.6:43210", client=("192.168.1.10", 50000)
    ) as c:
        api = "/api/download-history"
        assert c.get(api).status_code == 401
        assert (
            c.post(
                "/pair", data={"pin": "012345678901"}, follow_redirects=False
            ).status_code
            == 303
        )
        assert len(c.cookies["hub_pair"]) == 43
        item = c.get(api).json()[0]
        assert item["available"] and item["job"] == job and item["size"] == 100
        for request, end in [("bytes=20-40", 40), ("bytes=20-", 99)]:
            result = c.get(api + "/1/file", headers={"Range": request})
            assert result.status_code == 206
            assert result.headers["content-range"] == f"bytes 20-{end}/100"
            assert result.content == path.read_bytes()[20 : end + 1]
print("Verified Hub pairing, download history and both byte-range formats.")
