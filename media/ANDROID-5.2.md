# GPT Hub preview for Android 5.2.31 and Windows 5.2.31

## Update

Install **GPT-Hub-5.2.31.apk** on an ARM64 phone over the previous signed build (GPT Hub Media 5.1.4 or later). Keep the existing app installed so Android can preserve its private storage. If Android reports a signing conflict, cancel installation and check which package is installed before clearing anything. The original 5.1.1 phone app has its own identity and can remain installed.

Close the previous Windows app before launching **GPT-Hub-5.2.31.exe** on Windows x64. Both apps keep separate libraries. Existing Windows 5.1.5 installations still work with **Transfers** and **Laptop tools**. The **Downloads** tool works with the laptop switched off. Internet is required for checking links and downloading.

For the first install, use the [Android download page](../ANDROID.md). On Windows, **Settings → Get Android app** displays a QR code for the public GitHub downloads folder.

Open **Settings → App updates → Check now**. In Android builds 5.2.11 through 5.2.17, open **App updates** from the home screen. Enable daily checks to read the GitHub checksum list on app launch once a day. Hub follows the **Wi-Fi only** preference in Downloads. Tap **Download APK** to fetch a newer version. Keep Hub open. It checks SHA-256, the package, version and signing certificate before opening the save picker. Open the saved APK in Android Files to install it. The check contacts GitHub and never uploads your library.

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

## Downloads in 5.2.28

Paste one public HTTPS share message or a list of links, one per line. Try **Check links** to see available choices. Site recognition includes YouTube, Bilibili, Facebook, Instagram, X, TikTok, Douyin (抖音), Pornhub and xHamster. MissAV requires a directly exposed public stream. Availability varies by post, region and site restrictions. **Run next** moves a queued item behind the active transfer.

For chapters, select **Offline library** after review or save to a folder. Open **Manga library** from Downloads or the library toolbar. Import CBZ files containing up to 500 supported images and 512 MiB per archive. Swipe between pages, bookmark a page and return to your saved position. Use **Chapter alerts** for public series pages with numbered chapter links. Checks run about every six hours while the app is open. Clear app storage only after saving separate copies of your books.

## Downloads in 5.2.27

Android now uses its native HTTPS client for public Pornhub pages and routes xHamster, Vimeo and other supported video sites to the bundled extractor. Windows preserves regional page links. Sites can still refuse access.

Open **Universal Downloader → Manga downloader · CBZ** for permitted public chapter images. Choose **Review chapters** and a folder on Android or **Choose CBZ format** on Windows. Script-only and protected readers are unsupported.

## Player, editing and backups in 5.2.24

Start a video and choose **Video controls**. Use **Set A**, seek ahead at least half a second, then choose **Set B**. Clear the loop to continue normally. Up to 100 bookmarks per video are stored locally. SRT and VTT files apply to the current playback session. Picture-in-picture appears only on supporting browsers.

In Android **Media editor**, select a range, then choose a rotation or speed preset. **Repeat preview** loops the selected interval. Export writes a new file. Windows offers the same rotation and speed choices under **Trim media**.

In **Playlists**, choose **Move to folder** and enter a folder name. This groups playlists without moving files. To unfile a playlist, click the folder name and clear the field. Under **Storage & backup**, save media ZIPs and a separate profile. Restore media first. Confirm the match counts before restoring the profile. Playlists receive new names on conflict. Matching files receive the saved play history, favorites, bookmarks and resume positions.

## Android 5.2.22

The downloader recognizes shared Pornhub links with tracking parameters before the video ID and checks public streams before downloading. Choose **Up to 1080p** to allow lower resolutions. Site access restrictions still apply.

## What changed in 5.2.21

