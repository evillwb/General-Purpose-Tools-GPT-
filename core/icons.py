"""PWA icons, drawn at runtime so the project has no binary assets."""
from __future__ import annotations

import io
from functools import lru_cache

from PIL import Image, ImageDraw

SIZES = (180, 192, 512)


@lru_cache(maxsize=len(SIZES))
def icon_png(size: int) -> bytes:
    image = Image.new("RGB", (1024, 1024), "#151527")
    draw = ImageDraw.Draw(image)
    # Three facets of the toolbox mark, inset for Android maskable icons.
    for y, color in [(610, "#8466ff"), (458, "#ab94ff")]:
        draw.polygon([(198,y),(512,y+145),(826,y),(826,y+105),
                      (512,y+252),(198,y+105)],fill=color)
    draw.polygon([(198,408),(512,251),(826,408),(512,553)],fill="#e5deff")
    draw.polygon([(512,251),(826,408),(512,553)],fill="#69e2d3")
    image = image.resize((size, size), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()
