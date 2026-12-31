import os
import sys
from pathlib import Path

base = Path(
    os.getenv(
        "GPT_HUB_MODELS", str(Path(__file__).resolve().parent / "data" / "models")
    )
)
for key, folder in [
    ("TORCH_HOME", "torch"),
    ("HF_HOME", "huggingface"),
    ("U2NET_HOME", "rembg"),
    ("NUMBA_CACHE_DIR", "numba"),
]:
    os.environ.setdefault(key, str(base / folder))


def stamp(value, lrc=False):
    units = 100 if lrc else 1000
    total, fraction = divmod(round(value * units), units)
    minutes, seconds = divmod(total, 60)
    if lrc:
        return f"[{minutes:02}:{seconds:02}.{fraction:02}]"
    return f"{minutes // 60:02}:{minutes % 60:02}:{seconds:02},{fraction:03}"


def whisper(source, srt, lrc, model=None, device=None):
    import ctranslate2
    from faster_whisper import WhisperModel

    device = device or os.getenv("GPT_HUB_WHISPER_DEVICE", "auto")
    if os.getenv("GPT_HUB_CPU") == "1":
        device = "cpu"
    auto = device == "auto"
    if auto:
        device = "cuda" if ctranslate2.get_cuda_device_count() else "cpu"
    size = model or os.getenv("GPT_HUB_WHISPER", "tiny")
    try:
        model = WhisperModel(
            size,
            device=device,
            compute_type="default" if device == "cuda" else "int8",
            cpu_threads=2,
        )
    except (RuntimeError, OSError):
        if not auto or device != "cuda":
            raise
        model = WhisperModel(size, device="cpu", compute_type="int8", cpu_threads=2)
    segments, _ = model.transcribe(str(source), beam_size=3)
    with (
        srt.open("w", encoding="utf8") as sub,
        lrc.open("w", encoding="utf8") as lyrics,
    ):
        for i, seg in enumerate(segments, 1):
            sub.write(
                f"{i}\n{stamp(seg.start)} --> {stamp(seg.end)}\n{seg.text.strip()}\n\n"
            )
            lyrics.write(stamp(seg.start, True) + seg.text.strip() + "\n")


def background(source, target):
    from rembg import new_session, remove

    target.write_bytes(remove(source.read_bytes(), session=new_session("u2netp")))


if __name__ == "__main__":
    import json

    from music_tasks import separate, transcribe

    args = sys.argv[2:]
    options = json.loads(args.pop()) if args[-1].startswith("{") else {}
    {
        "separate": separate,
        "transcribe": transcribe,
        "background": background,
        "whisper": whisper,
    }[sys.argv[1]](*map(Path, args), **options)
