import importlib.util
import json
import os
import wave
from pathlib import Path

import numpy as np

STEMS = ("guitar", "bass", "drums", "vocals", "piano", "other")


def separate(source, *targets, shifts=0):
    if shifts not in (0, 1):
        raise ValueError("Invalid shifts")
    import soundfile as sf
    import torch
    from demucs.apply import apply_model
    from demucs.pretrained import get_model

    torch.set_num_threads(2)
    model = get_model("htdemucs_6s").eval()
    data, rate = sf.read(source, dtype="float32", always_2d=True)
    x = torch.from_numpy(data.T.copy())
    if x.shape[0] == 1:
        x = x.repeat(2, 1)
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
                    shifts=shifts,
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

    providers = ["CPUExecutionProvider"]
    if (
        os.getenv("GPT_HUB_CPU") != "1"
        and "CUDAExecutionProvider" in ort.get_available_providers()
    ):
        providers.insert(0, "CUDAExecutionProvider")
        try:
            return _notes(x, ort, providers)
        except Exception as exc:
            import logging

            logging.warning(
                "CUDA inference failed (%s), retrying CPU", type(exc).__name__
            )
    return _notes(x, ort, ["CPUExecutionProvider"])


def _notes(x, ort, providers):

    spec = importlib.util.find_spec("basic_pitch")
    if not spec:
        raise ImportError("basic_pitch is not installed")
    path = Path(spec.origin).parent / "saved_models/icassp_2022/nmp.onnx"
    session = ort.InferenceSession(str(path), providers=providers)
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
    running = {}
    last = np.full(88, -20)
    for frame in range(len(scores) - 3):
        if frame * 256 >= len(x):
            break
        for key in list(running):
            if scores[frame, key] < 0.2:
                events[running.pop(key)][2] = frame * 256 / 22050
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
                if i in running:
                    events[running[i]][2] = frame * 256 / 22050
                running[i] = len(events)
                events.append([frame * 256 / 22050, int(i + 21), len(x) / 22050])
                last[i] = frame
    return events


def fallback(x):
    import librosa

    freq, voiced, _ = librosa.pyin(x, sr=22050, fmin=70, fmax=2000, hop_length=512)
    return group(np.where(voiced, freq, np.nan), len(x))


def group(freq, n):
    events = []
    last = None
    for i, hz in enumerate(freq):
        if i * 512 >= n:
            break
        pitch = (
            round(69 + 12 * np.log2(hz / 440)) if np.isfinite(hz) and hz > 0 else None
        )
        if pitch is not None:
            if pitch != last:
                events.append([i * 512 / 22050, int(pitch), 0])
            events[-1][2] = min(n, (i + 1) * 512) / 22050
        last = pitch
    return events


def lightweight(x):
    # Normalized autocorrelation peak for numpy-only installations.
    def pitch(a):
        if np.max(abs(a)) < 0.01:
            return np.nan
        r = np.correlate(a, a, "full")[len(a) - 1 :][:317]
        peaks = (
            np.flatnonzero(
                (r[1:-1] > r[:-2]) & (r[1:-1] >= r[2:]) & (r[1:-1] > 0.5 * r[0])
            )
            + 1
        )
        peaks = peaks[peaks >= 11]
        return 22050 / peaks[0] if peaks.size else np.nan

    return group([pitch(x[i : i + 2048]) for i in range(0, len(x) - 1024, 512)], len(x))


def resample(x):
    try:
        from scipy.signal import resample_poly
    except ImportError:
        t = np.arange(-48, 49)
        h = np.sinc(0.45 * t) * np.hamming(len(t))
        return np.convolve(np.pad(x, 48), h / h.sum(), "valid")[::2].astype("float32")
    return resample_poly(x, 1, 2).astype("float32")


def transcribe(source, target):
    with wave.open(str(source)) as reader:
        if reader.getframerate() != 44100 or reader.getsampwidth() != 2:
            raise ValueError("Expected 44.1 kHz PCM16")
        x = resample(
            np.frombuffer(reader.readframes(reader.getnframes()), dtype="<i2")
            .reshape(-1, reader.getnchannels())
            .astype("float32")
            .mean(axis=1)
            / 32768
        )
    from core.diagnostics import clean

    warnings = []
    bpm = 120
    try:
        import librosa

        estimate, _ = librosa.beat.beat_track(y=x, sr=22050)
        bpm = int(np.clip(round(float(np.asarray(estimate).item()) or 120), 30, 260))
    except (ImportError, OSError, ValueError, RuntimeError, AttributeError) as exc:
        warnings.append("Tempo defaulted: " + type(exc).__name__)
    events = []
    method = "Basic Pitch ONNX"
    try:
        events = onnx_notes(x)
        if not events:
            warnings.append("Basic Pitch found no notes")
    except Exception as exc:
        warnings.append(
            "Basic Pitch unavailable: "
            + type(exc).__name__
            + " "
            + clean(str(exc))[:120]
        )
    if not events:
        method = "librosa pYIN"
        try:
            events = fallback(x)
        except (ImportError, OSError, RuntimeError, ValueError, AttributeError) as exc:
            warnings.append("pYIN unavailable: " + type(exc).__name__)
            events = lightweight(x)
            method = "NumPy autocorrelation"
    target.write_text(
        json.dumps(
            dict(
                events=[e[:2] for e in events],
                offsets=[e[2] for e in events],
                bpm=bpm,
                method=method,
                engine=method,
                warning="; ".join(warnings),
            )
        ),
        encoding="utf8",
    )
