import io, zipfile, math, os
from PIL import Image, ImageOps
from pillow_heif import register_heif_opener
from core.registry import Tool
from core.queue import ToolError
from core.compute import compute
from ._common import number, choice, integer, work, out_name, open_pdf
from .pdf_suite import field, select

register_heif_opener()
IMAGES = (".jpg", ".jpeg", ".webp", ".png", ".heic", ".heif")
VIDEO = (".mp4", ".mkv", ".mov", ".webm", ".avi")
MEDIA = VIDEO + (".mp3", ".aac", ".m4a", ".wav", ".flac", ".ogg", ".opus")
BASE = [
    "-nostdin",
    "-v",
    "error",
    "-y",
    "-filter_threads",
    "1",
    "-protocol_whitelist",
    "file,pipe",
]


async def ff(ctx, path, *args):
    await ctx.run([ctx.require("ffmpeg"), *BASE, "-i", path, *args], timeout=3600)


async def trim(ctx, files, p):
    item = files[0]
    start = number(p, "start", 0, 0, 86400)
    end = number(p, "end", 0, 0, 86400)
    if end and end <= start:
        raise ToolError("End must be later than start.")
    await ctx.run(
        [
            ctx.require("ffmpeg"),
            *BASE,
            "-ss",
            start,
            "-i",
            item.path,
            *(["-t", end - start] if end else []),
            "-c",
            "copy",
            "-avoid_negative_ts",
            "make_zero",
            ctx.output(out_name(item, "-trim" + item.path.suffix)),
        ]
    )


async def compress(ctx, files, p):
    item = files[0]
    target = int(choice(p, "size", "8", ("8", "25"))) * 1000000
    duration = float(
        await ctx.run(
            [
                ctx.require("ffprobe"),
                "-v",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-show_entries",
                "format=duration",
                "-of",
                "csv=p=0",
                item.path,
            ]
        )
    )
    if not math.isfinite(duration) or duration <= 0:
        raise ToolError("Video duration unavailable.")
    budget = target * 8 / duration * 0.95
    audio = min(96000, int(budget * 0.2))
    rate = min(30000000, int(budget - audio))
    out = ctx.output(out_name(item, "-small.mp4"))
    for attempt in range(3):
        if rate < 65000:
            break
        ctx.progress(10 + attempt * 30, "Encoding to fit")
        height = 360 if rate < 500000 else 720 if rate < 2000000 else 1080
        await ff(
            ctx,
            item.path,
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-vf",
            f"scale=-2:trunc(min(ih\\,{height})/2)*2",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "veryfast",
            "-b:v",
            rate,
            "-maxrate",
            rate,
            "-bufsize",
            rate * 2,
            "-c:a",
            "aac",
            "-b:a",
            audio,
            "-movflags",
            "+faststart",
            out,
        )
        if out.stat().st_size <= target:
            return
        rate = int(rate * target / out.stat().st_size * 0.90)
    raise ToolError("This clip cannot fit. Trim it or use a larger target.")


async def animation(ctx, files, p):
    item = files[0]
    kind = choice(p, "format", "gif", ("gif", "webp"))
    size = integer(p, "width", 480, 64, 1280)
    fps = integer(p, "fps", 12, 1, 24)
    filters = f"fps={fps},scale={size}:-2:flags=lanczos"
    if kind == "gif":
        filters += ",split[a][b];[a]palettegen=stats_mode=single[p];[b][p]paletteuse=new=1:dither=bayer"
    await ctx.run([
        ctx.require("ffmpeg"), *BASE, "-abort_on", "empty_output", "-ss", number(p, "start", 0, 0, 86400),
        "-t", number(p, "seconds", 10, 0.1, 60),
        "-i", item.path, "-map", "0:V:0",
        "-map_metadata", "-1",
        "-an",
        "-vf",
        filters,
        "-loop",
        "0",
        ctx.output(out_name(item, "." + kind)),
    ], timeout=3600)


async def normalize(ctx, files, p):
    start = number(p, "start", 0, 0, 86400)
    end = number(p, "end", 0, 0, 86400)
    if end and end <= start:
        raise ToolError("End must be later than start.")
    await ctx.run([
        ctx.require("ffmpeg"), *BASE, "-abort_on", "empty_output", "-ss", start,
        *(["-t", end - start] if end else []),
        "-i", files[0].path, "-map", "0:a:0", "-map_metadata", "-1",
        "-vn",
        "-af",
        "loudnorm=I=-16:TP=-1.5:LRA=11",
        "-ar",
        "48000",
        ctx.output("normalized.wav"),
    ], timeout=3600)


def photo(item, path, width=0, height=0):
    with Image.open(item.path) as src:
        if src.width * src.height > int(os.getenv("GPT_HUB_IMAGE_PIXELS", "48000000")):
            raise ToolError("Image exceeds the server pixel limit.")
        img = ImageOps.exif_transpose(src)
        if width or height:
            img.thumbnail(
                (width or img.width, height or img.height), Image.Resampling.LANCZOS
            )
        rgb = img.convert("RGBA")
        if path.suffix in (".jpg", ".jpeg", ".heic", ".heif"):
            base = Image.new("RGB", rgb.size, "white")
            base.paste(rgb, mask=rgb.getchannel("A"))
            rgb = base
        rgb.info.clear()
        rgb.save(
            path,
            format="HEIF" if path.suffix in (".heic", ".heif") else None,
            quality=92,
        )