- **Settings** remembers your theme on this device. Choose the Home filter and optional bottom navigation on Android. The Home search includes matching local playlists and media.
- **Now playing → Sound** has a five-band equalizer and a crossfade selector for music. With crossfade off, Hub preloads the next audio track. Decoder timing depends on device and format. Android background controls require Hub to stay running.
- **Library → Storage → Browse media folder** scans selected files. **Find duplicates** compares file contents. Android lists the top level of picked folders and other items you selected in Files & PDF, up to 200 entries and 128 MiB per media file. Import makes an offline copy and skips identical content. In **Files & PDF → Files** choose **Check duplicates** to group any checked files up to 2 GiB combined.
- **Save profile** exports listening statistics, favorites, playlists and selected preferences as JSON. Use **Back up media ZIP** separately for media, tags and lyrics. Restore the media first. Only matching files receive profile metadata. Credentials and folder permissions stay on the original device.
- **Settings → Windows updates** stages a portable EXE after verifying the six parts and the complete file against the published GitHub checksums. Repeated attempts reuse matching parts. Keep the old EXE until you have launched the new one successfully.

## Library and playlists

Android and Windows store files independently. Open **Library** on your phone or **Media library** in Windows. Search by title, filename, artist or album. You can enter words in any order and omit accents. Tap the star on a track to favorite it, choose **Favorites** to find it later, or choose **No playlist** to find unorganized files. Sort by **Largest first** to see what takes up space.

- **Select** starts a group. Choose tracks in the order you want, or use **Select visible** for the current results. Changing the search keeps checked files. Check the selected count and size before saving. **Clear** resets the group and **Done** exits selection.
- **Add to playlist** appends new entries once. In a playlist, **Remove from playlist** keeps your offline files. **Edit → Remove offline copy** moves the library copy into **Storage → Recycle bin** and removes its playlist entries. Restore it there or empty the bin to reclaim space. It leaves your original file intact.
- **Save ZIP** bundles selected original files and Playlist.m3u8 in selection order. Choose up to 199 files with a total limit of 512 MB including the playlist. Allow space for both temporary and final copies. Close the progress dialog to cancel packing. Extract the entire ZIP before opening it in another player.
- **Export M3U8** saves just the open playlist, in its saved order. Keep the list alongside the original filenames for use with other players. **Back up playlists** saves all playlist names and track order to a JSON file. Neither format includes media, favorite flags, artwork or library edits.
- To restore on another device, add the same media files to its library first, then choose **Playlists → Import playlist** and review the counts. Hub matches its own lists by file contents even after a rename. External M3U and M3U8 files use unique local filenames. Links are never fetched. Unmatched entries are skipped and conflicting playlist names get a numbered suffix. Import accepts UTF-8 files up to 8 MB and backups of up to 2,000 playlists.

### Move a playlist between devices

1. Open a playlist and tap **Save playlist ZIP**. To pack just a few tracks, use **Select → Save ZIP**. The archive contains the original media and a playable M3U8 file. The index includes the playlist name, title, artist, album and favorite status. Cover edits and playback positions stay on this device.
2. Copy the ZIP to the other device using USB, a file share or your preferred transfer method. Anyone with the ZIP can read it. Keep it intact.
3. On the other device open **Playlists → Import playlist**, choose the ZIP, review the new files and existing matches, then tap **Import selected**. Close the preview or progress dialog to cancel before saving. The new playlist keeps the selected tracks in their original order. Existing copies keep their local tags and favorites. A repeated playlist name gets a number.

To update an existing playlist, choose it under **Destination playlist** and tap **Merge selected**. Hub appends missing tracks in archive order. Tracks already in the playlist keep their positions. If all are present, the button stays disabled.

Open a playlist and tap **Select** to move a group to the top or bottom in its original playlist order. **Move to playlist** moves entries to another existing playlist after confirmation. **Add to playlist** keeps them in both. Neither action deletes media files.

Both devices can import Hub playlist ZIPs offline. Older Hub archives use the ZIP filename and embedded media tags. The limit is 199 files and 512 MB including the index. Leave extra free space for the archive and imported files. Only Hub playlist ZIPs are supported here. Use the file manager to extract other archives.

## Settings

Tap the sliders at the top right of the Android toolbox or any of its built-in tools. Changes save on this phone. Tap **Done** or press Back to return to your current tool.

