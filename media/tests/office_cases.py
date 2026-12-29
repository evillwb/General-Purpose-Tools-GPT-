"""Office conversions through the packaged UI with synthetic local documents."""

import io
from zipfile import ZipFile, ZIP_DEFLATED
import fitz
from pathlib import Path
from docx import Document
from openpyxl import Workbook, load_workbook
from pptx import Presentation
from playwright.sync_api import expect


def check_office(page, base, sample, click, launch, result):
    source = fitz.open()
    first = source.new_page()
    first.insert_text((40, 70), "Alpha & Beta")
    first.insert_text((220, 70), "=1+2")
    first.insert_text((220, 92), "Missing first cell")
    source.new_page().insert_text((40, 70), "Second page")
    source.new_page()
    pdf = source.tobytes()
    data = pdf
    page.route(
        base + "/office/*",
        lambda r: r.fulfill(body=data, content_type="application/octet-stream"),
    )
    page.route(
        base + "/slide/**", lambda r: r.fulfill(body=sample, content_type="image/jpeg")
    )

    def run(key, ext="pdf", body=pdf, pages="1-2", error=None):
        nonlocal data
        data = body
        page.evaluate("ext=>window.extension=ext", ext)
        launch(key)
        click("Choose " + ext.upper())
        if ext == "pdf":
            page.get_by_placeholder("All pages").fill(pages)
        if key == "pdf-to-word" and not error:
            assert page.evaluate("document.body.scrollWidth<=innerWidth")
            page.screenshot(
                path=str(Path(__file__).resolve().parents[1] / ".build/converter.png")
            )
        click("Convert on phone")
        if error:
            expect(page.locator(".docs [role=status]")).to_contain_text(error)
            output = None
        else:
            try:
                output = result()
            except Exception:
                print(page.locator("body").inner_text())
                raise
            click("Discard")
        click("Remove")
        click("All tools")
        return output

    doc = Document(io.BytesIO(run("pdf-to-word")))
    assert "Alpha & Beta" in doc.paragraphs[0].text
    assert "Second page" in doc.paragraphs[-1].text
    excel = load_workbook(io.BytesIO(run("pdf-to-excel")))
    assert len(excel.worksheets) == 2
    assert excel.active["A1"].value == "Alpha & Beta"
    assert excel.active["B1"].value == "=1+2" and excel.active["B1"].data_type == "s"
    assert (
        excel.active["B2"].value == "Missing first cell"
        and not excel.active["A2"].value
    )
    ppt = Presentation(io.BytesIO(run("pdf-to-powerpoint")))
    assert len(ppt.slides) == 2 and ppt.slides[0].shapes[0].image.blob == sample
    md = run("pdf-to-markdown", pages="2").decode()
    assert "Second page" in md and "Alpha" not in md
    run("pdf-to-word", pages="4", error="within pages")
    run("pdf-to-markdown", pages="3", error="No selectable text")

    def save(model):
        out = io.BytesIO()
        model.save(out)
        return out.getvalue()

    def text(body):
        with fitz.open(stream=body, filetype="pdf") as output:
            return "\n".join(p.get_text() for p in output)

    doc = Document()
    doc.add_paragraph("Offline document")
    doc.add_paragraph("More text")
    assert "Offline document" in text(run("word-to-pdf", "docx", save(doc)))
    excel = Workbook()
    excel.active.append(["Budget", 42, "=SUM(B1)"])
    excel.active.append(["Hidden row"])
    excel.active.row_dimensions[2].hidden = True
    excel.active["D1"] = "Hidden column"
    excel.active.column_dimensions["D"].hidden = True
    excel.create_sheet("Hidden sheet").sheet_state = "hidden"
    rows = text(run("excel-to-pdf", "xlsx", save(excel)))
    assert (
        "Budget" in rows and "42" in rows and "Hidden" not in rows and "SUM" not in rows
    )
    ppt = Presentation()
    for title in ["Meeting notes", "Next steps"]:
        ppt.slides.add_slide(ppt.slide_layouts[0]).shapes.title.text = title
    notes = text(run("powerpoint-to-pdf", "pptx", save(ppt)))
    assert "Meeting notes" in notes and "Next steps" in notes
    html = b'<html><head><title>Hidden</title></head><body><p>Local &amp; only</p><script>Hidden</script><img src="https://example.org/sample"></body></html>'
    contents = text(run("html-to-pdf", "html", html))
    assert "Local & only" in contents and "Hidden" not in contents
    packed = io.BytesIO()
    with ZipFile(packed, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b"x" * (16 * 1048576 + 1))
    run("word-to-pdf", "docx", packed.getvalue(), error="Expanded text exceeds")
    with fitz.open(
        stream=run("html-to-pdf", "html", "<p>東京</p>".encode()), filetype="pdf"
    ) as out:
        assert out[0].get_images()
    print(
        "Eight offline document conversions, range handling, scan warning and literal formula cells passed."
    )
