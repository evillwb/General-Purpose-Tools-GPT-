import asyncio
import io
from unittest.mock import AsyncMock

import pytest
from PIL import Image
from test_pass1 import client as hub_client  # noqa: F401
from test_pass1 import run

from core.queue import Job, JobContext, ToolError
from core.settings import SettingsStore
from routers import anime as a
from routers import utilities as u


@pytest.fixture
def ctx(tmp_path):
    return JobContext(Job("id", "anime", tmp_path), SettingsStore(tmp_path), {})


@pytest.mark.parametrize("kind", ["jpg", "webp"])
def test_size_target(hub_client, kind):  # noqa: F811
    sample = io.BytesIO()
    Image.effect_noise((480, 640), 60).save(sample, "PNG")
    files = [("a.png", sample.getvalue()), ("b.png", sample.getvalue())]
    _, outputs = run(hub_client, "photo-size", files, {"format": kind, "kib": 20})
    assert len(outputs) == 2
    for item in outputs:
        assert 0 < len(item) <= 20 * 1024
        with Image.open(io.BytesIO(item)) as im:
            im.load()
            assert im.format == ("JPEG" if kind == "jpg" else "WEBP")
    _, converted = run(
        hub_client, "file-converter", [("a." + kind, outputs[0])], {"format": "png"}
    )
    assert converted[0].startswith(b"\x89PNG")


def test_converter_rejects_incompatible(ctx):
    from pathlib import Path
    from types import SimpleNamespace

    with pytest.raises(ToolError, match="matching files"):
        asyncio.run(
            u.convert_files(
                ctx, [SimpleNamespace(path=Path("audio.wav"))], {"format": "mp4"}
            )
        )


def episode(n):
    return {
        "episode": n,
        "channel": list(a.CHANNELS)[n % 2],
        "source": "Publisher",
        "title": f"Series Episode {n}",
        "seconds": 1110,
        "exact": True,
        "id": f"samplevid{n:02d}",
    }


def test_range_subtitles_and_retry(ctx, monkeypatch):
    async def search(_, opts):
        return [episode(opts["episode"])]

    publishers = []

    async def fetch(_, params, *, budget, scratch, publisher):
        assert params["preset"] == "subs"
        publishers.append(publisher)
        if len(publishers) == 2:
            raise ToolError("No captions available")
        result = scratch / "captions.srt"
        result.write_bytes(b"text")
        return [result]

    monkeypatch.setattr(a, "search", search)
    monkeypatch.setattr(a.dl, "fetch", fetch)
    asyncio.run(
        a.anime(
            ctx,
            [],
            {"name": "Series", "episode": 2, "last": 4, "auto": True, "preset": "subs"},
        )
    )
    assert publishers == [episode(i)["channel"] for i in (2, 3, 4)]
    assert len(ctx.outputs) == 2
    assert ctx.data["failed_links"] == [1]
    assert ctx.data["retry_episodes"][0]["episode"] == 3
    assert "last" not in ctx.data["retry_episodes"][0]


def test_review_range_and_missing(ctx, monkeypatch):
    with pytest.raises(ToolError, match="10 consecutive"):
        asyncio.run(a.anime(ctx, [], {"name": "Series", "last": 11}))
    monkeypatch.setattr(
        a, "search", AsyncMock(side_effect=[[episode(1)], [], [episode(3)]])
    )
    asyncio.run(a.anime(ctx, [], {"name": "Series", "last": 3, "auto": True}))
    assert ctx.data["anime"]["missing"] == [2]
    assert not ctx.outputs


def test_manual_range(ctx, monkeypatch):
    download = AsyncMock()
    monkeypatch.setattr(a.dl, "download", download)
    monkeypatch.setattr(
        a, "search", AsyncMock(side_effect=[[episode(1), episode(5)], [episode(2)]])
    )
    asyncio.run(
        a.anime(
            ctx,
            [],
            {
                "name": "Series",
                "last": 2,
                "picked": {"1": episode(5)["id"], "2": episode(2)["id"]},
            },
        )
    )
    assert list(download.await_args.kwargs["publisher"].values()) == [
        episode(i)["channel"] for i in [5, 2]
    ]
