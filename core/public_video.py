"""Pin the public video landing page to the user's URL in a single-job process."""

import io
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