- **Appearance** lets you choose Mint, Sky, Lilac or Peach. Turn on **Compact toolbox** for smaller shortcut tiles and a tool list without descriptions.
- **Downloads** sets the video format and a destination for new reviews. For a folder, tap **Choose folder** and grant Android access to the location. Direct files use their original format. Queued tasks keep their own destination.
- With **Remember last format and destination** on, the next download uses your latest choices. A mixed-format batch keeps your existing format default. Turn the switch off to keep your chosen defaults across downloads.
- **Wi-Fi only** controls downloads, online checks and updates. The same switch appears in Downloads. **App updates** displays the installed version, daily check preference and manual update controls. A dot on the Settings button indicates an available update.

## Toolbox

Open **All** to search by task or filter by category. Tap the star beside a tool to keep it under **Pinned**. The 64 entries include shortcuts to shared editors. **All tools** returns to your previous search. Android Back on the home screen clears the filters.

- **Offline** lists 51 shortcuts for locally stored files. This includes the library, playlists, file manager, photo and QR tools, and local versions of 39 registered laptop tools.
- **Internet** marks Universal Downloader. It runs on Android without pairing and supports the public sources listed below.
- **Laptop** opens the full laptop versions of all 48 registered tools, plus Workflow and Clipboard & file shelf. In **All** and **Pinned**, tools with a phone version default to it. Use the **Laptop** filter to choose the desktop version explicitly.
- **Pair laptop** opens Transfers. Enable Phone sharing on the Windows Hub, then enter the displayed address and 12-digit PIN on the phone. Use a trusted private network. Pairing traffic uses HTTP. A pending shortcut opens after pairing. The laptop must stay awake and have the required software installed. Paired operations send input to the laptop and some tools use external services.
- **Screen recorder** explains how to start Android’s own Quick Settings recorder on supported devices. Return to Media editor to trim the saved file.

The other eight registered tools require the laptop. These include AI, subtitles, stem separation, Anime Downloader, Unlock PDF and sending reviewed receipts to Google Sheets. Android also supports fewer formats and editing options for several local tools.

## Scan and read

**Scan & read** recognizes printed English, Malay and Simplified Chinese from a selected PDF, JPG, PNG or WebP. The OCR engine and all three models are bundled in the app. Choose Language before reading. For Chinese text, use TXT because the searchable PDF layer only supports Latin text. Store the source on the phone for airplane mode. Clear, evenly lit pages give the best results. Handwriting, other languages and complex layouts may produce errors.

1. Tap **Choose scan** and select one file up to 32 MiB. Use an unencrypted PDF or an image up to 48 megapixels. For a PDF, select up to ten pages per run, for example `1, 3-5`.
2. Select **Auto** for documents or **Single block** for simpler layouts. Adjust **Rotation** to orient the text upright. Tap **Read text** and keep Hub open. Use **Cancel** to stop a long job.
3. Review the recognized text, including names and numbers. Confidence counts are estimates. If the result is poor, use **Rescan** to try a different layout or rotation.
4. **Prepare searchable PDF** creates a copy with an invisible text layer positioned over page images. This flattens forms and removes links. The PDF uses the original recognition results. Edits in the text box apply only to **Prepare TXT**.
5. Use **Save As** to choose the destination, then share the saved copy if needed. **Back to review** discards the prepared output. **Clear scan** releases the selection and review without deleting the original. Unsaved review data does not survive a restart.

For a long document, export smaller ranges and join the results with **Merge PDF**. Each run supports up to 30,000 detected words and 24 MiB of generated page images. OCR can make sensitive text searchable. Check the saved copy before sharing.

## Receipts

Open **Receipts**, choose an image or one PDF page and tap **Read text**. Compare the merchant, date, total and currency against the displayed receipt. Hub uses simple text patterns to suggest fields. Check the decimal separator and currency yourself. **Prepare CSV** saves one reviewed row with those four fields. **Prepare TXT** saves the text box separately. Android does not send the receipt to an online service.

## Document converter

Open **Document converter** on the home screen, or search for a conversion such as **PDF to Word**. Pick the conversion and choose one local file. For PDF inputs, leave **Pages** blank for all pages or enter a range like `1, 3-5`. Choose a name, tap **Convert on phone**, then **Save As**. You can share the saved copy. **Remove** clears the selection and keeps the original file.

