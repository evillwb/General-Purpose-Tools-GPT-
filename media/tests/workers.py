"""Local WASM smoke test using synthetic speech, text and images. Requires FFmpeg with Flite."""

import io
import os
import struct
import subprocess
import tempfile
import zipfile
import zlib
from pathlib import Path

import fitz
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[2] / "static"
base = "https://media.gpt-hub.invalid"
doc = fitz.open()
page = doc.new_page()
page.insert_text((30, 100), "Hello reading", fontsize=32)
pdf = doc.tobytes()
epub = io.BytesIO()
with zipfile.ZipFile(epub, "w") as z:
    z.writestr(
        "META-INF/container.xml",
        '<container><rootfile full-path="OEBPS/main.opf"/></container>',
    )
    z.writestr(
        "OEBPS/main.opf",
        '<package><manifest><item id="a" href="p.xhtml" /></manifest><spine><itemref idref="a"/></spine></package>',
    )
    z.writestr(
        "OEBPS/p.xhtml",
        "<html><body><h1>Hello world</h1><p>Test book</p></body></html>",
    )
audio = subprocess.check_output(
    [
        "ffmpeg",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "flite=text=Welcome to the wonderful world of computer science. This is a simple test of speech recognition.:voice=slt",
        "-ar",
        "16000",
        "-f",
        "f32le",
        "-",
    ]
)
img = Image.new("RGB", (560, 130), "white")
ImageDraw.Draw(img).text(
    (10, 16), "HELLO WORLD", font=ImageFont.truetype("DejaVuSans.ttf", 56), fill="black"
)
buf = io.BytesIO()
img.save(buf, "PNG")


def block(c, flags, payload):
    data = struct.pack("<BHH", c, flags, len(payload) + 7) + payload
    return struct.pack("<H", zlib.crc32(data) & 65535) + data


png = buf.getvalue()
cbr = (
    b"Rar!\x1a\x07\x00"
    + block(0x73, 0, b"\0" * 6)
    + block(
        0x74,
        0x8000,
        struct.pack(
            "<IIBIIBBHI", len(png), len(png), 2, zlib.crc32(png), 0, 20, 48, 5, 32
        )
        + b"1.png",
    )
    + png
    + block(0x7B, 0, b"")
)


def serve(route):
    name = route.request.url.split("/")[-1]
    files = {
        "page.cbr": cbr,
        "audio": audio,
        "page.pdf": pdf,
        "page.epub": epub.getvalue(),
        "test.png": buf.getvalue(),
    }
    if name in files:
        route.fulfill(body=files[name], content_type="application/octet-stream")
    elif (root / name).is_file():
        route.fulfill(
            path=root / name,
            headers={
                "content-security-policy": "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; img-src 'self' blob: data:; connect-src 'self' blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'"
            },
        )
    else:
        route.fulfill(status=404)


with sync_playwright() as p:
    b = p.chromium.launch(
        executable_path=os.getenv("CHROME", "/usr/bin/chromium"), args=["--no-sandbox"]
    )
    t = b.new_page()
    t.route("**/*", serve)
    t.on("pageerror", lambda e: print("error", str(e)[:300]))
    t.on("console", lambda e: print("console", e.text[:200]))
    t.goto(base + "/media.html")
    for job in ["cbr", "pdf", "epub", "bubble", "speech"]:
        result = t.evaluate(
            """async job=>{
    const speech=job==='speech',ocr=job==='bubble';
    const file=await (await fetch(speech?'audio':ocr?'test.png':'page.'+job)).blob();
    const w=new Worker('/'+(speech||ocr?job:'book')+'-worker.js',speech?{type:'module'}:{});
    const data=speech?{audio:new Float32Array(await file.arrayBuffer()),language:'en',translate:false}:ocr?{blob:file,lang:'eng'}:{file,ext:job};
    try{return await new Promise(resolve=>{w.onmessage=({data:d})=>{if(!('progress'in d) && !d.action)resolve(d.book?.size||d)};w.onerror=e=>resolve(e.message);w.postMessage(data);setTimeout(()=>resolve('timeout'),60000)})}finally{w.terminate()}
  }""",
            job,
        )
        if job == "speech":
            assert (
                "science" in result["cues"][0][-1].lower()
                and result["cues"][0][1] > 1000
            ), result
        elif job == "bubble":
            assert result == {"text": "HELLO WORLD"}, result
        else:
            assert isinstance(result, int) and result > 100, result
        print(job, "passed")
    with tempfile.TemporaryDirectory() as td:
        video = Path(td) / "sample.webm"
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=blue:s=240x136:r=5:d=7",
                "-f",
                "f32le",
                "-ar",
                "16000",
                "-ac",
                "1",
                "-i",
                "pipe:0",
                "-c:v",
                "libvpx",
                "-c:a",
                "libopus",
                "-f",
                "webm",
                str(video),
            ],
            input=audio,
            check=True,
        )
        clip = video.read_bytes()
    t.locator("#files").set_input_files(
        {"name": "Test.webm", "mimeType": "video/webm", "buffer": clip}
    )
    t.locator(".track .name").first.wait_for()
    t.evaluate("postMessage({action:'import',id:{store:'captions'}},location.origin)")

    def click(title):
        t.get_by_role("button", name=title, exact=True).click(timeout=8000)

    click("Open video controls")
    t.get_by_label("Spoken language").select_option("en")
    click("Generate subtitles")
    try:
        t.get_by_text("Save SRT", exact=True).wait_for(timeout=80000)
    except Exception:
        print(t.locator("#editor").inner_text())
        raise
    with t.expect_download() as result:
        click("Save SRT")
    saved = result.value.path().read_bytes()
    assert b"science" in saved.lower() and b"-->" in saved
    t.locator("#editor input[type=file]").set_input_files(
        {"name": "Reopen.srt", "mimeType": "text/plain", "buffer": saved}
    )
    t.get_by_text("Reopen.srt", exact=False).wait_for()
    print("Local video to SRT export and reimport passed")
    b.close()
