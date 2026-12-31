"""Run the APK's Tesseract engine and English model with local page fixtures."""

import csv
import io
from pathlib import Path

import fitz
from docx import Document
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import expect


def check_scans(page, base, click, launch, result):
    folder = Path(__file__).resolve().parents[1] / ".build"

    def scan(text):
        image = Image.new("RGB", (1200, 500), "white")
        font = ImageFont.truetype("DejaVuSans.ttf", 68)
        ImageDraw.Draw(image).multiline_text(
            (54, 30), text, font=font, fill="black", spacing=24
        )
        out = io.BytesIO()
        image.save(out, "JPEG", quality=94)
        return out.getvalue()

    scans = [
        scan("GREEN MARKET\n12/04/2026\nTotal $42.50\nTHANK YOU"),
        scan("ORANGE GARDEN\nPrinted in England"),
    ]
    doc = fitz.open()
    for image in scans:
        sheet = doc.new_page(width=600, height=250)
        sheet.insert_image(sheet.rect, stream=image)
        assert not sheet.get_text()
    input_file = doc.tobytes()
    page.route(
        base + "/scan/*",
        lambda r: r.fulfill(body=input_file, content_type="application/octet-stream"),
    )
    page.route(
        base + "/scan-page/**",
        lambda r: r.fulfill(
            body=scans[int(r.request.url.split("/")[-2])], content_type="image/jpeg"
        ),
    )

    def recognize():
        click("Read text")
        try:
            expect(page.get_by_label("Recognized text")).to_be_visible(timeout=18000)
        except AssertionError:
            print(page.locator("body").inner_text())
            raise

    launch("ocr")
    page.evaluate("window.extension='pdf'")
    click("Choose scan")
    page.get_by_label("Layout").select_option("block")
    page.get_by_placeholder("All pages").fill("1-11")
    click("Read text")
    expect(page.locator(".scan-panel [role=status]")).to_contain_text("within pages")
    page.get_by_placeholder("All pages").fill("1-2")
    click("Read text")
    click("Cancel")
    expect(page.locator(".scan-panel [role=status]")).to_contain_text("Canceled")
    for code in ["msa+eng", "chi_sim+eng"]:
        page.get_by_role("combobox", name="Language").select_option(code)
        recognize()
        assert page.get_by_label("Recognized text").input_value()
        click("Rescan")
    page.get_by_role("combobox", name="Language").select_option("eng")
    recognize()
    assert "GREEN MARKET" in page.get_by_label("Recognized text").input_value()
    assert page.evaluate("document.body.scrollWidth<=innerWidth")
    page.screenshot(path=str(folder / "scan-review.png"))
    click("Prepare searchable PDF")
    searchable = result()
    with fitz.open(stream=searchable, filetype="pdf") as pdf:
        assert len(pdf) == 2
        for index, word in enumerate(["MARKET", "GARDEN"]):
            sheet = pdf[index]
            assert sheet.search_for(word), sheet.get_text()
            assert sheet.rect.width == 600
            assert sheet.get_images()
            assert all(t["type"] == 3 for t in sheet.get_texttrace())
    click("Back to review")
    page.get_by_label("Recognized text").fill("Verified text")
    click("Prepare TXT")
    assert result().decode() == "Verified text"
    click("Back to review")
    click("Clear scan")
    click("All tools")
    page.route(
        base + "/office/*",
        lambda r: r.fulfill(body=searchable, content_type="application/octet-stream"),
    )
    launch("pdf-to-word")
    click("Choose PDF")
    click("Convert on phone")
    exported = Document(io.BytesIO(result()))
    assert any("MARKET" in p.text for p in exported.paragraphs)
    click("Discard")
    click("Remove")
    click("All tools")
    page.unroute(base + "/office/*")
    launch("receipt")
    input_file = scans[0]
    page.evaluate("extension='jpg'")
    click("Choose scan")
    recognize()
    assert page.get_by_label("Total", exact=True).input_value() == "42.50"
    expect(page.get_by_alt_text("Receipt for review")).to_be_visible()
    page.get_by_label("Currency").fill("USD")
    page.get_by_label("Merchant").fill("=Edited, Market")
    click("Prepare CSV")
    row = list(csv.DictReader(io.StringIO(result().decode())))[0]
    assert row == dict(
        Merchant="'=Edited, Market", Date="12/04/2026", Total="42.50", Currency="USD"
    ), row
    click("Back to review")
    click("Clear scan")
    click("All tools")
    print(
        "Offline image OCR, searchable PDF, corrected text and receipt review passed."
    )
