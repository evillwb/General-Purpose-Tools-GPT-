import asyncio
import json
import os
import sys
from pathlib import Path

from .queue import ToolError

SCRIPT = Path(__file__).resolve().parents[1] / "ml_task.py"


def interpreter():
    local = (
        Path(sys.executable).parent.parent
        / "ml"
        / Path(sys.executable).parent.name
        / Path(sys.executable).name
    )
    return os.getenv(
        "GPT_HUB_ML_PYTHON", str(local) if local.exists() else sys.executable
    )


def validate_options(kind, options):
    allowed = {
        "separate": {"shifts": (0, 1)},
        "whisper": {
            "model": ("tiny", "base", "small", "medium", "large-v3-turbo"),
            "device": ("auto", "cpu", "cuda"),
        },
    }.get(kind, {})
    if not isinstance(options, dict) or any(
        k not in allowed or v not in allowed[k] for k, v in options.items()
    ):
        raise ValueError("Invalid inference option")
    return options


async def compute(ctx, kind, source, targets, **options):
    validate_options(kind, options)
    ctx.progress(55 if kind == "transcribe" else 35, "Running " + kind)
    try:
        if socket := os.getenv("GPT_HUB_WORKER"):
            try:
                async with asyncio.timeout(7200):
                    reader, writer = await asyncio.open_unix_connection(socket)
                    try:
                        payload = [
                            kind,
                            ctx.job.id,
                            source.name,
                            *(p.name for p in targets),
                        ]
                        if options:
                            payload.append(options)
                        writer.write(json.dumps(payload).encode() + b"\n")
                        await writer.drain()
                        reply = await reader.readline()
                        if reply != b"ok\n":
                            from .diagnostics import clean

                            raise ToolError(
                                clean(reply.decode("utf8", "replace"))
                                or "Worker failed."
                            )
                        return
                    finally:
                        writer.close()
                        await writer.wait_closed()
            except TimeoutError as exc:
                raise ToolError("Local CPU worker timed out.") from exc
            except OSError as exc:
                raise ToolError("Local CPU worker unavailable.") from exc
        if kind == "transcribe" and os.getenv("GPT_HUB_LIGHT") == "1":
            from music_tasks import transcribe

            return await ctx.thread(transcribe, source, *targets)
        await ctx.run(
            [
                interpreter(),
                SCRIPT,
                kind,
                source,
                *targets,
                *([json.dumps(options)] if options else []),
            ],
            timeout=7200,
        )
    except ToolError as e:
        raise ToolError(f"{kind} failed: {e}") from e
