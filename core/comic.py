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


class ReaderHTTPError(ComicError):
    def __init__(self, code):
        self.code = code
        super().__init__(
            f"Reader returned HTTP {code}. Check public access and the chapter URL."
        )


def fetch(url, limit, rate=0, *, gallery=None):
    # Retry a single failed page instead of throwing away a long chapter.
    for attempt in range(3):
        try:
            return _fetch(url, limit, rate, gallery=gallery)
        except ReaderHTTPError as exc:
            if attempt == 2 or exc.code not in (500, 502, 503, 504):
                raise
        except ComicError as exc:
            if attempt == 2 or not isinstance(
                exc.__cause__, (TimeoutError, ConnectionError)
            ):
                raise
        time.sleep(2**attempt)


def _fetch(url, limit, rate=0, *, gallery=None):
    checked(url)
    headers = {"User-Agent": "GPT-Hub/5.2", "Accept-Encoding": "identity"}
    if gallery:
        headers["Referer"] = gallery
        headers["Accept"] = "image/webp,image/*,*/*;q=0.8"
    req = Request(url, headers=headers)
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
        raise ReaderHTTPError(exc.code) from exc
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
        "reader-pages",
        "chapter-pages",
        "reading-area",
        "reader-content",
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
                "data-lazy",
                "data-original-src",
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
            # Some lazy readers expose only a responsive image list.
            choices = []
            for candidate in (a.get("data-srcset") or a.get("srcset") or "").split(","):
                match = re.fullmatch(r"\s*([^\s,]+)\s+([1-9][0-9]{0,4})w\s*", candidate)
                if match and not match[1].startswith("data:"):
                    choices.append((int(match[2]), match[1]))
            if choices:
                self.images[urljoin(self.base, max(choices)[1])] = None
                if len(self.images) > MAX_PAGES:
                    raise ComicError("Choose a chapter of up to 500 pages.")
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


def gallery_links(data, number):
    if not isinstance(data, dict) or str(data.get("id")) != number:
        raise ValueError
    media = str(data["media_id"])
    entries = data["pages"] if "pages" in data else data["images"]["pages"]
    if (
        not re.fullmatch(r"[0-9]{1,15}", media)
        or not isinstance(entries, list)
        or not 1 <= len(entries) <= MAX_PAGES
        or data.get("num_pages", len(entries)) != len(entries)
    ):
        raise ValueError
    ext = {"j": "jpg", "p": "png", "g": "gif", "w": "webp"}
    links = []
    for i, entry in enumerate(entries, 1):
        prefix = f"galleries/{media}/{i}."
        if "pages" in data:
            path = entry["path"]
            if entry["number"] != i or path not in {
                prefix + suffix for suffix in ext.values()
            }:
                raise ValueError
        else:
            path = prefix + ext[entry["t"]]
        links.append("https://i.nhentai.net/" + path)
    return links


class GalleryPage(HTMLParser):
    """Read only the gallery's embedded SvelteKit response, never scripts."""

    def __init__(self, endpoint):
        super().__init__()
        self.endpoint = endpoint
        self.capture = False
        self.body = None

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            a = dict(attrs)
            self.capture = (
                a.get("type") == "application/json"
                and "data-sveltekit-fetched" in a
                and (a.get("data-url") or "").partition("?")[0] == self.endpoint
            )

    def handle_endtag(self, tag):
        if tag == "script":
            self.capture = False

    def handle_data(self, text):
        if self.capture:
            self.body = text


def gallery_pages(number, rate):
    endpoint = "/api/v2/galleries/" + number
    invalid = (ValueError, KeyError, TypeError, RecursionError)
    try:
        raw, _ = fetch("https://nhentai.net" + endpoint, 2 * MIB, rate)
        return gallery_links(json.loads(raw), number)
    except ReaderHTTPError as exc:
        if exc.code not in (403, 404):
            raise
    except invalid:
        pass
    try:
        raw, base = fetch(f"https://nhentai.net/g/{number}/", 4 * MIB, rate)
    except ReaderHTTPError as exc:
        raise ComicError(
            f"Gallery page refused access (HTTP {exc.code}). No public gallery data available."
        ) from exc
    if checked(base).hostname not in GALLERY:
        raise ComicError("Gallery redirected outside the public reader.")
    reader = GalleryPage(endpoint)
    reader.feed(raw.decode("utf-8", "replace"))
    reader.close()
    try:
        payload = json.loads(reader.body)
        if payload["status"] != 200:
            raise ValueError
        return gallery_links(json.loads(payload["body"]), number)
    except invalid as exc:
        raise ComicError(
            "No complete public gallery metadata found. Browser verification may be required. Maximum 500 pages."
        ) from exc


def pages(url, rate):
    p = checked(url)
    if p.hostname in GALLERY:
        m = re.fullmatch(r"/g/([1-9][0-9]{0,9})/?", p.path)
        if not m:
            raise ComicError("Paste a full gallery link ending in /g/number/.")
        return gallery_pages(m[1], rate)
    if p.hostname in READER and not (
        p.path.startswith("/read/") or re.search(r"/chapter[-/][0-9]", p.path)
    ):
        raise ComicError("Open a MangaFire chapter and paste its /read/ link.")
    raw, base = fetch(url, 4 * MIB, rate)
    if (
        p.hostname in READER
        and urlsplit(base).path.startswith("/title/")
        and "/chapter" not in urlsplit(base).path
    ):
        raise ComicError(
            "MangaFire redirected to the series page. Open a chapter and copy its current reader link. Script-only chapters are unsupported."
        )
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
    page = checked(url)
    options = {}
    if page.hostname in GALLERY:
        options["gallery"] = "https://nhentai.net" + page.path.rstrip("/") + "/"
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
                try:
                    image, _ = fetch(link, min(24 * MIB, remaining), rate, **options)
                except ReaderHTTPError as exc:
                    raise ComicError(
                        f"Image {i} of {len(links)} refused (HTTP {exc.code}). No partial CBZ was saved."
                    ) from exc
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
