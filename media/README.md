# GPT Hub media and Android build

Android 5.2.18 adds a Settings panel, a compact toolbox and optional batch quality checks. Run `tests/network.py` to verify early review and selection token handling. The APK tests in `tests/dashboard.py` and `tests/downloader.py` check preference persistence, layout, batch selection, partial results and format availability using simulated Android bridges.

Android 5.2.17 lets you retry a stopped video with a different format while keeping the original destination and queue entry. The native bridge checks the source without exposing the stored URL to the page. Run `python3 tests/network.py` to check destination retention, duplicates and stale reviews. The APK tests cover the retry dialog and portrait resolution ranking.

Android 5.2.16 reports video and audio transfers, merging, conversion and saving separately in the download queue. The engine test checks progress events during a real local merge, and the phone UI test checks that processing clears the stream percentage and ETA.

Android 5.2.15 checks available video formats on request using the bundled extractor in metadata-only mode. Tests in `tests/engine.py` exercise the pinned selector API and merge synthetic portrait video and audio. The APK UI checks in `tests/downloader.py` simulate unavailable formats and verification requests. Real site availability and the native runtime require device testing.

Android and Windows 5.2.13 let you merge a Hub ZIP into an existing playlist and move multiple tracks together.

Android and Windows 5.2.12 add offline playlist ZIP import with selection, content checks and duplicate reuse. See [transfer instructions](ANDROID-5.2.md#move-a-playlist-between-devices).

Android 5.2.11 adds an optional GitHub update check and downloader recovery controls. Android 5.2.10 adds offline AES-256 PDF protection, multi-page image redaction and AES ZIP creation and extraction. Android 5.2.6 adds [offline English OCR](ANDROID-5.2.md#scan-and-read), receipt review, live photo edits and plain background removal. See the [Android guide](ANDROID-5.2.md) for file tools, editing and standalone downloads. The 5.2.9 preview adds animated GIF and WebP exports, audio normalization and PDF repair on Android, plus clip controls for Windows. Run `python3 tests/browser.py` to check favorites, selection, ZIP contents and offline playlist backup and restore. Run `python3 tests/downloader.py` for the APK UI, simulated chunked export and download filters.

For ARM64 Android, build.py verifies and embeds the Maven runtimes and PyPI wheels pinned in bundle_engine.py. The APK installs its executable launchers in the Android native library directory. The first video operation expands the supporting libraries into private storage. See [third-party notices](android/engine-NOTICE.txt) before distributing binaries. Run `python3 tests/engine.py` with host FFmpeg and FFprobe to test synthetic conversions with the APK wheels. This does not execute the Android native binaries.

See the [recovery guide](../RECOVERY.md) for installation and usage. The Android app remains in the 5.1.4 package namespace to preserve library data. Its paired tools view uses local dashboard assets, an isolated renderer without the media JavaScript interface and an in-memory pairing session. The host API is accessed over unencrypted private Wi-Fi.

The original native photo, PDF and QR module is in `android/legacy/classes.dex`. It is the exact compiled module from the supplied 5.1.1 APK, SHA-256 `a9742df90f3daa50038872bbf4f9c77c46bff3681a4b220f2d1e6a7307915950` for the original APK. It includes ZXing and is packaged as classes2.dex with the supplied Apache license. Original Java sources for this module were unavailable. It is registered as an internal activity. Android 9 and later load both DEX files natively.

## Build and verify

Run commands inside the media folder on Linux. Use Python 3.11+, Pillow, Node 22.13+ or 24.2+, npm and a JDK with java and keytool. Set `MEDIA_TOOLS` to a local directory containing the following components for the requested builds.

- Android SDK Platform 35 in `android-35/` and Android Build Tools 35.0.0 in `android-15/` (the folder name in the Linux archive).
- A Mono installation under `mono/usr` with `mono/etc` configuration. The build expects mono, mcs and the 4.5 runtime assemblies. Extract the NuGet Microsoft.NETFramework.ReferenceAssemblies.net462 package under `refs/` and save the Microsoft.Web.WebView2 1.0.3405.78 NuGet package as `web.zip`. The build checks its SHA-256 digest.

```sh
npm ci --ignore-scripts
python3 build.py hub
python3 build.py android
python3 build.py windows  # optional standalone Media executable
```

Builds are written to `.build/release/`. The Android build creates a personal keystore and password in `.build/` on first use. Keep these files private and secure. Future in-place APK updates need the same signing key. The source archive omits signing material. A local rebuild with a different key cannot update the supplied APK in place.

Run `python3 tests/browser.py` after a web build with Playwright, FFmpeg, ffprobe and Chromium installed. Set `CHROME` if Chromium is outside /usr/bin. This generates silent audio, artwork and a test pattern. The forced 503 tests interruption recovery. The Android bridge is simulated. Run `python3 tests/host.py` inside the original checkout with FastAPI, python-multipart and the Starlette test client dependencies to check the actual pairing and history routes. Neither test replaces live Windows and Android validation.

Run `python3 build.py hub` after editing web sources to refresh the checked-in static dashboard assets. The integrated Windows launcher is built through the main packaging scripts. The optional Media-only executable is for separate testing. Run `python3 tests/integrated.py` from an environment containing the root dependencies after building the Android package to test the Hub and the paired dashboard together.

The APK bundles the converter as a conversion worker and a separate PDF reader. The conversion worker imports the PDF.js text reader only for selectable-text exports. Office input uses bounded decompression with fflate and event parsing with saxes. HTML uses htmlparser2 without inserting markup into the app. PPTX exports use PptxGenJS and Android-rendered JPEGs. The build reads pinned versions from npm and packages third-party license notices.

The APK includes the Tesseract.js Core LSTM WebAssembly build and English trained data from the npm lockfile. A dedicated worker reads local asset URLs and processes one page at a time. OCR does not require an Android system language pack. Photo preview and export use the same pixel transformations.

## Toolbox checks

Run `python3 tests/dashboard.py` after the APK build with the root Hub dependencies, PyMuPDF, Pillow, python-docx, python-pptx, openpyxl, Playwright, Chromium and the DejaVu Sans font. The test checks `web/catalog.json` against the live registry, opens the packaged UI, disconnects the browser and exercises pins, filters, photo, QR and PDF exports. It opens output from the packaged conversion workers with independent readers, checks missing spreadsheet cells and literal formula text, and exercises page ranges and input limits. The scan tests use the packaged English OCR engine on generated receipt and document images, then check text extraction, PDF rendering mode and CSV cell values. Photo tests inspect output dimensions, color and transparency. The picker, native bridge and Android page renderer use synthetic fixtures. The integration test opens all 50 paired shortcuts on a running local Hub and checks each dialog title. It does not execute every server job.

For device testing, install over 5.2.11 without uninstalling. With network access disabled, recognize a photo and a scanned PDF, search the result in another app, save a reviewed receipt and try cropping and background removal on a camera photo. In airplane mode, convert a local text PDF to DOCX and a scanned PDF to PPTX. Open both saved files in an Office viewer and check page order and readability. Check library retention, Android Back, airplane-mode image selection, a rotated PDF with handwriting, ZIP extraction, Save As cancellation and sharing. Pair on trusted Wi-Fi and open a laptop shortcut before and after pairing.

## Editor checks

The Android build packages DeepMedia Transcoder, Egloo, Kotlin and AndroidX annotations with pinned SHA-256 digests and third-party notices. The editor uses Android MediaCodec and MediaMuxer on the device. No extra storage permissions or server components are required.

Run `python3 tests/editor.py` after building the APK. With a JDK, host FFmpeg and Pillow installed, this checks the Java edit plan, measures synthetic animation and audio exports and exercises the packaged UI in Chromium with synthetic media and a simulated Android bridge. For device verification, import a short landscape and portrait video, a silent video and an audio file. In airplane mode, trim each one, try compression and audio extraction where available, export a GIF and WebP loop, listen to a normalized WAV, cancel an export, save separate copies, reopen the copies, and check their orientation, duration, sound and readability. Test sharing from a locally saved copy.

## Document checks

The Files & PDF tab loads the existing bundled pdf-lib in a dedicated worker. The Android bridge limits file access to picker results, streams file copies and ZIP entries, and stages PDF output in private cache for Save As. No persistent storage grants are taken by this tab.

Run `python3 tests/documents.py` after building the APK with PyMuPDF, Chromium, Playwright and the JDK installed. The test exercises the packaged worker with generated inputs, independently reads its output with PyMuPDF, and tests Java ZIP handling and safe output names. The Android document picker and share actions use a simulated bridge. On a device, verify selection, saving, sharing, cancellation and denied folder access with local files.

The Android PDF worker loads qpdf 12.2.0 from the bundled WebAssembly package for protection. The native ZIP bridge uses zip4j 2.12.0. Run `python3 tests/secure_zip.py` after the Android build with pyzipper 0.4.0 installed to check AES-256 interoperability, wrong passwords, damaged data and unsafe paths. The document tests verify output with PyMuPDF, including password prompts, flattened redactions and rejection of changed pages.

On an ARM64 device in airplane mode, open a protected copy in a second PDF viewer, check masked areas on portrait and landscape pages, then create and extract an AES ZIP with a local folder. Test a canceled destination picker and an incorrect password. Confirm that the original documents remain unchanged.

### 5.2.23

- Choose a speed limit and optional start time up to 30 days away in download options. Keep the desktop Hub running. Android uses an inexact alarm. Reopen Hub after reboot, and resume manually if Android blocks a background start. Use **Start now** to bring a scheduled Android download forward. The Android extractor refreshes from the signed APK on upgrade. Automatic YouTube quality checks apply to capped video presets. Exact 1080p never silently selects a lower resolution.
- On Android, open **Library → Import Playlist** to match an Exportify CSV offline or retrieve public Spotify embed metadata online. The embed may omit songs. Prefer CSV for a complete list. Matching uses title, artist and a five-second duration tolerance when durations are available. Ambiguous tracks stay in **Review missing** until matched or unchecked. This import never retrieves audio.
- Smart playlists update when you open them. Artwork can come from another local track with the same artist and album. For word highlighting import enhanced LRC with inline timestamps such as `[00:01.00]<00:01.00>First <00:01.50>second`. Translate sends timed lines to the configured Hub AI after confirmation and saves the result alongside the original on success. Android needs pairing for translation.
- Use **Quick access → Customize** on Android to show, hide or move shortcuts. These preferences are local to the phone.

Run `node tests/local-playlists.mjs` from this directory to check the local importer and enhanced LRC parser without network access.

### 5.2.25 downloader

- On Android use **Universal Downloader → Check links** for available video formats. xHamster, Vimeo, Dailymotion, Streamable, Twitch, Bilibili and several other public video hosts now use the packaged video extractor. Direct media files still use the resumable file downloader. Android loads public Pornhub video pages with its guarded HTTPS client and gives the downloaded HTML to the extractor in the job's private scratch directory. Windows preserves the submitted regional page when the extractor requests its canonical equivalent. A real access refusal, DRM or a browser check can still prevent a download.
- Paste a permitted public gallery or chapter URL and open **Manga downloader · CBZ**. Android uses **Review chapters** followed by a folder choice and **Download selected**. Windows uses **Choose CBZ format** followed by **Download**. Use one link per line. Each chapter produces one numbered CBZ archive. Android requires a chosen folder for CBZ files.
- The gallery adapter reads public nhentai.net gallery metadata for /g/number/ links. The chapter reader uses publicly exposed page images in static HTML, including MangaFire /read/ links when available. It does not execute reader scripts or open browser sessions. Readers that hide images behind JavaScript, verification or a login can fail. A successful export includes the detected page images only. Limits are 500 pages and 512 MiB per chapter (24 MiB per image), subject to the desktop batch limit.
