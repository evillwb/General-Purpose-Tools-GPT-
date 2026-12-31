"""Exercise the APK's Python code and wheels with a synthetic local video."""

import os
import sys
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from unittest.mock import patch

apk = Path(__file__).resolve().parents[1] / ".build/release/GPT-Hub-5.2.14.apk"
with TemporaryDirectory() as directory, ZipFile(apk) as package:
    os.chdir(directory)
    root = Path(directory)
    for file in ("yt-dlp.zip", "yt-dlp-ejs.zip", "run.py"):
        package.extract("assets/engine/" + file)
    for file in ("yt-dlp.zip", "yt-dlp-ejs.zip"):
        with ZipFile("assets/engine/" + file) as wheel:
            wheel.extractall("assets/engine")
    sys.path.insert(0, str(root / "assets/engine"))
    import run
    import yt_dlp

    for name in ("ffmpeg", "ffprobe"):
        assert package.read("lib/arm64-v8a/lib" + name + ".so")[:4] == b"\x7fELF"
        (root / ("lib" + name + ".so")).symlink_to(shutil.which(name))
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=size=320x240:duration=1",
            "-f",
            "lavfi",
            "-i",
            "anullsrc",
            "-shortest",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            "clip.mp4",
        ],
        check=True,
    )
    for address in [
        ("127.0.0.1", 443),
        ("::1", 443),
        ("10.0.0.1", 443),
        ("8.8.8.8", 80),
    ]:
        try:
            run.guard("socket.connect", (None, address))
        except PermissionError:
            continue
        raise AssertionError(address)
    result = run.playlist({"entries": [{"id": "abcdef01234"}] * 201})
    assert result["capped"] and result["skipped"] == 199 and len(result["items"]) == 1
    for error, expected in [
        ("HTTP Error 429", "rate limiting"),
        ("sign in", "verification"),
        ("Sign in to confirm you’re not a bot", "human verification"),
        ("private video", "Restricted"),
        ("HTTP Error 403 https://example.invalid/login", "refused"),
        ("HTTP Error 403", "refused"),
        ("requested format", "resolution"),
    ]:
        result = run.failure(
            Exception(error + " https://private.invalid/?token=secret")
        )
        assert (
            expected in result["error"]
            and "secret" not in result["error"]
            and not result.get("retry")
        )
    assert run.failure(TimeoutError("timed out"))["retry"]

    # Mixed source formats: a low MP4 must not outrank a full HD stream.
    def pick(preset, heights):
        opts = run.options(directory, preset)
        with yt_dlp.YoutubeDL(opts) as client:
            formats = [
                dict(
                    format_id=str(h),
                    height=h,
                    width=h * 16 // 9,
                    url=f"https://example.invalid/{h}",
                    ext="webm" if h == 1080 else "mp4",
                    acodec="none" if h == 1080 else "aac",
                    vcodec="vp9" if h == 1080 else "h264",
                )
                for h in heights
            ]
            formats.append(
                dict(
                    format_id="audio",
                    url="https://example.invalid/audio",
                    ext="m4a",
                    acodec="aac",
                    vcodec="none",
                )
            )
            return client.process_ie_result(
                dict(id="test", title="Test", extractor="fixture", formats=formats),
                download=False,
            )

    for preset in ("1080", "exact1080"):
        choice = pick(preset, [720, 1080, 2160])
        assert choice["height"] == 1080 and len(choice["requested_formats"]) == 2
    assert pick("1080", [720, 2160])["height"] == 720
    try:
        pick("exact1080", [720, 2160])
        raise AssertionError("Exact quality fell back")
    except yt_dlp.utils.ExtractorError as exc:
        assert "resolution" in run.failure(exc)["error"]
    print("1080p preference, strict quality and fallback passed")
    sys.addaudithook(run.guard)

    def fixture(client, url, download):
        client.params["enable_file_urls"] = True
        return client.process_ie_result(
            {
                "id": "fixture",
                "title": "Test",
                "url": (root / "clip.mp4").as_uri(),
                "ext": "mp4",
                "height": 240,
                "acodec": "aac",
                "vcodec": "h264",
            },
            download=download,
        )

    with patch.object(yt_dlp.YoutubeDL, "extract_info", fixture):
        for preset, extension in [
            ("1080", "mp4"),
            ("original", "mp4"),
            ("mp3", "mp3"),
            ("m4a", "m4a"),
        ]:
            result = run.run(directory, preset, "https://example.invalid")
            assert (
                result["name"] == "Test." + extension
                and Path("finished").stat().st_size
            )
            Path("finished").unlink()
            print(preset, "passed")
