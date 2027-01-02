"""Pin the public video landing page to the user's URL in a single-job process."""

import io
import ipaddress
import re
from urllib.parse import urlsplit, parse_qs


def bind_page(url, document=None):
    """Keep the extractor for formats, without silently switching regional sites.

    Android supplies an anonymous page from its guarded HTTPS client. Desktop
    keeps yt-dlp's existing transport (including any user-selected settings).
    """
    page = urlsplit(url)
    host = re.fullmatch(
        r"(?:[a-z0-9-]+\.)*(pornhub\.(?:com|net|org))", page.hostname or ""
    )
    keys = parse_qs(page.query, keep_blank_values=True).get("viewkey", [])
    if (
        not host
        or page.scheme != "https"
        or page.username is not None
        or page.port not in (443, None)
        or page.path != "/view_video.php"
        or len(keys) != 1
        or not re.fullmatch("[a-z0-9]{1,128}", keys[0])
    ):
        return
    from yt_dlp.extractor.pornhub import PornHubIE
    from yt_dlp.networking import Response

    original = PornHubIE._download_webpage_handle
    canonical = f"https://www.{host[1]}/view_video.php?viewkey={keys[0]}"

    def read(self, request, video_id, *args, **kwargs):
        if request == canonical and video_id == keys[0]:
            if document is not None:
                return document.decode("utf-8", "replace"), Response(
                    io.BytesIO(document),
                    url,
                    {"Content-Type": "text/html; charset=utf-8"},
                )
            request = url
        return original(self, request, video_id, *args, **kwargs)

    PornHubIE._download_webpage_handle = read


def canonical(url):
    """Normalize only known public share formats. Leave signed media URLs intact."""
    try:
        page = urlsplit(url)
        if (
            page.scheme != "https"
            or page.username is not None
            or page.port not in (None, 443)
            or re.search(r"[\s\\\x00-\x1f]", url)
        ):
            return url
        host = page.hostname or ""
        path = page.path
        if re.fullmatch(r"(?:www\.|m\.)?douyin\.com|(?:www\.)?iesdouyin\.com", host):
            ids = parse_qs(page.query).get("modal_id", [])
            match = re.fullmatch(r"/(?:share/)?video/([0-9]{5,25})/?", path)
            if match:
                return "https://www.douyin.com/video/" + match[1]
            if len(ids) == 1 and re.fullmatch("[0-9]{5,25}", ids[0]):
                return "https://www.douyin.com/video/" + ids[0]
        if host in ("m.bilibili.com", "bilibili.com", "www.bilibili.com"):
            match = re.fullmatch(r"/video/(BV[a-zA-Z0-9]{10}|av[0-9]+)/?", path)
            if match:
                part = parse_qs(page.query).get("p", [""])[0]
                return (
                    "https://www.bilibili.com/video/"
                    + match[1]
                    + ("?p=" + part if re.fullmatch("[1-9][0-9]{0,4}", part) else "")
                )
        # Normalize only recognized single-video routes. Never forward a nested
        # share URL, signed query or unlisted Vimeo hash to another endpoint.
        query = parse_qs(page.query, keep_blank_values=True)
        if host in ("vimeo.com", "www.vimeo.com", "m.vimeo.com"):
            video = re.fullmatch(r"/([0-9]{1,15})/?", path)
            if video and query.keys() <= {"share", "ts", "autoplay"}:
                return "https://player.vimeo.com/video/" + video[1]
        if host in (
            "facebook.com",
            "m.facebook.com",
            "mobile.facebook.com",
            "www.facebook.com",
            "web.facebook.com",
        ):
            reel = re.fullmatch(r"/reels?/([0-9]{1,25})/?", path)
            if reel:
                return "https://www.facebook.com/reel/" + reel[1]
            if path in ("/watch", "/watch/", "/video.php", "/video/video.php"):
                ids = query.get("v", [])
                if len(ids) == 1 and re.fullmatch("[0-9]{1,25}", ids[0]):
                    return "https://www.facebook.com/watch/?v=" + ids[0]
            video = re.fullmatch(r"/([\w.]+)/videos/(?:[\w.-]+/)?([0-9]{1,25})/?", path)
            if video:
                return f"https://www.facebook.com/{video[1]}/videos/{video[2]}/"
        if host in (
            "youtube.com",
            "www.youtube.com",
            "m.youtube.com",
            "www.youtube-nocookie.com",
            "music.youtube.com",
            "youtu.be",
            "www.youtu.be",
        ):
            ids = query.get("v", [])
            if (
                path == "/watch"
                and "list" not in query
                and len(ids) == 1
                and re.fullmatch(r"[A-Za-z0-9_-]{11}", ids[0])
            ):
                return "https://www.youtube.com/watch?v=" + ids[0]
            route = (
                r"/([\w-]{11})/?"
                if host.endswith("youtu.be")
                else r"/(?:embed|shorts|live|v)/([\w-]{11})/?"
            )
            video = re.fullmatch(route, path, re.ASCII)
            if video and "list" not in query:
                return "https://www.youtube.com/watch?v=" + video[1]
        if host in (
            "x.com",
            "mobile.x.com",
            "mobile.twitter.com",
            "twitter.com",
            "www.x.com",
            "www.twitter.com",
        ):
            match = re.fullmatch(
                r"/(?:(?:i/web|[a-zA-Z0-9_]+)/status|statuses)/([0-9]+)(/video/[1-9])?/?",
                path,
            )
            if match:
                return "https://x.com/i/status/" + match[1] + (match[2] or "")
        if host in ("www.instagram.com", "instagram.com", "m.instagram.com"):
            match = re.fullmatch(
                r"/(?:[A-Za-z0-9_.]+/)?(reels?|p|tv)/([a-zA-Z0-9_-]+)/?", path
            )
            if match and "img_index" not in parse_qs(page.query):
                return (
                    "https://www.instagram.com/"
                    + match[1].rstrip("s")
                    + "/"
                    + match[2]
                    + "/"
                )
        if host in ("www.tiktok.com", "m.tiktok.com", "tiktok.com"):
            embed = re.fullmatch(
                r"/(?:embed(?:/v2)?|player/v1|share/video|v)/([0-9]{1,25})(?:\.html)?/?",
                path,
            )
            if embed:
                return "https://www.tiktok.com/embed/" + embed[1]
            match = re.fullmatch(r"/(@[\w.-]+/video/[0-9]+)/?", path)
            if match:
                return "https://www.tiktok.com/" + match[1]
    except ValueError:
        pass
    return url


