import json, os, wave, importlib.util
from pathlib import Path
import numpy as np

STEMS = ("guitar", "bass", "drums", "vocals", "piano", "other")


def separate(source, *targets):
    import torch, soundfile as sf
    from demucs.pretrained import get_model
    from demucs.apply import apply_model

    torch.set_num_threads(2)
    model = get_model("htdemucs_6s").eval()
    data, rate = sf.read(source, dtype="float32", always_2d=True)
    x = torch.from_numpy(data.T.copy())
    ref = x.mean(0)
    scale = ref.std().clamp_min(1e-7)
    device = (
        "cuda"
        if torch.cuda.is_available() and os.getenv("GPT_HUB_CPU") != "1"
        else "cpu"
    )

    def infer(device):
        with torch.inference_mode():
            return (
                apply_model(
                    model,
                    ((x - ref.mean()) / scale)[None],
                    device=device,
                    shifts=0,
                    split=True,
                    segment=5,
                    overlap=0.25,
                    num_workers=0,
                )[0].cpu()
                * scale
                + ref.mean()
            )

    try:
        tracks = infer(device)
    except RuntimeError:
        if device == "cpu":
            raise
        model.cpu()
        torch.cuda.empty_cache()
        tracks = infer("cpu")
    gain = max(1.0, float(tracks.abs().max()) * 1.01)
    for name, dest in zip(STEMS, targets):
        sf.write(
            dest,
            (tracks[model.sources.index(name)] / gain).numpy().T,
            rate,
            subtype="PCM_16",
        )


def onnx_notes(x):
    import onnxruntime as ort

    spec = importlib.util.find_spec("basic_pitch")
    if not spec:
        raise ImportError()
    path = Path(spec.origin).parent / "saved_models/icassp_2022/nmp.onnx"
    session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    hop = 142 * 256
    signal = np.pad(x, (15 * 256, 43844))
    frames = []
    for start in range(0, len(x), hop):
        a, b = session.run(
            ["StatefulPartitionedCall:1", "StatefulPartitionedCall:2"],
            {"serving_default_input_2:0": signal[start : start + 43844][None, :, None]},
        )
        frames.append((a[0, 15:-15], b[0, 15:-15]))
    scores, onsets = map(np.concatenate, zip(*frames))
    events = []
    last = np.full(88, -20)
    for frame in range(len(scores) - 3):
        if frame * 256 >= len(x):
            break
        active = np.minimum(scores[frame], scores[frame + 2]) > 0.28
        hits = (
            active
            & (
                (onsets[frame] > 0.45)
                | ((scores[frame - 1] if frame else np.zeros(88)) < 0.28)
            )
            & (frame - last >= 6)
        )
        for i in np.flatnonzero(hits):
            if 38 <= i + 21 <= 95:
                events.append((frame * 256 / 22050, int(i + 21)))
                last[i] = frame
    return events


def fallback(x):
    events = []
    last = None
    for start in range(0, len(x) - 2048, 1024):
        sample = x[start : start + 2048]
        if np.max(abs(sample)) < 0.01:
            last = None
            continue
        fft = abs(np.fft.rfft(sample * np.hanning(2048), 8192))
        hz = (np.argmax(fft[26:510]) + 26) * 22050 / 8192
        pitch = round(69 + 12 * np.log2(hz / 440))
        if pitch != last:
            events.append((start / 22050, int(pitch)))
        last = pitch
    return events


def transcribe(source, target):
    with wave.open(str(source)) as reader:
        x = (
            np.frombuffer(reader.readframes(reader.getnframes()), dtype="<i2")
            .reshape(-1, 2)
            .astype("float32")
            .mean(axis=1)[::2]
            / 32768
        )
    bpm = 120
    try:
        import librosa

        estimate, _ = librosa.beat.beat_track(y=x, sr=22050)
        bpm = int(np.clip(round(float(np.asarray(estimate).item()) or 120), 30, 260))
    except (ImportError, ValueError, RuntimeError):
        pass
    try:
        events = onnx_notes(x)
    except (ImportError, OSError, RuntimeError):
        events = []
    method = "Basic Pitch ONNX"
    if not events:
        events = fallback(x)
        method = "Monophonic spectrum estimate"
    target.write_text(
        json.dumps(dict(events=events, bpm=bpm, method=method)), encoding="utf8"
    )
