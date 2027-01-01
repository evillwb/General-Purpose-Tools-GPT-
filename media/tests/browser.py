"""Run against the built bundle using locally generated silent media."""

import io
import json
from zipfile import ZipFile
import os
import shutil
import subprocess
import tempfile
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parents[1]
os.chdir(root)
temp = tempfile.TemporaryDirectory()
folder = Path(temp.name)


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], cwd=folder, check=True)


ff(
    "-f",
    "lavfi",
    "-i",
    "anullsrc=r=44100:cl=mono",
    "-i",
    str(root / "web/icon.png"),
    "-map",
    "0",
    "-map",
    "1",
    "-t",
    "12",
    "-c:a",
    "libmp3lame",
    "-c:v",
    "mjpeg",
    "-id3v2_version",
    "3",
    "-metadata",
    "title=Silent test",
    "-metadata",
    "artist=Hub QA",
    "-metadata",
    "album=Lab",
    "test.mp3",
)
shutil.copyfile(folder / "test.mp3", folder / "renamed.mp3")
ff(
    "-f",
    "lavfi",
    "-i",
    "testsrc2=s=320x180:r=10",
    "-t",
    "4",
    "-c:v",
    "libvpx",
    "test.webm",
)
ff("-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", "14", "test.wav")
data = (folder / "test.wav").read_bytes()
ranges = []


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/api/download-history":
            record = dict(
                id=7,
                name="Queued.wav",
                job="a" * 32,
                size=len(data),
                available=True,
                day="2026-01-01",
            )
            blob = json.dumps(
                [record, dict(record, id=8, name="gone.wav", available=False)]
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
        elif self.path == "/saved/" + "a" * 32 + "-7":
            blob = data
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
        elif self.path == "/api/download-history/7/file":
            start, end = map(int, self.headers["Range"][6:].split("-"))
            ranges.append(start)
            if len(ranges) == 2:
                self.send_error(503)
                return
            blob = data[start : end + 1]
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
            self.send_header("Content-Type", "audio/wav")
        else:
            return super().do_GET()
        self.send_header("Content-Length", str(len(blob)))
        self.end_headers()
        self.wfile.write(blob)


server = ThreadingHTTPServer(
    ("127.0.0.1", 0), partial(Handler, directory=str(root / ".build/assets"))
)
threading.Thread(target=server.serve_forever, daemon=True).start()
with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.getenv("CHROME", "/usr/bin/chromium"), args=["--no-sandbox"]
    )
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    page.set_default_timeout(6500)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "console",
        lambda m: print("console", m.text[:160]) if m.type == "error" else None,
    )
    page.on("requestfailed", lambda r: print("failed", r.url[:90], r.failure))
    page.goto(f"http://127.0.0.1:{server.server_port}/index.html")

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()

    def show(target, value):
        expect(page.locator(target)).to_contain_text(value)

    def playing():
        for _ in range(60):
            if page.locator("#media").evaluate("v=>v.currentTime") > 0.05:
                return
            page.wait_for_timeout(100)
        raise AssertionError(page.locator("#notice").inner_text())

    def layout():
        assert page.evaluate("document.body.scrollWidth<=innerWidth")

    show("#content", "Add your first file")
    page.locator("#files").set_input_files(
        [folder / x for x in ["test.mp3", "renamed.mp3", "test.webm"]]
    )
    expect(page.locator("#notice")).to_contain_text(
        "2 added · 1 identical", timeout=20000
    )
    show("#content", "Silent test")
    show("#content", "Hub QA · Lab")
    page.locator(".track").filter(has_text="Video").locator(".name").first.click()
    playing()
    page.locator("#media").evaluate("v=>v.pause()")
    click("Video controls")
    page.locator("#editor select").select_option("1.5")
    assert page.locator("#media").evaluate("v=>v.playbackRate") == 1.5
    click("Bookmark position")
    expect(page.locator("#editor").get_by_text("Remove", exact=True)).to_be_visible()
    page.locator("#editor input[type=file]").set_input_files(
        dict(
            name="captions.srt",
            mimeType="text/plain",
            buffer=b"1\n00:00:00,000 --> 00:00:01,000\nExample",
        )
    )
    expect(page.locator("#editor")).to_contain_text("1 cues")
    page.locator("#cancel").click()
    click("Close player")
    expect(page.locator(".track img")).to_have_count(2)
    page.locator(".track .name").last.click()
    playing()
    click("Close player")
    page.locator(".track .name").first.click()
    playing()
    click("Close player")
    page.locator(".track").filter(has_text="Silent test").get_by_role(
        "button", name="Edit"
    ).click()
    page.get_by_label("Title", exact=True).fill("New title")
    with page.expect_download() as wait:
        click("Export tagged MP3 copy")
    probe = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_format",
                "-show_streams",
                "-of",
                "json",
                wait.value.path(),
            ]
        )
    )
    assert probe["format"]["tags"]["title"] == "New title"
    assert any(s["disposition"]["attached_pic"] for s in probe["streams"])
    click("Save details")
    show("#content", "New title")
    click("Playlists")
    click("+ New playlist")
    page.get_by_placeholder("Playlist name").fill("Offline")
    click("Create")
    click("Add from library")
    click("Select all")
    click("Add selected")
    expect(page.locator(".track")).to_have_count(2)
    (folder / "test.mp3").unlink()
    (folder / "test.webm").unlink()
    (folder / "renamed.mp3").unlink()
    page.set_viewport_size({"width": 360, "height": 760})
    layout()
    page.reload()
    click("Playlists")
    click("Open")
    expect(page.locator(".track")).to_have_count(2)
    page.context.set_offline(True)
    page.locator(".track .name").first.click()
    playing()
    layout()
    click("Close player")
    page.locator(".track .name").last.click()
    playing()
    click("Close player")
    page.context.set_offline(False)
    click("Transfers")
    click("Load history")
    show("#content", "Queued.wav")
    expect(page.locator("#content")).not_to_contain_text("gone.wav")
    click("Select all")
    click("Download selected")
    show("#notice", "requested file range")
    page.reload()
    show("#notice", "resume")
    click("Transfers")
    click("Load history")
    click("Resume")
    show("#notice", "1 saved offline")
    assert ranges == [0, 2097152, 2097152], ranges
    click("Library")
    show("#content", "Queued")
    layout()
    page.get_by_placeholder("Search title, artist, album or file").fill("láb new")
    expect(page.locator(".track")).to_have_count(1)
    click("Favorite New title")
    expect(page.get_by_role("button", name="Favorite New title")).to_have_attribute(
        "aria-pressed", "true"
    )
    page.reload()
    page.get_by_label("Filter library").select_option("favorites")
    expect(page.locator(".track")).to_have_count(1)
    show("#content", "New title")
    page.get_by_label("Filter library").select_option("unlisted")
    expect(page.locator(".track")).to_have_count(1)
    show("#content", "Queued")
    page.get_by_label("Filter library").select_option("all")
    page.get_by_label("Sort library").select_option("size")
    expect(page.locator(".track").first).to_contain_text("Queued")
    page.screenshot(path=str(root / ".build/phone.png"))
    click("Select")
    page.locator(".track").first.locator("input").check()
    page.get_by_placeholder("Search title, artist, album or file").fill("lab")
    click("Select visible")
    show(".selection", "2 selected")
    layout()
    with page.expect_download() as archive:
        click("Save ZIP")
    with ZipFile(archive.value.path()) as contents:
        assert contents.testzip() is None
        assert contents.read("001 - Queued.wav") == data
        lines = contents.read("Playlist.m3u8").decode().splitlines()
        assert [x[2:] for x in lines if x.startswith("./")] == contents.namelist()[1:]
    subprocess.run(
        [
            "java",
            "-m",
            "jdk.compiler/com.sun.tools.javac.Main",
            "-d",
            folder,
            "android/DocumentFiles.java",
            "tests/DocumentFilesTest.java",
        ],
        check=True,
    )
    subprocess.run(
        [
            "java",
            "-ea",
            "-cp",
            folder,
            "io.github.evillwb.gpthub.media.DocumentFilesTest",
            archive.value.path(),
        ],
        check=True,
    )
    click("Add to playlist")
    click("+ New playlist")
    page.get_by_placeholder("Playlist name").fill("Travel")
    click("Create")
    expect(page.locator(".track").first).to_contain_text("Queued")
    with page.expect_download() as full:
        click("Save playlist ZIP")
    packed = full.value.path().read_bytes()
    receiver = browser.new_page(viewport={"width": 360, "height": 740})
    receiver.on("pageerror", lambda e: errors.append(str(e)))
    receiver.goto(page.url)
    receiver.context.set_offline(True)

    def receive(name):
        receiver.get_by_role("button", name=name, exact=True).click(timeout=5000)

    def open_zip(data):
        receiver.locator("#tools input[type=file]").set_input_files(
            dict(name="Transfer.zip", mimeType="application/zip", buffer=data)
        )

    # Repack as a legacy Hub index. The damaged version has a valid ZIP CRC
    # but the last body no longer matches the original playlist's content ID.
    def repack(*, damage=False, extra=False):
        output = io.BytesIO()
        with ZipFile(io.BytesIO(packed)) as src, ZipFile(output, "w") as dst:
            for name in src.namelist():
                value = src.read(name)
                if name == "Playlist.m3u8":
                    value = b"\n".join(
                        line
                        for line in value.splitlines()
                        if not line.startswith((b"#HUB-LIST:", b"#HUB-TAGS:"))
                    )
                elif damage and name.startswith("002"):
                    value += b"changed"
                dst.writestr(name, value)
            if extra:
                dst.writestr("../extra.wav", b"unlisted")
        return output.getvalue()

    receive("Playlists")
    open_zip(repack(extra=True))
    expect(receiver.locator("#notice")).to_contain_text("intact Hub playlist")
    open_zip(repack(damage=True))
    expect(receiver.locator("#editor")).to_contain_text("2 new")
    receive("Import selected")
    expect(receiver.locator("#notice")).to_contain_text("do not match", timeout=15000)
    receive("Library")
    expect(receiver.locator(".track")).to_have_count(0)
    receive("Playlists")
    open_zip(repack())
    expect(receiver.locator("#editor")).to_contain_text("Transfer")
    receive("Close")
    expect(receiver.locator(".list")).to_have_count(0)
    open_zip(packed)
    expect(receiver.locator("#editor")).to_contain_text("2 new")
    receiver.screenshot(path=str(root / ".build/playlist-review.png"))
    assert receiver.evaluate(
        "document.body.scrollWidth<=innerWidth && document.querySelector('dialog').scrollWidth<=document.querySelector('dialog').clientWidth"
    )
    receive("Clear")
    expect(receiver.get_by_role("button", name="Import selected")).to_be_disabled()
    receive("Select all")
    receive("Import selected")
    expect(receiver.locator("#notice")).to_contain_text(
        "2 added · 0 reused · Travel", timeout=15000
    )
    expect(receiver.locator(".track").first).to_contain_text("Queued")
    expect(receiver.get_by_role("button", name="Favorite New title")).to_have_attribute(
        "aria-pressed", "true"
    )
    receive("Favorite New title")
    expect(receiver.get_by_role("button", name="Favorite New title")).to_have_attribute(
        "aria-pressed", "false"
    )
    receive("All playlists")
    open_zip(packed)
    expect(receiver.locator("#editor")).to_contain_text("2 already offline")
    receiver.locator("#editor input").first.uncheck()
    receive("Import selected")
    expect(receiver.locator("#notice")).to_contain_text(
        "0 added · 1 reused · Travel (2)"
    )
    expect(receiver.locator(".track")).to_have_count(1)
    expect(receiver.get_by_role("button", name="Favorite New title")).to_have_attribute(
        "aria-pressed", "false"
    )
    receive("All playlists")
    open_zip(packed)
    target = receiver.get_by_label("Destination playlist")
    target.select_option(label="Travel")
    merge = receiver.get_by_role("button", name="Merge selected")
    expect(merge).to_be_disabled()
    target.select_option(label="Travel (2)")
    expect(receiver.locator("#editor h2")).to_have_text("Import Travel")
    expect(receiver.locator("#editor")).to_contain_text("1 to append · 1 already")
    receiver.screenshot(path=str(root / ".build/merge-review.png"))
    receive("Merge selected")
    tracks = receiver.locator(".track")
    expect(tracks).to_have_count(2)
    expect(tracks.first).to_contain_text("New title")
    expect(tracks.last).to_contain_text("Queued")
    for action, title in [("Move to top", "Queued"), ("Move to bottom", "New title")]:
        receive("Select")
        tracks.filter(has_text="Queued").locator("input").check()
        receive(action)
        expect(tracks.first).to_contain_text(title)
    receive("Select")
    tracks.last.locator("input").check()
    receive("Move to playlist")
    receiver.once("dialog", lambda d: d.dismiss())
    receive("Travel")
    expect(tracks).to_have_count(2)
    receiver.once("dialog", lambda d: d.accept())
    receive("Travel")
    expect(tracks).to_have_count(1)
    expect(tracks.first).to_contain_text("New title")
    receive("All playlists")
    receiver.locator(".list").filter(has_text="2 files").get_by_role(
        "button", name="Open"
    ).click()
    expect(tracks).to_have_count(2)
    expect(tracks.first).to_contain_text("Queued")
    print(
        "ZIP merge, duplicate prevention, positioning, move cancellation and playlist moves passed"
    )
    receive("Library")
    expect(receiver.locator(".track")).to_have_count(2)
    receiver.locator(".track .name").first.click()
    expect(receiver.locator("#player")).to_be_visible()
    receiver.close()
    print(
        "Offline playlist ZIP transfer, selection, tags, favorite retention and duplicate reuse passed"
    )
    with page.expect_download() as playlist:
        click("Export M3U8")
    click("All playlists")
    page.get_by_placeholder("Search playlists or tracks").fill("Queued")
    expect(page.locator(".list")).to_have_count(1)
    click("Move to folder")
    page.get_by_placeholder("Folder name").fill("Commute")
    click("Save folder")
    expect(page.locator(".list")).to_contain_text(["Commute"])
    page.get_by_label("Playlist folder").select_option("Commute")
    expect(page.locator(".list")).to_have_count(1)
    with page.expect_download() as backup:
        click("Back up playlists")
    picker = page.locator("#tools input[type=file]")
    picker.set_input_files(
        dict(
            name="lists.json",
            mimeType="application/json",
            buffer=backup.value.path().read_bytes(),
        )
    )
    show("#editor", "2 new playlists")
    click("Import playlists")
    show("#content", "Travel (2)")
    page.get_by_label("Playlist folder").select_option("Commute")
    expect(page.locator(".list")).to_have_count(2)
    page.get_by_label("Playlist folder").select_option("*")
    picker.set_input_files(
        dict(
            name="Trip.m3u8",
            mimeType="text/plain",
            buffer=playlist.value.path().read_bytes()
            + b"https://example.invalid/Queued.wav\nmissing.wav\n",
        )
    )
    show("#editor", "2 skipped entries")
    click("Import playlists")
    page.locator(".list").filter(has_text="Trip").get_by_role(
        "button", name="Open"
    ).click()
    expect(page.locator(".track")).to_have_count(2)
    expect(page.locator(".track").first).to_contain_text("Queued")
    click("Select")
    click("Select visible")
    page.once("dialog", lambda d: d.accept())
    click("Remove from playlist")
    expect(page.locator(".track")).to_have_count(0)
    click("Library")
    expect(page.locator(".track")).to_have_count(3)
    print(
        "Favorites, search, ZIP contents, playlist round trips and safe batch removal passed"
    )
    phone = browser.new_page(viewport={"width": 360, "height": 740})
    phone.on("pageerror", lambda e: errors.append(str(e)))
    # Emulate the Android bridge being suspended after it queued a file.
    phone.add_init_script("""
       window.HubMedia={
        phoneTools:()=>window.opened='phone',
        laptopTools:()=>window.opened='laptop',
        paired:()=>!!window.didPair,
        connect:(address,pin)=>window.didPair=pin==='012345678901',
        partial:key=>0,
        status:(key,size)=>localStorage.finished?size:0,
        download:batch=>{localStorage.submitted=batch;return true},
        clear:key=>{localStorage.cleared=key}
       }
    """)
    phone.goto(page.url)
    phone.get_by_text("Phone tools", exact=True).click()
    assert phone.evaluate("window.opened") == "phone"
    phone.get_by_text("Laptop tools", exact=True).click()
    phone.get_by_placeholder("http://192.168.1.10:54321/").fill(
        "http://192.168.1.6:43210/"
    )
    phone.get_by_placeholder("12-digit PIN").fill("012345678901")
    phone.get_by_text("Pair & load", exact=True).click()
    phone.get_by_text("Open laptop tools", exact=True).click()
    assert phone.evaluate("window.opened") == "laptop"
    assert phone.evaluate("document.body.scrollWidth<=innerWidth")
    phone.get_by_text("Select all", exact=True).click()
    phone.get_by_text("Download selected", exact=True).click()
    expect(phone.locator("#notice")).to_contain_text("Saving Queued.wav")
    assert phone.evaluate("JSON.parse(localStorage.submitted)[0].size") == len(data)
    assert "012345678901" not in phone.evaluate("JSON.stringify(localStorage)")
    phone.evaluate("localStorage.finished='yes'")
    phone.reload()
    expect(phone.locator("#notice")).to_contain_text("1 saved offline")
    assert phone.evaluate("localStorage.cleared") == "a" * 32 + "-7"
    phone.locator(".track .name").click()
    expect(phone.locator("#player")).to_be_visible()
    assert not errors, errors
    print(
        "Passed imports, artwork, metadata export, audio and video playback, offline playlists, layout, recovery"
    )
    browser.close()
server.shutdown()
