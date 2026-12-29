"""Inspect built APK in Chromium with Android's bridge simulated, no live media."""

from pathlib import Path
import io, os, wave
from zipfile import ZipFile
from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parents[1]
base = "https://media.gpt-hub.invalid"
buf = io.BytesIO()
with wave.open(buf, "wb") as sample:
    sample.setparams((1, 2, 8000, 0, "NONE", "NONE"))
    sample.writeframes(bytes(32000))
data = buf.getvalue()
with ZipFile(root / ".build/release/GPT-Hub-5.2.0.apk") as apk, sync_playwright() as p:

    def serve(route):
        path = route.request.url[len(base) :]
        if path == "/internet/item":
            route.fulfill(body=data, content_type="application/octet-stream")
        else:
            types = {
                "js": "text/javascript",
                "html": "text/html",
                "css": "text/css",
                "png": "image/png",
            }
            route.fulfill(
                body=apk.read("assets" + path), content_type=types[path.split(".")[-1]]
            )

    browser = p.chromium.launch(
        executable_path=os.getenv("CHROME", "/usr/bin/chromium"), args=["--no-sandbox"]
    )
    page = browser.new_page(viewport={"width": 360, "height": 780})
    page.set_default_timeout(6000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route(base + "/**", serve)
    page.add_init_script("""
    let incoming='Shared link https://example.org/test',result='',status={jobs:[],folder:'',wifi:false};
    window.HubMedia={phoneTools(){},laptopTools(){},paired(){return false}};
    window.HubDownloads={
        shared(){let s=incoming;incoming=null;return s;},
        jobs(){return JSON.stringify(status)},
        wifi(v){status.wifi=v},
        folder(){status.folder='Movies'},
        cancelPreview(){result=''},
        preview(url){result=JSON.stringify([{host:'example.org',choices:[{token:'1',quality:'720p',type:'video/mp4',size:1048576,name:'clip.mp4'},
         {token:'2',quality:'Original',type:'audio/wav',size:32044,name:'silent.wav'}]}]);return '';},
        reviewed(){return result},
        enqueue(batch){window.chosen=JSON.parse(batch);status.jobs=[{name:'silent.wav',id:'item',destination:'Library',state:'running',speed:1000,bytes:1234,size:32044}];return ''},
        action(id,cmd){status.jobs[0].state={pause:'paused',resume:'ready',imported:'done'}[cmd];status.jobs[0].outputBytes=32044;return ''}
    }
    """)
    page.goto(base + "/index.html")

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()

    expect(page.locator("textarea")).to_have_value("https://example.org/test")
    page.get_by_label("Wi-Fi only").check()
    click("Check links")
    expect(page.get_by_text("clip.mp4", exact=True)).to_be_visible()
    page.locator("select").first.select_option("1")
    expect(page.get_by_text("silent.wav", exact=True)).to_be_visible()
    page.get_by_label("Save to").select_option("folder")
    click("Choose folder")
    expect(page.get_by_text("Movies", exact=True)).to_be_visible()
    page.get_by_label("Save to").select_option("library")
    assert page.evaluate("document.body.scrollWidth<=innerWidth")
    page.screenshot(path=str(root / ".build/download-preview.png"), full_page=True)
    click("Download selected")
    assert page.evaluate("chosen") == [dict(token="2", mode="original", toFolder=False)]
    click("Pause")
    click("Resume")
    expect(page.locator("#notice")).to_contain_text("Saved to library")
    click("Library")
    expect(page.locator(".track")).to_have_count(1)
    page.context.set_offline(True)
    page.locator(".track .name").click()
    expect(page.locator("#player")).to_be_visible()
    assert not errors, errors
    browser.close()
    print(
        "Share intent, format selection, destination, pause, resume, library import and player passed."
    )
