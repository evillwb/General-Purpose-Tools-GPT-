"""Build the Windows workspace using the pinned Microsoft WebView2 SDK."""

import hashlib
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
build = root / "packaging/.build"
build.mkdir(exist_ok=True, parents=True)
sdk = build / "microsoft.web.webview2.1.0.3405.78.nupkg"
if not sdk.is_file():
    urllib.request.urlretrieve(
        "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/1.0.3405.78/"
        + sdk.name,
        sdk,
    )
if (
    hashlib.sha256(sdk.read_bytes()).hexdigest()
    != "d035807b2aaba871e8c014759626f566e96934e6ce6f0587056ee81d5228c373"
):
    raise RuntimeError("Unexpected WebView2 SDK checksum.")
dest = build / "shell"
dest.mkdir(exist_ok=True)
dlls = ["Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll"]
with zipfile.ZipFile(sdk) as z:
    for name in dlls:
        (dest / name).write_bytes(z.read("lib/net462/" + name))
    (dest / "WebView2Loader.dll").write_bytes(
        z.read("runtimes/win-x64/native/WebView2Loader.dll")
    )
    (dest / "WebView2-LICENSE.txt").write_bytes(z.read("LICENSE.txt"))
sys.path.insert(0, str(root))
from core.icons import SIZES, icon_png
from PIL import Image
from io import BytesIO

static = dest / "workspace"
static.mkdir(exist_ok=True)
for src in (root / "static").iterdir():
    if src.is_file() and src.name != "sw.js":
        shutil.copyfile(src, static / src.name)
html = static / "index.html"
html.write_text(
    html.read_text(encoding="utf8").replace(
        "/* DESKTOP_HOOK */",
        (root / "packaging/workspace.js").read_text(encoding="utf8"),
    ),
    encoding="utf8",
)
for size in SIZES:
    (static / f"icon-{size}.png").write_bytes(icon_png(size))
Image.open(BytesIO(icon_png(512))).save(
    build / "hub.ico",
    sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
)
shutil.copyfile(root / "packaging/check-workspace.js", dest / "check-workspace.js")
if "--assets-only" in sys.argv:
    sys.exit(0)
compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
subprocess.run(
    [
        str(compiler),
        "/nologo",
        "/codepage:65001",
        "/target:winexe",
        "/platform:x64",
        "/optimize+",
        "/out:" + str(dest / "Workspace.exe"),
        "/win32icon:" + str(build / "hub.ico"),
        "/reference:System.Web.Extensions.dll",
        *["/reference:" + str(dest / f) for f in dlls],
        str(root / "packaging/Workspace.cs"),
    ],
    check=True,
)
