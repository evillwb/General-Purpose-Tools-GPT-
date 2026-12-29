package io.github.evillwb.gpthub.media;

import android.content.*;
import android.media.*;
import android.net.Uri;
import android.util.Base64;
import android.webkit.JavascriptInterface;
import com.otaliastudios.transcoder.*;
import com.otaliastudios.transcoder.common.TrackStatus;
import com.otaliastudios.transcoder.source.*;
import com.otaliastudios.transcoder.strategy.*;
import java.io.*;
import java.util.concurrent.*;
import org.json.*;

/** Only the packaged page gets this bridge. Content URIs always come from the system picker. */
public final class Editor {
  final Main host;
  private final ExecutorService worker = Executors.newSingleThreadExecutor();
  private Uri picked, source, saved;
  private File input, result;
  private OutputStream stream;
  private String state = "idle", message = "", name = "", mime = "", outName = "";
  private long duration, expected;
  private boolean audio, closed;
  private int width, height, rate, progress;
  private Future<Void> running;

  Editor(Main host) {
    this.host = host;
    File[] stale = host.getCacheDir().listFiles((d, n) -> n.startsWith("hub-edit-"));
    if (stale != null)
      for (File f : stale)
        if (f.lastModified() < System.currentTimeMillis() - 86400000L) f.delete();
  }

  synchronized void picked(Uri uri) {
    picked = uri;
  }

  private boolean busy() {
    return state.matches("reading|encoding|choosing|saving");
  }

  private void outputCleanup() {
    if (result != null) result.delete();
    result = null;
    saved = null;
  }

  private void clear() {
    try {
      if (stream != null) stream.close();
    } catch (IOException ignored) {
    }
    stream = null;
    if (input != null) input.delete();
    input = null;
    source = null;
    outputCleanup();
    state = "idle";
    message = "";
    duration = 0;
    progress = 0;
    width = height = rate = 0;
    audio = false;
  }

  @JavascriptInterface
  public synchronized void reset() {
    if (!busy()) clear();
  }

  @JavascriptInterface
  public synchronized String status() {
    try {
      return new JSONObject()
          .put("state", state)
          .put("message", message)
          .put("duration", duration)
          .put("width", width)
          .put("height", height)
          .put("audio", audio)
          .put("progress", progress)
          .put("name", outName)
          .put("bytes", result == null ? 0 : result.length())
          .put("share", saved != null)
          .toString();
    } catch (JSONException e) {
      return "{}";
    }
  }

  // Library blobs live in WebView IndexedDB. Stage them in bounded chunks, never a full base64
  // string.
  @JavascriptInterface
  public synchronized boolean begin(long size) {
    if (busy() || closed) return false;
    clear();
    if (size <= 0 || size > host.getCacheDir().getUsableSpace() - 33554432L) return false;
    try {
      expected = size;
      input = File.createTempFile("hub-edit-", ".input", host.getCacheDir());
      stream = new FileOutputStream(input);
      state = "copying";
      return true;
    } catch (IOException e) {
      clear();
      return false;
    }
  }

  @JavascriptInterface
  public synchronized boolean append(String data) {
    if (stream == null || data.length() > 524288) return false;
    try {
      stream.write(Base64.decode(data, Base64.NO_WRAP));
      return input.length() <= expected;
    } catch (Exception e) {
      clear();
      return false;
    }
  }

  private static int number(MediaMetadataRetriever probe, int key) {
    try {
      return Integer.parseInt(probe.extractMetadata(key));
    } catch (NumberFormatException e) {
      return 0;
    }
  }

