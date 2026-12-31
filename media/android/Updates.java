package io.github.evillwb.gpthub.media;

import android.content.*;
import android.content.pm.*;
import android.net.Uri;
import android.webkit.JavascriptInterface;
import java.io.*;
import java.util.Arrays;
import java.util.concurrent.*;
import okhttp3.*;
import org.json.*;

/** User-initiated Save As. Neither the page nor the manifest can supply an arbitrary URL. */
public final class Updates {
  static final int SAVE = 17;
  private final Main host;
  private final PackageInfo installed;
  private final SharedPreferences prefs;
  private final ExecutorService worker = Executors.newSingleThreadExecutor();
  private volatile Call call;
  private volatile boolean closed, canceled;
  private volatile String message = "";
  private volatile Release latest;
  private volatile File verified;
  private volatile String state = "idle";

  Updates(Main host) {
    this.host = host;
    prefs = host.getSharedPreferences("updates", Context.MODE_PRIVATE);
    try {
      installed =
          host.getPackageManager()
              .getPackageInfo(host.getPackageName(), PackageManager.GET_SIGNING_CERTIFICATES);
    } catch (PackageManager.NameNotFoundException e) {
      throw new IllegalStateException(e);
    }
    if (prefs.getBoolean("daily", false)
        && System.currentTimeMillis() - prefs.getLong("checked", 0) > TimeUnit.DAYS.toMillis(1))
      check();
  }

  @JavascriptInterface
  public String status() {
    try {
      Release entry = latest;
      return new JSONObject()
          .put("current", installed.versionName)
          .put(
              "available",
              entry != null && entry.code > installed.getLongVersionCode() ? entry.version : "")
          .put("daily", prefs.getBoolean("daily", false))
          .put("message", message)
          .put("state", state)
          .toString();
    } catch (JSONException e) {
      return "{}";
    }
  }

  @JavascriptInterface
  public void daily(boolean enabled) {
    prefs.edit().putBoolean("daily", enabled).apply();
    if (enabled) check();
  }

  private void copy(String resource, OutputStream out, int limit) throws IOException {
    Downloads.network(host);
    call = WebSource.CLIENT.newCall(new Request.Builder().url(Release.BASE + resource).build());
    if (closed || canceled) throw new IOException();
    try (Response response = call.execute()) {
      if (response.code() != 200 || response.body() == null) throw new IOException();
      InputStream in = response.body().byteStream();
      byte[] block = new byte[65536];
      int total = 0;
      for (int n; (n = in.read(block)) != -1; ) {
        if (closed || canceled || total + n > limit) throw new IOException();
        if (total / 1048576 != (total + n) / 1048576) {
          Downloads.network(host);
          message = "Downloading APK · " + ((total + n) / 1048576) + " MiB";
        }
        total += n;
        out.write(block, 0, n);
      }
    } finally {
      call = null;
    }
  }

  @JavascriptInterface
  public synchronized void check() {
    if (closed || !state.equals("idle")) return;
    canceled = false;
    state = "checking";
    message = "Checking GitHub…";
    worker.execute(
        () -> {
          try {
            ByteArrayOutputStream manifest = new ByteArrayOutputStream();
            copy("SHA256SUMS.txt", manifest, 131072);
            latest = Release.latest(manifest.toString("UTF-8"));
            prefs.edit().putLong("checked", System.currentTimeMillis()).apply();
            message =
                latest.code > installed.getLongVersionCode()
                    ? "Update available · " + latest.version
                    : "You have the latest published version or newer.";
          } catch (Exception e) {
            message =
                canceled
                    ? "Check canceled."
                    : "Cannot check GitHub. Check your connection and Wi-Fi setting.";
          }
          state = "idle";
        });
  }

  @JavascriptInterface
  public synchronized void download() {
    Release target = latest;
    if (closed
        || !state.equals("idle")
        || target == null
        || target.code <= installed.getLongVersionCode()) return;
    canceled = false;
    state = "downloading";
    message = "Downloading APK…";
    worker.execute(
        () -> {
          File tmp = null;
          try {
            tmp = File.createTempFile("hub-update-", ".apk", host.getCacheDir());
            try (OutputStream out = new FileOutputStream(tmp)) {
              copy(target.filename, out, 150 * 1024 * 1024);
            }
            message = "Verifying update…";
            target.verify(tmp);
            PackageInfo info =
                host.getPackageManager()
                    .getPackageArchiveInfo(tmp.getPath(), PackageManager.GET_SIGNING_CERTIFICATES);
            if (info == null
                || !installed.packageName.equals(info.packageName)
                || !target.version.equals(info.versionName)
                || target.code != info.getLongVersionCode()
                || info.signingInfo == null
                || !Arrays.equals(
                    installed.signingInfo.getApkContentsSigners(),
                    info.signingInfo.getApkContentsSigners())) throw new IOException();
            synchronized (this) {
              if (closed || canceled) throw new IOException();
              verified = tmp;
              state = "picking";
              message = "Verified. Choose where to save the APK.";
            }
            host.runOnUiThread(
                () -> {
                  if (closed) return;
                  try {
                    host.startActivityForResult(
                        new Intent(Intent.ACTION_CREATE_DOCUMENT)
                            .addCategory(Intent.CATEGORY_OPENABLE)
                            .setType("application/vnd.android.package-archive")
                            .putExtra(Intent.EXTRA_TITLE, target.filename),
                        SAVE);
                  } catch (Exception e) {
                    destination(null);
                  }
                });
          } catch (Exception e) {
            if (tmp != null) tmp.delete();
            message =
                canceled
                    ? "Download canceled."
                    : message.startsWith("Verifying")
                        ? "Update verification failed. Download discarded."
                        : "Download stopped. Check your connection, Wi-Fi setting and free space.";
            state = "idle";
          }
        });
  }

  @JavascriptInterface
  public void cancel() {
    canceled = true;
    Call active = call;
    if (active != null) active.cancel();
  }

  synchronized void destination(Uri uri) {
    if (closed || !state.equals("picking")) return;
    File file = verified;
    verified = null;
    if (uri == null) {
      file.delete();
      message = "Save canceled.";
      state = "idle";
      return;
    }
    state = "saving";
    message = "Saving verified APK…";
    worker.execute(
        () -> {
          try (InputStream in = new FileInputStream(file);
              OutputStream out = host.getContentResolver().openOutputStream(uri, "wt")) {
            if (out == null) throw new IOException();
            DocumentFiles.copy(in, out, () -> {});
            out.flush();
          } catch (Exception e) {
            message = "Could not save. Check for an incomplete file.";
            file.delete();
            state = "idle";
            return;
          }
          try (InputStream stored=host.getContentResolver().openInputStream(uri);
               InputStream expected=new FileInputStream(file)) {
            if(stored==null) throw new IOException();
            byte[] chunk=new byte[65536], reference=new byte[65536];
            DataInputStream original=new DataInputStream(expected);
            for(int n; (n=stored.read(chunk))!=-1;){
              original.readFully(reference,0,n);
              for(int i=0;i<n;i++)if(reference[i]!=chunk[i])throw new IOException();
            }
            if(original.read()!=-1)throw new IOException();
            message="Saved and verified. Open the APK in Files to update Hub.";
          } catch (Exception e) {
            message="Cannot verify the saved APK. Save again to a local folder before installing.";
          } finally {
            file.delete();
            state = "idle";
          }
        });
  }

  synchronized void close() {
    closed = true;
    cancel();
    if (verified != null) verified.delete();
    worker.shutdown();
  }
}
