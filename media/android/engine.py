"""One public link per process. Only structured, sanitized results leave the job directory."""

import ipaddress
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit


def guard(event, args):
    if event == "socket.connect":
        address = args[1]
        if not isinstance(address, tuple) or address[1] != 443:
            raise PermissionError("HTTPS required")
        ip = ipaddress.ip_address(address[0])
        if not ip.is_global or ip.is_multicast or getattr(ip, "ipv4_mapped", None):
            raise PermissionError("Public hosts only")
    elif event == "subprocess.Popen":
        executable, command = args[:2]
        if os.path.basename(executable) not in {
            "libffmpeg.so",
            "libffprobe.so",
            "libqjs.so",
        } or any("://" in str(a) for a in command):
            raise PermissionError("Local media only")


def playlist(info):
    rows = []
    seen = set()
    skipped = 0
    entries = info.get("entries") or []
    for entry in entries[:200]:
        key = (entry or {}).get("id") or ""
        if (
            not re.fullmatch(r"[\w-]{11}", key, re.ASCII)
            or key in seen
            or entry.get("availability") not in (None, "public", "unlisted")
            or entry.get("title") in ("[Private video]", "[Deleted video]")
        ):
            skipped += 1
            continue
        seen.add(key)
        rows.append(
            dict(
                title=(entry.get("title") or key)[:140],
                link="https://www.youtube.com/watch?v=" + key,
                host="youtube.com",
            )
        )
    if not rows:
        return {"error": "No accessible videos in this playlist."}
    return dict(
        title=(info.get("title") or "YouTube")[:140],
        items=rows,
        skipped=skipped,
        capped=len(entries) > 200,
    )


def report(stage, done=0, total=0):
    # Publish an atomic snapshot. No source URLs or extractor diagnostics leave the runner.
    Path("next").write_text(f"{stage} {int(done)} {int(total)}")
    os.replace("next", "progress")


def identity(info, preset):
    title = (
        re.sub(
            r"(?i)https?://\S+|[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]",
            " ",
            info.get("title") or "",
        ).strip()[:200]
        or "Video"
    )
    stem = re.sub(r"[^\w .()-]", "_", title)[:55].strip(". ") or "Video"
    ext = "mp4" if preset.isdigit() or preset == "exact1080" else preset
    if ext == "original":
        ext = info.get("ext") or ""
    return dict(
        title=title,
        name=stem + ("." + ext if re.fullmatch("[a-z0-9]{2,5}", ext) else ""),
    )


def progress(data, preset="original"):
    if data.get("status") == "finished":
        report("prepare")
    elif data.get("status") == "downloading":
        info = data.get("info_dict") or {}
        if info.get("title") and not Path("identity").exists():
            Path("identity.tmp").write_text(json.dumps(identity(info, preset)))
            os.replace("identity.tmp", "identity")
        stage = "download"
        if info.get("vcodec") == "none":
            stage = "audio"
        elif info.get("acodec") == "none":
            stage = "video"
        report(
            stage,
            data.get("downloaded_bytes") or 0,
            data.get("total_bytes") or data.get("total_bytes_estimate") or 0,
        )


def processing(data):
    if data.get("status") == "started":
        stage = {
            "Merger": "merge",
            "ExtractAudio": "extract",
            "VideoConvertor": "convert",
        }.get(data.get("postprocessor"))
        if stage:
            report(stage)


def select(info, *, incomplete=False):
    if (
        info.get("is_live")
        or info.get("has_drm")
        or info.get("availability") not in (None, "public", "unlisted")
    ):
        return "Unavailable"


