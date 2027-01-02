"""Offline comic reader smoke tests against the shipped web assets."""

import io
import os
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import Image
from playwright.sync_api import expect, sync_playwright

root = Path(__file__).resolve().parents[2] / "static"
url = "https://media.gpt-hub.invalid/media.html"


def cbz(name, pages):
    data = io.BytesIO()
    with ZipFile(data, "w", ZIP_DEFLATED) as z:
        for filename, width in pages:
            png = io.BytesIO()
            Image.new("RGB", (width, 64), "blue").save(png, "PNG")
            z.writestr(filename, png.getvalue())
    return {
        "name": name,
        "mimeType": "application/vnd.comicbook+zip",
        "buffer": data.getvalue(),
    }


def serve(route):
    name = route.request.url.rsplit("/", 1)[-1].split("?")[0]
    if name in ("media.html", "media.js", "media.css"):
        route.fulfill(path=root / name)
    else:
        route.fulfill(status=404)


book = cbz("Synthetic.cbz", [("10.png", 100), ("2.png", 20), ("1.png", 10)])
with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.getenv("CHROME", "/usr/bin/chromium"), args=["--no-sandbox"]
    )
    for width in (360, 1280):
        page = browser.new_page(viewport={"width": width, "height": 780})
        page.set_default_timeout(5000)
        page.route("**/*", serve)
        errors = []
        page.on("pageerror", lambda ex, errors=errors: errors.append(str(ex)))
        page.goto(url)
        button = page.get_by_role("button", name="Manga library", exact=True).first
        button.click()
        panel = page.locator(".manga-panel")
        picker = panel.locator("input[type=file]")
        picker.set_input_files([book, book, cbz("bad.cbz", [("../1.png", 40)])])
        expect(panel).to_contain_text("bad.cbz")
        cover = panel.locator(".manga-cover")
        expect(cover).to_have_count(1)
        cover.click()
        image = panel.locator(".manga-page img")
        expect(image).to_have_js_property("naturalWidth", 10)
        panel.get_by_role("button", name="Next", exact=True).click()
        expect(image).to_have_js_property("naturalWidth", 20)
        panel.get_by_role("button", name="Bookmark", exact=True).click()
        expect(panel).to_contain_text("★ Marked")
        page.reload()
        button.click()
        expect(cover).to_contain_text("1 marked")
        cover.click()
        expect(image).to_have_js_property("naturalWidth", 20)
        page.keyboard.press("ArrowRight")
        expect(image).to_have_js_property("naturalWidth", 100)
        panel.get_by_label("RTL").check()
        expect(panel.get_by_label("Page layout")).to_be_enabled()
        page.keyboard.press("ArrowRight")
        expect(image).to_have_js_property("naturalWidth", 20)
        panel.get_by_label("Page layout").select_option(label="Two pages")
        expect(image).to_have_count(2)
        expect(panel.locator(".manga-page")).to_have_attribute("dir", "rtl")
        panel.get_by_label("Page layout").select_option(label="Vertical")
        expect(panel.locator(".book-cell")).to_have_count(3)
        expect(panel.locator(".book-cell img").first).to_be_visible()
        panel.get_by_role("button", name="Library", exact=True).click()
        chapters = iter(("2", "3"))
        page.route(
            "**/api/manga/watched/latest",
            lambda route, request, chapters=chapters: route.fulfill(
                json={"link": "https://example.org/chapter", "chapter": next(chapters)}
            ),
        )
        panel.get_by_text("Chapter alerts", exact=True).click()
        panel.get_by_placeholder("Series name").fill("Example")
        panel.get_by_placeholder("HTTPS series page").fill("https://example.org/series")
        panel.get_by_role("button", name="Follow series").click()
        expect(panel).to_contain_text("Latest · 2")
        panel.get_by_role("button", name="Check now").click()
        expect(panel).to_contain_text("New · 3")
        panel.get_by_role("button", name="Close", exact=True).click()
        expect(page.locator(".manga-button").first).to_have_text("Manga · 1 new")
        assert not errors, errors
        page.close()
        print("Offline reader passed", width)
    browser.close()