def public_sources(html):
    """Only accept explicit HTTPS video sources, never execute player code."""
    import html as markup

    if re.search(r'(?i)controlslist\s*=\s*["\x27][^"\x27]*nodownload', html):
        return []
    urls = {}
    for m in re.finditer(
        r"""(?i)\b(?:source(?:240|360|480|720|1080|1440|2160)?|hlsUrl|file|videoUrl)["']?\s*[:=]\s*["'](https://[^"'\s<>]{1,8192})["']""",
        html.replace(r"\/", "/"),
    ):
        url = markup.unescape(m[1])
        try:
            p = urlsplit(url)
            host = (p.hostname or "").rstrip(".").lower()
            if host == "localhost" or host.endswith((".local", ".localhost")):
                continue
            try:
                address = ipaddress.ip_address(host)
            except ValueError:
                if "." not in host or host.replace(".", "").isdigit():
                    continue
            else:
                address = getattr(address, "ipv4_mapped", None) or address
                if not address.is_global or address.is_multicast:
                    continue
            if (
                p.hostname
                and p.username is None
                and p.port in (None, 443)
                and not re.search(r"[\s\\\x00-\x1f]", url)
                and p.path.lower().endswith((".m3u8", ".mp4"))
            ):
                urls[url] = None
        except ValueError:
            continue
        if len(urls) >= 8:
            break
    return list(urls)


def enable_share_links():
    """Called only inside a single-use, network-guarded yt-dlp worker."""
    from yt_dlp.extractor.generic import GenericIE
    from yt_dlp.utils import ExtractorError

    original = GenericIE._extract_embeds
    if getattr(original, "hub_links", False):
        return

    def embeds(self, url, webpage, *, urlh=None, info_dict=None):
        actual = urlh.url if urlh else url
        page = urlsplit(actual)
        if page.scheme == "https" and re.fullmatch(
            r"(?:www\.)?missav\.(?:com|ws|ai|tv|live|plus|is)", page.hostname or ""
        ):
            if re.search(r'(?i)controlslist\s*=\s*["\x27][^"\x27]*nodownload', webpage):
                raise ExtractorError(
                    "This player has disabled downloads.", expected=True
                )
            formats = []
            for link in public_sources(webpage):
                if urlsplit(link).path.lower().endswith(".m3u8"):
                    formats.extend(
                        self._extract_m3u8_formats(
                            link, self._generic_id(actual), "mp4", fatal=False
                        )
                    )
                else:
                    formats.append({"url": link, "ext": "mp4"})
            if formats:
                return [{"id": self._generic_id(actual), "formats": formats}]
        return original(self, url, webpage, urlh=urlh, info_dict=info_dict or {})

    embeds.hub_links = True
    GenericIE._extract_embeds = embeds
    real = GenericIE._real_extract

    def resolve(self, url):
        target = canonical(url)
        if target != url:
            return self.url_result(target)
        return real(self, url)

    GenericIE._real_extract = resolve
