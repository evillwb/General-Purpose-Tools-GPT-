# Verification record

The working copy was verified on Windows. Baseline commit 9d77ebb preserves the supplied files. See the local Git history for each checkpoint. No live Pi installation was performed.

## Tested on Windows

- Python 3.12 with warnings treated as errors. 74 tests passed. The 3 optional integration tests for LibreOffice, Ghostscript and Tesseract were skipped because these programs were absent.
- Chrome automation at widths of 1280 and 390 pixels. Verified 52 tiles, the eight downloader presets, offline reload, image and PDF downloads, two-page camera-style input, QR decoding, server reconnect and exchange of clipboard text and a photo between two independent browser sessions.
- A repeat run exposed an idle proxy connection during HTML conversion. Uploaded HTML now uses only embedded assets. Filtering proxies close outstanding connections at job end.
- FFmpeg and FFprobe processed synthetic audio/video, including both animation formats, size check, metadata removal, trim and normalization. ZIP traversal rejection, encrypted 7z round trip and receipt review using simulated OCR and AI passed.
- CUDA was available on the RTX 4060. The browser check requested six stems from a synthetic 220 Hz recording and received all six plus Basic Pitch ONNX results. It checked playback, relative timing, looping, pitch-preserving speed and guitar mute. This is a functional test. Transcription quality on complete songs remains unmeasured.
- Separate ML smoke checks completed for rembg on a generated image and Whisper on a silent sample. The model cache and environments stay local and are excluded from Git.

## Still hardware or service dependent

- Android coverage uses Chrome touch emulation. A physical phone, camera hardware, native sharing and Tailscale HTTPS installation were not exercised. The launcher leaves private sharing opt-in. The app is stopped after verification.
- Downloader network behavior was tested with mocked public downloads and real local validation. Live sites, real cookies, Google Sheets, remote AI, RAR files and physical Pi limits were not tested. No documents or credentials were sent to those services.
- The Pi units and memory settings were checked structurally on Windows. Validate the units with systemd on the target before enabling them. On-device QR runs locally even while connected. Audio and advanced document tools need a server.
- Windows ML uses a separate Python 3.11 environment. A first run can take longer because models download or compile. The required AI endpoint and additional Office and OCR applications remain optional.

## Reproduce

Run the following from the project folder. Remove the REQUIRE_STEMS setting if verifying a setup without Demucs.

```powershell
.venv\Scripts\python.exe -m pytest -v -W error
.venv\Scripts\ruff.exe check --select F,E9 .
$env:REQUIRE_STEMS = '1'
.venv\Scripts\python.exe tests/browser_check.py
```
