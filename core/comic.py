"""Public chapter to CBZ worker. Run only inside a network-guarded subprocess."""

import ipaddress
import json
import os
import re
import shutil
import sys
import time
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, ProxyHandler, HTTPRedirectHandler, build_opener

MIB = 1024 * 1024
MAX_PAGES = 500
MAX_BYTES = 512 * MIB
GALLERY = {"nhentai.net", "www.nhentai.net"}
READER = {"mangafire.to", "www.mangafire.to"}


class ComicError(Exception):
    """Safe to display on both platforms."""


def checked(url):
    try:
        page = urlsplit(url)
        if (
            page.scheme == "https"
            and page.hostname
            and page.port in (None, 443)
            and page.username is None
            and page.password is None
            and len(url) <= 8192
            and not re.search(r"[\s\\\x00-\x1f]", url)
            and not page.hostname.rstrip(".").endswith((".local", ".localhost"))
            and page.hostname.rstrip(".") != "localhost"
        ):
            return page
    except ValueError:
        pass
    raise ComicError("Use public HTTPS chapter links without credentials.")


def guard(event, args):
    if event == "socket.connect":
        addr = args[1]
        if not isinstance(addr, tuple) or addr[1] != 443:
            raise PermissionError("HTTPS only")
        ip = ipaddress.ip_address(addr[0])
        if (
            not ip.is_global
            or ip.is_multicast
            or ip.is_reserved
            or getattr(ip, "ipv4_mapped", None)
        ):
            raise PermissionError("Private destination")
    elif event in ("socket.bind", "subprocess.Popen"):
        raise PermissionError("Disabled in chapter worker")


class Redirects(HTTPRedirectHandler):
    max_redirections = 4

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        checked(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, limit, rate=0):
    checked(url)
    req = Request(
        url, headers={"User-Agent": "GPT-Hub/5.2", "Accept-Encoding": "identity"}
    )
    try:
        with build_opener(ProxyHandler({}), Redirects()).open(
            req, timeout=22
        ) as response:
            if response.status != 200:
                raise ComicError("The reader returned an incomplete response.")
            data = bytearray()
            start = time.monotonic()
            while len(data) <= limit:
                chunk = response.read(min(65536, limit + 1 - len(data)))
                if not chunk:
                    if response.headers.get("Content-Length") not in (
                        None,
                        str(len(data)),
                    ):
                        raise ComicError("Incomplete chapter file. Retry later.")
                    return data, response.url
                data.extend(chunk)
                if rate:
                    time.sleep(
                        max(0, len(data) / (rate * 1024) - (time.monotonic() - start))
                    )
            raise ComicError("Chapter or page exceeds the download size limit.")
    except HTTPError as exc:
        exc.close()
        raise ComicError(
            f"Reader returned HTTP {exc.code}. Check public access and the chapter URL."
        ) from exc
    except (OSError, ValueError) as exc:
        raise ComicError(
            "Could not read the public chapter. Check the connection or link."
        ) from exc


class Reader(HTMLParser):
    # Only page images in a reader, never an entire site's decorations or thumbnails.
    containers = {
        "reader",
        "readerarea",
        "reader-area",
        "chapter-content",
        "reading-content",
        "reading-page",
        "page-break",
        "chapter-images",
        "manga-reader",
        "reader-images",
        "comic-page",
        "pages",
        "image-container",
        "readarea",
    }

    def __init__(self, base):
        super().__init__()
        self.base = base
        self.images = {}
        self.stack = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        markers = set(
            ((a.get("id") or "") + " " + (a.get("class") or "")).lower().split()
        )
        inside = bool(self.stack and self.stack[-1][1] or markers & self.containers)
        if tag == "img" and (
            inside
            or markers
            & {"reader-image", "chapter-img", "wp-manga-chapter-img", "page-image"}
            or "data-page" in a
        ):
            if markers & {"ad", "avatar", "banner", "thumb", "thumbnail", "logo"}:
                return
            for key in (
                "data-src",
                "data-original",
                "data-lazy-src",
                "data-url",
                "src",
            ):
                value = (a.get(key) or "").strip()
                if value and not value.startswith("data:"):
                    self.images[urljoin(self.base, value)] = None
                    if len(self.images) > MAX_PAGES:
                        raise ComicError("Choose a chapter of up to 500 pages.")
                    return
        if tag not in (
            "img",
            "br",
            "hr",
            "meta",
            "link",
            "input",
            "source",
            "wbr",
            "area",
            "base",
            "col",
            "embed",
            "param",
            "track",
        ):
            if len(self.stack) >= 256:
                raise ComicError("Invalid chapter layout.")
            self.stack.append((tag, inside))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                return


