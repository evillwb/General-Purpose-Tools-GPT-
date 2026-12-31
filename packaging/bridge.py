"""Private desktop transport for the existing ASGI handlers. No socket server."""

import asyncio
import json
import struct
import sys
import tempfile
from urllib.parse import unquote, urlsplit

ORIGIN = b"gpt-hub.invalid"
BLOCK = 256 * 1024
LIMIT = 510 * 1024 * 1024


def receive_request(pipe, body):
    line = pipe.readline(65536)
    if not line:
        return None
    req = json.loads(line)
    while True:
        (n,) = struct.unpack("<I", pipe.read(4))
        if not n:
            break
        if n > BLOCK or n + body.tell() > LIMIT:
            raise ValueError("Invalid desktop upload")
        block = pipe.read(n)
        if len(block) != n:
            raise EOFError
        body.write(block)
    body.seek(0)
    return req


async def handle(app, req, body, output):
    uri = urlsplit(req["path"])
    if uri.netloc or uri.scheme or not uri.path.startswith("/api/"):
        raise ValueError("Only local API paths are allowed")
    headers = [(b"host", ORIGIN)]
    for key in ("content-type", "range"):
        if req.get(key):
            headers.append((key.encode(), req[key].encode("latin1")))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "http_version": "1.1",
        "method": req["method"],
        "headers": headers,
        "scheme": "https",
        "path": unquote(uri.path),
        "raw_path": uri.path.encode(),
        "query_string": uri.query.encode(),
        "root_path": "",
        "server": (ORIGIN.decode(), 443),
        "client": None,
    }
    status = 500
    response = {}
    finished = asyncio.Event()
    sent = False

    async def receive():
        nonlocal sent
        if sent:
            await finished.wait()
            return {"type": "http.disconnect"}
        chunk = body.read(BLOCK)
        sent = len(chunk) < BLOCK
        return {"type": "http.request", "body": chunk, "more_body": not sent}

    async def send(msg):
        nonlocal status
        if msg["type"] == "http.response.start":
            status = msg["status"]
            for k, v in msg["headers"]:
                if k in (
                    b"content-type",
                    b"accept-ranges",
                    b"content-range",
                    b"content-disposition",
                ):
                    response[k.decode()] = v.decode("latin1")
        elif msg["type"] == "http.response.body":
            output.write(msg.get("body", b""))
            if not msg.get("more_body"):
                finished.set()

    await app(scope, receive, send)
    return status, response


def reply(pipe, status, headers, output):
    meta = json.dumps(
        dict(status=status, headers=headers, length=output.tell())
    ).encode()
    pipe.write(struct.pack("<I", len(meta)) + meta)
    output.seek(0)
    while chunk := output.read(BLOCK):
        pipe.write(chunk)
    pipe.flush()


async def serve(app):
    incoming, outgoing = sys.stdin.buffer, sys.stdout.buffer
    sys.stdout = sys.stderr
    from contextlib import AsyncExitStack
    from phone import Sharing

    from core.windows_update import WindowsUpdate

    updater = WindowsUpdate()
    sharing = Sharing(app)
    async with app.router.lifespan_context(app), AsyncExitStack() as stack:
        stack.push_async_callback(sharing.stop)
        uploads = Uploads()
        stack.callback(uploads.close)
        while True:
            with (
                tempfile.SpooledTemporaryFile(2**21) as upload,
                tempfile.SpooledTemporaryFile(2**21) as result,
            ):
                try:
                    req = await asyncio.to_thread(receive_request, incoming, upload)
                    if req is None:
                        return
                    try:
                        if req["path"].startswith("/api/desktop/upload/"):
                            status, headers = uploads.append(req, upload)
                        elif req["path"] == "/api/desktop/update" and req["method"] in (
                            "GET",
                            "POST",
                        ):
                            result.write(
                                json.dumps(
                                    updater.status(req["method"] == "POST")
                                ).encode()
                            )
                            status, headers = 200, {"content-type": "application/json"}
                        elif req.get("upload"):
                            status, headers = await uploads.process(app, req, result)
                        elif req["path"].partition("?")[0] == "/api/desktop/phone":
                            status, headers = await sharing.request(req, result)
                        else:
                            status, headers = await handle(app, req, upload, result)
                    except Exception:
                        result.seek(0)
                        result.truncate()
                        result.write(b'{"detail":"Desktop processing failed."}')
                        status, headers = 500, {"content-type": "application/json"}
                    await asyncio.to_thread(reply, outgoing, status, headers, result)
                except (BrokenPipeError, EOFError, struct.error):
                    return


class Uploads:
    def __init__(self):
        self.files = {}

    def close(self):
        for stream in self.files.values():
            stream.close()
        self.files.clear()

    def append(self, req, block):
        import re

        key = req["path"].split("/")[-1]
        if not re.fullmatch("[0-9a-f]{32}", key):
            raise ValueError
        if req["method"] == "DELETE":
            if stream := self.files.pop(key, None):
                stream.close()
        elif req["method"] == "POST":
            if key not in self.files:
                if len(self.files) >= 12:
                    return 429, {}
                self.files[key] = tempfile.SpooledTemporaryFile(2**21)
            dest = self.files[key]
            while data := block.read(BLOCK):
                if dest.tell() + len(data) > LIMIT:
                    self.files.pop(key).close()
                    return 413, {}
                dest.write(data)
        return 200, {}

    async def process(self, app, req, output):
        with self.files.pop(req["upload"]) as body:
            body.seek(0)
            return await handle(app, req, body, output)
