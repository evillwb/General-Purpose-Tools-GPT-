"""Live webpage printing through browser pipes. No local proxy listener."""

import asyncio
import http.client
import socket
from urllib.parse import urljoin, urlsplit

from core.queue import ToolError
from .downloader import public


def fetch_asset(url, endpoint):
    parts = urlsplit(url)
    cls = (
        http.client.HTTPSConnection
        if parts.scheme == "https"
        else http.client.HTTPConnection
    )
    conn = cls(parts.hostname, port=parts.port, timeout=12)
    # Keep original hostname for Host, SNI and certificate validation.
    conn._create_connection = lambda *a, **kw: socket.create_connection(
        endpoint, timeout=12
    )
    try:
        conn.request(
            "GET",
            parts._replace(
                scheme="", netloc="", fragment="", path=parts.path or "/"
            ).geturl(),
            headers={
                "Accept-Encoding": "identity",
                "User-Agent": "Mozilla/5.0 GPT-Hub/4.9.0",
            },
        )
        with conn.getresponse() as r:
            if r.status in (301, 302, 303, 307, 308) and r.getheader("Location"):
                return urljoin(url, r.getheader("Location"))
            data = r.read(12 * 1024**2 + 1)
            if len(data) > 12 * 1024**2:
                raise ValueError("Page asset exceeds limit")
            return (
                r.status,
                r.getheader("Content-Type", "application/octet-stream"),
                data,
            )
    finally:
        conn.close()


async def print_public(ctx, link, target):
    from playwright.async_api import async_playwright, Error

    remaining = 64 * 1024 * 1024
    budget = 160
    slots = asyncio.Semaphore(6)

    async def serve(route):
        nonlocal remaining, budget
        request = route.request
        try:
            if request.method != "GET" or request.resource_type in (
                "media",
                "websocket",
                "eventsource",
            ):
                return await route.abort()
            async with slots:
                url = request.url
                for _ in range(6):
                    budget -= 1
                    if budget < 0 or remaining <= 0:
                        break
                    addr = await public(url)
                    response = await asyncio.to_thread(fetch_asset, url, addr)
                    if isinstance(response, str):
                        url = response
                        continue
                    status, mime, body = response
                    remaining -= len(body)
                    if remaining < 0:
                        break
                    return await route.fulfill(
                        status=status, content_type=mime, body=body
                    )
        except (ToolError, OSError, ValueError, http.client.HTTPException, Error):
            pass
        try:
            await route.abort()
        except Error:
            pass

    try:
        async with asyncio.timeout(90), async_playwright() as pw:
            browser = await pw.chromium.launch(
                executable_path=ctx.require("browser"),
                headless=True,
                args=[
                    "--proxy-server=http://127.0.0.1:0",
                    "--proxy-bypass-list=<-loopback>",
                    "--disable-background-networking",
                    "--disable-quic",
                ],
            )
            try:
                context = await browser.new_context(
                    service_workers="block",
                    accept_downloads=False,
                    java_script_enabled=False,
                )
                await context.route("**/*", serve)
                page = await context.new_page()
                response = await page.goto(link, wait_until="load", timeout=60000)
                if not response or not response.ok:
                    raise ToolError(
                        "The website refused the request or the page could not load."
                    )
                await page.pdf(path=target, format="A4", print_background=True)
            finally:
                await browser.close()
    except (Error, TimeoutError) as exc:
        raise ToolError(
            "Could not render this public page. Check the URL and Chrome or Edge installation."
        ) from exc
