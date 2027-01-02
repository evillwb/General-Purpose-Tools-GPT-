"""Pinned Android ARM64 runtimes and pure Python packages for personal builds."""

import hashlib
import io
import stat
import urllib.request
from zipfile import ZipFile

AARS = {
    "library": "579b5fb480892b1abc2b218c2089699d52759cc8d7ba256bf876453f0365faef",
    "ffmpeg": "0a87ffa6cf912b0fe76c1a99b9107f543ee2f247935fae2c71f0822eb7bc5f49",
}
WHEELS = {
    "yt_dlp-2026.12.12": "76b13e5485f34841bf10807be1103bb9d8e0551c0aef9aedbfd0e8eb69d9d974",
    "yt_dlp_ejs-0.9.0": "26645e3c6ef8cf9fe1ecd99fbbc56c4e2571ee00d0e405bf042b8ceeed55659b",
}


def artifact(path, url, digest):
    if not path.exists():
        urllib.request.urlretrieve(url, path)
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected digest for {path}")
    return path


def bundle(apk, cache):
    cache.mkdir(exist_ok=True)
    for name, digest in AARS.items():
        url = f"https://repo.maven.apache.org/maven2/io/github/junkfood02/youtubedl-android/{name}/0.18.1/{name}-0.18.1.aar"
        with ZipFile(artifact(cache / (name + ".aar"), url, digest)) as aar:
            for entry in aar.namelist():
                if not entry.startswith("jni/arm64-v8a/"):
                    continue
                filename = entry.split("/")[-1]
                if filename.endswith(".zip.so"):
                    apk.writestr(f"assets/engine/{name}.zip", aar.read(entry))
                    with ZipFile(io.BytesIO(aar.read(entry))) as libs:
                        links = [
                            i.filename + " " + libs.read(i).decode()
                            for i in libs.infolist()
                            if stat.S_ISLNK(i.external_attr >> 16)
                        ]
                        apk.writestr(f"assets/engine/{name}.links", "\n".join(links))
                elif filename in (
                    "libpython.so",
                    "libffmpeg.so",
                    "libffprobe.so",
                    "libqjs.so",
                ):
                    apk.writestr("lib/arm64-v8a/" + filename, aar.read(entry))
    for name, digest in WHEELS.items():
        file = name + "-py3-none-any.whl"
        project = name.split("-")[0].replace("_", "-")
        url = f"https://files.pythonhosted.org/packages/py3/y/{project}/{file}"
        apk.write(artifact(cache / file, url, digest), f"assets/engine/{project}.zip")
    for module in ("comic.py", "public_video.py", "video_options.py"):
        apk.write("../core/" + module, "assets/engine/" + module)
    apk.write("android/engine.py", "assets/engine/run.py")