| Input | Phone output | What to check |
| --- | --- | --- |
| PDF | Word (.docx) | Editable text with page breaks. Complex layout and images are omitted. |
| PDF | Excel (.xlsx) | One sheet per selected page. Columns are inferred from spacing and values are stored as text. Verify missing cells, dates and amounts. |
| PDF | PowerPoint (.pptx) | One page image per slide. Works with scanned pages. Slide text stays part of the image. |
| PDF | Markdown (.md) | Page headings and selectable text. The converter escapes formatting characters. |
| Word (.docx) | PDF | Reflowed paragraphs. Pictures, headers and original styling are omitted. |
| Excel (.xlsx) | PDF | Sheet names and rows of labeled values. Dates may appear as numbers. Formulas use saved results, which can be missing or out of date. |
| PowerPoint (.pptx) | PDF | Text from visible slides, starting each slide on a new page. Images and speaker notes are omitted. Image-only slides have no text to export. |
| Saved HTML (.html or .htm) | PDF | UTF-8 text from a local file. Hub skips scripts and styles and does not fetch linked resources. |

**Review before sharing.** Text extraction can change reading order or reveal text that was hidden by formatting. PDF text exports require selectable text. For scanned pages, save a searchable PDF with **Scan & read** first. PDF output pages that require additional character sets are rendered as images with the phone’s available fonts. Check these for missing characters. For older Office formats, web addresses or more complete layout conversion, use **Laptop**.

Keep Android System WebView current. The converter accepts PDFs up to 32 MiB, with up to 100 pages for text exports or 30 image slides totaling up to 40 MiB of JPEG data. Office and HTML inputs are limited to 16 MiB and up to 100 PDF output pages. Large expanded XML or text content can reach a limit sooner. Use unencrypted files. Conversion runs on the phone and needs no account. A cloud document provider may need a connection to open or save a file.

## Photo tools and QR codes

- **Photo tools → Edit photo** opens a live preview. Drag a rectangle and tap **Apply crop**. **Full frame** restores the uncropped view. Rotate, mirror or adjust brightness, contrast and saturation. Set saturation to zero for grayscale. Tap **Create copy** to review, then **Edit again** or **Save As**.
- **Remove background** works best for a subject on a plain background. Tap the color to clear and adjust **Color tolerance**. The checkerboard shows transparency. Similar pixels connected to the edges or the tapped area are cleared. The laptop version supports more complex scenes.
- Both interactive tools work with one JPG, PNG or WebP up to 64 MiB and 48 megapixels. Output is limited to approximately 12 megapixels. Check fine edges in the exported file since the preview is scaled down.
- For batch operations, select up to 50 still images, each up to 48 megapixels, with up to 128 MiB of input in total. Rotate, fit within a box, convert to JPEG, PNG or WebP, or remove source metadata by re-encoding. JPEG fills transparent areas with white. For a target size in KiB, compression can lower both quality and resolution.
- **Photos to PDF** puts one picture per page in picker order. Other multi-image outputs use a ZIP. Check the first-image preview, then use **Save As** and **Share saved copy**. The combined generated data limit is 128 MiB. Try smaller batches for large images.
- **QR code** creates a PNG for text, a link or a WPA/WPA2 network. Anyone with a Wi-Fi code can read its credentials. Share it carefully.
- Use an up-to-date Android System WebView. **Phone tools** still opens the classic Android utilities.

## Organize PDF pages

1. Go to **Files & PDF → PDF tools → Add PDFs**. Choose one or more local PDFs. Tap **Count pages** to check the length of each selected document.
2. Use **Up** and **Down** to arrange the files. Uncheck any files to skip. **Remove** takes a file out of this selection and leaves the original in place.
3. Leave **Pages** blank for all pages, or enter pages in the desired order. For example, `3, 1, 5-7` selects five pages. Use `5-2` for pages 5, 4, 3 and 2. **Rotate** adds a clockwise rotation to the selected pages of that file.
4. Select **One PDF** to combine the pages or **One PDF per page** to create a ZIP of individual PDFs numbered in output order. Enter a name and tap **Create PDF output**.
5. Choose **Save As** and select a new file location with Android. You can then **Share saved copy**. If you cancel the Android save picker, the prepared output remains available until you save or discard it.

