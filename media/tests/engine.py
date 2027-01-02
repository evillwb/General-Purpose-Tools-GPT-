"""Exercise the APK's Python code and wheels with a synthetic local video."""

import os
import sys
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from unittest.mock import patch

apk = Path(__file__).resolve().parents[1] / ".build/release/GPT-Hub-5.2.30.apk"
with TemporaryDirectory() as directory, ZipFile(apk) as package:
    os.chdir(directory)
    root = Path(directory)
    for file in (
        "yt-dlp.zip",
        "yt-dlp-ejs.zip",
        "run.py",
        "public_video.py", "video_options.py",
        "comic.py",
    ):
        package.extract("assets/engine/" + file)
    for file in ("yt-dlp.zip", "yt-dlp-ejs.zip"):
        with ZipFile("assets/engine/" + file) as wheel:
            wheel.extractall("assets/engine")
    sys.path.insert(0, str(root / "assets/engine"))
    import run
    import yt_dlp

    import comic
    from yt_dlp.extractor import gen_extractor_classes
    from yt_dlp.extractor.xhamster import XHamsterIE
    from public_video import canonical, enable_share_links

    classes = gen_extractor_classes()
    for path, expected in {
        "www.youtube.com/watch?v=abcde123456": "Youtube",
        "m.youtube.com/shorts/abcde123456": "Youtube",
        "m.bilibili.com/video/BV1xx411c7mD": "BiliBili",
        "www.facebook.com/reel/123456789012": "FacebookReel",
        "www.instagram.com/reels/Example123/": "Instagram",
        "x.com/user/status/1234567890123456789": "Twitter",
        "www.tiktok.com/@name/video/1234567890123456789": "TikTok",
        "www.iesdouyin.com/share/video/1234567890123456789": "Douyin",
        "www.pornhub.com/view_video.php?viewkey=abc123": "PornHub",
        "xhamster.com/videos/test-video-123456": "XHamster",
    }.items():
        url = canonical("https://" + path)
        assert next(ie.ie_key() for ie in classes if ie.suitable(url)) == expected, path
    enable_share_links()
    with yt_dlp.YoutubeDL({"quiet": True}) as ydl:
        ie = ydl.get_info_extractor("Generic")
        entries = list(ie._extract_embeds("https://missav.ws/sample",
                            'source720 = "https://cdn.example.org/fixture.mp4"'))
        assert entries[0]["formats"][0]["url"] == "https://cdn.example.org/fixture.mp4"
    print("Bundled extractor routing and public source parsing passed")

    assert XHamsterIE.suitable("https://xhamster.com/videos/test-video-123456")
    with patch.object(
        comic,
        "fetch",
        side_effect=[
            (b'<div id="reader"><img data-src="/1.png"></div>', "https://example.org/"),
            (b"\x89PNG\r\n\x1a\nfixture", "https://example.org/1.png"),
        ],
    ):
        result = run.run(directory, "comic", "https://example.org/read/one")
        assert result["type"] == "application/vnd.comicbook+zip"
        with ZipFile("finished") as archive:
            assert archive.namelist() == ["0001.png"]
        Path("finished").unlink()
    Path("landing.html").write_text(
        '<h1 class="title">Example</h1><script>var flashvars_1 = {"mediaDefinitions":[{"quality":"720","videoUrl":"https://example.invalid/sample_720p_1200k.mp4"}]};</script>'
    )
    with patch.object(
        yt_dlp.YoutubeDL,
        "urlopen",
        side_effect=AssertionError("Unexpected page refetch"),
    ):
        preview = run.run(
            directory, "probe", "https://de.pornhub.com/view_video.php?viewkey=abc123"
        )
        assert "720" in preview["matches"], preview
    Path("landing.html").unlink()
    print(
        "Bundled chapter worker, public landing page handoff and video routing passed"
    )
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

    with patch.dict(os.environ, {"HUB_RATE": "256"}):
        settings = run.options(directory, "1080", "https://youtube.com/watch?v=fixture")
        assert (
            settings["ratelimit"] == 262144 and settings["check_formats"] == "selected"
        )
        assert "check_formats" not in run.options(
            directory, "1080", "https://notyoutu.be/"
        )
    assert "expired" in run.failure(Exception("HTTP Error 410"))["error"]
    public_page = "https://www.pornhub.com/view_video.php?viewkey=abc123"
    assert "check_formats" not in run.options(
        directory, "1080", "https://pornhub.com.example.org/view_video.php"
    )
    assert run.options(directory, "probe", public_page)["check_formats"] is False
    assert (
        "video page"
        in run.failure(Exception("Unable to download webpage: HTTP Error 403"))["error"]
    )
    # Exercise the APK's selector with a dead high rendition and a working lower one.
    opts = run.options(directory, "1080", public_page)
    with yt_dlp.YoutubeDL(opts) as client:
        formats = [
            dict(
                format_id=str(h),
                width=h * 16 // 9,
                height=h,
                url=f"https://example.invalid/{h}",
                ext="mp4",
                vcodec="avc1",
                acodec="aac",
            )
            for h in (720, 1080)
        ]

        def simulate(path, info, **kw):
            assert kw["test"]
            return info["height"] == 720, None

        with patch.object(client, "dl", side_effect=simulate):
            assert (
                client._select_formats(
                    formats, run.ranked(client.format_selector, "1080")
                )[0]["height"]
                == 720
            )
            assert not client._select_formats(
                formats, run.ranked(client.format_selector, "exact1080")
            )
    print("Public rendition fallback and strict selection passed")

    # Mixed source formats: a low MP4 must not outrank a full HD stream.
    def pick(preset, heights, portrait=False):
        opts = run.options(directory, preset)
        with yt_dlp.YoutubeDL(opts) as client:
            client.format_selector = run.ranked(client.format_selector, preset)
            formats = [
                dict(
                    format_id=str(h),
                    height=h * 16 // 9 if portrait else h,
                    width=h if portrait else h * 16 // 9,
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
    assert pick("1080", [360, 720, 1440], portrait=True)["width"] == 720
    assert pick("2160", [360, 720, 1080], portrait=True)["width"] == 1080
    assert pick("1440", [360, 720, 1080])["height"] == 1080
    try:
        pick("exact1080", [720, 2160])
        raise AssertionError("Exact quality fell back")
    except yt_dlp.utils.ExtractorError as exc:
        assert "resolution" in run.failure(exc)["error"]
    print("1080p preference, strict quality and fallback passed")

    # A metadata check must run without fetching a video or returning its link.
    def preview_fixture(client, url, download):
        assert not download and client.params["skip_download"]
        return client.process_ie_result(
            {
                "id": "short",
                "title": "Portrait test",
                "extractor": "fixture",
                "formats": [
                    dict(
                        format_id="video",
                        url="https://example.invalid/watch?private=key",
                        width=1080,
                        height=1920,
                        ext="mp4",
                        vcodec="h264",
                        acodec="none",
                        filesize=2400,
                    ),
                    dict(
                        format_id="audio",
                        url="https://example.invalid/sound",
                        ext="m4a",
                        acodec="aac",
                        vcodec="none",
                        filesize=800,
                    ),
                ],
            },
            download=False,
        )

    with patch.object(yt_dlp.YoutubeDL, "extract_info", preview_fixture):
        preview = run.run(directory, "probe", "https://example.invalid")
        assert preview["title"] == "Portrait test" and "example.invalid" not in str(
            preview
        )
        for mode in ("exact1080", "1080", "2160"):
            assert preview["matches"][mode] == {
                "resolution": "1080×1920",
                "bytes": 3200,
            }, preview
        assert "720" not in preview["matches"]
        assert preview["matches"]["m4a"]["bytes"] == 800
    with yt_dlp.YoutubeDL(run.options(directory, "probe")) as client:
        check = run.probe(client, pick("1080", [720]), directory)
        assert "exact1080" not in check["matches"]
        assert check["matches"]["1080"]["resolution"] == "1280×720"
        assert "error" in run.probe(client, {"is_live": True}, directory)
    print("Metadata-only inspection, portrait support and missing qualities passed")
    run.progress(
        dict(status="downloading", downloaded_bytes=15, total_bytes_estimate=100)
    )
    assert Path("progress").read_text() == "download 15 100"
    run.progress(dict(status="finished"))
    assert Path("progress").read_text() == "prepare 0 0"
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
            with patch.object(run, "report", wraps=run.report) as reports:
                result = run.run(directory, preset, "https://example.invalid")
            if preset in ("mp3", "m4a"):
                stages = [call.args[0] for call in reports.call_args_list]
                assert "extract" in stages, stages
            assert (
                result["name"] == "Test." + extension
                and Path("finished").stat().st_size
            )
            Path("finished").unlink()
            print(preset, "passed")

    # Check a complete two-stream merge with local FFmpeg and silent media.
    subprocess.run(
        [
            str(root / "libffmpeg.so"),
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=size=1080x1920:duration=1:rate=2",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "vertical.mp4",
        ],
        check=True,
    )
    subprocess.run(
        [
            str(root / "libffmpeg.so"),
            "-v",
            "error",
            "-i",
            "clip.mp4",
            "-vn",
            "-c:a",
            "copy",
            "sound.m4a",
        ],
        check=True,
    )

    def split_fixture(client, url, download):
        client.params["enable_file_urls"] = True
        return client.process_ie_result(
            dict(
                id="split",
                title="Test short",
                extractor="fixture",
                formats=[
                    dict(
                        format_id="v",
                        url=(root / "vertical.mp4").as_uri(),
                        width=1080,
                        height=1920,
                        ext="mp4",
                        vcodec="h264",
                        acodec="none",
                    ),
                    dict(
                        format_id="a",
                        url=(root / "sound.m4a").as_uri(),
                        ext="m4a",
                        vcodec="none",
                        acodec="aac",
                    ),
                ],
            ),
            download=download,
        )

    with (
        patch.object(yt_dlp.YoutubeDL, "extract_info", split_fixture),
        patch.object(run, "report", wraps=run.report) as reports,
    ):
        result = run.run(directory, "exact1080", "https://example.invalid")
        assert result["resolution"] == "1080×1920"
        stages = [call.args[0] for call in reports.call_args_list]
        assert stages.index("video") < stages.index("audio") < stages.index("merge"), (
            stages
        )
        assert "prepare" in stages, stages
        print("Separate video, audio and merge progress passed")
        streams = subprocess.check_output(
            [
                str(root / "libffprobe.so"),
                "-v",
                "error",
                "-show_entries",
                "stream=codec_type,width,height",
                "-of",
                "csv=p=0",
                "finished",
            ],
            text=True,
        )
        assert "video,1080,1920" in streams and "audio" in streams, streams
        print("Full HD portrait video and audio merge passed")
