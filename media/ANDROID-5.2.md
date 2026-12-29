# GPT Hub for Android 5.2.3

## Update

Install **GPT-Hub-5.2.3.apk** over GPT Hub 5.2.2, GPT Hub 5.2.1, GPT Hub 5.2.0, GPT Hub 5.1.5 or GPT Hub Media 5.1.4. Keep the existing app installed so Android can preserve its private storage. If Android reports a signing conflict, cancel installation and check which package is installed before clearing anything. The original 5.1.1 phone app has its own identity and can remain installed.

This release updates Android only. Windows 5.1.5 still works with **Transfers** and **Laptop tools**. The **Downloads** tab works with the laptop switched off. Internet is required for checking links and downloading.

## Organize PDF pages

1. Go to **Files & PDF → PDF tools → Add PDFs**. Choose one or more local PDFs. Tap **Count pages** to check the length of each selected document.
2. Use **Up** and **Down** to arrange the files. Uncheck any files to skip. **Remove** takes a file out of this selection and leaves the original in place.
3. Leave **Pages** blank for all pages, or enter pages in the desired order. For example, `3, 1, 5-7` selects five pages. Use `5-2` for pages 5, 4, 3 and 2. **Rotate** adds a clockwise rotation to the selected pages of that file.
4. Select **One PDF** to combine the pages or **One PDF per page** to create a ZIP of individual PDFs numbered in output order. Enter a name and tap **Create PDF output**.
5. Choose **Save As** and select a new file location with Android. You can then **Share saved copy**. If you cancel the Android save picker, the prepared output remains available until you save or discard it.

Use up to 64 MiB of input PDFs per operation. The combined output supports up to 500 pages. Split mode supports 50 pages. The total generated PDF data is limited to 128 MiB. If a file exceeds a limit, work in smaller batches. Password-protected PDFs are unsupported. Keep signed and interactive originals. Forms, bookmarks and signatures may lose functionality. Page extraction is unsuitable for secure redaction.

## Copy and archive files

- Under **Files & PDF → Files**, choose **Add files** or **Add folder**. Folder selection includes only the top level. Both tools share a temporary selection of up to 200 files. **Clear list** removes the selection and settings from the tools.
- Filter by name, sort or uncheck items. Only checked files matching the visible filter are included. **Save As** appears for one file. **Create ZIP** makes a flat archive. Duplicate names in the archive receive numeric suffixes.
- **Copy to folder** opens the destination folder picker. Leave the prefix blank to keep names, or enter a prefix like `Trip` for `Trip-001.jpg`, `Trip-002.jpg` and so on. Android providers can adjust filenames. Canceling a batch leaves completed copies in the destination.
- These tools run locally with the laptop off. Use device storage in airplane mode. Cloud storage providers and sharing destinations may require a connection. Keep the app open until saving finishes and allow space for temporary output. File selections do not persist across restarts.

## Edit audio and video offline

1. Open **Media editor** and tap **Choose file**. From the offline library, tap **Edit** beside a track and then **Open in media editor**. For large files, choosing the original directly avoids a temporary input copy.
2. Set the start and end in seconds. You can drag the sliders or pause the preview and use **Use playhead** at either boundary. **Preview clip** plays the selected section of the source. The minimum selection is 0.1 seconds.
3. Choose **Trim** for a video at its source resolution, **Compress** for a smaller target, or **Extract audio** for an M4A. Audio-only files open in **Trim audio**. For silent video, check **Remove sound**.
4. Tap **Export copy** and keep Hub open. **Cancel export** discards the unfinished copy. After export, compare the file sizes and tap **Save As** to choose a destination. **Share saved copy** opens the Android share sheet. **Edit again** returns to the same selection. **Finish** releases the working files.
5. To keep an exported copy in your library, use **Library** → **+ Add files** and select the saved copy.

The editor works on the phone without a network connection. Choose files stored on your device for fully offline operation. Cloud document providers and share destinations may use the internet. Hub never modifies your input file.

- Android decodes the source and re-encodes the selection to H.264 MP4 or AAC M4A. Trim targets up to 60 fps. Compression targets up to 30 fps and preserves the aspect ratio within 854 × 480, 1280 × 720 or 1920 × 1080, including portrait orientation. File size and cut timing depend on the source and phone codecs.
- Leave space for the temporary export and the saved copy. Library edits also require a temporary input copy. Keep Hub open until saving finishes. Interrupted edits cannot resume after Android closes the app.
- Some formats and resolutions are device dependent. If export fails, try 480p, a shorter selection, or a local H.264/AAC source. Outputs use the primary tracks. Extra soundtracks, subtitles and tags are not preserved.

## Download a file

