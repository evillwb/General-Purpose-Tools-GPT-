"""Offline tests for the Windows-only update staging path."""

import asyncio
import hashlib

import httpx
import pytest

from core.windows_update import WindowsUpdate


def test_stage_verifies_cached_parts(tmp_path):
    body = [b"MZ-test-header", b"payload"]
    hashes = [hashlib.sha256(b).hexdigest() for b in body]
    digest = hashlib.sha256(b"".join(body)).hexdigest()
    name = "GPT-Hub-8.0.0.exe"
    resources = {
        "version.py": 'VERSION = "8.0.0"',
        "Windows-SHA256SUMS.txt": digest + "  " + name,
        "parts.txt": "\n".join(hashes),
        "GPT-Hub.part00": body[0],
        "GPT-Hub.part01": b"wrong",
    }

    def handle(request):
        assert request.url.host == "raw.githubusercontent.com"
        return httpx.Response(200, content=resources[request.url.path.split("/")[-1]])

    async def exercise():
        update = WindowsUpdate(tmp_path)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            with pytest.raises(ValueError):
                await update.stage(client)
            assert not (tmp_path / name).exists()
            del resources["GPT-Hub.part00"]
            resources["GPT-Hub.part01"] = body[1]
            await update.stage(client)
            assert (tmp_path / name).read_bytes() == b"".join(body)
            resources["version.py"] = 'VERSION = "../bad"'
            with pytest.raises(ValueError):
                await update.stage(client)

    asyncio.run(exercise())
