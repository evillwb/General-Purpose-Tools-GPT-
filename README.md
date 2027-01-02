# GPT // General Purpose Tools

One private toolbox for a Windows laptop and Android Chrome. The Pi is an independent installation. The Windows setup has 48 registered server tools, a workflow builder, a shared shelf, five offline phone tools and local screen recording on supported desktops. The interface uses only local assets.

## New in 5.2.31

Downloads now recognize more shared links from Facebook, TikTok, Vimeo and X. The manga reader detects more chapter images and explains when MangaFire redirects to a series page. Chapters that require scripts are still unsupported.

## New in 5.2.30

Video downloads show the title and expected filename as soon as the source supplies them. The queue updates the filename after conversion.

## New in 5.2.29

- **Downloader** offers a video size target and up to four parallel fragments when available. The smart picker uses known or estimated sizes, accounts for separate audio and rejects oversized output. Strict quality settings still apply. A speed limit disables parallel fetching. Use **Check site** on Windows for extractor recognition or **Check links** on Android to inspect available qualities. Neither guarantees public access.
- **Available subtitles** can be embedded in Android MP4s or saved as SRT files beside full videos on Windows. Enable them in Android Downloads under **Smart size, captions and engine**, or in Windows downloader **Options**.
- **Engine updates** are off by default. Enabling this option lets the Windows and Android download workers check PyPI daily on use and load a newer stable yt-dlp wheel after HTTPS origin, package layout and SHA-256 checks. This trusts PyPI and its package maintainers separately from Hub. Disable the option for new jobs to use the bundled version.
- **Manga & books** accepts CBZ, single-volume CBR, PDF and EPUB. Imported documents are local page copies. EPUB formatting is simplified and text does not reflow. Keep the originals. Use unencrypted files up to 128 MiB for converted books, 512 MiB for CBZ, and up to 500 pages. Names like “River Vol 2 Ch 3” populate the series filter. Select vertical, two-page or right-to-left reading in the toolbar.
- **Translate** lets you mark a speech bubble, recognize Japanese, simplified Chinese or English offline, then review the text. Translation uses the browser translator where supported or asks before sending the selected text to MyMemory. Public translations may be retained. Never submit private text.
- **Local subtitles** uses bundled Whisper Tiny to transcribe a library video or translate speech into English. Open Video controls, choose the spoken language and select Generate subtitles. Keep the panel open, then use Save SRT. This local player path supports browser-decodable videos up to 30 minutes and 512 MiB. Short clips work best on phones. Review automatically generated captions for errors.

## New in 5.2.28

- Universal Downloader recognizes additional shared links, including Bilibili, Douyin (抖音), TikTok, X and Instagram. Paste a single copied message with one HTTPS URL, or use one URL per line for batches. YouTube, Facebook, Pornhub and xHamster use the bundled extractors. MissAV support is limited to public video sources exposed by the page. Login, verification, protected streams and regional restrictions can still prevent access. Only save authorized media.
- **Run next** moves a waiting download ahead of other waiting work. The active transfer continues. Temporary connection failures can retry automatically. Interrupted desktop batches keep completed links for the usual job retention period. Resume restarts the unfinished video link. Android direct file downloads can continue from a partial file if the server supports ranges and the file validator still matches.
- Open **Manga library** in the offline library or Android Downloads. Import CBZ files, favorite chapters, swipe or use arrow keys, save bookmarks and resume on the same device. Android can save a chapter to **Offline library** and the desktop offers **Save to Manga** on completed CBZ downloads. Keep separate copies of important files. The shelf uses local browser storage and is separate from Hub backups.
- **Chapter alerts** checks static public HTTPS series pages with numbered chapter links every six hours while the library app is open. The badge lets you review the latest chapter before starting a download.

## Reader update 5.2.27

Android and Windows now use the public v2 gallery page list for nhentai links. If the metadata endpoint is unavailable, Hub can read the same data embedded in the public gallery page. Protected galleries still require access on the site.

## Host update 5.2.26

