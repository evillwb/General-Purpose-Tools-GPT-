# GPT Hub 5.1.5 recovery build

This release combines the Windows and web Hub from 4.9.0 (8a77fcf), the 5.1.4 media library, and the native phone tools recovered from the supplied 5.1.1 APK. It cannot restore changes that existed only in the missing 5.1.3 sources. In particular, there is no Spotify account importer or dedicated YouTube playlist importer in this build.

## Windows laptop

Run **GPT-Hub-5.1.5.exe** on 64-bit Windows 10 or 11 with Microsoft Edge WebView2 Runtime and .NET Framework 4.6.2 or later. This personal release is unsigned. It unpacks a private Python runtime and media utilities on first launch. Allow about 1 GB of disk space plus room for your library and transfers.

The recovery build uses a separate directory under `%LOCALAPPDATA%\GPT Hub Recovery`. Your previous Hub and Media folders stay in place. To use existing files, select **Media library → Add files**. Windows settings and playlists from older builds are not migrated. The laptop dashboard uses a private connection to the local engine. No network sharing is needed for local work.

Select **Save offline** beside a completed audio or video download in a job or History. Open **Media library** to play it or organize playlists. Closing the media panel returns to the dashboard and leaves playback and transfers active. Keep the app open during transfers. Older temporary downloads can expire after 30 minutes.

## Android phone

Install **GPT-Hub-5.1.5.apk** on Android 9 or later with an up-to-date Android System WebView. It uses the package and signing certificate of the supplied **GPT Hub Media 5.1.4**. Install over that version to retain app storage. Avoid uninstalling or clearing app data, which can erase the offline library. The separate **GPT Hub 5.1.1** app can remain installed.

- **Phone tools** opens the original 5.1.1 native utilities, including photo resizing, metadata removal, photo-to-PDF and QR codes. The original module still displays its original version and offers a browser-based laptop shortcut. Android Back returns to the media library.
- **Add files**, **Playlists** and the player work locally without a laptop. Each device keeps its own library. Keep original files backed up separately.
- **Laptop tools** opens the full paired dashboard in the app. First, on Windows choose **Phone sharing → Enable phone sharing**. On the phone, enter the displayed Wi-Fi URL and 12-digit PIN in **Transfers → Pair & load**. Tap **Open laptop tools**. The laptop must stay awake on the same trusted Wi-Fi. HTTP is unencrypted. Avoid public networks and sensitive files. Stop sharing from the laptop when finished.
- **Transfers** lets you select available Hub media, save it in batches, and retry interrupted transfers. Android uses a foreground service for background copying. Allow notifications for progress updates. Reopen the app to finish importing completed copies. If the laptop restarts or sharing changes, enter the new address and PIN before resuming. You need extra storage for the temporary download and library copy.

Media tags and covers come from your files. The library detects identical bytes even when filenames differ. Exporting an edited MP3 creates a new copy with the displayed title, artist, album, track number and cover if available. Other tags may be omitted. MP3 export is limited to 100 MB. Playback depends on device codecs.

## Keeping the project

Keep the source ZIP alongside the installers. It includes the integrated web and Windows source, Android host source, build scripts, tests and the original compiled phone module. The ZIP excludes private signing material. A future in-place Android update requires the same private signing key. A build signed with a new key cannot overwrite this installation.

The Windows package was cross-built on Linux. The APK signature, package identity and content were verified. The dashboard, media library and backend were tested in Cloud, including browser simulations of the Android bridge. Native Windows and Android operation has not been verified on physical devices.
