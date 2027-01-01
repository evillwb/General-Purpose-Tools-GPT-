import asyncio, io, wave
from PIL import Image
from test_pass1 import client as client
from test_pass1 import run, make_pdf, INSTALLED
import pytest


def test_convert_clean(client):
    src = Image.new("RGB", (512, 100), "blue")
    buf = io.BytesIO()
    tags = Image.Exif()
    tags[315] = "Private"
    src.save(buf, "JPEG", exif=tags)
    _, (photo, doc) = run(
        client, "scrub", [("a.jpg", buf.getvalue()), ("b.pdf", make_pdf("ok"))]
    )
    assert not Image.open(io.BytesIO(photo)).getexif() and doc.startswith(b"%PDF")
    _, (image,) = run(
        client, "images", [("x.jpg", photo)], {"width": 128, "format": "webp"}
    )
    assert Image.open(io.BytesIO(image)).size == (128, 25)


@pytest.mark.skipif(
    not all(INSTALLED.get(k) for k in ["ffmpeg", "ffprobe"]),
    reason="requires FFmpeg tools",
)
def test_ffmpeg(client, tmp_path):
    async def generate():
        f = tmp_path / "src.mp4"
        p = await asyncio.create_subprocess_exec(
            INSTALLED["ffmpeg"],
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=160x120:rate=12",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440",
            "-t",
            "2",
            "-pix_fmt",
            "yuv420p",
            "-metadata",
            "title=Private",
            str(f),
        )
        assert await p.wait() == 0
        return f.read_bytes()

    src = asyncio.run(generate())
    for key, params in [
        ("file-converter", {"format": "webm"}),
        ("file-converter", {"format": "mp3"}),
        ("file-converter", {"format": "mp4"}),
        ("video-compress", {}),
        ("trim", {"end": 1}),
        ("trim", {"effect": "right"}),
        ("trim", {"effect": "fast"}),
        ("trim", {"effect": "slow"}),
        ("animation", {}),
        ("animation", {"format": "webp"}),
        ("animation", {"start": 0.5, "seconds": 1, "width": 160, "fps": 8}),
        ("normalize", {}),
        ("normalize", {"start": 0.5, "end": 1.5}),
        ("scrub", {}),
    ]:
        _, [data] = run(client, key, [("video.mp4", src)], params)
        assert 0 < len(data) <= 8000000
        if "effect" in params:
            import json
            import subprocess

            result = tmp_path / "edited.mp4"
            result.write_bytes(data)
            meta = json.loads(
                subprocess.check_output(
                    [
                        INSTALLED["ffprobe"],
                        "-v",
                        "error",
                        "-show_streams",
                        "-show_format",
                        "-of",
                        "json",
                        result,
                    ]
                )
            )
            if params["effect"] == "right":
                assert meta["streams"][0]["width"] == 120
            else:
                expected = 1 if params["effect"] == "fast" else 4
                assert abs(float(meta["format"]["duration"]) - expected) < 0.35
        if key == "animation" and "fps" in params:
            with Image.open(io.BytesIO(data)) as gif:
                assert gif.size == (160, 120) and gif.n_frames == 8
        if key == "normalize" and "start" in params:
            with wave.open(io.BytesIO(data)) as normalized:
                assert abs(normalized.getnframes() - 48000) < 1000
        if key == "scrub":
            assert b"Private" not in data