Use up to 64 MiB of input PDFs per operation. The combined output supports up to 500 pages. Split mode supports 50 pages. The total generated PDF data is limited to 128 MiB. If a file exceeds a limit, work in smaller batches. Start with an unencrypted PDF. To read a protected copy, open it in a PDF viewer that supports AES-256. Keep signed and interactive originals. Forms, bookmarks and signatures may lose functionality. Page extraction is unsuitable for secure redaction.

## Protect or redact a PDF

In **Files & PDF → PDF tools**, select one unencrypted PDF and choose **Export as**. Both options use every page in its original order. Leave the original in a safe place.

- **Protect PDF · AES-256** asks for a new password twice. Use a long, unique password. Hub requires at least eight characters, accepts up to 127 UTF-8 bytes and cannot recover a forgotten password. Tap **Create PDF output → Save As**. Reopen the saved file in an independent viewer and verify that it asks for the password. Anyone who knows the password can read and copy the contents.
- **Redact PDF · permanent** accepts up to 50 pages. Enter a page number and tap **Load page**. Drag solid black rectangles over private details, allowing a little extra space. Use **Undo last box** or **Clear this page** to correct mistakes. Load another page to add more boxes. Check the **Marked pages** list, then tap **Create PDF output → Save As**. If a marked page changes during the edit, load it again and review the boxes.
- Redaction rebuilds every page from an image after replacing the selected pixels. The copy loses searchable text, links, forms and signatures. It does not automatically find repeated details. Review every saved page at high zoom and check the filename before sharing. Drawing with **Edit PDF** and cropping leave original content in the document.

## More PDF tools

Choose a shortcut from the toolbox, then tap **Add PDFs**. Review which files are checked before exporting. The PDF tools share a selection. Tap **Clear list** to start over.

- **Repair PDF · rebuild copy** tries to recover readable pages from a PDF with a broken header or index. Select one unencrypted PDF, tap **Create PDF output**, then **Save As**. Repair ignores page ranges, rotations and stamps. Check the saved copy for missing pages or content. Forms, links and signatures may be lost. Keep the original.
- **Crop, watermark & page numbers** applies equal margins of 0–40% per edge, a basic Latin text stamp or output page numbers. Cropping only hides content. Use a dedicated redaction tool to remove sensitive information.
- **PDF to JPG** saves up to 50 pages in a ZIP. **Compress PDF** creates an image-only PDF. It discards searchable text, links and interactive fields and can increase size. Both use the page orientation in the input file.
- **Compare PDF** compares two files in list order. Choose up to 20 matching page pairs with similar proportions. The report highlights pixel changes in red over faded copies of the second document. Tiny shifts can highlight entire lines, and fine changes may be missed. Use the laptop version for a text comparison.
- **PDF Forms** works on one file. Tap **Load form fields** to edit supported text, checkbox, dropdown and radio fields. Optional flattening makes fields static. Check the output before sharing, especially for complex forms and non-Latin text.
- **Sign PDF** and **Edit PDF** let you draw on one page per export. Enter the page number and tap **Load page**, then choose a pen or highlighter. Loading another page clears the drawing. This adds a visual mark only and provides no cryptographic signature. Both markup and form exports keep the entire document and ignore ranges and rotation.

## Copy and archive files

