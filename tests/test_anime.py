import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from test_pass1 import run

from app import create_app
from core.queue import Job, JobContext, ToolError
from core.settings import SettingsStore
from routers import anime as a

SOURCE = "UCGbshtvS9t-8CW11W7TooQg"
EPISODE = {
    "channel_id": SOURCE,
    "id": "0123456789a",
    "title": "Example × Story - Episode 01 [English Sub]",
    "duration": 1440,
}
PARAMS = {"name": "Example X Story"}


@pytest.fixture
def ctx(tmp_path):
    return JobContext(
        Job("job", "anime", tmp_path),
        SettingsStore(tmp_path),
        {"yt-dlp": "yt-dlp", "ffmpeg": "ffmpeg"},
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"channel_id": "other", "channel": "Muse Asia"},
        {"id": "../12345678"},
        {"availability": "subscriber_only"},
        {"live_status": "is_live"},
        {"title": "Example Story - Episode 01"},
        {"title": "Example X Story Episode 1 Preview"},
        {"title": "Example X Story - Episode 01-12"},
        {"title": "Example X Story - Episode 01 + Episode 02"},
        {"title": "Example X Story - Episode 11"},
        {"title": "Example X Story Season 2 Episode 1"},
        {"title": "Example X Story Episode 1.5"},
        {"duration": 120},
        {"duration": 30000},
    ],
)
def test_reject(changes):
    assert a.candidate({**EPISODE, **changes}, a.request_options(PARAMS)) is None


def test_episode_formats():
    item = {**EPISODE, "title": "[English Dub] Example X Story - S2E03"}
    opt = a.request_options({**PARAMS, "season": 2, "episode": "03", "version": "dub"})
    assert a.candidate(item, opt)["exact"]
    assert not a.candidate(item, {**opt, "version": "sub"})
    assert not a.candidate(item, {**opt, "source": "UCzGf0DdUJVrsbcWL3e_tK1Q"})
    sources = next(field for field in a.TOOLS[0].fields if field["name"] == "source")
    assert dict(sources["options"])["UCzGf0DdUJVrsbcWL3e_tK1Q"].startswith("Anime!")


@pytest.mark.parametrize(
    "options",
    [
        {"name": " "},
        {"name": "http://foo.test"},
        {"episode": 0},
        {"season": 1.5},
        {"source": "untrusted"},
        {"preset": "mp3"},
    ],
)
def test_bad_options(options):
    with pytest.raises(ToolError):
        a.request_options({**PARAMS, **options})


def test_search_and_download(ctx, monkeypatch):
    async def run_search(args, timeout, on_line):
        assert "--skip-download" in args and "--flat-playlist" in args
        assert "--cookies" not in args and all(
            arg.startswith("ytsearch") for arg in args[args.index("--") + 1 :]
        )
        for record in (EPISODE, EPISODE, {}, None):
            on_line(json.dumps(record))
        on_line("WARNING: private information")

    monkeypatch.setattr(ctx, "run", run_search)
    send = AsyncMock()
    monkeypatch.setattr(a.dl, "download", send)
    asyncio.run(
        a.anime(
            ctx,
            [],
            {**PARAMS, "auto": True, "url": "https://else.invalid", "cookies": True},
        )
    )
    send.assert_awaited_once_with(
        ctx,
        [],
        {
            "url": "https://www.youtube.com/watch?v=0123456789a",
            "preset": "full",
            "max_mb": a.dl.DEFAULT_MB,
        },
        publisher=SOURCE,
    )
    assert "private" not in str(ctx.data)


def test_ambiguous_review_and_history(tmp_path, monkeypatch):
    items = [
        a.candidate({**EPISODE, "id": "0123456789" + v}, a.request_options(PARAMS))
        for v in "ab"
    ]
    monkeypatch.setattr(a, "search", AsyncMock(return_value=items))

    async def fake(ctx, files, p, *, publisher):
        assert p["url"].endswith("0123456789b") and publisher == SOURCE
        ctx.output("Episode.mp4").write_bytes(b"local fixture")

    monkeypatch.setattr(a.dl, "download", fake)
    with TestClient(create_app(tmp_path, tmp_path / "tmp")) as c:
        job, blobs = run(c, "anime", [], {**PARAMS, "auto": True})
        assert not blobs and len(job["data"]["anime"]["choices"]) == 2
        assert c.get("/api/download-history").json() == []
        job, blobs = run(c, "anime", [], {**PARAMS, "selected": items[1]["id"]})
        assert blobs == [b"local fixture"]
        entry = job["files"][0]["history_id"]
        assert c.delete("/api/download-history", params={"entry": entry}).json()[
            "removed"
        ] == [entry]
        assert c.get(job["files"][0]["url"]).status_code == 404


def test_selection_rechecked_and_partial_never_auto(ctx, monkeypatch):
    match = a.candidate(EPISODE, a.request_options({**PARAMS, "name": "Story"}))
    assert not match["exact"]
    monkeypatch.setattr(a, "search", AsyncMock(return_value=[match]))
    asyncio.run(a.anime(ctx, [], {"name": "Story", "auto": True}))
    assert "anime" in ctx.data
    with pytest.raises(ToolError, match="no longer"):
        asyncio.run(a.anime(ctx, [], {**PARAMS, "selected": "notreturned"}))


def test_download_verifies_publisher_before_saving(ctx, monkeypatch):
    utils = pytest.importorskip("yt_dlp.utils")

    async def fake(args, **kwargs):
        check = utils.match_filter_func([args[args.index("--match-filters") + 1]])
        assert check(EPISODE)
        assert check({**EPISODE, "availability": "public", "channel_id": "spoof"})
        assert check({**EPISODE, "availability": "public"}) is None
        folder = Path(args[args.index("-o") + 1]).parent
        (folder / "test.mp4").write_bytes(b"ok")

    monkeypatch.setenv("GPT_HUB_DESKTOP", "1")
    monkeypatch.setattr(a.dl, "public", AsyncMock())
    monkeypatch.setattr(
        a,
        "search",
        AsyncMock(return_value=[a.candidate(EPISODE, a.request_options(PARAMS))]),
    )
    monkeypatch.setattr(ctx, "run", fake)
    asyncio.run(a.anime(ctx, [], {**PARAMS, "auto": True, "preset": "original"}))
    assert ctx.outputs[0].path.read_bytes() == b"ok"
