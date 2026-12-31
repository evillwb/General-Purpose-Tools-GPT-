"""Desktop pipe only. Stage a verified portable EXE without executing it."""

import asyncio
import hashlib
import re
import shutil
import tempfile
from pathlib import Path

import httpx

from .version import VERSION

ROOT = "https://raw.githubusercontent.com/evillwb/General-Purpose-Tools-GPT-/"
VERSION_PATTERN = r"\d{1,3}\.\d{1,3}\.\d{1,4}"
MB = 1024**2


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


async def metadata(client, name):
    raw = bytearray()
    async with client.stream("GET", ROOT + name) as reply:
        reply.raise_for_status()
        async for chunk in reply.aiter_bytes(1024):
            raw.extend(chunk)
            if len(raw) > 4096:
                raise ValueError
    return raw.decode("ascii").strip()


class WindowsUpdate:
    def __init__(self, folder=None):
        self.folder = folder or Path.home() / "Downloads" / "GPT Hub updates"
        self.task = None
        self.message = "Ready"

    def status(self, start):
        if start and (not self.task or self.task.done()):
            self.task = asyncio.create_task(self.run())
            self.message = "Checking GitHub…"
        return {
            "running": bool(self.task and not self.task.done()),
            "message": self.message,
        }

    async def run(self):
        try:
            async with httpx.AsyncClient(timeout=45, follow_redirects=False) as client:
                await self.stage(client)
        except Exception as exc:
            self.message = f"Update stopped ({type(exc).__name__}). Check network and storage. Retry to reuse verified parts."

    async def stage(self, client):
        version = re.fullmatch(
            r'VERSION = "(' + VERSION_PATTERN + r')"',
            await metadata(client, "main/core/version.py"),
        )
        if not version:
            raise ValueError
        version = version[1]
        if tuple(map(int, version.split("."))) <= tuple(map(int, VERSION.split("."))):
            self.message = "Up to date · " + VERSION
            return
        prefix = "windows-" + version + "/"
        filename = f"GPT-Hub-{version}.exe"
        manifest = await metadata(client, prefix + "Windows-SHA256SUMS.txt")
        match = re.fullmatch(r"([0-9a-f]{64})  " + re.escape(filename), manifest)
        if not match:
            raise ValueError
        hashes = (await metadata(client, prefix + "parts.txt")).splitlines()
        if not 1 <= len(hashes) <= 12 or not all(
            re.fullmatch("[0-9a-f]{64}", h) for h in hashes
        ):
            raise ValueError
        folder = self.folder
        folder.mkdir(parents=True, exist_ok=True)
        cache = folder / ".parts"
        cache.mkdir(exist_ok=True)
        target = folder / filename
        if target.exists():
            if await asyncio.to_thread(digest, target) != match[1]:
                raise FileExistsError
        else:
            if shutil.disk_usage(folder).free < len(hashes) * 100 * MB:
                raise OSError
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                staged = Path(tmp) / "update.tmp"
                with staged.open("xb") as out:
                    for index, expected in enumerate(hashes):
                        self.message = (
                            f"Verifying part {index + 1} of {len(hashes)} · {version}"
                        )
                        part = cache / expected
                        if (
                            not part.is_file()
                            or await asyncio.to_thread(digest, part) != expected
                        ):
                            file = Path(tmp) / "part"
                            async with client.stream(
                                "GET", ROOT + prefix + f"GPT-Hub.part{index:02d}"
                            ) as reply:
                                reply.raise_for_status()
                                with file.open("wb") as f:
                                    async for block in reply.aiter_bytes(262144):
                                        if f.tell() + len(block) > 50 * MB:
                                            raise ValueError
                                        f.write(block)
                            if await asyncio.to_thread(digest, file) != expected:
                                raise ValueError
                            file.replace(part)
                        with part.open("rb") as src:
                            await asyncio.to_thread(shutil.copyfileobj, src, out)
                if await asyncio.to_thread(digest, staged) != match[1]:
                    raise ValueError
                staged.rename(target)
        for file in cache.iterdir():
            if re.fullmatch("[a-f0-9]{64}", file.name) and file.name not in hashes:
                file.unlink(missing_ok=True)
        self.message = "Verified. Close Hub and launch " + str(target)