- Under **Files & PDF → Files**, choose **Add files** or **Add folder**. Folder selection includes only the top level. Both tools share a temporary selection of up to 200 files. **Clear list** removes the selection and settings from the tools.
- Filter by name, sort or uncheck items. Only checked files matching the visible filter are included. **Save As** appears for one file. **Create ZIP** makes a flat archive. Duplicate names in the archive receive numeric suffixes.
- **Encrypted archive** opens Files with **Encrypt ZIP with AES-256** enabled. Choose files totaling up to 512 MiB, enter the new password twice, then tap **Create encrypted ZIP → Save As**. WinZip AES protects file contents. Filenames and sizes remain visible. Choose neutral filenames when necessary. Keep the password somewhere safe and share it through a separate channel.
- **Extract archive** filters the list for ZIPs. Select one ZIP, enter its password for an AES archive or leave the field blank for a standard ZIP, then tap **Extract ZIP to folder**. Encrypted extraction needs temporary space for the archive, up to 520 MiB. Hub checks all encrypted files before writing plaintext to the folder. Mixed, split and legacy ZipCrypto archives are unsupported. Extraction flattens folders and renames duplicates. The limits are 200 entries and 512 MiB of expanded data. Completed copies remain after a cancellation or error.
- **Copy to folder** opens the destination folder picker. Leave the prefix blank to keep names, or enter a prefix like `Trip` for `Trip-001.jpg`, `Trip-002.jpg` and so on. Android providers can adjust filenames. Canceling a batch leaves completed copies in the destination.
- These tools run locally with the laptop off. Use device storage in airplane mode. Cloud storage providers and sharing destinations may require a connection. Keep the app open until saving finishes and allow space for temporary output. File selections do not persist across restarts.

## Edit audio and video offline

1. Open **Media editor** and tap **Choose file**. From the offline library, tap **Edit** beside a track and then **Open in media editor**.
2. Set the start and end in seconds. You can drag the sliders or pause the preview and use **Use playhead** at either boundary. **Preview clip** plays the selected section of the source. The minimum selection is 0.1 seconds.
3. Choose **Trim** for a video at its source resolution, **Compress** for a smaller target, or **Extract audio** for an M4A. Audio-only files open in **Trim audio**. For silent video, check **Remove sound**.
4. Tap **Export copy** and keep Hub open. **Cancel export** discards the unfinished copy. After export, compare the file sizes and tap **Save As** to choose a destination. **Share saved copy** opens the Android share sheet. **Edit again** returns to the same selection. **Finish** releases the working files.
5. To keep exported audio or video in your library, use **Library** → **+ Add files** and select the saved copy.

For a silent loop, choose **Loop · GIF** or **Loop · animated WebP** and select up to 15 seconds. The animation runs at 12 fps with a maximum of 480 pixels on the longer side. View saved animations in an image viewer. For more control on Windows, **Video to GIF or WebP** lets you set the start time, duration, width and frame rate.

For more even volume, choose **Normalize audio · WAV** and select up to one hour of audio or video with sound. The target is −16 LUFS. The stereo WAV uses about 11 MiB per minute at 48 kHz. Windows **Normalize audio** also lets you set a start and end time. An end time of zero keeps the rest of the recording.

The phone preview plays the selected source range. Check the saved copy to see the animation quality or hear the volume change. The editor works on the phone without a network connection. Choose files stored on your device for fully offline operation. Cloud document providers and share destinations may use the internet. Hub never modifies your input file.

- For trim, compression and audio extraction, Android re-encodes the selection to H.264 MP4 or AAC M4A. Trim targets up to 60 fps. Compression targets up to 30 fps and preserves the aspect ratio within 854 × 480, 1280 × 720 or 1920 × 1080, including portrait orientation. File size and cut timing depend on the source and phone codecs.
- Leave space for the temporary export and the saved copy. Library edits, animation and WAV exports also require space for a temporary copy of the full input. Keep Hub open until saving finishes. Interrupted edits cannot resume after Android closes the app.
- Some formats and resolutions are device dependent. If export fails, try 480p, a shorter selection, or a local H.264/AAC source. Outputs use the primary tracks. Extra soundtracks, subtitles and tags are not preserved.

## Download a file

On **Windows**, paste one link in Universal Downloader and click **Download** to save to Download history. **Options** changes the remembered format, clip settings, size limit and optional saved cookies. Use **Load playlist** for a public YouTube playlist or a pasted list. Review each page and click **Download selected**. Each link uses the batch format from Options unless you select an individual format. Choices survive page changes and **Retry failed links**. After completion, **Save to folder** opens the Windows folder chooser at your last selection. **Save to playlist** copies available media into your offline library and lets you choose or create a playlist.

On both devices, **Up to 1080p** allows lower resolutions. **1080p only** requires a Full HD source with a shorter edge of 1080 pixels, including 1920×1080 videos and 1080×1920 Shorts. It stops if the source cannot provide that quality. Select the format in **Options**.

