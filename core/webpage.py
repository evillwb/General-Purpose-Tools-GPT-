"""Size-limited public HTML retrieval, with the connection pinned to a vetted IP."""

import asyncio
import ipaddress
from urllib.parse import urljoin, urlsplit

import httpx
from fastapi import HTTPException

from .queue import ToolError


async def validate(url):
    from routers.downloader import public

    try:
        host = urlsplit(url).hostname
        if (
            not host
            or len(url) > 4096
            or host.rstrip(".").endswith((".local", ".localhost"))
            or host.rstrip(".") == "localhost"
            or "%" in urlsplit(url).netloc
        ):
            raise ValueError
        ip, _ = await public(url)
        parsed = httpx.URL(url)
        if parsed.host.rstrip(".").lower() != host.rstrip(".").lower() or getattr(
            ipaddress.ip_address(ip), "ipv4_mapped", None
        ):
            raise ValueError
        return parsed, ip
    except (ValueError, ToolError, httpx.InvalidURL) as exc:
        raise HTTPException(422, "Enter a public HTTP or HTTPS URL.") from exc


async def _fetch(url):
    async with httpx.AsyncClient(
        trust_env=False,
        follow_redirects=False,
        timeout=10,
        limits=httpx.Limits(max_keepalive_connections=0),
    ) as client:
        for _ in range(5):
            parsed, ip = await validate(url)
            client.cookies.clear()
            async with client.stream(
                "GET",
                parsed.copy_with(host=ip),
                headers={
                    "Host": parsed.netloc.decode("ascii"),
                    "Accept-Encoding": "identity",
                },
                extensions={"sni_hostname": parsed.raw_host.decode("ascii")},
            ) as response:
                if response.is_redirect and "location" in response.headers:
                    url = urljoin(url, response.headers["location"])
                    continue
                response.raise_for_status()
                if response.headers.get(
                    "content-encoding", "identity"
                ).lower() != "identity" or response.headers.get(
                    "content-type", ""
                ).split(";")[0].lower().strip() not in {
                    "text/html",
                    "application/xhtml+xml",
                    "text/plain",
                }:
                    raise HTTPException(422, "Choose an HTML page.")
                raw = bytearray()
                async for chunk in response.aiter_raw():
                    if len(raw) + len(chunk) > 3 * 1024**2:
                        raise HTTPException(413, "Page exceeds 3 MiB.")
                    raw.extend(chunk)
                try:
                    text = raw.decode(response.encoding or "utf-8", errors="replace")
                except (UnicodeError, LookupError):
                    text = raw.decode("utf-8", errors="replace")
                return url, text
        raise HTTPException(422, "Too many redirects.")


async def fetch(url):
    try:
        return await asyncio.wait_for(_fetch(url), 25)
    except (
        httpx.HTTPError,
        httpx.InvalidURL,
        ValueError,
        LookupError,
        TimeoutError,
    ) as exc:
        raise HTTPException(422, "Cannot read that public page.") from exc


def parse(text):
    from lxml import etree, html

    try:
        return html.fromstring(
            text, parser=html.HTMLParser(no_network=True, remove_comments=True)
        )
    except (etree.ParserError, ValueError) as exc:
        raise HTTPException(422, "No readable HTML.") from exc