def pages(url, rate):
    p = checked(url)
    if p.hostname in GALLERY:
        m = re.fullmatch(r"/g/([1-9]\d{0,9})/?", p.path)
        if not m:
            raise ComicError("Paste a full gallery link ending in /g/number/.")
        raw, _ = fetch("https://nhentai.net/api/gallery/" + m[1], 2 * MIB, rate)
        try:
            data = json.loads(raw)
            media = str(data["media_id"])
            entries = data["images"]["pages"]
            if (
                not re.fullmatch(r"\d{1,15}", media)
                or not isinstance(entries, list)
                or not 1 <= len(entries) <= MAX_PAGES
                or int(data["id"]) != int(m[1])
                or data.get("num_pages", len(entries)) != len(entries)
            ):
                raise ValueError()
            ext = {"j": "jpg", "p": "png", "g": "gif", "w": "webp"}
            return [
                f"https://i.nhentai.net/galleries/{media}/{i}." + ext[e["t"]]
                for i, e in enumerate(entries, 1)
            ]
        except (ValueError, TypeError, KeyError, RecursionError) as exc:
            raise ComicError(
                "No complete public gallery metadata found. Maximum 500 pages."
            ) from exc
    if p.hostname in READER and not p.path.startswith("/read/"):
        raise ComicError("Open a MangaFire chapter and paste its /read/ link.")
    raw, base = fetch(url, 4 * MIB, rate)
    reader = Reader(base)
    reader.feed(raw.decode("utf-8", "replace"))
    reader.close()
    if not reader.images:
        raise ComicError(
            "No public page images in this chapter. Script-only and protected readers are unsupported."
        )
    return list(reader.images)


def image_type(data):
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith((b"GIF89a", b"GIF87a")):
        return "gif"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "webp"
    raise ComicError("A page was not a supported image. No partial CBZ was saved.")


def archive(url, target, limit, rate, progress):
    if not 0 <= rate <= 16384:
        raise ComicError("Invalid speed limit.")
    links = pages(url, rate)
    limit = min(limit, MAX_BYTES)
    partial = target.with_suffix(".partial")
    try:
        with zipfile.ZipFile(partial, "x", compression=zipfile.ZIP_STORED) as z:
            for i, link in enumerate(links, 1):
                if shutil.disk_usage(target.parent).free < 64 * MIB:
                    raise ComicError("Free up storage before saving this chapter.")
                remaining = limit - z.fp.tell() - 128 * len(links) - 128
                if remaining < 1:
                    raise ComicError("Chapter exceeds the download size limit.")
                image, _ = fetch(link, min(24 * MIB, remaining), rate)
                z.writestr(f"{i:04d}." + image_type(image), image)
                progress(i, len(links))
        if partial.stat().st_size > limit:
            raise ComicError("Chapter exceeds the download size limit.")
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.addaudithook(guard)
    try:
        archive(
            sys.argv[1],
            Path(sys.argv[2]),
            int(sys.argv[3]),
            int(sys.argv[4]),
            lambda i, n: print("PAGE", i, n, flush=True),
        )
    except ComicError as exc:
        print("READER", exc, flush=True)
        sys.exit(2)
    except Exception:
        print(
            "READER Could not save this chapter. Check the source and free storage.",
            flush=True,
        )
        sys.exit(2)