def options(bin_dir, preset, url=""):
    opts = dict(
        quiet=True,
        no_warnings=True,
        proxy="",
        cachedir=False,
        remote_components=[],
        js_runtimes={"quickjs": {"path": bin_dir + "/libqjs.so"}},
        ffmpeg_location=bin_dir + "/libffmpeg.so",
        socket_timeout=25,
        ratelimit=int(os.getenv("HUB_RATE", "0")) * 1024 or None,
        retries=3,
        fragment_retries=3,
        concurrent_fragment_downloads=1
        if int(os.getenv("HUB_RATE", "0"))
        else int(os.getenv("HUB_PARALLEL", "4")),
        extractor_retries=3,
        retry_sleep_functions={
            kind: lambda n: min(8, 2 ** (n - 1))
            for kind in ("http", "fragment", "extractor")
        },
        skip_unavailable_fragments=False,
        outtmpl="media.%(ext)s",
        progress_hooks=[lambda data: progress(data, preset)],
        postprocessor_hooks=[processing],
        match_filter=select,
        noplaylist=True,
        playlistend=1,
        fixup="never",
        hls_prefer_native=True,
    )
    # Test only candidates advertised by the public video extractor.
    # A stale rendition must not prevent selection of another valid stream.
    page = urlsplit(url)
    if (
        preset not in ("probe", "playlist")
        and re.fullmatch(
            r"(?:[a-z0-9-]+\.)*pornhub\.(com|org|net)", page.hostname or ""
        )
        and (page.path == "/view_video.php" or page.path.startswith("/embed/"))
    ):
        opts["check_formats"] = "selected"
    if preset.isdigit() and re.fullmatch(
        r"(?:[a-z0-9-]+\.)*(?:youtube\.com|youtu\.be|xhamster\d*\.(?:com|one|desi)|xvideos\.com|vimeo\.com|dailymotion\.com)",
        page.hostname or "",
    ):
        opts["check_formats"] = "selected"
    if preset == "playlist":
        opts.update(
            extract_flat=True, playlistend=201, noplaylist=False, skip_download=True
        )
    elif preset == "probe":
        opts.update(format="b/bv/ba", skip_download=True, check_formats=False)
    elif preset in ("mp3", "m4a"):
        opts.update(
            format="ba/b",
            postprocessors=[
                dict(
                    key="FFmpegExtractAudio",
                    preferredcodec=preset,
                    preferredquality="320" if preset == "mp3" else "192",
                )
            ],
        )
    elif preset == "original":
        opts.update(format="bv*+ba/b", merge_output_format="mkv")
    else:
        opts.update(
            format=(
                "bv[ext=mp4][vcodec^=avc]+ba[ext=m4a]/b[ext=mp4][vcodec^=avc]/"
                "bv[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv+ba/b"
            ),
            merge_output_format="mp4",
            postprocessors=[dict(key="FFmpegVideoConvertor", preferedformat="mp4")],
        )
    lang = os.getenv("HUB_CAPTION", "")
    if re.fullmatch("en|ja|zh|ms|ko|fr|es|de|id", lang) and (
        preset.isdigit() or preset == "exact1080"
    ):
        opts.update(
            writesubtitles=True,
            writeautomaticsub=True,
            subtitleslangs=[lang + ".*"],
            subtitlesformat="vtt/srt/best",
        )
        opts["postprocessors"].extend(
            [
                dict(key="FFmpegSubtitlesConvertor", format="srt"),
                dict(key="FFmpegEmbedSubtitle"),
            ]
        )
    return opts


def ranked(selector, preset):
    if preset != "exact1080" and not preset.isdigit():
        return selector
    limit = 1080 if preset == "exact1080" else int(preset)

    def choose(context):
        # Rank by shorter edge first. A 360×640 MP4 must not beat 720×1280
        # just because the latter's height exceeds the requested 1080p cap.
        by_edge = {}
        audio = []
        for fmt in context["formats"]:
            if fmt.get("has_drm") or fmt.get("protocol") == "mhtml":
                continue
            if fmt.get("vcodec") == "none":
                audio.append(fmt)
                continue
            height = fmt.get("height")
            if not height:
                continue
            edge = min(fmt.get("width") or height, height)
            if edge == limit or (preset != "exact1080" and edge < limit):
                by_edge.setdefault(edge, []).append(fmt)
        for edge in sorted(by_edge, reverse=True):
            # Within a resolution prefer MP4, retaining the extractor's
            # codec and bitrate ordering and separate audio candidates.
            for match in selector(dict(context, formats=audio + by_edge[edge])):
                yield match
                return

    return choose