  @JavascriptInterface
  public synchronized boolean inspect(String filename, boolean library) {
    if (busy() || closed) return false;
    if (library) {
      if (stream == null || input.length() != expected) return false;
      try {
        stream.close();
      } catch (IOException e) {
        clear();
        return false;
      }
      stream = null;
    } else {
      clear();
      if (picked == null) return false;
      source = picked;
      picked = null;
    }
    name = filename.replaceFirst("\\.[^.]+$", "").replaceAll("[^\\p{L}\\p{N} ._()-]", "_").trim();
    if (name.isEmpty()) name = "Media";
    name = name.substring(0, Math.min(name.length(), 60));
    state = "reading";
    final Uri uri = source;
    final File local = input;
    worker.execute(
        () -> {
          MediaMetadataRetriever probe = new MediaMetadataRetriever();
          try {
            if (uri != null) probe.setDataSource(host, uri);
            else
              try (FileInputStream in = new FileInputStream(local)) {
                probe.setDataSource(in.getFD());
              }
            long ms =
                Long.parseLong(probe.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION));
            boolean sound =
                "yes".equals(probe.extractMetadata(MediaMetadataRetriever.METADATA_KEY_HAS_AUDIO));
            int w = number(probe, MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH);
            int h = number(probe, MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT);
            int rotation = number(probe, MediaMetadataRetriever.METADATA_KEY_VIDEO_ROTATION);
            int bps = number(probe, MediaMetadataRetriever.METADATA_KEY_BITRATE);
            if (ms < 100 || (!sound && (w <= 0 || h <= 0))) throw new IOException();
            synchronized (this) {
              if (closed) return;
              audio = sound;
              duration = ms;
              rate = bps;
              width = rotation % 180 == 0 ? w : h;
              height = rotation % 180 == 0 ? h : w;
              state = "ready";
            }
          } catch (Exception e) {
            synchronized (this) {
              clear();
              message = "Cannot read this file. Try a local, unprotected video or audio file.";
            }
          } finally {
            try {
              probe.release();
            } catch (Exception ignored) {
            }
          }
        });
    return true;
  }

  private EditPlan plan(String mode, long from, long to, boolean mute) {
    return new EditPlan(duration, audio, width, height, rate, mode, from, to, mute);
  }

  @JavascriptInterface
  public synchronized String estimate(String mode, long from, long to, boolean mute) {
    try {
      EditPlan p = plan(mode, from, to, mute);
      return new JSONObject()
          .put("bytes", p.estimate)
          .put("width", p.width)
          .put("height", p.height)
          .toString();
    } catch (Exception e) {
      return "{}";
    }
  }

  private TrackStrategy videoStrategy(EditPlan p) {
    if (p.width == 0) return new RemoveTrackStrategy();
    return (formats, out) -> {
      MediaFormat in = formats.get(0);
      int fps =
          in.containsKey(MediaFormat.KEY_FRAME_RATE)
              ? in.getInteger(MediaFormat.KEY_FRAME_RATE)
              : 30;
      out.setString(MediaFormat.KEY_MIME, MediaFormat.MIMETYPE_VIDEO_AVC);
      out.setInteger(MediaFormat.KEY_WIDTH, p.width);
      out.setInteger(MediaFormat.KEY_HEIGHT, p.height);
      out.setInteger(MediaFormat.KEY_ROTATION, 0);
      out.setInteger(MediaFormat.KEY_FRAME_RATE, Math.min(p.fps, fps > 0 ? fps : 30));
      out.setInteger(MediaFormat.KEY_BIT_RATE, p.videoRate);
      out.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL, 2);
      out.setInteger(
          MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface);
      return TrackStatus.COMPRESSING;
    };
  }

  @JavascriptInterface
  public synchronized String exportClip(String mode, long from, long to, boolean mute) {
    if (!state.equals("ready") || closed) return "Choose a file first.";
    try {
      EditPlan p = plan(mode, from, to, mute);
      if (p.estimate > host.getCacheDir().getUsableSpace() - 33554432L)
        return "Free more space or choose a shorter clip.";
      result = File.createTempFile("hub-edit-", p.suffix, host.getCacheDir());
      mime = p.mime;
      outName = name + "-edited" + p.suffix;
      DataSource raw =
          source != null
              ? new UriDataSource(host, source)
              : new FilePathDataSource(input.getPath());
      TrimDataSource clip =
          new TrimDataSource(raw, p.startUs, p.tailUs) {
            @Override
            public double[] getLocation() {
              return null;
            }
          };
      progress = 0;
      message = "";
      state = "encoding";
      host.keepAwake(true);
      File file = result;
      running =
          Transcoder.into(file.getPath())
              .addDataSource(clip)
              .setVideoTrackStrategy(videoStrategy(p))
              .setAudioTrackStrategy(
                  p.sound
                      ? DefaultAudioStrategy.builder().bitRate(128000).build()
                      : new RemoveTrackStrategy())
              .setListener(
                  new TranscoderListener() {
                    public void onTranscodeProgress(double value) {
                      synchronized (Editor.this) {
                        if (result == file && state.equals("encoding"))
                          progress = Math.max(progress, Math.min(99, (int) (value * 100)));
                      }
                    }

                    // Wait for the Future below so the muxer has released the file before it is
                    // exposed.
                    public void onTranscodeCompleted(int code) {}

                    public void onTranscodeCanceled() {}

                    public void onTranscodeFailed(Throwable error) {}
                  })
              .transcode();
      Future<Void> task = running;
      worker.execute(() -> complete(task, file, p));
      return "";
    } catch (IllegalArgumentException e) {
      if (state.equals("encoding")) failed("Could not start the encoder.");
      return e.getMessage() == null ? "Unsupported settings." : e.getMessage();
    } catch (Exception e) {
      failed("Could not start the encoder.");
      return message;
    }
  }

  private void complete(Future<Void> task, File file, EditPlan p) {
    boolean valid = false;
    try {
      task.get();
      MediaExtractor check = new MediaExtractor();
      try {
        check.setDataSource(file.getPath());
        boolean sound = false, video = false;
        for (int i = 0; i < check.getTrackCount(); i++) {
          check.selectTrack(i);
          check.seekTo(0, MediaExtractor.SEEK_TO_CLOSEST_SYNC);
          if (check.getSampleTime() < 0) throw new IOException("Missing media samples.");
          check.unselectTrack(i);
          String type = check.getTrackFormat(i).getString(MediaFormat.KEY_MIME);
          if (MediaFormat.MIMETYPE_VIDEO_AVC.equals(type)) video = true;
          if (MediaFormat.MIMETYPE_AUDIO_AAC.equals(type)) sound = true;
        }
        valid = file.length() > 0 && video == (p.width > 0) && sound == p.sound;
      } finally {
        check.release();
      }
    } catch (Exception ignored) {
    }
    synchronized (this) {
      if (task != running || closed) return;
      running = null;
      if (!valid)
        failed("Encoding failed. Check free space, try a smaller preset or choose another file.");
      else {
        state = "done";
        progress = 100;
        host.keepAwake(false);
      }
    }
  }

  private void failed(String reason) {
    host.keepAwake(false);
    outputCleanup();
    state = "ready";
    message = reason;
  }

  @JavascriptInterface
  public synchronized void cancel() {
    if (state.equals("encoding") && running != null) {
      running.cancel(true);
      running = null;
      failed("Export canceled.");
    }
  }

  @JavascriptInterface
  public synchronized void again() {
    if (state.equals("done")) failed("");
  }

  @JavascriptInterface
  public synchronized void save() {
    if (!state.equals("done")) return;
    state = "choosing";
    message = "";
    host.runOnUiThread(
        () -> {
          try {
            host.startActivityForResult(
                new Intent(Intent.ACTION_CREATE_DOCUMENT)
                    .addCategory(Intent.CATEGORY_OPENABLE)
                    .setType(mime)
                    .putExtra(Intent.EXTRA_TITLE, outName),
                7);
          } catch (Exception e) {
            destination(null);
            host.message("No document picker available.");
          }
        });
  }

  synchronized void destination(Uri uri) {
    if (!state.equals("choosing")) return;
    if (uri == null || uri.equals(source)) {
      state = "done";
      message = uri == null ? "" : "Choose a separate output file.";
      return;
    }
    state = "saving";
    final File file = result;
    worker.execute(
        () -> {
          boolean ok = false;
          try {
            try (InputStream in = new FileInputStream(file);
                OutputStream out = host.getContentResolver().openOutputStream(uri, "wt")) {
              byte[] buffer = new byte[131072];
              for (int n; (n = in.read(buffer)) != -1; ) out.write(buffer, 0, n);
            }
            ok = true;
          } catch (Exception ignored) {
          }
          synchronized (this) {
            if (closed) {
              file.delete();
              return;
            }
            if (ok) saved = uri;
            state = "done";
            message = ok ? "Copy saved." : "Save failed. Check space and choose another location.";
          }
        });
  }

  @JavascriptInterface
  public synchronized void share() {
    if (saved == null || !state.equals("done")) return;
    Uri uri = saved;
    Intent send =
        new Intent(Intent.ACTION_SEND)
            .setType(mime)
            .putExtra(Intent.EXTRA_STREAM, uri)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
    send.setClipData(ClipData.newRawUri("Edited media", uri));
    host.runOnUiThread(
        () -> {
          try {
            host.startActivity(Intent.createChooser(send, "Share edited copy"));
          } catch (Exception e) {
            host.message("Unable to share. Try sharing from Files.");
          }
        });
  }

  synchronized void close() {
    closed = true;
    cancel();
    if (!state.equals("saving")) clear();
    else if (input != null) input.delete();
    worker.shutdown();
  }
}
