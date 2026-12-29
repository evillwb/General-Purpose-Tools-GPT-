"""Exercise the packaged editor with synthetic shapes and inspect the output pixels."""

import io
from pathlib import Path
from PIL import Image, ImageDraw
from playwright.sync_api import expect


def check_photos(page, click, launch, result):
    fixture = Image.new("RGB", (600, 400), "white")
    draw = ImageDraw.Draw(fixture)
    draw.rectangle((100, 70, 500, 330), fill="#cf452f")
    draw.rectangle((210, 130, 330, 225), fill="white")
    draw.ellipse((340, 125, 470, 255), fill="#183856")
    buf = io.BytesIO()
    fixture.save(buf, format="PNG")

    def choose():
        page.locator(".studio input[type=file]").set_input_files(
            dict(name="sample.png", mimeType="image/png", buffer=buf.getvalue())
        )
        canvas = page.locator(".photo-live")
        expect(canvas).to_be_visible()
        assert page.evaluate("document.body.scrollWidth<=innerWidth")
        return canvas

    launch("photos")
    canvas = choose()
    page.get_by_role("combobox", name="Format").select_option("image/png")
    canvas.scroll_into_view_if_needed()
    b = canvas.bounding_box()
    page.mouse.move(b["x"] + b["width"] * 0.1, b["y"] + b["height"] * 0.1)
    page.mouse.down()
    page.mouse.move(b["x"] + b["width"] * 0.9, b["y"] + b["height"] * 0.9, steps=6)
    page.mouse.up()
    click("Apply crop")
    click("Mirror")
    click("Rotate 90°")
    page.get_by_role("slider", name="Saturation").fill("0")
    click("Create copy")
    edited = Image.open(io.BytesIO(result()))
    assert abs(edited.width - 320) < 5 and abs(edited.height - 480) < 5, edited.size
    assert len(set(edited.convert("RGB").getpixel((95, 100)))) == 1
    click("Edit again")
    click("Reset edits")
    click("Create copy")
    assert Image.open(io.BytesIO(result())).size == (600, 400)
    click("Discard")
    click("All tools")
    launch("cutout")
    canvas = choose()
    canvas.click(position={"x": 7, "y": 7})
    page.screenshot(
        path=str(Path(__file__).resolve().parents[1] / ".build/photo-review.png")
    )
    click("Create copy")
    clear = Image.open(io.BytesIO(result())).convert("RGBA")
    assert clear.getpixel((0, 0))[3] == 0
    assert clear.getpixel((230, 170)) == (255, 255, 255, 255)
    assert clear.getpixel((180, 110)) == (207, 69, 47, 255)
    click("Discard")
    click("All tools")
    print(
        "Crop, mirror, rotate, grayscale, reset and edge-connected background removal passed."
    )
