"""Filename sanitising and path containment helpers."""
from __future__ import annotations

import re
import unicodedata
import uuid
from pathlib import Path

_BAD = re.compile(r'[<>:"|?*\x00-\x1f\x7f]')
_RESERVED = {"con", "prn", "aux", "nul"} | {
    f"{name}{n}" for name in ("com", "lpt") for n in range(1, 10)
}


def safe_filename(name: str | None, default: str = "file") -> str:
    """Return a display name that is safe on both Windows and Linux."""
    text = unicodedata.normalize("NFC", name or "")
    text = text.replace("\\", "/").rsplit("/", 1)[-1]
    text = _BAD.sub("_", text).strip(" .")
    if not text:
        return default
    if text.split(".", 1)[0].lower() in _RESERVED:
        text = "_" + text
    if len(text) > 120:
        suffix = Path(text).suffix[:12]
        text = text[: 120 - len(suffix)] + suffix
    return text


def safe_suffix(name: str) -> str:
    suffix = Path(safe_filename(name)).suffix.lower()
    return suffix if re.fullmatch(r"\.[a-z0-9]{1,8}", suffix) else ".bin"


def unique_path(folder: Path, suffix: str) -> Path:
    return folder / f"{uuid.uuid4().hex}{suffix}"


def is_inside(base: Path, target: Path) -> bool:
    return target.resolve().is_relative_to(base.resolve())