1. Open **Downloads** and paste up to ten public HTTPS links, one per line. Alternatively, use a browser's **Share** command and choose **GPT Hub 5.2.3**. Shared links wait for your review.
2. Enable **Wi-Fi only** if you want to avoid mobile downloads. Choose **Check links**. Hub contacts the source and may check multiple media variants to identify file types and sizes. This uses some data even before saving.
3. Review the available choices and select one per link. Uncheck any you want to skip. Original preserves the source. On compatible files you can extract an AAC track into M4A or repackage H.264 and AAC into MP4 without re-encoding. These options depend on the codecs present. Try Original if conversion fails.
4. Choose **Offline library** for supported audio or video, or **Selected folder** for files such as PDFs and ZIPs. Use Android's folder picker to grant access to a folder you control. The folder is remembered for later jobs.
5. Tap **Download selected** and allow notifications for progress. Downloads run sequentially. Reopen Hub to complete pending library imports after a background download.

## Download a playlist

1. In **Downloads**, paste one public podcast feed or playlist URL, or paste multiple HTTPS links on separate lines. **Open list file** fills the box from a selected UTF-8 M3U, M3U8, PLS or TXT file. Use absolute HTTPS links in local files. You can edit the text before continuing.
2. Choose **Load playlist**. Hub reads the index and shows up to 200 unique entries, ten at a time. Invalid links, duplicates and unsupported entries may be skipped. Pasted or local text is limited to 83,000 characters. Remote indexes are limited to 2 MiB per response.
3. Use **Clear page** or uncheck individual items, then tap **Check selected**. The app checks only those links. Review formats and file sizes before choosing **Download selected**. Use **Check links** for a single direct file.
4. To build a playlist as you download, choose **Offline library** and select a playlist, or tap **+ New playlist**. You can also leave **Library only** selected. A folder destination saves separate files outside the library.
5. Submitted items are marked on this page. Use **Next 10** for more. The review is temporary and resets when you replace the input or close the app. Submitted jobs keep their destination. Completed items join the chosen playlist as they import. Deleting the playlist leaves the files in the library.
6. In **Playlists**, open a list to rename or duplicate it. Both copies share the same local media and can be edited independently.

## Supported links

- Direct HTTPS files served on port 443 and publicly exposed progressive media, including HTML video and audio sources, Open Graph tags, explicit HTML download links and structured video metadata. Use **Load playlist** for a page with multiple download links.
- RSS and Atom enclosures, Media RSS entries, non-streaming M3U and PLS file lists, compatible public Mastodon posts, and public PeerTube playlists and videos with downloads enabled and direct files available. Some sites limit or change what they expose.
- Streaming-only players such as YouTube, HLS and DASH playlists, private hosts, logins, browser cookies and DRM are outside this release. This Android downloader cannot retrieve Spotify tracks or YouTube playlists. Only save material you have permission to download.

## Recovery and privacy

- Check **Queue & history** for speed, time remaining when known, errors and saved files. Connection errors retry up to three times. Android can stop long-running jobs. Resume interrupted tasks after reopening.
- Partial downloads can resume when servers supply a stable validator and support byte ranges. Otherwise the file starts over. Use **Restart** if a range is invalid. For expired URLs, remove the task and check a fresh link.
- Duplicate links for the same output are rejected while in history. The library also checks identical file contents. Removing a task discards any pending copy and leaves exported files and imported media intact.
- Allow space for temporary files and the final copy. With low storage, free space before retrying. If a folder grant expires, remove the failed task and choose a new destination when checking the link again.
- Link processing runs on the phone. No laptop credentials are used. The app retains full file URLs privately for pending tasks and clears them after the file is saved or the task is removed. History keeps a duplicate identifier and file details. A cloud folder selected in Android may upload files according to its provider's settings.

## Build and test notes

See the media README for the build toolchain. Run `python3 build.py android` in the media directory after installing npm dependencies. The build fetches checksum-pinned networking and editing libraries from Maven Central and Google Maven. Release signing keys are excluded from the source archive. A rebuild with another signing certificate cannot update this installation in place.

Run `python3 tests/documents.py` for offline PDF and file checks. Run `python3 tests/editor.py` for the Java export settings and the packaged editor UI with a simulated Android bridge. Run `python3 tests/network.py` for synthetic HTTP tests of the Java resolver, playlist parsing and byte-range logic. Run `python3 tests/downloader.py` for the packaged UI, playlist paging and offline library persistence using Chromium and a simulated Android bridge. The existing browser, host and integrated tests cover offline playback, pairing and transfers. No live media service or physical Android phone was used in these checks. Verify notification behavior, native codecs, folder access, network switching and update retention on a device.
