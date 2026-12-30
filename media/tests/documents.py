"""Use the packaged PDF worker and a simulated Android picker. Verify real output using PyMuPDF."""

import base64
import os
from pathlib import Path
import subprocess
from zipfile import ZipFile

import fitz
from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parents[1]
out = root / ".build/testdocuments"
out.mkdir(parents=True, exist_ok=True)
subprocess.run(
    [
        "java",
        "-m",
        "jdk.compiler/com.sun.tools.javac.Main",
        "-d",
        out,
        "android/DocumentFiles.java",
        "tests/DocumentFilesTest.java",
    ],
    cwd=root,
    check=True,
)
subprocess.run(
    ["java", "-ea", "-cp", out, "io.github.evillwb.gpthub.media.DocumentFilesTest"],
    check=True,
)


def pdf(title, count):
    with fitz.open() as doc:
        for i in range(count):
            page = doc.new_page()
            page.insert_text((100, 100), f"{title}{i + 1}")
            if i == 1:
                page.set_rotation(90)
        return doc.tobytes()


fixtures = {"guide": pdf("G", 3), "notes": pdf("N", 1), "broken": b"oops"}
base = "https://media.gpt-hub.invalid"
with ZipFile(root / ".build/release/GPT-Hub-5.2.9.apk") as apk, sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.getenv("CHROME", "/usr/bin/chromium"), args=["--no-sandbox"]
    )
    page = browser.new_page(viewport={"width": 360, "height": 780})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(5500)

    def serve(route):
        path = route.request.url[len(base) :]
        if path.startswith("/document/"):
            route.fulfill(
                body=fixtures[path.split("/")[-1]],
                content_type="application/octet-stream",
            )
            return
        mime = {
            "js": "text/javascript",
            "css": "text/css",
            "html": "text/html",
            "png": "image/png",
        }[path.split(".")[-1]]
        route.fulfill(body=apk.read("assets" + path), content_type=mime)

    page.context.route(base + "/**", serve)
    page.add_init_script("""
        window.HubMedia={phoneTools(){},laptopTools(){},paired(){return false}};
        window.HubDownloads={shared(){return null},jobs(){return '{"jobs":[]}'},reviewed(){return ''}};
        window.HubEditor={};
        let state={state:'idle',items:[]};
        const entry=(id,name,pdf=true)=>({id,name,pdf,size:2500});
        window.HubFiles={
          status(){return JSON.stringify(state)},
          pick(kind){state.items=kind==='pdf'?[entry('guide','Field guide.pdf'),entry('notes','Notes.pdf')]:
            [entry('photo','Hike.jpg',false),entry('notes','Notes.pdf')]},
          begin(title,split){window.parts=[];state.name=title+(split?'.zip':'.pdf');state.state='building';state.share=false;return true},
          append(data,first){if(first)parts.push([]);parts.at(-1).push(data);return true},
          finish(){state.state='ready'},
          save(){state.state='idle';state.share=true},
          share(){window.shared=true},
          remove(id){state.items=state.items.filter(x=>id!=='*'&&id!==x.id)},
          cancel(){state.state='idle'},
          files(mode,ids,name){window.batch=[mode,JSON.parse(ids),name];return ''}
        };
    """)
    page.goto(base + "/index.html")
    page.context.set_offline(True)

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()

    def pages():
        result = []
        for chunks in page.evaluate("parts"):
            with fitz.open(
                stream=b"".join(map(base64.b64decode, chunks)), filetype="pdf"
            ) as doc:
                result.append([(pg.get_text().strip(), pg.rotation) for pg in doc])
        return result

    click("Files & PDF")
    click("Add PDFs")
    click("Count pages")
    expect(page.get_by_text("3 pages", exact=False)).to_be_visible()
    page.get_by_label("Pages", exact=True).first.fill("3-2, 1")
    page.get_by_label("Rotate").first.select_option("90")
    page.get_by_text("↓ Down", exact=True).first.click()
    page.get_by_label("Output name").fill("Trail pack")
    assert page.evaluate("document.body.scrollWidth<=innerWidth")
    assert "null" not in page.locator(".docs").inner_text()
    page.screenshot(path=str(root / ".build/documents-preview.png"), full_page=True)
    click("Create PDF output")
    expect(page.get_by_text("Trail pack.pdf", exact=True)).to_be_visible()
    expected = [("N1", 0), ("G3", 90), ("G2", 180), ("G1", 90)]
    assert pages() == [expected], pages()
    click("Save As")
    click("Share saved copy")
    assert page.evaluate("shared")
    page.get_by_label("Export as").select_option("zip")
    click("Create PDF output")
    expect(page.get_by_text("Trail pack.zip", exact=True)).to_be_visible()
    assert pages() == [[entry] for entry in expected]
    click("Discard")
    page.get_by_label("Pages", exact=True).first.fill("2")
    click("Create PDF output")
    expect(
        page.get_by_text("Notes.pdf · Choose pages between 1 and 1.")
    ).to_be_visible()
    page.get_by_label("Pages", exact=True).first.fill("")
    fixtures["notes"] = fixtures["broken"]
    click("Create PDF output")
    expect(page.get_by_text("Notes.pdf · Unable to read this PDF.")).to_be_visible()
    page.get_by_label("Export as").select_option("repair")
    click("Create PDF output")
    expect(page.get_by_text("Choose exactly one PDF to repair.")).to_be_visible()
    page.get_by_label("Notes.pdf", exact=False).first.uncheck()
    page.get_by_label("Output name").fill("")
    expect(page.get_by_label("Pages", exact=True).first).to_be_disabled()
    raw = fixtures["guide"]
    fixtures["guide"] = raw[raw.index(b"1 0 obj") : raw.index(b"xref")]
    click("Create PDF output")
    expect(page.get_by_text("Field guide-repaired.pdf", exact=True)).to_be_visible()
    assert pages() == [[("G1", 0), ("G2", 90), ("G3", 0)]]
    print("Missing PDF header and index rebuilt with all three pages intact")
    click("Discard")
    click("Files")
    page.once("dialog", lambda dialog: dialog.accept())
    click("Clear list")
    click("Add folder")
    page.get_by_placeholder("Filter by file name").fill("jpg")
    page.get_by_label("Copy name prefix (optional)").fill("Trip")
    click("Copy to folder")
    assert page.evaluate("batch") == ["copy", ["photo"], "Trip"]
    page.get_by_placeholder("Filter by file name").fill("")
    page.get_by_label("ZIP name").fill("Trip")
    click("Create ZIP")
    assert page.evaluate("batch") == ["zip", ["photo", "notes"], "Trip"]
    assert page.evaluate("document.body.scrollWidth<=innerWidth")
    assert not errors, errors
    browser.close()
    print(
        "Offline PDF export, page order, rotation, separate pages, range validation, copy and ZIP selection passed."
    )