async def convert(ctx, files, p):
    kind = choice(p, "format", "jpg", ("jpg", "png", "webp", "heic"))
    for i, item in enumerate(files):
        ctx.progress(i * 100 / len(files), "Resizing photos")
        await ctx.thread(
            photo,
            item,
            ctx.output(out_name(item, "." + kind)),
            integer(p, "width", 0, 0, 16000),
            integer(p, "height", 0, 0, 16000),
        )


def scrub_document(item, out):
    if item.path.suffix == ".pdf":
        with open_pdf(item) as doc:
            doc.set_metadata({})
            doc.del_xml_metadata()
            for xref in range(1, doc.xref_length()):
                if (
                    doc.xref_is_image(xref)
                    and doc.xref_get_key(xref, "Metadata")[0] != "null"
                ):
                    doc.xref_set_key(xref, "Metadata", "null")
            doc.save(out, garbage=4, deflate=True)
    else:
        with (
            zipfile.ZipFile(item.path) as src,
            zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst,
        ):
            if (
                sum(x.file_size for x in src.infolist()) > 200000000
                or "word/document.xml" not in src.namelist()
            ):
                raise ToolError("Invalid or oversized DOCX.")
            for key in src.namelist():
                data = src.read(key)
                if key.startswith("docProps/") and key.endswith(".xml"):
                    from defusedxml.ElementTree import fromstring
                    from xml.etree.ElementTree import tostring

                    root = fromstring(data)
                    root.clear()
                    data = tostring(root)
                elif key.startswith("word/media/") and key.lower().endswith(
                    (".jpg", ".jpeg", ".png", ".webp")
                ):
                    with Image.open(io.BytesIO(data)) as image:
                        cleaned = ImageOps.exif_transpose(image)
                        cleaned.info.clear()
                        buf = io.BytesIO()
                        cleaned.save(buf, format=image.format, quality=92)
                        data = buf.getvalue()
                dst.writestr(key, data)


async def scrub(ctx, files, p):
    for item in files:
        ext = item.path.suffix
        out = ctx.output(out_name(item, "-clean" + ext))
        if ext in IMAGES:
            await ctx.thread(photo, item, out)
        elif ext == ".mp4":
            await ff(
                ctx,
                item.path,
                "-map",
                "0:v:0",
                "-map",
                "0:a?",
                "-c",
                "copy",
                "-map_metadata",
                "-1",
                "-map_metadata:s",
                "-1",
                "-map_chapters",
                "-1",
                out,
            )
        else:
            await work(ctx, scrub_document, item, out)
    ctx.data["text"] = (
        "Removed standard metadata. Check visible content, annotations, revisions and embedded files separately."
    )


async def subtitles(ctx, files, p):
    src = ctx.temp(".wav")
    await ff(ctx, files[0].path, "-vn", "-ar", "16000", "-ac", "1", src)
    await compute(
        ctx, "whisper", src, [ctx.output("captions.srt"), ctx.output("lyrics.lrc")]
    )


async def background(ctx, files, p):
    src = ctx.temp(".png")
    await ctx.thread(photo, files[0], src)
    await compute(ctx, "background", src, [ctx.output("cutout.png")])


def media(
    key, title, desc, handler, accept, fields=None, multi=False, requires=("ffmpeg",)
):
    return Tool(
        key,
        title,
        "Media Lab",
        desc,
        handler,
        accept=accept,
        multiple=multi,
        fields=fields or [],
        requires=requires,
    )


TOOLS = [
    media(
        "trim",
        "Trim media",
        "Fast keyframe cut without re-encoding.",
        trim,
        MEDIA,
        [
            field("start", "Start (seconds)", "number", 0),
            field("end", "End (0 to keep the rest)", "number", 0),
        ],
    ),
    media(
        "video-compress",
        "Compress video",
        "Verified H.264 for sharing.",
        compress,
        VIDEO,
        [select("size", "Size limit", "8", _8="8 MB", _25="25 MB")],
        requires=("ffmpeg", "ffprobe"),
    ),
    media(
        "animation",
        "Video to GIF or WebP",
        "Loop a selected range as GIF or WebP.",
        animation,
        VIDEO,
        [
            select("format", "Format", "gif", gif="GIF", webp="WebP"),
            field("start", "Start (seconds)", "number", 0, min=0),
            field("fps", "Frames per second", "number", 12, min=1, max=24),
            field("width", "Width", "number", 480, min=64, max=1280),
            field("seconds", "Seconds", "number", 10),
        ],
    ),
    media(
        "normalize", "Normalize audio", "Level loudness to −16 LUFS.", normalize, MEDIA,
        [
            field("start", "Start (seconds)", "number", 0, min=0),
            field("end", "End (0 to keep the rest)", "number", 0, min=0),
        ],
    ),
    media(
        "subtitles",
        "Captions and lyrics",
        "Transcribe to SRT and LRC with Whisper.",
        subtitles,
        MEDIA,
        requires=("ffmpeg", "whisper"),
    ),
    media(
        "images",
        "Batch images",
        "Convert or fit images inside a bounding box.",
        convert,
        IMAGES,
        [
            select(
                "format",
                "Format",
                "jpg",
                jpg="JPG",
                png="PNG",
                heic="HEIC",
                webp="WebP",
            ),
            field("width", "Max width (0 for original)", "number", 0),
            field("height", "Max height (0 for original)", "number", 0),
        ],
        True,
        (),
    ),
    media(
        "cutout",
        "Remove background",
        "Create transparent PNG with rembg.",
        background,
        IMAGES,
        requires=("background",),
    ),
    media(
        "scrub",
        "Strip metadata",
        "Remove standard tags from photos, MP4, PDF and DOCX.",
        scrub,
        IMAGES + (".mp4", ".pdf", ".docx"),
        multi=True,
        requires=(),
    ),
]
