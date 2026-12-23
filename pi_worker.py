"Local, serial inference worker, reached only through a private Unix socket."

import asyncio, json, os, re, signal
from pathlib import Path
from core.compute import interpreter, SCRIPT
from core.settings import default_scratch_dir

COUNTS = {"transcribe": 1, "whisper": 2, "background": 1, "separate": 6}


def validate(payload, root, allowed):
    kind, job, *names = payload
    if kind not in allowed or kind not in COUNTS or len(names) != COUNTS[kind] + 1:
        raise ValueError()
    if not re.fullmatch("[a-f0-9]{32}", job):
        raise ValueError()
    folder = root.resolve() / job
    if not folder.is_dir() or folder.is_symlink():
        raise ValueError()
    paths = []
    for name in names:
        if not re.fullmatch(r"[a-f0-9]{32}\.[a-z0-9]{1,8}", name):
            raise ValueError()
        path = folder / name
        if path.is_symlink() or path in paths or (paths and path.exists()):
            raise ValueError()
        paths.append(path)
    if not paths[0].is_file():
        raise ValueError()
    return kind, paths


async def main():
    slot = asyncio.Semaphore(1)
    socket = Path(os.environ["GPT_HUB_WORKER"])
    allowed = set(os.environ.get("GPT_HUB_TASKS", "transcribe").split(","))

    async def dispatch(reader, writer):
        status = b"error\n"
        try:
            payload = json.loads(await asyncio.wait_for(reader.readline(), 5))
            kind, paths = validate(payload, default_scratch_dir(), allowed)
            async with slot:
                child = await asyncio.create_subprocess_exec(
                    interpreter(),
                    SCRIPT,
                    kind,
                    *paths,
                    start_new_session=True,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                ended = asyncio.create_task(child.wait())
                disconnected = asyncio.create_task(reader.read(1))
                try:
                    await asyncio.wait(
                        [ended, disconnected],
                        return_when=asyncio.FIRST_COMPLETED,
                        timeout=7150,
                    )
                    if ended.done() and child.returncode == 0:
                        status = b"ok\n"
                finally:
                    disconnected.cancel()
                    if child.returncode is None:
                        try:
                            os.killpg(child.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                    await asyncio.gather(ended, disconnected, return_exceptions=True)
        except (ValueError, OSError, TypeError):
            pass
        finally:
            if not writer.is_closing():
                writer.write(status)
            writer.close()

    os.umask(0o077)
    if socket.is_socket():
        socket.unlink()
    async with await asyncio.start_unix_server(dispatch, path=socket) as server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
