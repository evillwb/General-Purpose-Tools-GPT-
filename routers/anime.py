"""Find numbered public episodes on a small list of publisher channels."""

import json
import re
import sys
import unicodedata
from pathlib import Path

from core.queue import ToolError
from core.registry import Tool

from . import downloader as dl
from ._common import choice, flag
from ._common import number as numeric
from .pdf_suite import field, select

# Channel display names are not unique. Never accept one as evidence of origin.
CHANNELS = {
    "UCGbshtvS9t-8CW11W7TooQg": "Muse Asia",
    "UC0wNSTMWIL3qaorLx0jie6A": "Ani-One Asia",
    "UCejtUitnpnf8Be-v5NuDSLw": "Gundam Channel Intl",
    "UCzGf0DdUJVrsbcWL3e_tK1Q": "Anime! on TMS Official Channel",
    "UCV1da9peoqEwqr45bpTJsbQ": "VIZ Media",
    "UC8I6E03SVRqPgAnrlrQfoYg": "Muse Malaysia",
    "UCYYhAzgWuxPauRXdPpLAX3Q": "Muse India",
}
VERSIONS = {"any": "Any version", "sub": "English sub", "dub": "English dub"}
PRESETS = {key: dl.presets[key] for key in ("full", "hd", "best", "original", "subs")}
LABEL = re.compile(
    r"\b(?:en|eng|english)[\s-]*(sub|dub)(?:s|bed|titles|titled)?\b", re.IGNORECASE
)
EP = re.compile(
    r"(?:\bep(?:isode?)?\.?\s*[-:#]?\s*|\bs\d{1,2}\s*e\s*|#|第)(\d{1,4})(?!\d|\.\d)",
    re.IGNORECASE,
)
SEASON = re.compile(r"\b(?:season\s*|s)(\d{1,2})(?=\b|e\d)", re.IGNORECASE)
REJECT = re.compile(
    r"\b(?:trailer|preview|teaser|pv|clip|highlights?|recap|reaction|marathon|compilation|music|ost|soundtrack|amv|opening|ending|karaoke|mv|op|ed|live)\b|complete series|full episodes\b",
    re.IGNORECASE,
)


def normalized(text):
    return unicodedata.normalize("NFKC", text).replace("×", " x ").casefold()


def words(text):
    return re.findall(r"[^\W_]+", normalized(text))


def whole(params, key, default, low, high):
    value = numeric(params, key, default, low, high)
    if not float(value).is_integer():
        raise ToolError(f"Use a whole number for {key}.")
    return int(value)


def request_options(p):
    name = " ".join(str(p.get("name") or "").split())
    if not 1 <= len(name) <= 100 or not words(name) or "://" in name or "\x00" in name:
        raise ToolError(
            "Enter a series title, up to 100 characters. Leave out the URL."
        )
    return {
        "name": name,
        "season": whole(p, "season", 1, 1, 99),
        "episode": whole(p, "episode", 1, 1, 9999),
        "source": choice(p, "source", "all", ("all", *CHANNELS)),
        "version": choice(p, "version", "any", tuple(VERSIONS)),
        "preset": choice(p, "preset", "full", tuple(PRESETS)),
        "max_mb": whole(p, "max_mb", dl.DEFAULT_MB, 1, dl.MAX_MB),
    }


def candidate(item, opt):
    if not isinstance(item, dict):
        return None
    channel = item.get("channel_id")
    vid = item.get("id")
    duration = item.get("duration")
    title = item.get("title")
    if (
        not isinstance(channel, str)
        or channel not in CHANNELS
        or opt["source"] not in ("all", channel)
        or not isinstance(vid, str)
        or not re.fullmatch(r"[\w-]{11}", vid, re.ASCII)
        or not isinstance(duration, (float, int))
        or not 300 <= duration <= 5400
        or item.get("availability") not in (None, "public")
        or item.get("live_status") not in (None, "not_live", "was_live")
        or not isinstance(title, str)
        or len(title) > 300
    ):
        return None
    clean = normalized(title)
    match = EP.search(clean)
    if (
        not match
        or {int(n) for n in EP.findall(clean)} != {opt["episode"]}
        or REJECT.search(clean)
        or re.match(r"\s*(?:[-–~+&]|to\b)\s*\d", clean[match.end() :])
    ):
        return None
    seasons = {int(v) for v in SEASON.findall(clean)}
    if (seasons or {1}) != {opt["season"]}:
        return None
    versions = set(LABEL.findall(clean))
    if opt["version"] != "any" and opt["version"] not in versions:
        return None
    prefix = clean[: match.start()]
    series = words(SEASON.sub(" ", LABEL.sub(" ", prefix)))
    wanted = words(opt["name"])
    if not any(series[i : i + len(wanted)] == wanted for i in range(len(series))):
        return None
    return {
        "id": vid,
        "channel": channel,
        "source": CHANNELS[channel],
        "title": title,
        "seconds": int(duration),
        "exact": series == wanted,
    }


