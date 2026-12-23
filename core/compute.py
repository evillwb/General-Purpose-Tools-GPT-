import os, sys, asyncio, json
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


async def compute(ctx, kind, source, targets):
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
                        writer.write(json.dumps(payload).encode() + b"\n")
                        await writer.drain()
                        if await reader.readline() != b"ok\n":
                            raise ToolError("Worker failed.")
                        return
                    finally:
                        writer.close()
                        await writer.wait_closed()
            except OSError as exc:
                raise ToolError("Local CPU worker unavailable.") from exc
        if kind == "transcribe" and os.getenv("GPT_HUB_LIGHT") == "1":
            from music_tasks import transcribe

            return await ctx.thread(transcribe, source, *targets)
        await ctx.run([interpreter(), SCRIPT, kind, source, *targets], timeout=7200)
    except ToolError as e:
        raise ToolError(
            f"{kind} failed. Check the ML environment, model cache and available memory."
        ) from e
