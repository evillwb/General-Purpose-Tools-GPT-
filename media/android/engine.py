"""One public link per process. Only structured, sanitized results leave the job directory."""

import ipaddress
import json
import os
from pathlib import Path
import re
import sys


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


def progress(data):
    if data.get("status") == "downloading":
        Path("next").write_text(
            f"{int(data.get('downloaded_bytes') or 0)} {int(data.get('total_bytes') or data.get('total_bytes_estimate') or 0)}"
        )
        os.replace("next", "progress")


def select(info, *, incomplete=False):
    if (
        info.get("is_live")
        or info.get("has_drm")
        or info.get("availability") not in (None, "public", "unlisted")
    ):
        return "Unavailable"


def options(bin_dir, preset):
    opts = dict(
        quiet=True,
        no_warnings=True,
        proxy="",
        cachedir=False,
        remote_components=[],
        js_runtimes={"quickjs": {"path": bin_dir + "/libqjs.so"}},
        ffmpeg_location=bin_dir + "/libffmpeg.so",
        socket_timeout=25,
        retries=2,
        fragment_retries=2,
        skip_unavailable_fragments=False,
        outtmpl="media.%(ext)s",
        progress_hooks=[progress],
        match_filter=select,
        noplaylist=True,
        playlistend=1,
        fixup="never",
        hls_prefer_native=True,
    )
    if preset == "playlist":
        opts.update(
            extract_flat=True, playlistend=201, noplaylist=False, skip_download=True
        )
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
        height = int(preset)
        opts.update(
            format=f"bv[height<={height}][ext=mp4]+ba[ext=m4a]/b[height<={height}][ext=mp4]/bv[height<={height}]+ba/b[height<={height}]",
            merge_output_format="mp4",
            postprocessors=[dict(key="FFmpegVideoConvertor", preferedformat="mp4")],
        )
    return opts


def run(bin_dir, preset, url):
    from yt_dlp import YoutubeDL
    from yt_dlp.globals import plugin_dirs

    plugin_dirs.value = []
    with YoutubeDL(options(bin_dir, preset)) as client:
        info = client.extract_info(url, download=preset != "playlist")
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
    if preset != "original" and ext != ("mp4" if preset.isdigit() else preset):
        raise ValueError()
    title = (
        re.sub(r"[^\w .()-]", "_", info.get("title") or "Video")[:55].strip(". ")
        or "Video"
    )
    file.rename("finished")
    return dict(name=f"{title}.{ext}", type=types[ext])


if __name__ == "__main__":
    sys.addaudithook(guard)
    try:
        data = run(*sys.argv[1:], sys.stdin.read().strip())
    except Exception:
        data = {
            "error": "No supported public media. Check access, format, network and storage. Login and protected streams are unavailable."
        }
    Path("result.json").write_text(json.dumps(data))
