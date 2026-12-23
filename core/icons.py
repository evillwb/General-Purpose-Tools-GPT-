"""PWA icons, drawn at runtime so the project has no binary assets."""
from __future__ import annotations

import io
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

SIZES = (180, 192, 512)


@lru_cache(maxsize=len(SIZES))
def icon_png(size: int) -> bytes:
    image = Image.new("RGB", (size, size), "#0b1020")
    draw = ImageDraw.Draw(image)
    edge = size * 0.16
    draw.rounded_rectangle(
        (edge, edge, size - edge, size - edge),
        radius=size * 0.14,
        fill="#182242",
        outline="#7dd3fc",
        width=max(2, size // 64),
    )
    font = ImageFont.load_default(size=size * 0.24)
    draw.text((size / 2, size / 2), "GPT", fill="#e0f2fe", font=font, anchor="mm")
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()
