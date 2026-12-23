"""Find optional command line tools."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

CANDIDATES = {
    **{k: (k,) for k in ("yt-dlp", "gallery-dl", "ffprobe", "deno", "unrar")},
    "7z": ("7z", "7zz"),
    "libreoffice": ("soffice", "libreoffice"),
    "ghostscript": ("gswin64c", "gs"),
    "qpdf": ("qpdf",),
    "ocrmypdf": ("ocrmypdf",),
    "tesseract": ("tesseract",),
    "ffmpeg": ("ffmpeg",),
    "browser": ("chromium", "chromium-browser", "google-chrome", "chrome", "msedge"),
}

# These Windows installers often leave their folder out of PATH.
WINDOWS_GLOBS = {
    "7z": ("7-Zip/7z.exe",),
    "libreoffice": ("LibreOffice/program/soffice.com",),
    "ghostscript": ("gs/*/bin/gswin64c.exe",),
    "qpdf": ("qpdf*/bin/qpdf.exe",),
    "tesseract": ("Tesseract-OCR/tesseract.exe",),
    "browser": (
        "Google/Chrome/Application/chrome.exe",
        "Microsoft/Edge/Application/msedge.exe",
    ),
}


def _windows_fallback(tool: str) -> str | None:
    if sys.platform != "win32":
        return None
    roots = [
        Path(os.environ[k])
        for k in ("ProgramFiles", "ProgramFiles(x86)")
        if k in os.environ
    ]
    for pattern in WINDOWS_GLOBS.get(tool, ()):
        for root in roots:
            matches = sorted(root.glob(pattern))
            if matches:
                return str(matches[-1])
    return None


def detect_tools() -> dict[str, str | None]:
    found: dict[str, str | None] = {}
    for tool, names in CANDIDATES.items():
        path = next(
            (
                p
                for p in (
                    shutil.which(
                        n,
                        path=os.pathsep.join(
                            [str(Path(sys.executable).parent), os.getenv("PATH", "")]
                        ),
                    )
                    for n in names
                )
                if p
            ),
            None,
        )
        # Windows can return .\ffmpeg.EXE when the launcher starts in its
        # install folder. Job subprocesses run from a different directory.
        found[tool] = str(Path(path).resolve()) if path else _windows_fallback(tool)
    import importlib.util

    from .compute import interpreter

    ml = Path(interpreter())
    for label, package in [
        ("whisper", "faster_whisper"),
        ("background", "rembg"),
        ("demucs", "demucs"),
    ]:
        found[label] = (
            str(ml)
            if ml.exists()
            and (
                importlib.util.find_spec(package)
                if ml == Path(sys.executable)
                else (ml.parent.parent / "Lib" / "site-packages" / package).exists()
                or any(ml.parent.parent.glob("lib/python*/site-packages/" + package))
            )
            else None
        )
    if os.getenv("GPT_HUB_WORKER"):
        allowed = os.getenv("GPT_HUB_TASKS", "transcribe").split(",")
        for key, task in (
            ("whisper", "whisper"),
            ("background", "background"),
            ("demucs", "separate"),
        ):
            if task not in allowed:
                found[key] = None
    return found
