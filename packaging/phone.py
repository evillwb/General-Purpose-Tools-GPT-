"""Opt-in phone sharing over a selected private interface."""

import asyncio
import ipaddress
import json
import secrets
import socket

import uvicorn
from starlette.applications import Starlette
from starlette.routing import Mount

from wifi import enable_phone


def interfaces():
    private = [
        ipaddress.ip_network(n)
        for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    ]
    try:
        addresses = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
        return sorted(
            {
                v[-1][0]
                for v in addresses
                if any(ipaddress.ip_address(v[-1][0]) in net for net in private)
            }
        )
    except OSError:
        return []


class Sharing:
    def __init__(self, app):
        self.app = app
        self.server = None
        self.task = None
        self.state = {}

    async def stop(self):
        if self.server:
            self.server.should_exit = True
            await asyncio.gather(self.task, return_exceptions=True)
        self.server = self.task = None
        self.state = {}

    async def request(self, req, output):
        # This control path exists only on the private desktop pipe.
        method = req["method"]
        if method == "DELETE":
            await self.stop()
        if method == "POST":
            address = req["path"].partition("?ip=")[2]
            if address not in interfaces() or self.server:
                raise ValueError("Choose an available network address")
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                sock.bind((address, 0))
                port = sock.getsockname()[1]
                pin = f"{secrets.randbelow(10**12):012d}"
                paired = Starlette(routes=[Mount("/", app=self.app)])
                enable_phone(paired, address, port, pin)
                server = uvicorn.Server(
                    uvicorn.Config(
                        paired,
                        lifespan="off",
                        access_log=False,
                        proxy_headers=False,
                        log_level="error",
                        timeout_graceful_shutdown=4,
                    )
                )
                self.server = server
                self.task = asyncio.create_task(server.serve(sockets=[sock]))
                async with asyncio.timeout(8):
                    while not server.started:
                        if self.task.done():
                            raise RuntimeError("Phone sharing failed")
                        await asyncio.sleep(0.04)
                self.state = dict(url=f"http://{address}:{port}/", pin=pin)
            except BaseException:
                sock.close()
                await self.stop()
                raise
        output.write(json.dumps(dict(addresses=interfaces(), **self.state)).encode())
        return 200, {"content-type": "application/json"}
