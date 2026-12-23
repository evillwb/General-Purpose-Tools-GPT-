"""Exercise the Windows application's transport without creating a web server."""

import asyncio
import importlib.util
import io
import json
import struct
from pathlib import Path
from uuid import uuid4

import pytest

from app import create_app

source = Path(__file__).resolve().parents[1] / "packaging" / "bridge.py"
spec = importlib.util.spec_from_file_location("desktop_bridge", source)
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


def test_partial_and_invalid_messages():
    with pytest.raises(EOFError):
        bridge.receive_request(io.BytesIO(b"{}\n\x04\x00\x00\x00ab"), io.BytesIO())
    with pytest.raises(ValueError):
        bridge.receive_request(
            io.BytesIO(b"{}\n" + struct.pack("<I", bridge.BLOCK + 1)), io.BytesIO()
        )
    for path in (
        "/",
        "file:///secret",
        "https://example.org/api/tools",
        "//example.org/api/tools",
    ):
        with pytest.raises(ValueError):
            asyncio.run(bridge.handle(None, {"path": path}, io.BytesIO(), io.BytesIO()))


def test_transport_frame_and_jobs(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Unexpected listening server")

    monkeypatch.setattr(asyncio, "start_server", forbidden)
    app = create_app(tmp_path / "data", tmp_path / "jobs")
    req = {"method": "GET", "path": "/api/tools"}
    pipe = io.BytesIO(json.dumps(req).encode() + b"\n" + struct.pack("<I", 0))
    body = io.BytesIO()
    output = io.BytesIO()
    parsed = bridge.receive_request(pipe, body)
    status, headers = asyncio.run(bridge.handle(app, parsed, body, output))
    returned = io.BytesIO()
    bridge.reply(returned, status, headers, output)
    returned.seek(0)
    (size,) = struct.unpack("<I", returned.read(4))
    meta = json.loads(returned.read(size))
    payload = returned.read()
    assert meta["status"] == 200 and meta["length"] == len(payload)
    assert {t["id"] for t in json.loads(payload)} == set(app.state.registry.tools)


def test_desktop_transfer_cleanup(tmp_path):
    app = create_app(tmp_path / "data", tmp_path / "jobs")
    transfers = bridge.Uploads()
    key = uuid4().hex
    req = {"path": "/api/desktop/upload/" + key, "method": "POST"}
    content = bytes(range(256)) * 9000
    body = (
        b'--sample\r\nContent-Disposition: form-data; name="file"; filename="test.bin"\r\n\r\n'
        + content
        + b"\r\n--sample--\r\n"
    )
    for i in range(0, len(body), 300000):
        assert transfers.append(req, io.BytesIO(body[i : i + 300000]))[0] == 200
    dest = {
        "path": "/api/shuttle/files",
        "method": "POST",
        "upload": key,
        "content-type": "multipart/form-data; boundary=sample",
    }
    output = io.BytesIO()
    status, _ = asyncio.run(transfers.process(app, dest, output))
    assert status == 200 and not transfers.files
    record = json.loads(output.getvalue())
    assert (tmp_path / "data" / "shelf" / record["id"]).read_bytes() == content
    transfers.append(req, io.BytesIO(b"partial"))
    partial = transfers.files[key]
    transfers.append(dict(req, method="DELETE"), io.BytesIO())
    assert partial.closed and not transfers.files
