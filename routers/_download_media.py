"""Verify downloaded tracks and make Windows-friendly MP4 files locally."""

import json
import re
from pathlib import Path

from core.queue import JobContext, ToolError

LIMITS = {
    "best": None,
    "full": 1080,
    "exact1080": 1080,
    "hd": 720,
    "low": 360,
    "sd": 480,
    "qhd": 1440,
    "uhd": 2160,
}
LOCAL = ["-protocol_whitelist", "file,pipe"]


class MissingAudio(ToolError):
    """The selected source needs another audio track."""


async def streams(ctx: JobContext, path: Path):
    try:
        result = await ctx.run(
            [
                ctx.require("ffprobe"),
                "-v",
                "error",
                *LOCAL,
                "-show_entries",
                "stream=index,codec_type,codec_name,profile,pix_fmt,channels,width,height,sample_rate:stream_disposition=attached_pic,default",
                "-of",
                "json",
                path,
            ],
            timeout=90,
        )
        tracks = json.loads(result)["streams"]
    except (KeyError, ValueError, ToolError) as exc:
        raise ToolError(
            "Could not read the downloaded media. Check FFprobe or try another quality."
        ) from exc
    video = next(
        (
            s
            for s in tracks
            if s["codec_type"] == "video"
            and not s.get("disposition", {}).get("attached_pic")
        ),
        None,
    )
    audio = [s for s in tracks if s["codec_type"] == "audio"]
    audio.sort(key=lambda s: -s.get("disposition", {}).get("default", 0))
    return video, audio


async def has_signal(ctx, path, track):
    """Decode the full track. A quiet opening is common in music videos."""
    peak = None

    def stats(line):
        nonlocal peak
        match = re.search(r"Peak level dB:\s*(-?inf|[-.\d]+)", line)
        if match:
            peak = float(match[1])

    try:
        await ctx.run(
            [
                ctx.require("ffmpeg"),
                "-hide_banner",
                "-nostdin",
                "-nostats",
                "-xerror",
                *LOCAL,
                "-i",
                path,
                "-map",
                f"0:{track['index']}",
                "-vn",
                "-af",
                "astats=measure_perchannel=none:measure_overall=Peak_level",
                "-f",
                "null",
                "-",
            ],
            on_line=stats,
            timeout=1800,
        )
    except ToolError:
        return False
    return peak is not None and peak > -90


async def compatible_mp4(ctx, source, mode, gpu=False, replacement=None):
    video, tracks = await streams(ctx, source)
    if not video:
        raise ToolError("This source has no video stream. Choose an audio preset.")
    width, height = video.get("width", 0), video.get("height", 0)
    if mode == "exact1080" and min(width, height) != 1080:
        raise ToolError(
            "1080p unavailable. Choose Up to 1080p to allow a lower resolution."
        )
    extra = []
    if replacement:
        _, tracks = await streams(ctx, replacement)
        extra = [*LOCAL, "-i", replacement]
    if not tracks:
        raise MissingAudio("No audio track in this video.")
    limit = LIMITS[mode]
    resize = limit and min(width or height, height) > limit
    copy_video = (
        video.get("codec_name") == "h264"
        and video.get("pix_fmt") == "yuv420p"
        and not resize
    )
    for track in tracks:
        audio_copy = (
            track.get("codec_name") == "aac"
            and track.get("profile") == "LC"
            and track.get("channels") in (1, 2)
            and track.get("sample_rate") in ("44100", "48000")
        )
        target = ctx.temp(".mp4")
        ctx.progress(76, "Preparing Windows-compatible MP4")
        command = [
            ctx.require("ffmpeg"),
            "-nostdin",
            "-y",
            "-v",
            "error",
            *LOCAL,
            "-i",
            source,
            *extra,
            "-map",
            f"0:{video['index']}",
            "-map",
            f"{int(bool(extra))}:{track['index']}",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
        ]
        if audio_copy:
            command += ["-c:a", "copy"]
        else:
            command += [
                "-c:a",
                "aac",
                "-profile:a",
                "aac_low",
                "-ac",
                "2",
                "-ar",
                "48000",
                "-b:a",
                "192k",
            ]
        if copy_video:
            command += ["-c:v", "copy"]
        else:
            scale = "pad=ceil(iw/2)*2:ceil(ih/2)*2"
            if resize:
                scale = f"scale={limit}:-2" if width < height else f"scale=-2:{limit}"
            command += ["-vf", scale, "-pix_fmt", "yuv420p"]
        end = ["-disposition:a:0", "default", "-movflags", "+faststart", target]
        encoders = (
            [[]]
            if copy_video
            else [["-c:v", "libx264", "-preset", "veryfast", "-crf", "19"]]
        )
        if gpu and not copy_video:
            encoders.insert(0, ["-c:v", "h264_nvenc", "-cq", "19"])
        for index, encoder in enumerate(encoders):
            try:
                await ctx.run([*command, *encoder, *end], timeout=3600)
                break
            except ToolError as exc:
                target.unlink(missing_ok=True)
                if index == len(encoders) - 1:
                    raise ToolError(
                        "MP4 conversion failed. Try Original quality or a lower resolution."
                    ) from exc
                ctx.progress(80, "GPU encoding unavailable. Using CPU.")
        ctx.progress(92, "Checking video and decoding audio")
        out_video, out_audio = await streams(ctx, target)
        if (
            not out_video
            or out_video.get("codec_name") != "h264"
            or out_video.get("pix_fmt") != "yuv420p"
        ):
            raise ToolError("MP4 video validation failed.")
        if (
            out_audio
            and out_audio[0].get("codec_name") == "aac"
            and await has_signal(ctx, target, out_audio[0])
        ):
            ctx.data["text"] = (
                f"Verified MP4 · {out_video['width']}×{out_video['height']} · H.264 + AAC"
            )
            return target
        target.unlink(missing_ok=True)
    raise MissingAudio("The downloaded audio is missing, silent or unreadable.")