def resolution(fmt):
    width, height = fmt.get("width"), fmt.get("height")
    if width and height:
        return f"{int(width)}×{int(height)}"
    return f"{int(height)}p" if height else ""


def probe(client, info, bin_dir):
    # Use the same selectors as the actual download. Never pass stream URLs,
    # headers or the full extractor result across the Android bridge.
    if not info or info.get("_type", "video") != "video" or select(info):
        return {"error": "Choose one public, recorded video."}
    formats = [f for f in info.get("formats", []) if not f.get("has_drm")]
    if not formats:
        return {"error": "No public formats found for this video."}
    matches = {}
    for preset in (
        "1080",
        "exact1080",
        "720",
        "480",
        "360",
        "1440",
        "2160",
        "original",
        "mp3",
        "m4a",
    ):
        selector = client.build_format_selector(options(bin_dir, preset)["format"])
        sources = client._select_formats(formats, ranked(selector, preset))
        if not sources:
            continue
        source = sources[0]
        parts = source.get("requested_formats") or [source]
        audio = preset in ("mp3", "m4a")
        if audio and all(part.get("acodec") == "none" for part in parts):
            continue
        if not audio and preset != "original" and source.get("vcodec") == "none":
            continue
        sizes = [part.get("filesize") or part.get("filesize_approx") for part in parts]
        matches[preset] = {
            "resolution": "Audio" if audio else resolution(source) or "Original",
            "bytes": int(sum(sizes)) if all(sizes) else -1,
        }
    if not matches:
        return {"error": "No usable formats found for this video."}
    return {"title": (info.get("title") or "Video")[:140], "matches": matches}


def run(bin_dir, preset, url):
    if preset == "comic":
        import comic

        try:
            comic.archive(
                url,
                Path("finished"),
                comic.MAX_BYTES,
                int(os.getenv("HUB_RATE", "0")),
                lambda i, n: report("pages", i, n),
            )
            return {"type": "application/vnd.comicbook+zip"}
        except comic.ComicError as exc:
            return {"error": str(exc)}
    from video_options import activate, fit

    if os.getenv("HUB_ENGINE"):
        activate(os.environ["HUB_ENGINE"])
    from public_video import canonical, enable_share_links

    enable_share_links()
    url = canonical(url)
    if Path("landing.html").is_file():
        from public_video import bind_page

        bind_page(url, Path("landing.html").read_bytes())
    from yt_dlp import YoutubeDL
    from yt_dlp.globals import plugin_dirs

    plugin_dirs.value = []
    opts = options(bin_dir, preset, url)
    cap = (
        int(os.getenv("HUB_FIT", "0")) * 1048576
        if preset.isdigit() or preset in ("exact1080", "original")
        else 0
    )
    if cap:
        opts["max_filesize"] = cap
    with YoutubeDL(opts) as client:
        client.format_selector = ranked(client.format_selector, preset)
        if cap:
            client.format_selector = fit(client.format_selector, cap)
        try:
            info = client.extract_info(
                url, download=preset not in ("playlist", "probe")
            )
        except Exception as exc:
            if cap and "requested format" in str(exc).lower():
                return {
                    "error": "No known-size video fits. Raise the limit or disable Smart size."
                }
            raise
        if preset == "probe":
            return probe(client, info, bin_dir)
    if preset == "playlist":
        return playlist(info)
    types = {
        "mp4": "video/mp4",
        "mkv": "video/x-matroska",
        "webm": "video/webm",
        "mov": "video/quicktime",
        "mp3": "audio/mpeg",
        "m4a": "audio/mp4",
    }
    files = [
        p
        for p in Path(".").glob("media.*")
        if p.suffix[1:] in types and p.stat().st_size
    ]
    if len(files) != 1:
        raise ValueError()
    file = files[0]
    ext = file.suffix[1:]
    if preset != "original" and ext != (
        "mp4" if preset.isdigit() or preset == "exact1080" else preset
    ):
        raise ValueError()
    if cap and file.stat().st_size > cap:
        return {"error": "Final video exceeds Smart size. Choose a lower resolution."}
    file.rename("finished")
    result = dict(identity(info, ext), type=types[ext])
    if ext not in ("mp3", "m4a") and info.get("height"):
        result["resolution"] = resolution(info)
    return result


