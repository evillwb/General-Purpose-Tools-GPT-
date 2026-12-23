# GPT // General Purpose Tools

One private toolbox for a Windows laptop and Android Chrome. The Pi is an independent installation. The Windows setup has 45 registered server tools, a workflow builder, a shared shelf and five offline tools. The interface uses only local assets.

## Start here on this laptop

Open PowerShell in the project folder. The local environments already exist.

```powershell
Set-Location "<project directory>"
.\Start-Hub.ps1
```

Open [the laptop dashboard](http://127.0.0.1:8765). Stop with Ctrl+C. The equivalent command is `.venv\Scripts\python.exe app.py`. Use one server process because the job queue and semaphore live in memory. Settings shows installed programs and model packages. Restart after installing extras.

### Android Chrome

1. Sign in to Tailscale on both devices under the same personal account. Restrict port 8770 to your devices in the [tailnet access rules](https://tailscale.com/docs/features/tailscale-serve). Check for broad existing grants. Keep the backend bound to loopback and use private Serve. Never enable Funnel for this app.
2. Stop the local launcher and run `.\Start-Hub.ps1 -Phone`. It reads the laptop account, sets the allowed login for the app, and requests a private HTTPS listener on 8770. Use the printed HTTPS hostname in Chrome. Tailscale may prompt you to enable HTTPS. The launcher refuses to replace an existing 8770 listener.
3. Install the app from Chrome's menu. Wait until the first load completes. Reopen with airplane mode enabled to check the **On device** tools.
4. Ctrl+C stops the launcher. After a crash, check `tailscale serve status`. To remove this mapping use `tailscale serve --https=8770 off` before running a local server on 8765 again.

**Access model.** There is no app password. All authorized devices share settings, job outputs and the shelf. Serve supplies the Tailscale login header. This protection depends on loopback binding and trusted local programs. The app does not manage your tailnet access policy. Do not expose the port directly.

## What runs where

- **On device** works after installation even when both servers are off. Resize a photo within a bounding box, convert JPG/PNG/WebP, strip metadata through re-encoding, rotate and crop multiple camera photos to PDF, or generate URL and WPA Wi-Fi QR codes. For scan margins, enter the percentage to remove from each edge before rotation. Files remain in the browser until you save or share them. Browser storage eviction can remove the shell, requiring another connected load.
- **Documents** includes all 31 original tools. Touch or drag on page previews to edit, sign, crop and redact. Workflow steps consume prior output files, with up to 12 steps. Saved workflows are specific to that browser and host. Password fields are omitted. Avoid saving confidential parameter values.
- **HTML to PDF** uses embedded assets for uploaded HTML. Select URL input when rendering a public website.
- **Downloader** takes a public, non-DRM HTTP(S) URL. Use material you have permission to download. Clip positions use seconds. Set both to zero for the whole file. Albums use gallery-dl. Other presets use yt-dlp and FFmpeg. Public address validation and a filtering proxy reduce access to private destinations. These controls are not a network sandbox. Restrict outbound traffic at the OS level for untrusted sources. Sites may require additional tools or reject downloads. Optional Netscape cookies are saved locally, used only when selected, and removable in Settings.
- **Media Lab** handles fast keyframe trim, H.264 size caps of 8 and 25 decimal MB, GIF/WebP, audio normalization, SRT/LRC transcription, photo batches, cutouts and metadata removal. The size tool checks the output and reports failure if the clip cannot fit. Scrubbing removes standard tags. Check visible text, embedded objects, comments, revision history and nonstandard metadata independently.
- **Shuttle** shares explicitly sent text and files across devices on the same server. It refreshes while open. The default lifetime is 30 minutes. Open a received file to save it. Archive extraction flattens names, rejects unsafe paths and limits expansion to 200 entries and the upload allowance. Encrypted 7z creation uses AES-256. RAR support requires 7-Zip and an unencrypted archive. Read receipt uses English OCR and the configured AI. Review the CSV locally before submitting it to Send reviewed CSV. Google export is optional.
- **Guitar & Stem Studio** accepts a recording or URL. It prepares 44.1 kHz stereo, tries Demucs six-stem separation, then transcribes guitar with Basic Pitch ONNX. Without separation it uses the mix. Without ONNX the lightweight fallback estimates a single pitch at a time. Tabs use a fixed 4/4 sixteenth-note grid with tempo override, three tunings and capo 0–7. Download TXT and MusicXML to edit. Durations, chords and fingerings are estimates. AI suggestions are optional. Open practice studio from a completed job for mixing, speed, looping and bar navigation. Save results before they expire.

## Recreate a Windows installation

Install Python via uv. The optional media bootstrap needs npm on Windows x64. The optional NVIDIA environment downloads several GB and requires a compatible driver.

```powershell
.\Setup-Hub.ps1 -Media -ML
.venv\Scripts\python.exe -m pytest -v -W error
.venv\Scripts\python.exe tests/browser_check.py
```

Omit both switches for the smaller development setup. For runtime only install `requirements.txt`. The development list adds tests, Chrome automation and linting. The extras list adds Sheets and downloaders. FFmpeg and FFprobe can alternatively be installed on PATH. For ML the script uses Python 3.11, a CUDA PyTorch build and a separate environment under `.venv/ml`. Basic Pitch supplies only the ONNX model. First use of some optional models requires downloading weights. There is no paid service requirement.

| Program | Features |
|---|---|
| LibreOffice | Office to PDF |
| Ghostscript | PDF/A and extra compression |
| Tesseract, OCRmyPDF | OCR and receipt reading |
| qpdf | Additional PDF repair |
| Chrome, Edge or Chromium | Browser HTML conversion |
| FFmpeg and FFprobe | Downloader, media and music |
| 7z or 7zz | RAR extraction |

## Configuration and privacy

| Environment variable | Default |
|---|---|
| GPT_HUB_HOST, GPT_HUB_PORT | 127.0.0.1 and 8765 |
| GPT_HUB_DATA, GPT_HUB_TMP | Project data and tmp folders |
| GPT_HUB_MAX_UPLOAD_MB | 500 |
| GPT_HUB_SHELF_MINUTES | 30 |
| GPT_HUB_AI_URL | http://127.0.0.1:11434/v1 |
| GPT_HUB_TAILSCALE_LOGIN | Set by the phone launcher |
| GPT_HUB_ML_PYTHON | Nested ML environment when present, otherwise server interpreter |
| GPT_HUB_MODELS | Project data/models |
| GPT_HUB_TRACK_MINUTES | 10 |
| GPT_HUB_WHISPER, GPT_HUB_WHISPER_DEVICE | tiny and cpu |

Use absolute paths for overrides. Credentials, uploaded cookies and clipboard data are local **unencrypted** data. Protect the account and storage. Exclude data, tmp and environments from transfers. Settings returns secret indicators only. Changing AI endpoints removes the old key. Local AI needs a running OpenAI-compatible service and a model. Selecting an external provider sends requested content to it. Google Sheets requires the optional packages and a service account with access to the destination. The service worker caches only the interface and local libraries.

Job files expire about 30 minutes after completion. Restarting loses in-memory jobs. Cleanup runs while the hub is active. The shelf survives restarts until expiry. PDFs signed here contain an image, not a certificate signature. Check important redactions and validate archival conformance separately.

## Verification and maintenance

See [Windows verification](VERIFICATION.md) and [Pi setup](systemd/README.md). A new router exports TOOLS or router or both. Keep the original 31 tool IDs intact. Add matching UI badges and tests. Update the named cache in static/sw.js on every frontend release. The browser test checks the catalog count and assumes Google Chrome is installed.

Local browser dependencies are pdf-lib 1.17.1 and qrcode-generator 1.4.4. Their notices are included with the static assets.
