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
with ZipFile(root / ".build/release/GPT-Hub-5.2.31.apk") as apk, sync_playwright() as p:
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
    const update={current:'5.2.31',state:'idle',daily:false};
    window.HubUpdates={status:()=>JSON.stringify(update),
      daily(enabled){update.daily=enabled},
      check(){update.available='5.2.32'},
      download(){update.message='Update verification failed. Download discarded.'}};
    window.HubMedia={libraryRequest(){throw Error('Unexpected paired request')},paired(){return window.active},openTool(id){window.opened=id},phoneTools(){}};
    window.HubDownloads={shared(){return null},cancelPreview(){},
      jobs(){return JSON.stringify({jobs:[],wifi:localStorage.mockWifi==='true',folder:localStorage.mockFolder})},
      folder(){localStorage.mockFolder='Movies'},wifi(v){localStorage.mockWifi=v},reviewed(){return ''}};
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

    click("Customize")
    page.get_by_role("button", name="Move up").first.click()
    expect(page.locator(".hub-fast").first).to_contain_text("Downloads")
    click("Restore defaults")
    click("Done")
    page.locator(".hub-fast").first.click()
    page.locator(".mobile-import").click()
    page.locator("#editor input[type=file]").set_input_files(
        {
            "name": "Pending.csv",
            "mimeType": "text/csv",
            "buffer": b"Track Name,Artist Name(s),Duration (ms)\nExample,Test,120000",
        }
    )
    click("Match Preview")
    expect(page.locator("#editor")).to_contain_text("1 missing")
    click("Save playlist")
    click("Review missing · 1")
    expect(page.locator("#editor")).to_contain_text("Example")
    page.locator("#cancel").click()
    page.locator(".brand").click()
    expect(page.locator(".hub-item")).to_have_count(64)
    assert page.evaluate("document.body.scrollWidth<=innerWidth")
    page.screenshot(path=str(root / ".build/home.png"))
    click("Settings")
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_label("Default video format")).to_have_value("1080")
    assert dialog.evaluate("d=>d.scrollWidth<=d.clientWidth")
    dialog.get_by_label("Theme", exact=True).select_option("light")
    expect(page.locator("html")).to_have_attribute("data-theme", "light")
    dialog.get_by_label("Theme", exact=True).select_option("black")
    expect(page.locator("html")).to_have_attribute("data-theme", "black")
    dialog.get_by_label("Theme", exact=True).select_option("dark")
    dock = dialog.get_by_label("Bottom navigation", exact=True)
    dock.select_option("files")
    expect(page.locator(".quick-dock")).to_be_visible()
    dock.select_option("off")
    page.screenshot(path=str(root / ".build/settings.png"))
    for width in (320, 412, 768, 360):
        page.set_viewport_size({"width": width, "height": 800})
        assert dialog.evaluate("d=>d.scrollWidth<=d.clientWidth")
        assert page.evaluate("document.body.scrollWidth<=innerWidth")
    click("Lilac")
    dialog.get_by_label("Compact toolbox").check()
    dialog.get_by_label("Default video format").select_option("exact1080")
    dialog.get_by_label("Default destination").select_option("folder")
    click("Choose folder")
    expect(dialog.get_by_text("Movies")).to_be_visible()
    dialog.get_by_label("Remember last format", exact=False).uncheck()
    dialog.get_by_label("Wi-Fi only", exact=True).check()
    page.locator("summary").filter(has_text="App updates").click()
    click("Check now")
    expect(page.get_by_text("Update available · 5.2.32")).to_be_visible()
    click("Download APK")
    expect(page.get_by_text("Update verification failed.", exact=False)).to_be_visible()
    page.get_by_text("Update available · 5.2.32").click()
    click("Done")
    expect(page.locator(".hub-settings-button.has-update")).to_be_visible()
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-accent", "Lilac")
    expect(page.locator(".hub-compact")).to_be_visible()
    page.screenshot(path=str(root / ".build/compact.png"))
    launch("download")
    expect(page.locator(".net-defaults")).to_contain_text("1080p only")
    expect(page.locator(".net-defaults")).to_contain_text("Movies")
    expect(page.get_by_label("Wi-Fi only", exact=True)).to_be_checked()
    page.locator("textarea").fill("https://example.org/draft")
    click("Settings")
    expect(dialog.get_by_label("Default destination")).to_have_value("folder")
    expect(dialog.get_by_label("Remember last format", exact=False)).not_to_be_checked()
    dialog.get_by_label("Compact toolbox").uncheck()
    click("Mint")
    dialog.get_by_label("Default destination").select_option("library")
    dialog.get_by_label("Default video format").select_option("1080")
    dialog.get_by_label("Wi-Fi only", exact=True).uncheck()
    click("Done")
    expect(page.locator("textarea")).to_have_value("https://example.org/draft")
    expect(page.get_by_label("Wi-Fi only", exact=True)).not_to_be_checked()
    expect(page.locator(".net-defaults")).to_contain_text("MP4 up to 1080p")
    page.screenshot(path=str(root / ".build/phone-download.png"))
    page.evaluate("""() => {
        let result='';
        HubDownloads.reviewed=()=>result;
        HubDownloads.collection=()=>{
            result=JSON.stringify({title:'Travel',items:[1,2].map(i=>({
                title:'Part '+i,host:'youtube.com',link:'https://youtube.com/shorts/'+i
            }))}); return '';
        };
        HubDownloads.checkFormats=()=>{
            result=JSON.stringify([1,2].map(i=>({host:'youtube.com',title:'Part '+i,
                choices:['1080','720'].map(engine=>({
                    engine,token:i+'-'+engine,quality:'MP4 up to '+engine+'p',
                    sourceQuality:engine==='720'?'720×1280':'1080×1920',
                    sourceBytes:engine==='720'?4000000:9000000,name:'movie.mp4'
                }))}))); return '';
        };
        HubDownloads.enqueue=choices=>{window.queued=JSON.parse(choices);return ''};
    }""")
    page.locator("textarea").fill("https://youtube.com/playlist?list=public")
    click("Load playlist")
    click("Check qualities")
    common = page.get_by_label("Set format for all 2 video pages")
    common.select_option("720")
    click("Settings")
    dialog.get_by_label("Default video format").select_option("exact1080")
    click("Done")
    expect(common).to_have_value("720")
    page.locator(".net-review").evaluate("el=>el.scrollIntoView({block:'start'})")
    page.screenshot(path=str(root / ".build/phone-playlist.png"))
    click("Download selected")
    assert page.evaluate("queued.map(x=>x.token)") == ["1-720", "2-720"]
    assert page.evaluate("localStorage.getItem('video-format')") == "exact1080"
    click("All tools")
    print(
        "Settings persistence, native preferences, update controls and draft retention passed"
    )
    page.locator(".hub-office").click()
    expect(page.get_by_label("Conversion")).to_have_value("pdf-to-word")
    click("All tools")
    page.get_by_placeholder("Search all tools").fill("document converter")
    expect(page.locator(".hub-item")).to_have_count(8)
    page.evaluate("hubBack()")
    click("Pin Merge PDF")
    expect(page.locator("#stats")).to_contain_text("1 pinned")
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
    expect(page.locator(".hub-item")).to_have_count(52)
    offline = set(
        page.locator(".hub-item").evaluate_all("(items)=>items.map(i=>i.dataset.tool)")
    )
    assert len(offline.intersection(registry.tools)) == 40
    assert {"subtitles","normalize", "animation", "repair", "pack", "protect", "redact"} <= offline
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
