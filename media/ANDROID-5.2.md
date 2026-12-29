# GPT Hub for Android 5.2.0

## Update

Install **GPT-Hub-5.2.0.apk** over GPT Hub 5.1.5 or GPT Hub Media 5.1.4. Keep the existing app installed so Android can preserve its private storage. If Android reports a signing conflict, cancel installation and check which package is installed before clearing anything. The original 5.1.1 phone app has its own identity and can remain installed.

This release updates Android only. Windows 5.1.5 still works with **Transfers** and **Laptop tools**. The new **Downloads** tab works with the laptop switched off. Internet is required for checking links and downloading.

## Download a file

1. Open **Downloads** and paste up to ten public HTTPS links, one per line. Alternatively, use a browser's **Share** command and choose **GPT Hub 5.2.0**. Shared links wait for your review.
2. Enable **Wi-Fi only** if you want to avoid mobile downloads. Choose **Check links**. Hub contacts the source and may check multiple media variants to identify file types and sizes. This uses some data even before saving.
3. Review the available choices and select one per link. Uncheck any you want to skip. Original preserves the source. On compatible files you can extract an AAC track into M4A or repackage H.264 and AAC into MP4 without re-encoding. These options depend on the codecs present. Try Original if conversion fails.
4. Choose **Offline library** for supported audio or video, or **Selected folder** for files such as PDFs and ZIPs. Use Android's folder picker to grant access to a folder you control. The folder is remembered for later jobs.
5. Tap **Download selected** and allow notifications for progress. Downloads run sequentially. Reopen Hub to complete pending library imports after a background download.

## Supported links

- Direct HTTPS files served on port 443 and publicly exposed progressive media, including HTML video and audio sources, Open Graph tags and structured video metadata.
- Compatible public Mastodon posts and public PeerTube videos with downloads enabled and direct files available. Some sites limit or change what they expose.
- Streaming-only players such as YouTube, HLS and DASH playlists, private hosts, logins, browser cookies and DRM are outside this release. Spotify integration and dedicated playlist downloads are separate work. Only save material you have permission to download.

## Recovery and privacy

- Check **Queue & history** for speed, time remaining when known, errors and saved files. Connection errors retry up to three times. Android can stop long-running jobs. Resume interrupted tasks after reopening.
- Partial downloads can resume when servers supply a stable validator and support byte ranges. Otherwise the file starts over. Use **Restart** if a range is invalid. For expired URLs, remove the task and check a fresh link.
- Duplicate links for the same output are rejected while in history. The library also checks identical file contents. Removing a task discards any pending copy and leaves exported files and imported media intact.
- Allow space for temporary files and the final copy. With low storage, free space before retrying. If a folder grant expires, remove the failed task and choose a new destination when checking the link again.
- Link processing runs on the phone. No laptop credentials are used. The app retains full file URLs privately for pending tasks and clears them after the file is saved or the task is removed. History keeps a duplicate identifier and file details. A cloud folder selected in Android may upload files according to its provider's settings.

## Build and test notes

See the media README for the build toolchain. Run `python3 build.py android` in the media directory after installing npm dependencies. The build fetches checksum-pinned OkHttp, Okio and jsoup jars from Maven Central. Release signing keys are excluded from the source archive. A rebuild with another signing certificate cannot update this installation in place.

Run `python3 tests/network.py` for synthetic HTTP tests of the Java resolver and byte-range logic. Run `python3 tests/downloader.py` for the packaged UI using Chromium and a simulated Android bridge. The existing browser, host and integrated tests cover offline playback, pairing and transfers. No live media service or physical Android phone was used in these checks. Verify notification behavior, native codecs, folder access, network switching and update retention on a device.