def failure(error):
    # Never send the original exception (possibly including a signed URL) to notifications.
    reason = re.sub(r"https?://\S+", "", str(error).lower())
    if "http error 451" in reason:
        return {
            "error": "Unavailable for legal reasons (451). Choose another public source."
        }
    if "http error 410" in reason or "url has expired" in reason:
        return {
            "error": "This media link expired or was removed. Check the original public page again."
        }
    if "http error 403" in reason and "webpage" in reason:
        return {
            "error": "The site refused the video page (403). Check public access in your browser. Changing quality cannot fix page access."
        }
    rules = (
        (
            ("tls fingerprint",),
            "The site rejected the downloader connection. Try a direct public video link.",
        ),
        (
            (
                "no video could be found in this tweet",
                "no video found. check if this post",
                "broadcast is no longer available",
            ),
            "No public video found on this post. Check that the original video is still available without signing in.",
        ),
        (
            ("only available for registered users", "only works when logged-in"),
            "This video requires an account. Android accepts public links only.",
        ),
        (
            ("http error 429", "too many requests", "rate limit"),
            "The site is rate limiting requests. Wait before trying again.",
        ),
        (
            (
                "not a bot",
                "confirm you’re human",
                "confirm you are human",
            ),
            "The site requested a human verification check. This can affect public videos. Try later. Changing quality will not resolve it.",
        ),
        (
            (
                "private video",
                "members only",
                "members-only",
                "age-restricted",
                "age verification",
            ),
            "Restricted video. Android supports public links without an account.",
        ),
        (
            (
                "sign in",
                "log in",
                "login required",
                "require login",
                "login is required",
            ),
            "The site requested sign-in or verification. Android downloads public links without a browser session.",
        ),
        (
            ("not available in your country", "geo restricted", "geographic"),
            "The publisher restricts this video in your region.",
        ),
        (
            ("http error 403", "http error 401", "forbidden", "access denied"),
            "The site refused access. Check the public link or share it again.",
        ),
        (
            ("http error 404", "removed", "video unavailable", "deleted"),
            "The post is unavailable. Check the link in a browser.",
        ),
        (
            ("requested format", "no video formats", "no formats found"),
            "That format is unavailable. Try Original or a different resolution.",
        ),
        (("drm", "protected content"), "Protected streams are unsupported."),
        (("no space left", "disk full"), "Free storage on the phone and retry."),
        (
            ("unsupported url", "no suitable extractor"),
            "Share a specific public video or post.",
        ),
        (
            ("ffmpeg", "postprocessing"),
            "Conversion failed. Try Original or a smaller video.",
        ),
    )
    for patterns, message in rules:
        if any(pattern in reason for pattern in patterns):
            return {"error": message}
    if any(
        term in reason
        for term in (
            "timed out",
            "timeout",
            "connection reset",
            "connection aborted",
            "temporary failure",
            "unable to resolve",
            "name resolution",
            "network is unreachable",
            "remote end closed",
            "incomplete read",
            "http error 500",
            "http error 502",
            "http error 503",
            "http error 504",
        )
    ):
        return {
            "error": "Temporary network or server error. Try again later.",
            "retry": True,
        }
    return {
        "error": "Could not read public media. Check the link or try another source."
    }


if __name__ == "__main__":
    sys.addaudithook(guard)
    try:
        data = run(*sys.argv[1:], sys.stdin.read().strip())
    except Exception as exc:
        data = failure(exc)
        if sys.argv[2] == "exact1080" and "format is unavailable" in data["error"]:
            data["error"] = (
                "No playable 1080p video with audio. Choose Change format to see available resolutions, or try Up to 1080p."
            )
    Path("result.json").write_text(json.dumps(data))
