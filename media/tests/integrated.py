"""Drive the real Hub + Media integration at Windows and mobile widths."""

import json
import os
import socket
import sys
import threading
import time
import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import uvicorn
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

with TemporaryDirectory() as directory:
    root = Path(directory)
    os.environ.update(GPT_HUB_DATA=str(root / "data"), GPT_HUB_TMP=str(root / "tmp"))
    from app import app

    job = "b" * 32
    path = root / "tmp" / job / ("c" * 32 + ".wav")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as audio:
        audio.setparams((2, 2, 44100, 0, "NONE", "NONE"))
        audio.writeframes(bytes(44100 * 4 * 14))
    app.state.queue.history.record(
        SimpleNamespace(
            id=job, files=[SimpleNamespace(name="Studio - Silent.wav", path=path)]
        )
    )
    server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [sock]}, daemon=True
    )
    thread.start()
    try:
        for _ in range(200):
            if server.started:
                break
            time.sleep(0.05)
        assert server.started
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.environ.get("CHROME", "/usr/bin/chromium"),
                args=["--no-sandbox"],
            )
            for width in (1280, 360):
                page = browser.new_page(viewport=dict(width=width, height=820))
                page.set_default_timeout(8000)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(url)
                expect(page.locator(".tile")).to_have_count(56)
                page.evaluate("navigator.serviceWorker.ready.then(()=>true)")
                assert page.evaluate("document.body.scrollWidth<=innerWidth")
                page.locator(".tile").filter(
                    has_text="Universal Downloader"
                ).first.click()
                pane = page.locator("#dialog")
                expect(pane.get_by_text("1080p MP4", exact=False).first).to_be_visible()
                pane.locator("summary").filter(has_text="Manga downloader").click()
                pane.get_by_role("button", name="Choose CBZ format").click()
                expect(pane.locator(".fields select").first).to_have_value("comic")
                pane.locator(".fields select").first.select_option("full")
                pane.locator("summary").filter(has_text="Options").first.click()
                pane.locator("textarea").fill(
                    "\n".join(f"https://example.invalid/{n}" for n in range(12))
                )
                pane.get_by_role("button", name="Download", exact=True).click()
                expect(pane.locator(".check:visible")).to_have_count(10)
                preset = pane.get_by_label("Format for link 1", exact=True)
                preset.select_option("m4a")
                second = pane.get_by_label("Format for link 2", exact=True)
                second.select_option("exact1080")
                pane.get_by_role("button", name="Next 10").click()
                pane.get_by_role("button", name="Previous").click()
                expect(preset).to_have_value("m4a")
                expect(second).to_have_value("exact1080")
                pane.get_by_role("button", name="Next 10").click()
                expect(pane.locator(".check:visible")).to_have_count(2)
                pane.get_by_role("button", name="Clear page").click()
                expect(pane.get_by_role("button", name="Download selected")).to_contain_text("10 across all pages")
                pane.get_by_role("button", name="Previous").click()
                pane.get_by_role("button", name="Clear page").click()
                pane.get_by_role("button", name="Download selected").click()
                expect(
                    pane.get_by_text("Enter a link or select items.")
                ).to_be_visible()
                page.keyboard.press("Escape")
                page.get_by_role("button", name="History", exact=True).click()
                page.get_by_role("button", name="Save offline").click()
                frame = page.frame_locator("#media-frame")
                expect(frame.locator("#notice")).to_contain_text("1 saved offline")
                expect(frame.locator(".track")).to_have_count(1)
                page.locator("#media-back").click()
                page.get_by_role("button", name="Save offline").click()
                expect(frame.locator("#notice")).to_contain_text("Already saved")
                page.locator("#media-back").click()
                page.evaluate(
                    "async () => showMedia([(await (await fetch('/api/download-history')).json())[0].id])"
                )
                frame.get_by_role("button", name="New playlist", exact=True).click()
                frame.get_by_placeholder("Playlist name").fill("Saved downloads")
                frame.get_by_role("button", name="Create", exact=True).click()
                expect(frame.locator("#title")).to_have_text("Saved downloads")
                expect(frame.locator(".track")).to_have_count(1)
                page.locator("#media-back").click()
                page.context.set_offline(True)
                page.reload()
                page.locator("#open-media").click()
                expect(frame.locator(".track")).to_have_count(1)
                frame.locator(".name").click()
                expect(frame.locator("#player")).to_be_visible()
                for _ in range(50):
                    if frame.locator("video").evaluate("v=>v.currentTime") > 0.05:
                        break
                    page.wait_for_timeout(100)
                else:
                    raise AssertionError("Offline playback failed")
                assert not errors, errors
                page.close()
                print(
                    "History to library, duplicate prevention and offline playback passed at",
                    width,
                )
            # Exercise the exact paired dashboard HTML shipped inside the signed APK.
            from zipfile import ZipFile

            apk = ROOT / "media/.build/release/GPT-Hub-5.2.29.apk"
            with ZipFile(apk) as package:
                dashboard = package.read("assets/tools/index.html")
            phone = browser.new_page(viewport=dict(width=360, height=780))
            phone.set_default_timeout(6000)
            phone.route(
                url + "/index.html*",
                lambda r: r.fulfill(body=dashboard, content_type="text/html"),
            )
            phone.route(
                url + "/back-to-library*", lambda r: r.fulfill(body="Return to library")
            )
            catalog = json.loads((ROOT / "media/web/catalog.json").read_text())
            shortcuts = [(entry[0], entry[1]) for entry in catalog]
            shortcuts.extend(
                [
                    ("workflow", "Create a Workflow"),
                    ("shuttle", "Clipboard & file shelf"),
                ]
            )
            for key, label in shortcuts:
                phone.goto(url + "/index.html?tool=" + key)
                expect(phone.locator("#dialog")).to_be_visible()
                expect(phone.locator("#dialog-title")).to_have_text(label)
            print(
                "Verified all", len(shortcuts), "paired shortcuts on a phone viewport"
            )
            phone.goto(url + "/index.html")
            expect(phone.locator(".tile")).to_have_count(56)
            expect(phone.locator("#open-settings")).to_be_hidden()
            phone.get_by_role("button", name="History", exact=True).click()
            phone.get_by_role("button", name="Save offline").click()
            phone.wait_for_url(url + "/back-to-library?action=1")
            print("Paired dashboard returned to the correct media history entry")

            page = browser.new_page(viewport=dict(width=1280, height=850))
            page.set_default_timeout(10000)
            page.goto(url + "/media.html")
            locate = page.locator

            def click(sel, label):
                locate(sel).get_by_role("button", name=label, exact=True).click()

            locate("#files").set_input_files(
                dict(
                    name="Artist - Signal.wav",
                    mimeType="audio/wav",
                    buffer=path.read_bytes(),
                )
            )
            locate(".track .name").first.click()
            locate(".cover-button").click()
            click(".now-sheet", "Lyrics")
            locate(".lyric-tools input[type=file]").set_input_files(
                dict(
                    name="test.lrc",
                    mimeType="text/plain",
                    buffer=b"[00:00.00][00:08.00]First\n[00:00.00]Second\n[00:10.00]Third",
                )
            )
            expect(locate(".lyric")).to_have_count(4)
            expect(locate(".lyric small")).to_have_text("Second")
            with page.expect_response(
                lambda r: (
                    "/api/library/lyrics/" in r.url
                    and r.request.method == "PUT"
                    and r.request.post_data_json["offset_ms"] == 250
                )
            ):
                click(".lyric-tools", "+0.25s")
            expect(locate(".lyric-tools small")).to_have_text("0.25s")
            page.eval_on_selector("video", "e=>e.pause()")
            # Wait for the automatic smooth centering after the timing adjustment.
            locate(".lyric-lines").evaluate("""async node => {
              let last = node.scrollTop, stable = 0;
              for (let i = 0; i < 90 && stable < 5; ++i) {
                await new Promise(requestAnimationFrame);
                stable = node.scrollTop === last ? stable + 1 : 0;
                last = node.scrollTop;
              }
            }""")
            locate(".lyric").last.click()
            assert (
                abs(page.eval_on_selector("video", "e=>e.currentTime") - 10.25) < 0.05
            )
            page.reload()
            locate(".track .name").first.click()
            locate(".cover-button").click()
            click(".now-sheet", "Lyrics")
            expect(locate(".lyric.dots")).to_have_count(1)
            page.set_viewport_size(dict(width=390, height=844))
            assert page.evaluate("document.body.scrollWidth<=innerWidth")
            page.reload()
            click(".music-hero", "Import Playlist")
            click("#editor", "Upload CSV (Exportify)")
            locate("#editor input[accept*=csv]").set_input_files(
                dict(
                    name="Test.csv",
                    mimeType="text/csv",
                    buffer=b"Track Name,Artist Name(s),Album Name,Duration (ms)\nSignal,Artist,Test,14000",
                )
            )
            click("#editor", "Match Preview")
            expect(locate(".match-pill")).to_have_text("Already in Library")
            locate("#editor label input[type=checkbox]").first.uncheck()
            click("#editor", "Import Playlist")
            expect(locate("#editor")).to_be_hidden()

            with page.expect_download() as full:
                page.get_by_role("button", name="Save playlist ZIP", exact=True).click()
            with ZipFile(full.value.path()) as z:
                side = next(x for x in z.namelist() if x.endswith(".lrc"))
                assert b"[offset:250]" in z.read(side)
            receiver = browser.new_page()
            receiver.goto(page.url)
            receiver.context.set_offline(True)
            receiver.get_by_role("button", name="Playlists", exact=True).click()
            receiver.locator("#tools input[type=file]").set_input_files(
                dict(
                    name="Offline.zip",
                    mimeType="application/zip",
                    buffer=full.value.path().read_bytes(),
                )
            )
            receiver.get_by_role("button", name="Import selected", exact=True).click()
            receiver.locator(".track .name").first.click(timeout=8000)
            receiver.locator(".cover-button").click()
            receiver.locator(".now-sheet").get_by_role(
                "button", name="Lyrics", exact=True
            ).click()
            expect(receiver.locator(".lyric small")).to_have_text("Second")
            print("Offline ZIP lyrics passed")
            page.on("dialog", lambda d: d.accept())
            page.get_by_role("button", name="Library", exact=True).click()
            click("#tools", "Storage")
            with page.expect_download() as saved:
                click("#editor", "Save profile")
            profile = saved.value.path().read_bytes()
            assert json.loads(profile)["tracks"][0]["plays"] >= 1
            locate("#editor input[accept*=json]").set_input_files(
                dict(name="profile.json", mimeType="application/json", buffer=profile)
            )
            expect(locate("#editor")).to_be_hidden()
            click(".track", "Edit")
            click("#editor", "Remove offline copy")
            expect(locate(".track")).to_have_count(0)
            click("#tools", "Storage")
            click("#editor", "Restore")
            expect(locate(".track")).to_have_count(1)
            page.get_by_role("button", name="Close", exact=True).click()
            locate(".track .name").first.click()
            locate(".cover-button").click()
            click(".now-sheet", "Sound")
            locate("#editor select").select_option("2")
            expect(locate("#editor input[type=range]")).to_have_count(5)
            print("Profile, recycle bin, playback settings passed")
            locate("#cancel").click()
            click(".now-sheet", "↓ Close")
            locate("#close").click()
            locate("#files").set_input_files(
                dict(
                    name="Artist - Second.wav",
                    mimeType="audio/wav",
                    buffer=path.read_bytes() + b"\0\0",
                )
            )
            expect(locate(".track")).to_have_count(2)
            locate(".track .name").first.click()
            locate("#media").evaluate("""async e => {
              for(let i=0; i<500 && e.readyState<3; i++) await new Promise(requestAnimationFrame);
              if(e.readyState<3)throw Error("Media not ready");
            }""")
            page.evaluate("document.querySelector('#media').currentTime=10")
            expect(locate("#playing")).to_have_text("Signal", timeout=12000)
            assert page.evaluate("document.querySelector('#media').currentTime>0.3")
            print("Crossfade advanced into the preloaded track")
            browser.close()
    finally:
        server.should_exit = True
        thread.join(5)
