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

            apk = ROOT / "media/.build/release/GPT-Hub-5.2.18.apk"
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
            browser.close()
    finally:
        server.should_exit = True
        thread.join(5)
