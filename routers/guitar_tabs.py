import json, os
from core.ai import AIClient
from core.compute import compute
from core.queue import ToolError
from core.registry import Tool
from core.tabs import solve, bars, musicxml, TUNINGS
from music_tasks import STEMS
from .pdf_suite import field, select
from ._common import integer, choice, flag
from .media_lab import ff
from .downloader import fetch


async def studio(ctx, files, p):
    if bool(files) == bool(p.get("url")):
        raise ToolError("Choose one file or one public URL.")
    tuning = choice(p, "tuning", "standard", tuple(TUNINGS))
    capo = integer(p, "capo", 0, 0, 7)
    bpm = integer(p, "tempo", 0, 0, 260)
    if bpm and bpm < 30:
        raise ToolError("Choose a tempo from 30 to 260 BPM.")
    path = (
        files[0].path
        if files
        else (await fetch(ctx, {"url": p["url"], "preset": "opus"}))[0]
    )
    mix = ctx.temp(".wav")
    ctx.progress(18, "Preparing stereo audio")
    minutes = int(os.getenv("GPT_HUB_TRACK_MINUTES", "10"))
    await ff(
        ctx,
        path,
        "-vn",
        "-ac",
        "2",
        "-ar",
        "44100",
        "-t",
        minutes * 60 + 1,
        "-c:a",
        "pcm_s16le",
        mix,
    )
    if mix.stat().st_size > minutes * 60 * 176400 + 4096:
        raise ToolError(f"Trim this recording to {minutes} minutes first.")
    tracks = {"mix": mix}
    notes = []
    if flag(p, "separate", True) and ctx.tools.get("demucs"):
        paths = [ctx.temp(".wav") for _ in STEMS]
        try:
            await compute(ctx, "separate", mix, paths)
            if all(x.is_file() for x in paths):
                tracks = dict(zip(STEMS, paths))
        except ToolError:
            pass
    if "mix" in tracks:
        notes.append(
            "Using original mix. For best results supply an isolated guitar or enable Demucs."
        )
    result = ctx.temp(".json")
    await compute(ctx, "transcribe", tracks.get("guitar", mix), [result])
    data = json.loads(result.read_text("utf8"))
    bpm = bpm or data["bpm"]
    ctx.progress(70, "Choosing fingerings")
    tab = await ctx.thread(solve, data["events"], bpm, tuning, capo)
    lines = bars(tab, tuning)
    header = f"{bpm} BPM · 4/4 · {tuning} · Capo {capo} · {data['method']}"
    if not tab:
        notes.append("No playable notes detected.")
    text = header + "\n\n" + "\n\n".join(lines)
    ctx.output("guitar.txt").write_text(text, encoding="utf8")
    ctx.output("guitar.musicxml").write_bytes(musicxml(tab, bpm, tuning, capo))
    for name, wav in tracks.items():
        await ff(
            ctx, wav, "-c:a", "libmp3lame", "-b:a", "192k", ctx.output(name + ".mp3")
        )
    ctx.data["studio"] = {
        "tracks": list(tracks),
        "bars": lines,
        "bpm": bpm,
        "header": header,
    }
    if flag(p, "polish"):
        try:
            advice = await AIClient(ctx.settings).chat(
                "Estimate sections with bar ranges, chord progressions, amp, drive, EQ and delay settings. Distinguish guesses.",
                text[:15000],
            )
            ctx.output("suggestions.txt").write_text(advice, encoding="utf8")
            notes.append(advice)
        except ToolError:
            notes.append("AI suggestions unavailable. Tab and audio are ready.")
    ctx.data["text"] = "\n".join([header, *notes])


TOOLS = [
    Tool(
        "guitar",
        "Guitar & Stem Studio",
        "Music",
        "Generate estimated tabs, stems and a practice session.",
        studio,
        accept=(".mp3", ".mp4", ".wav"),
        min_files=0,
        requires=("ffmpeg",),
        fields=[
            field("url", "Or enter a public URL"),
            select(
                "tuning",
                "Tuning",
                "standard",
                standard="Standard EADGBE",
                drop_d="Drop D",
                half_down="Half-step down",
            ),
            field("capo", "Capo", "number", 0, min=0, max=7),
            field("tempo", "BPM (0 for auto)", "number", 0),
            field("separate", "Separate six stems where available", "checkbox", True),
            field("polish", "Ask configured AI for suggestions", "checkbox", False),
        ],
    )
]
