"""Options shared by the two isolated public video workers."""

import hashlib
import http.client
import io
import json
import os
import re
import sys
import time
import zipfile
from importlib.metadata import version
from pathlib import Path
from tempfile import NamedTemporaryFile

MIB = 1024**2


def fit(selector, cap):
    """Try highest short edge first. Budget for both streams plus mux overhead."""

    def size(f):
        return (
            f.get("filesize")
            or f.get("filesize_approx")
            or (f.get("duration") or 0) * (f.get("tbr") or 0) * 125
        )

    def choose(context):
        audio = []
        videos = []
        for f in context["formats"]:
            amount = size(f)
            if (
                amount <= 0
                or amount > cap
                or f.get("has_drm")
                or f.get("protocol") == "mhtml"
            ):
                continue
            (audio if f.get("vcodec") == "none" else videos).append(f)

        def rank(f):
            h = f.get("height") or 0
            return min(h, f.get("width") or h), f.get("tbr") or 0

        for video in sorted(videos, key=rank, reverse=True):
            allowed = [a for a in audio if (size(a) + size(video)) * 1.02 <= cap]
            if video.get("acodec") == "none" and not allowed:
                continue
            for selected in selector(dict(context, formats=allowed + [video])):
                yield selected
                return

    return choose


def read_https(host, path, limit):
    # No redirects, URL input, local package indexes, or pip hooks.
    conn = http.client.HTTPSConnection(host, timeout=8)
    try:
        conn.request("GET", path, headers={"User-Agent": "GPT-Hub/5.2"})
        res = conn.getresponse()
        if res.status != 200:
            raise ValueError("Update unavailable")
        raw = res.read(limit + 1)
        if len(raw) > limit:
            raise ValueError("Update exceeds size limit")
        return raw
    finally:
        conn.close()


def numeric(v):
    if not re.fullmatch(r"20[0-9]{2}\.\d{1,2}\.\d{1,2}", v):
        raise ValueError("Expected stable version")
    return tuple(map(int, v.split(".")))


def refresh(folder, current):
    info = json.loads(read_https("pypi.org", "/pypi/yt-dlp/json", 8 * MIB))
    latest = info["info"]["version"]
    if numeric(latest) <= numeric(current):
        return
    name = f"yt_dlp-{latest}-py3-none-any.whl"
    item = next(f for f in info["urls"] if f["filename"] == name and not f["yanked"])
    url = item["url"]
    if not re.fullmatch(
        "https://files[.]pythonhosted[.]org/packages/[a-f0-9/]+/" + re.escape(name), url
    ):
        raise ValueError("Unexpected package origin")
    data = read_https("files.pythonhosted.org", url.split(".org", 1)[1], 12 * MIB)
    digest = hashlib.sha256(data).hexdigest()
    if digest != item["digests"]["sha256"]:
        raise ValueError("Package checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if (
            sum(i.file_size for i in z.infolist()) > 64 * MIB
            or any(
                not (
                    n.startswith("yt_dlp/")
                    or n.startswith(f"yt_dlp-{latest}.data/")
                    or n.startswith(f"yt_dlp-{latest}.dist-info/")
                )
                or ".." in n
                or "\\" in n
                for n in z.namelist()
            )
            or "yt_dlp/__init__.py" not in z.namelist()
            or z.testzip()
        ):
            raise ValueError("Unexpected wheel contents")
    with NamedTemporaryFile(dir=folder, delete=False) as tmp:
        tmp.write(data)
    try:
        os.replace(tmp.name, folder / f"{latest}-{digest}.zip")
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def activate(directory):
    """Opt-in only. Check daily and fall back to the packaged engine on failure."""
    folder = Path(directory)
    try:
        base = version("yt-dlp")
        folder.mkdir(exist_ok=True, parents=True)
        stamp = folder / "checked"

        def cached():
            return sorted(
                (
                    p
                    for p in folder.glob("*.zip")
                    if re.fullmatch(r"20\d\d\.\d{1,2}\.\d{1,2}-[a-f0-9]{64}", p.stem)
                ),
                key=lambda p: numeric(p.stem.split("-")[0]),
                reverse=True,
            )

        if not stamp.exists() or time.time() - stamp.stat().st_mtime > 86400:
            stamp.touch()
            try:
                installed = cached()
                latest = installed[0].stem.split("-")[0] if installed else base
                refresh(folder, max((base, latest), key=numeric))
            except Exception:
                print(
                    "WARNING: Engine update unavailable. Using installed version.",
                    file=sys.stderr,
                )
        for p in cached():
            v, digest = p.stem.split("-")
            if (
                numeric(v) <= numeric(base)
                or hashlib.sha256(p.read_bytes()).hexdigest() != digest
            ):
                continue
            sys.path.insert(0, str(p))
            try:
                import yt_dlp

                if numeric(yt_dlp.version.__version__) != numeric(v):
                    raise ValueError()
            except Exception:
                sys.path.remove(str(p))
                for key in list(sys.modules):
                    if key == "yt_dlp" or key.startswith("yt_dlp."):
                        sys.modules.pop(key)
                continue
            for old in cached()[1:]:
                if old != p:
                    old.unlink(missing_ok=True)
            return
    except Exception:
        print("WARNING: Using bundled engine.", file=sys.stderr)
