# Earlier releases

## 5.1.5 recovery build

Read the [installation and recovery guide](RECOVERY.md) for the integrated Windows and Android packages. The dashboard now includes **Media library** and a **Save offline** action on available downloads. The Android app combines the offline library, the supplied 5.1.1 phone utilities and a paired laptop dashboard.

The following 4.9 notes describe the server and dashboard used as the recovery baseline. For build details, see [Windows packaging](packaging/README.md) and [Android and media builds](media/README.md).

## Changes in 4.9

- **Anime Downloader** supports up to ten consecutive episodes per job. Set Last episode to zero for one. Review the release for each episode when multiple versions match. Subtitles (SRT) downloads separate captions where available. Captions burned into a video cannot be separated with this preset.
- **Screen recorder** uses the system picker and records video without audio on supported desktops. Stop to preview and save WebM locally. Closing discards unsaved video. The recorder stops at about 200 MB or 15 minutes.
- **Compress images** targets a KiB limit per still image. The tool reduces quality first and scales dimensions when necessary. **File converter** handles batch conversion between image formats, video formats, audio formats and video to audio.
- Press **?** for shortcuts. Search history by filename and date, filter by availability and sort by size or time. Retry failed downloads from the current window. Retry inputs stay in memory for up to 30 recent downloader jobs and are lost on reload.
- The previous guitar transcription accuracy issue is still open.

## Known issue with Guitar & Stem Studio

Some recordings produce inaccurate or empty guitar tabs. The 4.0.3 Windows package omits Basic Pitch weights and ONNX Runtime. Without a connected ML environment it can estimate just one pitch at a time from the entire mix. Stem separation can also fail silently. This issue is open. For now, try an isolated guitar recording, set BPM manually and check the output against the recording. Future work should compare known notes and chords, check the model and stem actually used, and report empty transcriptions clearly.

## Windows desktop in 4.9.0

Open GPT-Hub-4.9.0.exe. The Windows Forms window uses the installed Microsoft Edge WebView2 Runtime to display the same 56 tiles as the dashboard. The desktop engine processes requests over private pipes. There is no browser tab, URL to open, or listening server during normal desktop use. Settings, PDF editors and forms, workflows, the practice player, the clipboard and shelf, the five device tools and download history are in this window. Click a result to save it before it expires. Desktop favorites stay in the app profile. Workflow presets sync through the active Hub.

Phone sharing is off by default. Choose Phone sharing, select a trusted private network, and enable it to get a temporary address and pairing code. Stop sharing from the same control. The phone connection uses unencrypted HTTP and paired devices can access jobs and history. Use Settings to connect the optional ML environment and restart. Desktop webpage printing fetches public page assets without a listening proxy. It requires Chrome or Edge and may omit interactive content. Desktop download clips are cut after retrieval, so the full source must fit the size limit.

Starting with 4.0.4 the Hub keeps a local SQLite history of completed downloader files, including filenames, sizes and completion dates. History stores a hash of the source identifier. Retry links are stored separately with recent jobs. The list is shared by devices connected to that Hub. Temporary results expire after 30 minutes. Use History to delete a single item, a calendar day in server time, or the entire list. Deletion also removes the corresponding temporary output if available. Copies saved to another folder or device are unaffected. Earlier versions did not save a history.
