import base64
import io
import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from PIL import Image
from pydantic import BaseModel, Field

from .library import entries, remove, save

router = APIRouter(prefix="/api/pdf/stamps")


class Stamp(BaseModel):
    name: str = Field(min_length=1, max_length=70)
    kind: Literal["signature", "initials", "text", "date", "image"] = "signature"
    image: str = Field(default="", max_length=2000000)
    text: str = Field(default="", max_length=100)


@router.get("")
def listing(request: Request):
    return entries(request, "stamp")


@router.post("")
def create(request: Request, body: Stamp):
    item = body.model_dump()
    if body.kind in ("text", "date"):
        item["image"] = ""
        if body.kind == "text" and not body.text.strip():
            raise HTTPException(422, "Enter stamp text.")
    else:
        try:
            data = base64.b64decode(
                body.image.removeprefix("data:image/png;base64,"), validate=True
            )
            with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
                if image.width * image.height > 4000000:
                    raise ValueError
                out = io.BytesIO()
                image.convert("RGBA").save(out, format="PNG")
                item["image"] = (
                    "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()
                )
        except (ValueError, OSError, Image.DecompressionBombError) as exc:
            raise HTTPException(422, "Choose a smaller valid PNG.") from exc
    return save(request, "stamp", dict(id=uuid.uuid4().hex, **item))


@router.delete("/{id}")
def delete(request: Request, id: str):
    return remove(request, "stamp", id)