On **Android**, paste a single public video link and tap **Check links**, or choose **Options → Check available quality**. This checks the source online before queuing a download. Review the title, estimated source size when available and dimensions for each compatible preset. Selecting an unavailable saved format requires choosing another format before the job can start. **Refresh qualities** checks again. For capped MP4 presets, Android ranks available sources by the shorter edge first. For example, **Up to 1080p** prefers 720×1280 over 360×640 when those are the available sizes. Sizes are estimates before conversion. Availability can change by the time you download.

**Download** still uses the saved preset immediately unless you have reviewed choices. Use **Check selected** for a quick playlist review with presets, or **Check qualities** for an online format check. YouTube may require human verification even on a public video. Android Hub does not share a browser sign-in. Changing quality cannot resolve an access restriction.

On **Android**, the first video page job unpacks tools to private storage. Allow extra free space for the engine, separate streams and the finished file. Internet is required. Public video pages use MP4 up to 1080p by default. Choose a lower resolution, 1440p, 2160p, original quality, MP3 or M4A under **Options**. These are requests. The site determines availability when the job runs. Original quality can merge separate tracks into MKV. Playback depends on the phone's codecs.

1. In **Downloads**, paste a public HTTPS link or share it to **GPT Hub 5.2.28**. Tap **Download** for the displayed video preset and destination, or **Options** to review them. Direct files retain their original format by default. Shared links never start automatically.
2. Enable **Wi-Fi only** if you want to avoid mobile downloads. Choose **Check links**. Hub contacts the source and may check multiple media variants to identify file types and sizes. This uses some data even before saving.
3. Review the available choices and select one per link. Uncheck any you want to skip. Original preserves the source. On compatible files you can extract an AAC track into M4A or repackage H.264 and AAC into MP4 without re-encoding. These options depend on the codecs present. Try Original if conversion fails.
4. Choose **Offline library** for supported audio or video, or **Selected folder** for files such as PDFs and ZIPs. Use Android's folder picker to grant access to a folder you control. The folder is remembered for later jobs.
5. Tap **Download selected** and allow notifications for progress. Downloads run sequentially. Reopen Hub to complete pending library imports after a background download.

For a video with separate streams, the progress bar tracks one stream at a time. **Downloading video** can reach 100% before **Downloading audio** begins. During **Combining video and audio**, conversion and saving, the bar moves without a percentage. Wait for **Saved to folder** or **Saved to library** before opening the file.

## Download a playlist

1. In **Downloads**, paste one public YouTube playlist, podcast feed or playlist URL, or paste multiple HTTPS links on separate lines. **Open list file** fills the box from a selected UTF-8 M3U, M3U8, PLS or TXT file. Use absolute HTTPS links in local files. You can edit the text before continuing.
2. Choose **Load playlist**. Hub reads the index and shows up to 200 unique entries, ten at a time. Invalid links, duplicates and unsupported entries may be skipped. Pasted or local text is limited to 83,000 characters. Remote indexes are limited to 2 MiB per response.
3. Use **Clear page** or uncheck individual items. Tap **Check selected** for a quick review or **Check qualities** to look up each selected video in order. The latter takes longer and requires internet. Once one link finishes, **Review checked** stops the remaining checks and opens the results so far. **Cancel** discards the review and keeps your page selections. The common format menu offers choices usable across the reviewed videos. You can set individual formats instead. An unavailable video never blocks the others. The size estimate counts known source sizes before conversion and lists how many are unknown. Tap **Download selected** when ready.
4. To build a playlist as you download, choose **Offline library** and select a playlist, or tap **+ New playlist**. You can also leave **Library only** selected. A folder destination saves separate files outside the library.
5. Submitted items are marked on this page. Use **Next 10** for more. The review is temporary and resets when you replace the input or close the app. Submitted jobs keep their destination. Completed items join the chosen playlist as they import. Deleting the playlist leaves the files in the library.
6. In **Playlists**, open a list to rename or duplicate it. Both copies share the same local media and can be edited independently.

## Supported links

