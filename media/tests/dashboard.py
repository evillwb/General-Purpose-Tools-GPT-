"""Exercise the signed APK shell, local workers and registry coverage with a simulated Android bridge."""

import io, os, json, sys, base64
from pathlib import Path
from zipfile import ZipFile
from PIL import Image
from fastapi import FastAPI
from playwright.sync_api import sync_playwright, expect
import fitz
from office_cases import check_office
from scan_cases import check_scans
from photo_cases import check_photos

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root.parent))
from core.registry import Registry

registry = Registry()
registry.load(FastAPI())
assert not registry.errors
assert json.loads((root / "web/catalog.json").read_text()) == [
    [x.id, x.name, x.category, x.description] for x in registry.tools.values()
]
base = "https://media.gpt-hub.invalid"
file = io.BytesIO()
Image.effect_noise((800, 600), 90).convert("RGB").save(file, "JPEG", quality=90)
sample = file.getvalue()
file = io.BytesIO()
Image.new("RGB", (800, 600), "white").save(file, "JPEG")
other = file.getvalue()
doc = fitz.open()
source = doc.new_page()
source.insert_text((100, 100), "Page One")
field = fitz.Widget()
field.field_name = "Full name"
field.field_type = fitz.PDF_WIDGET_TYPE_TEXT
field.rect = fitz.Rect(40, 125, 260, 160)
source.add_widget(field)
pdf = doc.tobytes()
with ZipFile(root / ".build/release/GPT-Hub-5.2.11.apk") as apk, sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.getenv("CHROME", "/usr/bin/chromium"), args=["--no-sandbox"]
    )
    page = browser.new_page(viewport={"width": 360, "height": 800})
    page.set_default_timeout(4000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def serve(route):
        path = route.request.url[len(base) :]
        if path.startswith("/raster/"):
            route.fulfill(
                body=other if path.startswith("/raster/second/") else sample,
                content_type="image/jpeg",
            )
        elif path.startswith("/document/"):
            route.fulfill(body=pdf, content_type="application/octet-stream")
        else:
            mime = {
                "js": "text/javascript",
                "wasm": "application/octet-stream",
                "traineddata": "application/octet-stream",
                "css": "text/css",
                "html": "text/html",
                "png": "image/png",
            }[path.split(".")[-1]]
            route.fulfill(body=apk.read("assets" + path), content_type=mime)

    page.context.route(base + "/**", serve)
    page.add_init_script("""
    window.active=false;
    const update={current:'5.2.11',state:'idle',daily:false};
    window.HubUpdates={status:()=>JSON.stringify(update),
      daily(enabled){update.daily=enabled},
      check(){update.available='5.2.12'},
      download(){update.message='Update verification failed. Download discarded.'}};
    window.HubMedia={paired(){return window.active},openTool(id){window.opened=id},phoneTools(){}};
    window.HubDownloads={shared(){return null},jobs(){return '{"jobs":[]}'},reviewed(){return ''}};
    window.HubEditor={status(){return '{"state":"idle"}'}};
    function api(){
      let s={state:'idle',items:[]};
      return {status(){return JSON.stringify(s)},
      remove(){s.items=[]},
      pick(kind){if(kind==="scan"||kind?.startsWith("office")){s.items=[{id:"local",pdf:extension==="pdf",name:"Example."+extension,size:2000}];return} s.items.push({id:s.items.length?'second':'source',size:320,pdf:true,name:'Sample.pdf'})},
      beginAsset(name,ext,archive){window.chunks=[];s.state='building';s.name=name+'.'+(archive?'zip':ext);return true},
      begin(name,archive){return this.beginAsset(name,'pdf',archive)},
      append(data){chunks.push(data);return true},
      finish(){s.state='ready';s.bytes=chunks.join('').length},
      cancel(){s.state='idle'}
      }
    }
    window.HubScans=api();window.HubOffice=api();window.HubPhotos=api();window.HubFiles=api();
    """)
    page.goto(base + "/index.html")
    page.context.set_offline(True)

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()

    def launch(name):
        page.locator(f'[data-tool="{name}"] .hub-action').click()

    def result():
        expect(page.get_by_role("button", name="Save As", exact=True)).to_be_visible()
        return b"".join(map(base64.b64decode, page.evaluate("chunks")))

    expect(page.locator(".hub-item")).to_have_count(64)
    assert page.evaluate("document.body.scrollWidth<=innerWidth")
    page.screenshot(path=str(root / ".build/home.png"))
    page.locator("summary").filter(has_text="App updates").click()
    click("Check now")
    expect(page.get_by_text("Update available · 5.2.12")).to_be_visible()
    click("Download APK")
    expect(page.get_by_text("Update verification failed.", exact=False)).to_be_visible()
    page.get_by_text("Update available · 5.2.12").click()
    page.locator(".hub-office").click()
    expect(page.get_by_label("Conversion")).to_have_value("pdf-to-word")
    click("All tools")
    page.get_by_placeholder("Search all tools").fill("document converter")
    expect(page.locator(".hub-item")).to_have_count(8)
    page.evaluate("hubBack()")
    click("Pin Merge PDF")
    click("Pinned")
    expect(page.locator(".hub-item")).to_have_count(1)
    page.reload()
    click("Pinned")
    expect(page.locator(".hub-item")).to_have_count(1)
    click("Laptop")
    expect(page.locator(".hub-item")).to_have_count(50)
    launch("ocr")
    expect(page.get_by_placeholder("12-digit PIN")).to_be_visible()
    page.evaluate("active=true;hubBack()")
    launch("ocr")
    assert page.evaluate("opened") == "ocr"
    click("Offline")
    expect(page.locator(".hub-item")).to_have_count(51)
    offline = set(
        page.locator(".hub-item").evaluate_all("(items)=>items.map(i=>i.dataset.tool)")
    )
    assert len(offline.intersection(registry.tools)) == 39
    assert {"normalize", "animation", "repair", "pack", "protect", "redact"} <= offline
    click("All")
    for shortcut in ("protect", "redact", "pack"):
        launch(shortcut)
        click("Add files" if shortcut == "pack" else "Add PDFs")
        if shortcut == "pack":
            expect(page.get_by_label("Encrypt ZIP with AES-256")).to_be_checked()
        else:
            expect(page.get_by_label("Export as")).to_have_value(shortcut)
        page.once("dialog", lambda dialog: dialog.accept())
        click("Clear list")
        click("All tools")
    check_photos(page, click, launch, result)
    check_scans(page, base, click, launch, result)
    check_office(page, base, sample, click, launch, result)
    search = page.get_by_placeholder("Search all tools")
    search.fill("watermark")
    launch("watermark")
    click("Add PDFs")
    page.get_by_label("Crop each edge (%)").fill("5")
    page.get_by_label("Watermark").fill("DRAFT")
    page.get_by_label("Add page numbers").check()
    click("Create PDF output")
    with fitz.open(stream=result(), filetype="pdf") as out:
        assert (
            "DRAFT" in out[0].get_text()
            and "1" in out[0].get_text()
            and out[0].rect.width < 550
        )
    click("Discard")
    click("All tools")
    search.fill("")
    launch("pdf-to-jpg")
    click("Create PDF output")
    assert result() == sample
    click("Discard")
    click("All tools")
    launch("compress")
    click("Create PDF output")
    with fitz.open(stream=result(), filetype="pdf") as out:
        assert out[0].get_images() and not out[0].get_text()
    click("Discard")
    click("All tools")
    launch("forms")
    click("Load form fields")
    page.get_by_label("Full name").fill("Avery")
    click("Create PDF output")
    with fitz.open(stream=result(), filetype="pdf") as out:
        filled = out[0]
        assert filled.first_widget.field_value == "Avery"
    click("Discard")
    click("All tools")
    launch("sign")
    click("Load page")
    canvas = page.locator(".markup-paper canvas").last
    canvas.scroll_into_view_if_needed()
    box = canvas.bounding_box()
    page.mouse.move(box["x"] + 25, box["y"] + 25)
    page.mouse.down()
    page.mouse.move(box["x"] + 100, box["y"] + 60, steps=5)
    page.mouse.up()
    click("Create PDF output")
    with fitz.open(stream=result(), filetype="pdf") as out:
        assert out[0].get_images() and "Page One" in out[0].get_text()
    click("Discard")
    click("All tools")
    launch("compare")
    click("Add PDFs")
    click("Create PDF output")
    with fitz.open(stream=result(), filetype="pdf") as out:
        assert out[0].get_images() and "changes marked in red" in out[0].get_text()
    click("Discard")
    click("All tools")
    launch("photo-size")
    page.locator(".studio input[type=file]").set_input_files(
        {"name": "pic.jpg", "mimeType": "image/jpeg", "buffer": sample}
    )
    page.get_by_label("Target KiB per image").fill("32")
    click("Create copy")
    image = result()
    assert len(image) <= 32 * 1024 and Image.open(io.BytesIO(image)).format == "JPEG"
    click("Discard")
    click("All tools")
    launch("local-qr")
    page.get_by_label("Link or text").fill("https://example.org")
    click("Generate QR code")
    assert Image.open(io.BytesIO(result())).format == "PNG"
    click("Discard")
    click("All tools")
    launch("jpg-to-pdf")
    page.locator(".studio input[type=file]").set_input_files(
        {"name": "pic.jpg", "mimeType": "image/jpeg", "buffer": sample}
    )
    click("Create PDF")
    with fitz.open(stream=result(), filetype="pdf") as out:
        assert out[0].get_images()
    assert not errors, errors
    print(
        "Dashboard catalog, offline favorites, navigation, photo compression, QR, image PDFs, forms, ink, comparison, stamps, cropping and raster export passed."
    )
    browser.close()
