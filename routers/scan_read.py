import functools
import re
import subprocess
from time import monotonic

from fastapi import APIRouter, Request

from core.queue import ToolError

router = APIRouter()


def languages(path):
    return _languages(path, int(monotonic() // 60))


@functools.lru_cache(maxsize=8)
def _languages(path, minute):
    if not path:
        return ["eng"]
    try:
        out = subprocess.run(
            [path, "--list-langs"],
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        ).stdout
        return sorted(
            {
                s.strip()
                for s in out.splitlines()
                if re.fullmatch("[a-zA-Z0-9_]+", s.strip())
            }
        ) or ["eng"]
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return ["eng"]


@router.get("/api/ocr/languages")
def available(request: Request):
    return languages(request.app.state.queue.tools.get("tesseract"))


async def validate_lang(ctx, value):
    if (
        not isinstance(value, str)
        or len(value) > 128
        or not re.fullmatch(r"[a-zA-Z0-9_]+(?:\+[a-zA-Z0-9_]+)*", value)
    ):
        raise ToolError("Invalid OCR language.")
    installed = await ctx.thread(languages, ctx.tools.get("tesseract"))
    if not set(value.split("+")) <= set(installed):
        raise ToolError("Install the requested OCR language data first.")
    return value