- Direct HTTPS files served on port 443 and publicly exposed progressive media, including HTML video and audio sources, Open Graph tags, explicit HTML download links and structured video metadata. Use **Load playlist** for a page with multiple download links.
- RSS and Atom enclosures, Media RSS entries, non-streaming M3U and PLS file lists, compatible public Mastodon posts, and public PeerTube playlists and videos with downloads enabled and direct files available. Some sites limit or change what they expose.
- Experimental public video page handling for YouTube, Shorts, X, Facebook, Instagram, Pornhub, TikTok and Reddit. Site restrictions, region, age checks and changing formats may prevent downloads. No site is certified on native devices yet.
- Android excludes private hosts, sign-ins, saved browser cookies, DRM and Spotify audio retrieval. Only download media you have permission to save. Direct HLS and DASH playlist imports are unsupported.
- Pausing an extracted video stops processing. Resume starts that video over. Direct file range resume works as described below.

## Recovery and privacy

- Search Android downloads by filename, destination or format. Choose **Needs attention** for paused or failed jobs.
- If a video page download fails or you pause it, tap **Change format** on its task. Hub checks the public source again. Pick another available format and tap **Retry with this format**. The same task restarts from the beginning with its original folder or library playlist. Your default stays unchanged. Close the dialog to keep the old task untouched. Formats already in Downloads are disabled.
- For a direct file or a video that has finished downloading and needs to be saved, use **Resume** or **Retry**. There is no format switch at that stage. Changing format cannot resolve a sign-in or verification request.
- Check **Queue & history** for speed, time remaining when known, errors and saved files. Temporary connection errors retry up to three times. For multiple failures use **Retry failed** to retry up to ten matching failed jobs at once. Paused jobs stay paused. Rate limits and sign-in requirements need separate attention. Android can stop long-running jobs. Resume interrupted tasks after reopening.
- Partial downloads can resume when servers supply a stable validator and support byte ranges. Otherwise the file starts over. Hub requests a fresh copy if the server rejects the saved position with HTTP 416. Use **Restart** if a range is invalid. For expired URLs, remove the task and check a fresh link.
- Duplicate links for the same output are rejected while in history. The library also checks identical file contents. Removing a task discards any pending copy and leaves exported files and imported media intact.
- Allow space for temporary files and the final copy. With low storage, free space before retrying. If a folder grant expires, remove the failed task and choose a new destination when checking the link again.
- Link processing runs on the phone. No laptop credentials are used. The app retains full file URLs privately for pending tasks and clears them after the file is saved or the task is removed. History keeps a duplicate identifier and file details. A cloud folder selected in Android may upload files according to its provider's settings.

## Build and test notes

See the media README for the build toolchain. Run `python3 build.py android` in the media directory after installing npm dependencies. The build fetches checksum-pinned networking and editing libraries from Maven Central and Google Maven. Release signing keys are excluded from the source archive. A rebuild with another signing certificate cannot update this installation in place.

Run `python3 tests/dashboard.py` for catalog coverage, all eight document conversions and offline photo, QR and PDF checks. Run `python3 tests/documents.py` for offline PDF and file checks, including recovery of a PDF with a missing header and index. Run `python3 tests/editor.py` for the Java export settings, synthetic FFmpeg exports on the build machine and the packaged editor UI with a simulated Android bridge. Run `python3 tests/network.py` for synthetic HTTP tests of the Java resolver, playlist parsing and byte-range logic. Run `python3 tests/downloader.py` for the packaged UI, playlist paging and offline library persistence using Chromium and a simulated Android bridge. The existing browser, host and integrated tests cover offline playback, pairing and transfers. No live media service or physical Android phone was used in these checks. Verify notification behavior, native codecs, folder access, network switching and update retention on a device.


## Native verification still required

Test on ARM64 Android with the laptop off and separately on Windows x64. Use your own authorized public video, Short and 12-item YouTube playlist. Verify picture and sound, a smaller preset, pause and restart, Wi-Fi interruption, skipped entries, two review pages, a custom folder and offline playlist playback. Repeat with one permitted link per secondary website. Record failures separately for each site and device. The automated tests simulate the bridge and use local synthetic media only.
