"""Use the packaged PDF worker and a simulated Android picker. Verify real output using PyMuPDF."""

import base64
import os
import subprocess
from pathlib import Path
from zipfile import ZipFile

import fitz
from playwright.sync_api import expect, sync_playwright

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
            if title == "Private":
                page.insert_text((55, 66), "TRAVEL EXPENSES", fontsize=23)
                page.insert_text((55, 140), "Account  5555 5555 5555 5555", fontsize=16)
                for index, line in enumerate(
                    [
                        "Train tickets          $120",
                        "Taxi ride                   $24",
                        "Hotel                      $220",
                    ]
                ):
                    page.insert_text((55, 230 + index * 52), line, fontsize=20)
            if i == 1:
                page.set_rotation(90)
        return doc.tobytes()


fixtures = {"guide": pdf("G", 3), "notes": pdf("N", 1), "broken": b"oops"}
base = "https://media.gpt-hub.invalid"
with ZipFile(root / ".build/release/GPT-Hub-5.2.16.apk") as apk, sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.getenv("CHROME", "/usr/bin/chromium"), args=["--no-sandbox"]
    )
    page = browser.new_page(viewport={"width": 360, "height": 780})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(5500)

    def serve(route):
        path = route.request.url[len(base) :]
        if path.startswith("/raster/"):
            _, _, key, index, mode = path.split("/")
            assert mode == "redact"
            with fitz.open(stream=fixtures[key], filetype="pdf") as doc:
                image = doc[int(index)].get_pixmap(matrix=fitz.Matrix(2, 2))
                route.fulfill(body=image.tobytes("png"), content_type="image/png")
            return
        if path.startswith("/document/"):
            route.fulfill(
                body=fixtures[path.split("/")[-1]],
                content_type="application/octet-stream",
            )
            return
        mime = {
            "js": "text/javascript",
            "wasm": "application/wasm",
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
          secureFiles(mode,ids,name,key){window.batch=[mode,JSON.parse(ids),name,key.length];return ''},
          archive(){state.items=[entry('zip','Safe.zip',false)]},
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
    fixtures["guide"] = raw
    page.get_by_label("Export as").select_option("protect")
    page.get_by_label("New password").fill("A private sample 42!")
    page.get_by_label("Confirm password").fill("A private sample 41!")
    click("Create PDF output")
    expect(page.get_by_text("The two passwords must match.")).to_be_visible()
    page.get_by_label("Confirm password").fill("A private sample 42!")
    click("Create PDF output")
    expect(page.get_by_text("Field guide-protected.pdf", exact=True)).to_be_visible()
    with fitz.open(
        stream=b"".join(map(base64.b64decode, page.evaluate("parts[0]"))),
        filetype="pdf",
    ) as secured:
        assert secured.needs_pass and not secured.authenticate("wrong password")
        assert secured.authenticate("A private sample 42!")
        assert "256-bit AES" in secured.metadata["encryption"]
        assert [pg.get_text().strip() for pg in secured] == ["G1", "G2", "G3"]
    click("Discard")
    expect(page.get_by_label("New password")).to_have_value("")
    print("AES-256 encrypted PDF independently opened with all three pages intact.")
    raw = fixtures["guide"] = pdf("Private", 3)
    page.get_by_label("Export as").select_option("redact")
    click("Create PDF output")
    expect(
        page.get_by_text("Select one PDF, load a page and drag over an area to remove.")
    ).to_be_visible()

    def mark(number):
        page.get_by_label("Page to mark").fill(str(number))
        click("Load page")
        expect(
            page.get_by_text(
                f"Drag over private details on page {number}.", exact=False
            )
        ).to_be_visible()
        overlay = page.locator(".markup-paper canvas").last
        overlay.scroll_into_view_if_needed()
        box = overlay.bounding_box()

        def move(x, y):
            page.mouse.move(box["x"] + x * box["width"], box["y"] + y * box["height"])

        move(0.06, 0.09)
        page.mouse.down()
        move(0.54, 0.19)
        page.mouse.up()

    mark(1)
    click("Undo last box")
    expect(page.get_by_text("No areas marked yet.")).to_be_visible()
    mark(1)
    mark(3)
    expect(page.get_by_text("Marked pages · 1, 3")).to_be_visible()
    assert page.evaluate("document.body.scrollWidth<=innerWidth")
    page.screenshot(path=str(root / ".build/redact-preview.png"), full_page=True)
    fixtures["guide"] = pdf("CHANGED", 3)
    click("Create PDF output")
    expect(page.get_by_text("A marked page changed.", exact=False)).to_be_visible()
    fixtures["guide"] = raw
    click("Create PDF output")
    expect(page.get_by_text("Field guide-redacted.pdf", exact=True)).to_be_visible()
    with fitz.open(
        stream=b"".join(map(base64.b64decode, page.evaluate("parts[0]"))),
        filetype="pdf",
    ) as masked:
        assert len(masked) == 3 and masked[1].rect.width > masked[1].rect.height
        for i, pg in enumerate(masked):
            assert (
                not pg.get_text() and not pg.get_links() and len(pg.get_images()) == 1
            )
            image = fitz.Pixmap(masked, pg.get_images()[0][0])
            assert image.pixel(200, 200) == ((255, 255, 255) if i == 1 else (0, 0, 0))
            if i != 1:
                assert image.pixel(205, 190) == (0, 0, 0)
                assert image.pixel(800, 800) == (255, 255, 255)
    print(
        "Multi-page redaction, changed-page rejection, flattened pixels and orientation passed."
    )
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
    page.get_by_label("Encrypt ZIP with AES-256").check()
    page.get_by_label("New password").fill("example ZIP key")
    page.get_by_label("Confirm password").fill("example ZIP key")
    click("Create encrypted ZIP")
    assert page.evaluate("batch") == ["zip", ["photo", "notes"], "Trip", 15]
    expect(page.get_by_label("New password")).to_have_value("")
    page.evaluate("HubFiles.pick=HubFiles.archive")
    click("Add files")
    page.get_by_label("ZIP password (if encrypted)").fill("example ZIP key")
    click("Extract ZIP to folder")
    assert page.evaluate("batch") == ["extract", ["zip"], "", 15]
    expect(page.get_by_label("ZIP password (if encrypted)")).to_have_value("")
    assert not errors, errors
    browser.close()
    print(
        "Offline PDF export, page order, rotation, separate pages, range validation, copy and ZIP selection passed."
    )
