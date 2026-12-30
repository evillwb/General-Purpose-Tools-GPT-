"""Exercise the APK's Python code and wheels with a synthetic local video."""

import os
import sys
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from unittest.mock import patch

apk = Path(__file__).resolve().parents[1] / ".build/release/GPT-Hub-5.2.13.apk"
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