- In **Settings → Encrypted Backup & Restore** on the host, choose a passphrase of at least eight characters. Keep it safe. A .gpthub file contains a portable snapshot of credentials, preferences, presets, Quick Drop, history, watched lists, indexed documents, stamps and synced lyrics. The snapshot limit is 128 MiB before compression. Temporary jobs, downloaded files, browser storage, cookies and ML models remain separate. Restore only trusted backups. Restore replaces these tables together and leaves a pre-restore database in the data folder.
- The Windows app can hide in the system tray when closed. **Quit** exits the app. Starting at sign-in is optional and applies to the current EXE path. Disable it before moving the EXE.
- Open **Sign PDF** to save signatures, PNGs and text or date stamps. **Clip article** exports public articles as Markdown, HTML, EPUB or PDF and can index the text in Study.
- **Universal Downloader → Watched Manga** checks public HTTPS series pages with static, numbered chapter links on the same host. Set a starting chapter to skip older chapters. Automatic mode checks about every six hours while Hub runs. Each check queues up to ten unseen chapters for the CBZ worker. Save finished files before job expiry. Readers that need JavaScript or authentication may not work.
- **LAN share** creates a temporary HTTP link for one file on a private IPv4 interface. Use trusted networks only. Anyone with the link and optional PIN can download up to the chosen limit. Five bad PINs revoke the link. Active shares keep a copy in memory until revoked, used, expired or the app quits. Each file can be up to 64 MiB, or 16 MiB in light mode. Hub itself stays on its existing listener.

## Published downloads for Android 5.2.31 and Windows 5.2.31

