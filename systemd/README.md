# Independent Pi 5 installation

This is a deployment package. No Pi has been changed. The target is Debian ARM64 with systemd user services. All commands run on the Pi. Copy only the Git-tracked source to ~/gpt-hub. Do not copy Windows environments, job files or credentials.

## Install

Use a 64-bit Python 3.12 interpreter. If the distribution uses another Python, install uv and use the following commands. The seeded environment supplies pip for the optional update timer.

```bash
cd ~/gpt-hub
sudo apt install ffmpeg tesseract-ocr tesseract-ocr-eng 7zip
uv venv --seed --python 3.12 .venv
.venv/bin/python -m pip install -r requirements-dev.txt -r requirements-extras.txt
.venv/bin/python -m pytest -v -W error
.venv/bin/python systemd/setup.py
```

Install LibreOffice, Ghostscript, qpdf, Chromium, OCRmyPDF and OCR languages as needed. If a wheel is unavailable for ARM64, verify the Python version and dependencies before enabling the service.

The setup command installs user units, reads physical RAM from /proc/meminfo and writes a worker limit. It creates ~/.config/gpt-hub.env only when missing. Set GPT_HUB_TAILSCALE_LOGIN to your Tailscale account login in this file before sharing. Configure absolute GPT_HUB_DATA, GPT_HUB_MODELS and GPT_HUB_TMP paths here if using an SSD. Both processes must see the same scratch directory.

| Detected RAM | Worker cap | Track limit |
|---|---|---|
| Under 1700 MiB | 384 MiB | 1 minute |
| 1700–3399 MiB | 768 MiB | 2 minutes |
| 3400 MiB or more | 1536 MiB | 4 minutes |

These are initial ceilings, not measured hardware guarantees. The web service has MemoryMax=1G, Nice=15 and CPUWeight=30. Allow headroom for the OS and any other services. Start with the default 100 MB upload limit and 12 megapixel image limit. The CPU worker accepts only allowlisted operations over a private Unix socket. A queued job holds its slot while the worker runs. The default worker supports lightweight transcription. Without an ML stack it estimates a melody from the mix and uses 120 BPM unless overridden.

## Start privately

```bash
systemd-analyze --user verify ~/.config/systemd/user/pi-gpt*.service ~/.config/systemd/user/yt-dlp-update.*
systemctl --user daemon-reload
systemctl --user enable --now pi-gpt.service
loginctl enable-linger "$USER"
curl -fsS http://127.0.0.1:8765/api/health
```

Verify your tailnet grants and the account setting. Inspect existing Serve mappings before assigning port 8770. Use the private HTTPS hostname printed by [Tailscale Serve](https://tailscale.com/docs/reference/tailscale-cli/serve).

```bash
tailscale serve status
tailscale serve --bg --https=8770 http://127.0.0.1:8765
```

Install the Pi address separately on Android. Confirm another account cannot open it. Check a small photo, PDF, phone transfer, and short WAV with the laptop off. For local AI, run a small compatible model separately only if memory permits and set its local endpoint in Settings.

## Optional inference

The Pi has no dependency on the laptop. Use a separate compatible ARM64 environment for optional models. Set GPT_HUB_ML_PYTHON to its absolute executable. Test the model on a short sample with the worker memory limit before enabling it. Keep GPT_HUB_TASKS=transcribe unless tested. Append comma-separated whisper, background or separate individually after verification. Demucs on a 4 GB or smaller Pi is experimental. Keep it disabled if the worker exceeds the limit, competes with other services or cannot load the model. Check CPU, peak memory, free disk and processing time before increasing duration.

```bash
systemctl --user restart pi-gpt-worker pi-gpt
systemctl --user show pi-gpt-worker -p MemoryCurrent -p MemoryPeak -p MemoryMax
journalctl --user -u pi-gpt -u pi-gpt-worker -n 80
```

## Updates and rollback

Keep a copy of the prior source, a pip freeze and a backup of the data folder with services stopped. Never publish these backups. To opt into weekly yt-dlp upgrades use `systemctl --user enable --now yt-dlp-update.timer`. Check the last run with `journalctl --user -u yt-dlp-update.service`.

To update, stop both services during idle time, replace the tracked source, install requirements, run tests and rerun setup.py. Reload systemd and start the hub. If health fails, stop the units, restore the previous source and virtual environment, rerun setup.py, reload and start again. To undo a downloader upgrade, disable the timer and reinstall the recorded yt-dlp version. If the worker socket is missing, check the user runtime directory and worker journal. If a model is killed, remove its task from the allowlist and restart both services.

To disconnect use `tailscale serve --https=8770 off`, then `systemctl --user disable --now pi-gpt yt-dlp-update.timer` and `systemctl --user stop pi-gpt-worker`.
