"Generate per-user settings without starting services."

import os, shutil
from pathlib import Path


def limits(mem):
    return (1536, 4) if mem >= 3400 else (768, 2) if mem >= 1700 else (384, 1)


def main():
    root = Path(__file__).resolve().parents[1]
    if root != Path.home() / "gpt-hub":
        raise SystemExit("Install under ~/gpt-hub for these user units.")
    memory = int(Path("/proc/meminfo").read_text().splitlines()[0].split()[1]) // 1024
    budget, minutes = limits(memory)
    cfg = Path.home() / ".config"
    target = cfg / "systemd/user"
    override = target / "pi-gpt-worker.service.d"
    override.mkdir(parents=True, exist_ok=True)
    for p in (root / "systemd").iterdir():
        if p.suffix in {".timer", ".service"}:
            shutil.copyfile(p, target / p.name)
    (override / "memory.conf").write_text(f"[Service]\nMemoryMax={budget}M\n")
    env = cfg / "gpt-hub.env"
    if not env.exists():
        os.umask(0o077)
        env.write_text(
            f"GPT_HUB_WORKER={os.environ['XDG_RUNTIME_DIR']}/gpt-hub.sock\nGPT_HUB_TASKS=transcribe\nGPT_HUB_TRACK_MINUTES={minutes}\nGPT_HUB_MAX_UPLOAD_MB=100\nGPT_HUB_IMAGE_PIXELS=12000000\nGPT_HUB_LIGHT=1\n"
        )
    print(
        f"Detected {memory} MiB. Worker budget {budget} MiB. Review {env} before starting."
    )


if __name__ == "__main__":
    main()