async def search(ctx, opt):
    ctx.require("yt-dlp")
    query = opt["name"]
    if opt["season"] > 1:
        query += f" Season {opt['season']}"
    query += f" Episode {opt['episode']}"
    if opt["version"] != "any":
        query += " " + VERSIONS[opt["version"]]
    source = CHANNELS.get(opt["source"])
    if source:
        query += " " + source
    # Flat search returns listing metadata only. Never pass a result URL to the downloader.
    args = [
        sys.executable,
        "-B",
        Path(__file__).resolve().parents[1] / "direct_media.py",
        "yt_dlp",
        "--ignore-config",
        "--no-cache-dir",
        "--no-remote-components",
        "--proxy",
        "",
        "--flat-playlist",
        "--skip-download",
        "--encoding",
        "utf-8",
        "--socket-timeout",
        "10",
        "--extractor-retries",
        "1",
        "--print",
        "%(.{channel_id,id,title,duration,live_status,availability})j",
        "--",
        f"ytsearch30:{query}",
    ]
    if not source:
        args.extend(
            f"ytsearch12:{query} {name}" for name in ("Muse Asia", "Ani-One Asia")
        )
    found = {}

    def read(line):
        try:
            item = json.loads(line)
        except ValueError:
            return
        result = candidate(item, opt)
        if result:
            found[result["id"]] = result

    try:
        await ctx.run(args, timeout=75, on_line=read)
    except ToolError:
        if not found:
            raise ToolError(
                "Could not search YouTube. Check the connection and yt-dlp installation, then retry."
            ) from None
        # A partial search may have missed a second version.
        for result in found.values():
            result["exact"] = False
    return sorted(found.values(), key=lambda item: not item["exact"])


async def anime(ctx, files, p):
    if files:
        raise ToolError("Search by series title only.")
    opt = request_options(p)
    first = opt["episode"]
    last = whole(p, "last", 0, 0, 9999) or first
    if not first <= last < first + 10:
        raise ToolError(
            "Choose up to 10 consecutive episodes. Last episode must be at least the first."
        )
    chosen = p.get("picked", {})
    if not isinstance(chosen, dict):
        raise ToolError("Select the releases again.")
    selections = []
    choices = []
    missing = []
    for number in range(first, last + 1):
        ctx.progress(
            1 + 3 * (number - first) / (last - first + 1),
            f"Searching official channels · episode {number}",
        )
        results = await search(ctx, {**opt, "episode": number})
        choices.extend({**r, "episode": number} for r in results[:12])
        selected = chosen.get(str(number)) if last != first else p.get("selected")
        if selected is not None:
            item = next((r for r in results if r["id"] == selected), None)
            if not item:
                raise ToolError(
                    f"Episode {number} is no longer in the results. Search again."
                )
            selections.append(item)
        elif not results:
            missing.append(number)
        elif flag(p, "auto") and len(results) == 1 and results[0]["exact"]:
            selections.append(results[0])
    if not choices:
        raise ToolError(
            "No matching public episode found. Check the series title and numbering, try Any version or a different channel. Availability varies by region."
        )
    if len(selections) != last - first + 1:
        ctx.data["anime"] = {
            "options": {**opt, "last": last},
            "choices": choices,
            "missing": missing,
        }
        if missing:
            ctx.data["text"] = (
                "No match for episode(s) "
                + ", ".join(map(str, missing))
                + ". Download available episodes individually or narrow the range."
            )
        return
    by_url = {
        "https://www.youtube.com/watch?v=" + r["id"]: r["channel"] for r in selections
    }
    if len(by_url) != len(selections):
        raise ToolError(
            "The same video appeared for two episodes. Choose separate releases."
        )
    ctx.progress(4, "Preparing selected releases")
    await dl.download(
        ctx,
        [],
        {
            "url": "\n".join(by_url),
            "preset": opt["preset"],
            "max_mb": opt["max_mb"],
        },
        publisher=selections[0]["channel"] if len(selections) == 1 else by_url,
    )
    lines = [r["source"] + " · " + r["title"] for r in selections]
    ctx.data["text"] = "\n".join([*lines, ctx.data.get("text", "")]).strip()
    if ctx.data.get("failed_links"):
        ctx.data["retry_episodes"] = [
            {**opt, "episode": first + i, "selected": selections[i]["id"]}
            for i in ctx.data["failed_links"]
        ]


TOOLS = [
    Tool(
        "anime",
        "Anime Downloader",
        "Download",
        "Find an episode by title on official YouTube channels.",
        anime,
        accept=(),
        min_files=0,
        requires=("yt-dlp", "ffmpeg", "ffprobe"),
        fields=[
            field("name", "Anime title"),
            field("season", "Season", "number", 1, min=1, max=99),
            field("episode", "First episode", "number", 1, min=1, max=9999),
            field("last", "Last episode (0 for single)", "number", 0, min=0, max=9999),
            select("version", "Version", "any", **VERSIONS),
            field(
                "source",
                "Channel",
                "select",
                "all",
                options=[["all", "All listed channels"], *CHANNELS.items()],
            ),
            select("preset", "Video or subtitles", "full", **PRESETS),
            field(
                "max_mb",
                "Download limit (MB)",
                "number",
                dl.DEFAULT_MB,
                min=1,
                max=dl.MAX_MB,
            ),
        ],
    )
]