[Download Windows x64 5.2.31 (341 MB ZIP)](https://codeload.github.com/evillwb/General-Purpose-Tools-GPT-/zip/refs/heads/windows-5.2.31)

Choose **Extract All**, open the folder and double-click **Create GPT Hub.cmd**. Windows PowerShell joins the eight parts locally and verifies the EXE checksum. After verification, open **GPT-Hub-5.2.31.exe**. The desktop app requires Microsoft Edge WebView2 Runtime.

Run the updated Hub on your laptop or Pi to use the shared features. Installing the Android APK alone updates phone features and the paired dashboard. The signed Android APK is available on GitHub. [Download GPT Hub 5.2.31 for Android](ANDROID.md).
### New in 5.2.25

Android now uses its native HTTPS client for public Pornhub pages and routes xHamster, Vimeo and other supported video sites to the bundled extractor. Windows preserves regional page links. Sites can still refuse access.

Open **Universal Downloader → Manga downloader · CBZ** for permitted public chapter images. Choose **Review chapters** and a folder on Android or **Choose CBZ format** on Windows. Script-only and protected readers are unsupported.

### New in 5.2.24

This release includes the unpublished 5.2.23 improvements.

- **Video controls** adds speed, ten-second jumps, section looping, bookmarks, local SRT/WebVTT subtitles and picture-in-picture where the browser supports it.
- **Media editor** on Android lets you repeat the preview, rotate clips or export at half or double speed. On Windows, open **Trim media** and choose a video edit.
- **Playlists** can be grouped by folder. Profile backups include bookmarks, playback positions, shortcut preferences and pending Spotify matches. Restore media before importing the profile.
- **Android Library** matches a public Spotify playlist preview or an offline Exportify CSV to local music. Use CSV for complete playlists. Smart playlists, shared album artwork and word-timed lyrics work locally. Translation requires a configured Hub AI.
- **Downloader** offers speed limits, scheduling and quality fallback on supported capped presets. Keep Windows Hub running. Android can delay scheduled jobs under battery restrictions.

### New in 5.2.21

- **Downloads** on Windows can pause a job, keep completed items and restart unfinished links with Resume. Previously downloaded links start unchecked in batch review. Android has a notification pause action and prefers AVC video at the selected resolution. Strict 1080p still requires an available source. Account and verification requirements still apply.
- **Appearance** in Settings offers Dark, Light and AMOLED black. On Android you can customize the bottom bar and default tool filter. Search includes local media and playlists.
- **Player** → **Sound** offers preloading, crossfade and a five-band equalizer. Listening statistics stay on this device. On Android keep the app running to use playback controls while locked.
- **Library** → **Storage** lets you check for duplicate media, restore deleted copies and save a media ZIP and profile. Restore the ZIP first, then the profile. Use multiple smaller selections for libraries over the ZIP limit. The profile excludes secrets and server settings.
- **Files & PDF** on Android can compare selected files by SHA-256 and compress PDF pages at three quality levels. OCR runs locally in English, Malay and Simplified Chinese. Keep TXT for Chinese text because the PDF text layer supports Latin characters.
- **Windows updates** in Settings checks this repository, downloads missing parts and verifies the assembled portable EXE. Close the old app and open the verified file from your Downloads folder. The Android updater now reads back the saved APK to verify the copy.

- **Offline Player** adds a queue, sleep timer and synced lyrics. Import LRC or SRT files locally and transfer lyrics with playlist ZIPs. Use the Hub for Whisper generation or LRCLIB lookup.
- **Import Playlist** previews Spotify URLs or Exportify CSV files and matches your library. Supply permitted audio for missing songs on the laptop. On Android, pair with the Hub and add files to your library before matching.


- **Android sharing** routes text links to Downloader and images or PDFs to offline Scan. Choose a language and tap Read text. Under Transfers, save the Home LAN address and the HTTPS Tailscale Serve address, for example `https://host.tailnet.ts.net:8770`. Use the PIN only on a trusted home network. The app probes LAN when pairing and falls back to Serve if unreachable. Leave the PIN empty for Serve only. Follow the [private server setup](systemd/README.md) and configure the allowed login first.
- **Quick Drop** saves text, links and attachments up to 8 MiB. The bar saves for 24 hours. Open Inbox to change expiry or remove items. Authorized clients of this Hub share the inbox, workflow presets, watched playlists and document index. Favorite tools stay on each device.
- **Ask Your Docs** indexes PDF text, TXT, Markdown and DOCX on this Hub. Run OCR first on scans. Select documents and ask a question to send the question and matching excerpts to the configured AI. Expand a citation to read the source. Remove indexed documents when finished. Install additional Tesseract language data on the host and restart to update language choices.
- **Compress PDF** offers strict 2 or 5 MB portal limits. Compress video targets 8 or 25 MB. Split or trim files when the limit cannot be met. Scan to PDF can straighten photos and run OCR in one job. Compare PDF lists changed text by page and highlights visual differences with PyMuPDF.
- **Captions and lyrics** uses the Whisper model and device in Settings. A second language sends caption text to your configured AI and adds bilingual SRT and ASS files. Burn-in needs video and FFmpeg with libass.
- **Universal Downloader** can watch a public YouTube playlist. Check for new items reviews up to 200 entries and filters successful downloads recorded by this version. Removing history also removes that deduplication record. A check only retrieves metadata.
- **Media → Transfers** lets the laptop publish playlist names and track hashes. Pair the phone, refresh downloads and import a published list. The library reuses matching local tracks and requests missing files while they remain available in download history. For files outside history use playlist ZIP transfer.

## Android and Windows features

Open **Settings → Get Android app** in Windows to scan the GitHub QR code. On Android, open **Settings → App updates** for signed updates. Daily GitHub checks are opt-in.

Tap the sliders in the Android header to choose a [compact toolbox, accent color and download defaults](media/ANDROID-5.2.md#settings). In a playlist, **Check qualities** previews available formats and estimates the selected file sizes. **Review checked** stops a slow check and lets you work with the results so far.

On Android, tap **Change format** on a failed or paused video to check available alternatives and restart it in the same folder or playlist. The change applies to that task only.

Android now shows when it is downloading video, downloading audio, combining tracks or saving the file. Transfer percentages apply to the current stream.

On Android, use **Check links** for a single public video to see source dimensions and estimated sizes before downloading. Both platforms now offer **1080p only** for landscape videos and vertical Shorts. See [quality options](media/ANDROID-5.2.md#download-a-file).

When importing a playlist ZIP, choose an existing playlist to append missing tracks. Inside a playlist, use **Select** to move tracks to another playlist or to the top or bottom of this one.

**Move a playlist with its files** between Android and Windows. Use **Save playlist ZIP**, copy the file and open **Playlists → Import playlist** on the other device. [Review and import selected tracks offline](media/ANDROID-5.2.md#move-a-playlist-between-devices).

Windows playlist review now lets you override the format per link. Retrying failed links keeps their choices. Android recognizes more shared links, marks previously queued video formats and retries temporary failures. See [download recovery](media/ANDROID-5.2.md#recovery-and-privacy).

Android now supports [password protection and permanent redaction for PDFs](media/ANDROID-5.2.md#protect-or-redact-a-pdf) and [encrypted ZIP creation and extraction](media/ANDROID-5.2.md#copy-and-archive-files) offline. Redaction turns all pages into images. ZIP filenames remain visible.

Android can now [make looping GIFs and WebP animations, normalize audio to WAV](media/ANDROID-5.2.md#edit-audio-and-video-offline) and [repair a PDF copy](media/ANDROID-5.2.md#more-pdf-tools) offline. Windows adds start time and frame rate controls for loops and range selection for loudness normalization.

The [offline library](media/ANDROID-5.2.md#library-and-playlists) adds favorites, search across playlists, selection across filters, file size and duration sorting, and ZIP export with a playable M3U8 index. Back up and restore playlists independently of media files. Android also adds queue filters and a common video format selector for reviewed batches.

Universal Downloader adds **Download** and **Options**, a 1080p MP4 default for video pages, playlist review in groups of ten and local playlist or folder export. The ARM64 APK bundles its own extractor and media runtime. Public video page support is experimental pending native device tests. See the [download guide](media/ANDROID-5.2.md#download-a-file).

## Android tools

[Scan & read](media/ANDROID-5.2.md#scan-and-read) turns printed English in photos and scanned PDFs into searchable PDF copies or editable text. [Receipts](media/ANDROID-5.2.md#receipts) lets you check suggested values before saving CSV. The photo editor adds drag-to-crop, mirroring, color adjustments and transparent PNG export for plain backgrounds. These features work offline.

The [offline document converter](media/ANDROID-5.2.md#document-converter) exports selectable PDF text to Word, Excel or Markdown and turns PDF pages into PowerPoint image slides. It can also reflow text from DOCX, XLSX, PPTX and saved HTML into a PDF. Use the paired versions when document layout matters.

The [Android toolbox](media/ANDROID-5.2.md#toolbox) adds search, pinned shortcuts and filters for offline and paired tools. Android has local versions of 39 registered tools plus a standalone internet downloader. Pairing opens all 48 laptop tools, Workflow and the clipboard shelf.

[Photo tools](media/ANDROID-5.2.md#photo-tools-and-qr-codes) resize, rotate, convert and compress images, create PDFs and generate QR codes. [PDF tools](media/ANDROID-5.2.md#more-pdf-tools) add cropping, watermarks, numbering, JPG export, image-only compression, visual comparison, form filling and handwritten marks. The file manager can also extract ZIPs.

[Files & PDF](media/ANDROID-5.2.md#organize-pdf-pages) merges, splits, reorders and rotates PDF pages on the phone. Select files or a folder to create ZIPs, save individual copies, or make numbered copies in a destination you choose.

The [offline media editor](media/ANDROID-5.2.md#edit-audio-and-video-offline) trims audio and video, extracts sound to M4A, and compresses or mutes MP4 output. Start with a selected phone file or a track in the offline library. Use Save As to keep a copy and share it from Android.

The [standalone Android downloader](media/ANDROID-5.2.md) checks and saves supported public HTTPS links directly on the phone. Review playlist entries in groups of ten, then save selected media to an offline playlist or chosen folder.

[Earlier release notes](CHANGELOG.md)

## Start here on this laptop

Open PowerShell in the project folder. Run .\Setup-Hub.ps1 -Media on first setup.

```powershell
Set-Location "<project directory>"
.\Start-Hub.ps1
```

Open [the laptop dashboard](http://127.0.0.1:8765). Stop with Ctrl+C. The equivalent command is `.venv\Scripts\python.exe app.py`. Use one server process. One heavy job can run alongside two fast utilities, or one fast utility with GPT_HUB_LIGHT=1. Settings shows installed programs and model packages. Restart after installing extras.

### Android Chrome

1. Sign in to Tailscale on both devices under the same personal account. Restrict port 8770 to your devices in the [tailnet access rules](https://tailscale.com/docs/features/tailscale-serve). Check for broad existing grants. Keep the backend bound to loopback and use private Serve. Never enable Funnel for this app.
2. Stop the local launcher and run `.\Start-Hub.ps1 -Phone`. It reads the laptop account, sets the allowed login for the app, and requests a private HTTPS listener on 8770. Use the printed HTTPS hostname in Chrome. Tailscale may prompt you to enable HTTPS. The launcher refuses to replace an existing 8770 listener.
3. Install the app from Chrome's menu. Wait until the first load completes. Reopen with airplane mode enabled to check the **On device** tools.
4. Ctrl+C stops the launcher. After a crash, check `tailscale serve status`. To remove this mapping use `tailscale serve --https=8770 off` before running a local server on 8765 again.

**Access model.** There is no app password. All authorized devices share settings, job outputs and the shelf. Serve supplies the Tailscale login header. This protection depends on loopback binding and trusted local programs. The app does not manage your tailnet access policy. Do not expose the port directly.

## What runs where

- **On device** works after installation even when both servers are off. Resize a photo within a bounding box, convert JPG/PNG/WebP, strip metadata through re-encoding, rotate and crop multiple camera photos to PDF, or generate URL and WPA Wi-Fi QR codes. For scan margins, enter the percentage to remove from each edge before rotation. Files remain in the browser until you save or share them. Browser storage eviction can remove the shell, requiring another connected load.
- **Documents** includes all 31 original tools. Touch or drag on page previews to edit, sign, crop and redact. Workflow steps consume prior output files, with up to 12 steps. Saved workflows are shared through this Hub and cached locally. Download can be the first step without a file. Password fields are omitted. Avoid saving confidential parameter values.
- **HTML to PDF** uses embedded assets for uploaded HTML. Select URL input when rendering a public website.
- **Anime Downloader** searches numbered episodes by series title, season and episode. Both numbers default to 1. **Find & download** starts a single exact title match. **Search only** lets you review releases. Choose the original series title without the season or episode suffix. Results use YouTube listing metadata from Muse Asia, Ani-One Asia, Gundam Channel Intl, Anime! on TMS, VIZ Media, Muse Malaysia and Muse India. Channel IDs are checked again at download. Search sends the title and selected filters to YouTube. Only download material you have permission to save. An official upload does not by itself grant download rights. No subscription, region, or DRM bypass is included. Searches may miss episodes with different numbering or title formats. Sub and dub filters use title labels, so they do not guarantee embedded subtitles. Downloads appear in History.
- **Downloader** accepts up to 200 public, non-DRM links, one per line. Use a direct post or video page. Best MP4, 4K, 1080p and 720p produce H.264 with AAC audio for Windows. Each MP4 is checked for a decodable audio signal, with one retry for missing or silent audio. For intentionally silent media, choose Original quality to keep the source codecs. On Windows the batch limit defaults to 8192 MB (8 GiB). Set Download limit per batch to any whole number from 1 to 32768 MB. Other hosts retain a 500 MB maximum. The limit covers source downloads and finished output, including conversion. Leave extra disk space for temporary files. Stream size estimates are for progress only. NVIDIA video conversion is optional and falls back to CPU. The Windows package includes Deno and yt-dlp EJS for sites that use JavaScript. Use material you have permission to download. Clip positions use seconds. Set both to zero for the whole file. Albums use gallery-dl. Other presets use yt-dlp and FFmpeg. Public address validation and a filtering proxy reduce access to private destinations. These controls are not a network sandbox. Restrict outbound traffic at the OS level for untrusted sources. Sites may require additional tools or reject downloads. Optional Netscape cookies are saved locally, used only when selected, and removable in Settings.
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

Use absolute paths for overrides. Windows DPAPI encrypts AI keys, Spotify credentials and Google service account JSON for the current Windows user. On other systems those credentials are stored locally in plaintext. Windows also encrypts newly uploaded cookies with DPAPI. Re-upload older cookies to encrypt them. Other platforms store cookies in plaintext. Clipboard data remains unencrypted. Protect the account and storage. Exclude data, tmp and environments from transfers. Settings returns secret indicators only. Changing AI endpoints removes the old key. Local AI needs a running OpenAI-compatible service and a model. Selecting an external provider sends requested content to it. Google Sheets requires the optional packages and a service account with access to the destination. The service worker caches only the interface and local libraries.

Job files expire about 30 minutes after completion. SQLite retains recent job metadata. Restart marks unfinished jobs interrupted. Failed or interrupted downloader jobs retain links and options for retry until job expiry. Avoid entering confidential links. Cleanup runs while the hub is active. The shelf survives restarts until expiry. PDFs signed here contain an image, not a certificate signature. Check important redactions and validate archival conformance separately.

## Verification and maintenance

See [Windows verification](VERIFICATION.md) and [Pi setup](systemd/README.md). A new router exports TOOLS or router or both. Keep the original 31 tool IDs intact. Add matching UI badges and tests. Update the named cache in static/sw.js on every frontend release. The browser test checks the catalog count and assumes Google Chrome is installed.

Local browser dependencies are pdf-lib 1.17.1 and qrcode-generator 1.4.4. Their notices are included with the static assets.

## Download history

The Hub keeps a local SQLite history of completed downloader files, including filenames, sizes and completion dates. History stores a hash of the source identifier. Retry links are stored separately with recent jobs. The list is shared by devices connected to that Hub. Temporary results expire after 30 minutes. Use History to delete a single item, a calendar day in server time, or the entire list. Deletion also removes the corresponding temporary output if available. Copies saved to another folder or device are unaffected. Earlier versions did not save a history.
