import os, sys, tempfile, threading, time, socket
from pathlib import Path
from playwright.sync_api import sync_playwright
from PIL import Image
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as root:
    os.environ.update(GPT_HUB_DATA=root, GPT_HUB_TMP=root)
    from app import app

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [sock]}, daemon=True
    )
    thread.start()
    while not server.started:
        time.sleep(0.05)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome")
            for width in (1280, 390):
                ctx = browser.new_context(
                    viewport={"width": width, "height": 840},
                    has_touch=width == 390,
                    is_mobile=width == 390,
                )
                page = ctx.new_page()
                page.set_default_timeout(6000)
                page.on("pageerror", lambda err: print(err))
                page.goto("http://127.0.0.1:" + str(sock.getsockname()[1]))
                page.locator(".tile", has_text="Merge PDF").first.wait_for()
                assert page.locator(".tile").count() >= 37
                page.evaluate("navigator.serviceWorker.ready.then(()=>true)")
                assert page.evaluate("document.body.scrollWidth<=innerWidth")
                assert page.locator(".tile").count() == 52
                page.get_by_text("Universal Downloader", exact=True).click()
                assert page.locator("dialog select option").count() == 8
                page.locator("#dialog-close").click()
                ctx.set_offline(True)
                page.reload()
                path = Path(root) / "sample.jpg"
                Image.new("RGB", (100, 120), "orange").save(path)
                for name in [
                    "Resize photos",
                    "Convert photos",
                    "Remove photo metadata",
                    "Scan to PDF",
                    "Create QR code",
                ]:
                    page.locator(".tile").filter(has_text=name).first.click()
                    if "QR" in name:
                        page.locator("dialog input[type=text]").fill(
                            "https://example.org"
                        )
                    else:
                        page.locator("dialog input[type=file]").first.set_input_files(
                            str(path)
                        )
                    if "PDF" in name:
                        page.locator("dialog input[type=file]").first.set_input_files(
                            str(path)
                        )
                        page.get_by_text("Rotate 90°", exact=True).first.click()
                    page.get_by_text("Process on device").click()
                    page.locator("dialog a[download]").wait_for()
                    with page.expect_download() as saved:
                        page.locator("dialog a[download]").click()
                    data = saved.value.path().read_bytes()
                    if "QR" in name:
                        import cv2, numpy as np

                        assert (
                            cv2.QRCodeDetector().detectAndDecode(
                                cv2.imdecode(np.frombuffer(data, np.uint8), 1)
                            )[0]
                            == "https://example.org"
                        )
                    elif "PDF" in name:
                        import pymupdf

                        with pymupdf.open(stream=data, filetype="pdf") as doc:
                            assert (
                                len(doc) == 2 and doc[0].rect.width > doc[0].rect.height
                            )
                    else:
                        import io

                        assert Image.open(io.BytesIO(data)).size == (100, 120)
                    page.locator("#dialog-close").click()
                ctx.set_offline(False)
                page.evaluate("reconnect()")
                assert page.evaluate("connected")
                if width == 390:
                    other = browser.new_page()
                    other.goto(page.url)
                    for view in [page, other]:
                        view.get_by_text("Clipboard & file shelf", exact=True).click()
                    other.locator("dialog textarea").fill("laptop")
                    other.get_by_text("Send text", exact=True).click()
                    page.locator("dialog pre", has_text="laptop").wait_for()
                    page.locator("dialog input[type=file]").first.set_input_files(
                        str(path)
                    )
                    page.get_by_text("Add to shelf", exact=True).click()
                    with other.expect_download() as sent:
                        other.locator("dialog a[download]").click()
                    assert sent.value.path().read_bytes() == path.read_bytes()
                    other.close()
                    page.locator("#dialog-close").click()
                    from test_pass3 import tone
                    import httpx

                    base = page.url.rstrip("/")
                    with httpx.Client(timeout=60) as c:
                        job = c.post(
                            base + "/api/tools/guitar",
                            files={"files": ("sample.wav", tone())},
                        ).json()
                        deadline = time.time() + 240
                        while job["status"] in ["queued", "running"]:
                            assert time.time() < deadline
                            time.sleep(0.4)
                            job = c.get(base + "/api/jobs/" + job["id"]).json()
                        assert job["status"] == "done", job
                        print(
                            job["data"]["studio"]["tracks"],
                            job["data"]["studio"]["header"],
                        )
                        if os.getenv("REQUIRE_STEMS"):
                            assert len(job["data"]["studio"]["tracks"]) == 6
                    page.evaluate(
                        "() => { window.samples=[];const Native=window.Audio;window.Audio=function(src){const a=new Native(src);samples.push(a);return a;} }"
                    )
                    page.evaluate("job=>practice(job)", job)
                    page.get_by_role("button", name="Play", exact=True).click()
                    until = time.time() + 8
                    while (
                        float(page.locator("dialog input[type=range]").input_value())
                        <= 0.2
                    ):
                        assert time.time() < until, page.locator("dialog").inner_text()
                        page.wait_for_timeout(50)
                    page.get_by_text("Set A", exact=True).click()
                    page.wait_for_timeout(500)
                    page.get_by_text("Set B", exact=True).click()
                    page.locator("dialog select").select_option("0.75")
                    if page.get_by_text("Backing track", exact=True).count():
                        page.get_by_text("Backing track", exact=True).click()
                    page.wait_for_timeout(600)
                    assert page.locator("dialog input[type=checkbox]").is_checked()
                    assert page.evaluate(
                        "samples.every(s=>s.preservesPitch && s.playbackRate===.75)"
                    )
                    assert (
                        page.evaluate(
                            "Math.max(...samples.map(s=>s.currentTime))-Math.min(...samples.map(s=>s.currentTime))"
                        )
                        < 0.12
                    )
                    if len(job["data"]["studio"]["tracks"]) == 6:
                        assert page.evaluate("samples[0].muted && !samples[1].muted")
                    page.locator("#dialog-close").click()
                ctx.close()
                print(width, "passed")
            browser.close()
    finally:
        server.should_exit = True
        thread.join(5)
