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
  private volatile FormatRetry retry;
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

  private WebSource inspectorSource(int token) {
    WebSource source =
        new WebSource(
            WebSource.CLIENT,
            new WebSource.Monitor() {
              public void check() throws IOException {
                if (token != revision) throw new InterruptedIOException();
                Downloads.network(host);
              }

              public void progress(String label, long n, long total) {}
            });
    current = source;
    return source;
  }

  private synchronized void publish(int token, String value) {
    if (token == revision) review = value;
  }

  @JavascriptInterface
  public String collection(String input) {
    if (input == null || input.trim().isEmpty() || input.length() > 83000)
      return "Paste a playlist link or a list of HTTPS links.";
    cancelPreview();
    final int token = revision;
    inspector.execute(
        () -> {
          if (token != revision) return;
          try {
            JSONObject result =
                Engine.isPlaylist(input.trim())
                    ? Engine.playlist(host, input.trim(), inspectorSource(token).monitor)
                    : new CollectionSource(inspectorSource(token)).load(input);
            publish(token, result.toString());
          } catch (Exception e) {
            try {
              String message =
                  e instanceof WebSource.Rejected || e instanceof WebSource.Temporary
                      ? e.getMessage()
                      : e instanceof JSONException
                          ? "Could not read the playlist."
                          : Downloads.issue(host);
              publish(token, new JSONObject().put("error", message).toString());
            } catch (JSONException ignored) {
            }
          }
        });
    return "";
  }

  @JavascriptInterface
  public String preview(String input) {
    return inspect(input, false);
  }

  @JavascriptInterface
  public String checkFormats(String input) {
    return inspect(input, true);
  }

  private String inspect(String input, boolean checkFormats) {
    if (input.length() > 83000) return "Shorten the list of links.";
    final Set<String> links = new LinkedHashSet<>();
    for (String raw : input.split("\n")) {
      if (raw.trim().isEmpty()) continue;
      try {
        links.add(WebSource.mediaLink(WebSource.checked(raw.trim())));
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
          Set<String> existing = new HashSet<>();
          try {
            for (JSONObject job : Downloads.rows(host)) {
              if (job.has("engine"))
                existing.add(job.optString("linkKey") + ":" + job.optString("engine"));
            }
          } catch (JSONException ignored) {
            // The final duplicate check still runs under the queue lock at submission.
          }
          for (String url : links) {
            if (token != revision) return;
            JSONObject row = new JSONObject();
            try {
              row.put("host", WebSource.checked(url).host());
              WebSource source = inspectorSource(token);
              JSONArray found = Engine.supports(url) ? Engine.options(url) : source.inspect(url),
                  safe = new JSONArray();
              JSONObject matches = null;
              if (checkFormats && links.size() == 1 && Engine.supports(url)) {
                JSONObject details = Engine.probe(host, url, source.monitor);
                row.put("title", details.getString("title"));
                matches = details.getJSONObject("matches");
              }
              String key = Downloads.duplicateKey(url);
              for (int i = 0; i < found.length(); i++) {
                JSONObject opt = found.getJSONObject(i).put("source", url);
                if (matches != null && !matches.has(opt.getString("engine"))) continue;
                String id = UUID.randomUUID().toString();
                if (token != revision) return;
                options.put(id, opt);
                JSONObject visible = new JSONObject(opt.toString());
                if (opt.has("engine") && existing.contains(key + ":" + opt.getString("engine")))
                  visible.put("duplicate", true);
                if (matches != null) {
                  JSONObject match = matches.getJSONObject(opt.getString("engine"));
                  visible.put("sourceQuality", match.getString("resolution"));
                  visible.put("sourceBytes", match.getLong("bytes"));
                }
                visible.remove("source");
                visible.remove("link");
                safe.put(visible.put("token", id));
              }
              row.put("choices", safe);
            } catch (Exception e) {
              try {
                row.put(
                    "error",
                    e instanceof WebSource.Rejected || e instanceof WebSource.Temporary
                        ? e.getMessage()
                        : Downloads.issue(host));
              } catch (JSONException ignored) {
              }
            }
            results.put(row);
          }
          publish(token, results.toString());
        });
    return "";
  }

  @JavascriptInterface
  public String reviewed() {
    return review;
  }

  @JavascriptInterface
  public synchronized void cancelPreview() {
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

  // Keep recovery separate from any playlist or pasted-link review in progress.
  @JavascriptInterface
  public synchronized String checkRetry(String id) {
    try {
      FormatRetry request = Downloads.reviewFormat(host, id);
      retry = request;
      inspector.execute(
          () -> {
            if (retry != request) return;
            try {
              WebSource.Monitor monitor =
                  new WebSource.Monitor() {
                    public void check() throws IOException {
                      if (retry != request) throw new InterruptedIOException();
                      Downloads.network(host);
                    }

                    public void progress(String label, long n, long total) {}
                  };
              JSONObject info = Engine.probe(host, request.link, monitor);
              request.prepare(info, Engine.options(request.link), Downloads.rows(host));
            } catch (Exception e) {
              String reason =
                  e instanceof WebSource.Rejected || e instanceof WebSource.Temporary
                      ? e.getMessage()
                      : Downloads.issue(host);
              request.result = "{\"error\":" + JSONObject.quote(reason) + "}";
            }
          });
      return "";
    } catch (Exception e) {
      return "Cannot check this task. Refresh Downloads and try again.";
    }
  }

  @JavascriptInterface
  public String retryResult() {
    FormatRetry request = retry;
    return request == null ? "" : request.result;
  }

  @JavascriptInterface
  public synchronized void cancelRetry() {
    retry = null;
  }

  @JavascriptInterface
  public synchronized String retryAs(String id, String engine) {
    if (retry == null || !retry.id.equals(id)) return "Check this task again.";
    try {
      Downloads.changeFormat(host, retry, engine);
      retry = null;
      return "";
    } catch (JSONException e) {
      return "Could not update the queue. Check storage and try again.";
    } catch (Exception e) {
      return e.getMessage() == null ? "Unable to retry." : e.getMessage();
    }
  }

  void close() {
    cancelRetry();
    cancelPreview();
    inspector.shutdownNow();
  }
}
