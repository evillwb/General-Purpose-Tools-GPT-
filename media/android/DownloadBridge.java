package io.github.evillwb.gpthub.media;

import android.content.*;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.provider.DocumentsContract;
import android.webkit.JavascriptInterface;
import java.io.*;
import java.util.*;
import java.util.concurrent.*;
import org.json.*;

/** Only attached to the bundled library. Untrusted pages never receive a native bridge. */
public class DownloadBridge {
  private final Main host;
  private final ExecutorService inspector = Executors.newSingleThreadExecutor();
  private final Map<String, JSONObject> options = new ConcurrentHashMap<>();
  private volatile String review = "";
  private volatile int revision;
  private volatile WebSource current;
  private String share = "";
  private boolean requested;

  DownloadBridge(Main host) {
    this.host = host;
    Downloads.recover(host);
  }

  synchronized void accept(Intent intent) {
    if (intent == null) return;
    if (Intent.ACTION_SEND.equals(intent.getAction()) && "text/plain".equals(intent.getType())) {
      String text = intent.getStringExtra(Intent.EXTRA_TEXT);
      if (text != null) {
        share = text.substring(0, Math.min(text.length(), 83000));
        requested = true;
      }
    } else if ("hub.DOWNLOADS".equals(intent.getAction())) requested = true;
  }

  @JavascriptInterface
  public synchronized String shared() {
    if (!requested) return null;
    String text = share;
    share = "";
    requested = false;
    return text;
  }

  @JavascriptInterface
  public String jobs() {
    try {
      return Downloads.snapshot(host);
    } catch (Exception e) {
      return "";
    }
  }

  @JavascriptInterface
  public void wifi(boolean value) {
    Downloads.store(host).edit().putBoolean("wifi", value).commit();
  }

  @JavascriptInterface
  public void folder() {
    host.runOnUiThread(
        () -> {
          try {
            host.startActivityForResult(
                new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE)
                    .addFlags(
                        Intent.FLAG_GRANT_READ_URI_PERMISSION
                            | Intent.FLAG_GRANT_WRITE_URI_PERMISSION
                            | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION
                            | Intent.FLAG_GRANT_PREFIX_URI_PERMISSION),
                5);
          } catch (Exception e) {
            host.message("No folder picker available.");
          }
        });
  }

  void selected(Intent data) {
    try {
      Uri uri = data.getData();
      if (!DocumentsContract.isTreeUri(uri)) throw new IOException();
      host.getContentResolver()
          .takePersistableUriPermission(
              uri,
              data.getFlags()
                  & (Intent.FLAG_GRANT_READ_URI_PERMISSION
                      | Intent.FLAG_GRANT_WRITE_URI_PERMISSION));
      String name = DocumentsContract.getTreeDocumentId(uri).replaceFirst("^.*[:/]", "");
      Downloads.store(host)
          .edit()
          .putString("directory", uri.toString())
          .putString("directoryName", name.isEmpty() ? "Selected folder" : name)
          .apply();
    } catch (Exception e) {
      host.message("Choose a writable folder on this phone.");
    }
  }

  @JavascriptInterface
  public String preview(String input) {
    if (input.length() > 83000) return "Shorten the list of links.";
    final Set<String> links = new LinkedHashSet<>();
    for (String raw : input.split("\n")) {
      if (raw.trim().isEmpty()) continue;
      try {
        links.add(WebSource.checked(raw.trim()).toString());
      } catch (IOException e) {
        return e.getMessage();
      }
    }
    if (links.isEmpty() || links.size() > 10) return "Enter one to ten HTTPS links.";
    cancelPreview();
    final int token = revision;
    review = "";
    inspector.execute(
        () -> {
          JSONArray results = new JSONArray();
          for (String url : links) {
            if (token != revision) return;
            JSONObject row = new JSONObject();
            try {
              row.put("host", WebSource.checked(url).host());
              WebSource source =
                  new WebSource(
                      WebSource.CLIENT,
                      new WebSource.Monitor() {
                        public void check() throws IOException {
                          if (token != revision) throw new InterruptedIOException();
                          Downloads.network(host);
                        }

                        public void progress(long n, long total) {}
                      });
              current = source;
              JSONArray found = source.inspect(url), safe = new JSONArray();
              for (int i = 0; i < found.length(); i++) {
                JSONObject opt = found.getJSONObject(i).put("source", url);
                String id = UUID.randomUUID().toString();
                if (token != revision) return;
                options.put(id, opt);
                JSONObject visible = new JSONObject(opt.toString());
                visible.remove("source");
                visible.remove("link");
                safe.put(visible.put("token", id));
              }
              row.put("choices", safe);
            } catch (Exception e) {
              try {
                row.put(
                    "error",
                    e instanceof WebSource.Rejected ? e.getMessage() : Downloads.issue(host));
              } catch (JSONException ignored) {
              }
            }
            results.put(row);
          }
          if (token == revision) review = results.toString();
        });
    return "";
  }

  @JavascriptInterface
  public String reviewed() {
    return review;
  }

  @JavascriptInterface
  public void cancelPreview() {
    revision++;
    options.clear();
    review = "";
    WebSource source = current;
    if (source != null) source.cancel();
  }

  @JavascriptInterface
  public String enqueue(String batch) {
    try {
      Downloads.enqueue(host, new JSONArray(batch), options);
      if (Build.VERSION.SDK_INT >= 33
          && host.checkSelfPermission("android.permission.POST_NOTIFICATIONS")
              != PackageManager.PERMISSION_GRANTED)
        host.runOnUiThread(
            () ->
                host.requestPermissions(new String[] {"android.permission.POST_NOTIFICATIONS"}, 3));
      return "";
    } catch (Exception e) {
      return e.getMessage() == null ? "Unable to start download." : e.getMessage();
    }
  }

  @JavascriptInterface
  public String action(String id, String action) {
    try {
      Downloads.command(host, id, action);
      return "";
    } catch (Exception e) {
      return e.getMessage() == null ? "Cannot update task." : e.getMessage();
    }
  }

  void close() {
    cancelPreview();
    inspector.shutdownNow();
  }
}
