"""Target-size still images and batch media conversion."""

import io
import os

from PIL import Image, ImageOps

from core.queue import ToolError

from ._common import choice, integer, out_name
from .media_lab import IMAGES, MEDIA, VIDEO, ff, media, photo
from .pdf_suite import field, select


def fit_image(path, output, limit):
    with Image.open(path) as src:
        if src.width * src.height > int(os.getenv("GPT_HUB_IMAGE_PIXELS", "48000000")):
            raise ToolError("Image exceeds the server pixel limit.")
        if getattr(src, "n_frames", 1) != 1:
            raise ToolError("Select a still image. Animated images are not supported.")
        image = ImageOps.exif_transpose(src).convert("RGBA")
    codec = "WEBP" if output.suffix == ".webp" else "JPEG"
    if codec == "JPEG":
        flat = Image.new("RGB", image.size, "white")
        flat.paste(image, mask=image.getchannel("A"))
        image = flat
    image.info.clear()
    # Keep the original resolution if possible, then shrink until a usable quality fits.
    while True:
        low, high, best = 40, 95, None
        while low <= high:
            quality = (low + high) // 2
            buffer = io.BytesIO()
            image.save(buffer, format=codec, quality=quality, method=2)
            if buffer.tell() <= limit:
                best = buffer
                low = quality + 1
            else:
                high = quality - 1
        if best:
            output.write_bytes(best.getvalue())
            return image.size
        if max(image.size) <= 32:
            raise ToolError("Choose a larger target size.")
        ratio = min(0.8, (limit / buffer.tell()) ** 0.5)
        image = image.resize(
            tuple(max(1, int(d * ratio)) for d in image.size), Image.Resampling.LANCZOS
        )


async def compress_images(ctx, files, p):
    limit = integer(p, "kib", 500, 5, 32768) * 1024
    kind = choice(p, "format", "jpg", ("jpg", "webp"))
    notes = []
    for i, item in enumerate(files):
        ctx.progress(100 * i / len(files), f"Compressing photo {i + 1} of {len(files)}")
        output = ctx.output(out_name(item, "." + kind))
        try:
            width, height = await ctx.thread(fit_image, item.path, output, limit)
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise ToolError(
                f"Photo {i + 1} could not be encoded. Check its format and dimensions."
            ) from exc
        notes.append(
            f"{i + 1}. {width} × {height} · {item.path.stat().st_size / 1024:.1f} → {output.stat().st_size / 1024:.1f} KiB"
        )
    ctx.data["text"] = "\n".join(notes)


IM_OUT = {"jpg": "JPEG", "webp": "WebP", "png": "PNG"}
VID_OUT = {"mp4": ("libx264", "aac"), "webm": ("libvpx-vp9", "libopus")}
AUDIO_OUT = {
    "mp3": "libmp3lame",
    "wav": "pcm_s16le",
    "flac": "flac",
    "m4a": "aac",
    "opus": "libopus",
}
FORMATS = {**IM_OUT, **{k: k.upper() for k in (*VID_OUT, *AUDIO_OUT)}}


async def convert_files(ctx, files, p):
    kind = choice(p, "format", "mp4", tuple(FORMATS))
    allowed = IMAGES if kind in IM_OUT else VIDEO if kind in VID_OUT else MEDIA
    if any(f.path.suffix.lower() not in allowed for f in files):
        raise ToolError(
            f"{FORMATS[kind]} accepts {', '.join(allowed)}. Choose matching files or another output format."
        )
    for i, item in enumerate(files):
        ctx.progress(100 * i / len(files), f"Converting file {i + 1} of {len(files)}")
        out = ctx.output(out_name(item, "." + kind))
        if kind in IM_OUT:
            try:
                await ctx.thread(photo, item, out)
            except (OSError, ValueError, Image.DecompressionBombError) as exc:
                raise ToolError(
                    f"Cannot read image {i + 1}. Check the image format."
                ) from exc
            continue
        ctx.require("ffmpeg")
        if kind in VID_OUT:
            video, audio = VID_OUT[kind]
            args = [
                "-map",
                "0:v:0",
                "-map",
                "0:a:0?",
                "-vf",
                "pad=ceil(iw/2)*2:ceil(ih/2)*2",
                "-pix_fmt",
                "yuv420p",
                "-c:v",
                video,
                "-c:a",
                audio,
            ]
            args += (
                ["-movflags", "+faststart", "-preset", "veryfast"]
                if kind == "mp4"
                else ["-deadline", "realtime", "-cpu-used", "5"]
            )
        else:
            args = ["-map", "0:a:0", "-vn", "-c:a", AUDIO_OUT[kind]]
        try:
            await ff(ctx, item.path, *args, "-map_metadata", "-1", out)
        except ToolError as exc:
            raise ToolError(
                f"File {i + 1} could not be converted to {FORMATS[kind]}. Check for a usable {'video' if kind in VID_OUT else 'audio'} track. {exc}"
            ) from exc


TOOLS = [
    media(
        "photo-size",
        "Compress images",
        "Fit each still image under a target size. JPEG uses a white background.",
        compress_images,
        IMAGES,
        [
            field("kib", "Maximum KiB per image", "number", 500, min=5, max=32768),
            select(
                "format", "Output", "jpg", jpg="JPEG", webp="WebP with transparency"
            ),
        ],
        True,
        (),
    ),
    media(
        "file-converter",
        "File converter",
        "Batch convert photos, videos or audio. Extract audio from video.",
        convert_files,
        IMAGES + MEDIA,
        [
            select("format", "Output format", "mp4", **FORMATS),
        ],
        True,
        (),
    ),
]
