"""Build the x64 Windows package from Linux using the official Windows Python distribution.

See packaging/README.md for prerequisites. The standard Windows build still uses pack.py.
"""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from zipfile import ZipFile, ZIP_DEFLATED

root = Path(__file__).resolve().parents[1]
os.chdir(root)
out = root / "packaging/.build"
out.mkdir(exist_ok=True)
tools = Path(os.environ.get("MEDIA_TOOLS", "/tmp/media-tools")).resolve()
mono = tools / "mono"
runtime = mono / "usr/lib/mono/4.5"
refs = tools / "refs/build/.NETFramework/v4.6.2"
shell = out / "shell"
win = out / "win"
deps = win / "Lib/site-packages"


def verify(path, digest):
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected {path.name} checksum")


def compile_windows(name, destination, libraries, *options):
    env = dict(
        os.environ,
        MONO_CFG_DIR=str(mono / "etc"),
        MONO_PATH=str(runtime),
        LD_LIBRARY_PATH=str(mono / "usr/lib"),
    )
    base = [
        "mscorlib",
        "System",
        "System.Core",
        "System.Drawing",
        "System.Windows.Forms",
    ]
    subprocess.run(
        [
            mono / "usr/bin/mono",
            runtime / "mcs.exe",
            "-noconfig",
            "-nostdlib",
            "-target:winexe",
            "-platform:x64",
            "-optimize+",
            "-win32icon:" + str(out / "hub.ico"),
            "-out:" + str(destination),
            *["-r:" + str(refs / (x + ".dll")) for x in base + libraries],
            *options,
            "packaging/" + name + ".cs",
        ],
        check=True,
        env=env,
    )


def build():
    python = out / "python.nupkg"
    probe = out / "ffprobe-installer-win32-x64-5.1.0.tgz"
    verify(python, "0eb85c2dfccccf1b17352de4c397f69194035b7d37149eacc16f1147d93de3b8")
    verify(probe, "97992b5e3b651c7df625831fd369eecc5ec0e9532ac98921138b1c4fbc8de96e")
    shutil.copyfile(tools / "web.zip", out / "microsoft.web.webview2.1.0.3405.78.nupkg")
    subprocess.run(
        [sys.executable, "packaging/workspace_build.py", "--assets-only"], check=True
    )
    compile_windows(
        "Workspace",
        shell / "Workspace.exe",
        ["System.Web.Extensions"],
        *[
            "-r:" + str(shell / f"Microsoft.Web.WebView2.{n}.dll")
            for n in ("Core", "WinForms")
        ],
    )
    with ZipFile(out / "app.zip", "w", ZIP_DEFLATED, compresslevel=3) as archive:

        def tree(directory, prefix, omit=()):
            for path in sorted(directory.rglob("*")):
                relative = path.relative_to(directory)
                if (
                    not path.is_file()
                    or relative.parts[0] in omit
                    or "__pycache__" in relative.parts
                ):
                    continue
                if path.suffix not in {".pyc", ".pdb", ".pth"}:
                    archive.write(path, Path(prefix) / relative)

        with ZipFile(python) as std:
            for entry in std.namelist():
                if (
                    entry.startswith("tools/")
                    and not entry.startswith(
                        ("tools/Lib/site-packages/", "tools/Scripts/")
                    )
                    and not entry.endswith("/")
                ):
                    archive.writestr(entry[6:], std.read(entry))
        tree(deps, "Lib/site-packages", {"bin", "imageio_ffmpeg"})
        archive.write(
            next((deps / "imageio_ffmpeg/binaries").glob("*.exe")), "ffmpeg.exe"
        )
        archive.write(deps / "bin/deno.exe", "deno.exe")
        with tarfile.open(probe) as tar:
            archive.writestr(
                "ffprobe.exe", tar.extractfile("package/ffprobe.exe").read()
            )
        for item in (
            "app.py",
            "direct_media.py",
            "desktop.py",
            "ml_task.py",
            "music_tasks.py",
            "README.md",
            "CHANGELOG.md",
            "RECOVERY.md",
            "VERIFICATION.md",
        ):
            archive.write(item)
        for name in ("static", "routers", "core"):
            tree(root / name, name)
        for item in ("bridge.py", "phone.py", "start.py"):
            archive.write(root / "packaging" / item, item)
        for item in (
            "Workspace.exe",
            "Microsoft.Web.WebView2.Core.dll",
            "Microsoft.Web.WebView2.WinForms.dll",
            "WebView2Loader.dll",
            "WebView2-LICENSE.txt",
            "check-workspace.js",
        ):
            archive.write(shell / item, item)
        for item in (shell / "workspace").iterdir():
            if item.is_file() and (
                item.name.startswith("icon-") or (root / "static" / item.name).is_file()
            ):
                archive.write(item, "workspace/" + item.name)
        archive.writestr(
            "python312._pth", ".\nLib\nDLLs\nLib/site-packages\nimport site\n"
        )
    subprocess.run([sys.executable, "packaging/finish.py"], check=True)
    compile_windows(
        "Hub",
        out / "GPT-Hub.exe",
        ["System.IO.Compression", "System.IO.Compression.FileSystem"],
        "-resource:" + str(out / "app.zip") + ",hub.zip",
    )


if __name__ == "__main__":
    build()
