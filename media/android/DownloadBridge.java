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
  private volatile LinkReview batch;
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
    return inspect(input, false, false);
  }

  @JavascriptInterface
  public String checkFormats(String input) {
    return inspect(input, true, false);
  }

  @JavascriptInterface
  public String chapters(String input) {
    return inspect(input, false, true);
  }

  private String inspect(String input, boolean checkFormats, boolean chapters) {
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
    final LinkReview page = new LinkReview(links.size());
    batch = page;
    inspector.execute(
        () -> {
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
              okhttp3.HttpUrl parsed = WebSource.checked(url);
              boolean comic = chapters || WebSource.comicSite(parsed);
              boolean video = !comic && Engine.supports(url);
              JSONArray found;
              if (comic) {
                String slug = parsed.encodedPath().replaceAll("[^a-zA-Z0-9.-]+","-").replaceAll("^-|-$","");
                if (slug.length()>48) slug=slug.substring(slug.length()-48);
                String suffix=Downloads.duplicateKey(url).replaceAll("[^a-zA-Z0-9]","").substring(0,8);
                found = new JSONArray().put(new JSONObject().put("comic",true)
                    .put("link",url).put("quality","Manga chapter · CBZ")
                    .put("name","Chapter-"+slug+"-"+suffix+".cbz")
                    .put("type","application/vnd.comicbook+zip").put("size",-1));
              } else found = video ? Engine.options(url) : source.inspect(url);
              JSONObject matches = null;
              if (checkFormats && video) {
                JSONObject details = Engine.probe(host, url, source.monitor);
                row.put("title", details.getString("title"));
                matches = details.getJSONObject("matches");
              }
              if (token != revision) return;
              page.add(row, url, Downloads.duplicateKey(url), found, matches, existing);
            } catch (Exception e) {
              if (token != revision) return;
              try {
                page.error(
                    row,
                    e instanceof WebSource.Rejected || e instanceof WebSource.Temporary
                        ? e.getMessage()
                        : Downloads.issue(host));
              } catch (JSONException ignored) {
              }
            }
          }
        });
    return "";
  }

  @JavascriptInterface
  public String reviewed() {
    LinkReview page = batch;
    return page == null ? review : page.result();
  }

  @JavascriptInterface
  public synchronized void finishPreview() {
    if (batch == null || !batch.finish()) return;
    revision++;
    WebSource source = current;
    if (source != null) source.cancel();
  }

  @JavascriptInterface
  public synchronized void cancelPreview() {
    revision++;
    batch = null;
    review = "";
    WebSource source = current;
    if (source != null) source.cancel();
  }

  @JavascriptInterface
  public String enqueue(String batch) {
    try {
      LinkReview page = this.batch;
      if (page == null) return "Refresh the preview first.";
      Downloads.enqueue(host, new JSONArray(batch), page.choices());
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

  private final ExecutorService watches = Executors.newSingleThreadExecutor();
  private volatile String watchToken="", watchResult="";
  private volatile WebSource watchSource;

  @JavascriptInterface
  public synchronized String checkSeries(String link){
    if (link==null || link.length()>4096 || (!watchToken.isEmpty() && watchResult.isEmpty())) return "";
    final String token=UUID.randomUUID().toString();
    watchToken=token;
    watchResult="";
    watches.execute(()->{
      WebSource source=new WebSource(WebSource.CLIENT,new WebSource.Monitor(){
        public void check() throws IOException{
          if(Thread.currentThread().isInterrupted())throw new InterruptedIOException();
          Downloads.network(host);
        }
        public void progress(String label,long n,long total){}
      });
      watchSource=source;
      try(okhttp3.Response r=source.open(link,0,"")){
        okhttp3.HttpUrl base=r.request().url();
        org.jsoup.nodes.Document doc=org.jsoup.Jsoup.parse(source.boundedText(r,true),base.toString());
        java.util.regex.Pattern pattern=java.util.regex.Pattern.compile("(?i)\\bch(?:apter)?[\\s._:#/-]*(\\d{1,7}(?:\\.\\d{1,4})?)\\b");
        double highest=-1;
        JSONObject latest=null;
        for(org.jsoup.nodes.Element a:doc.select("a[href]")){
          okhttp3.HttpUrl target;
          try{target=WebSource.checked(a.absUrl("href"));}catch(IOException e){continue;}
          if(!base.host().equals(target.host())||target.toString().length()>4096)continue;
          java.util.regex.Matcher m=pattern.matcher(a.text()+" "+target.encodedPath());
          if(m.find()&&Double.parseDouble(m.group(1))>highest){
            highest=Double.parseDouble(m.group(1));
            latest=new JSONObject().put("chapter",m.group(1)).put("link",target.toString());
          }
        }
        if(latest==null)throw new IOException();
        watchResult=latest.toString();
      }catch(Exception e){watchResult="{\"error\":\"No readable public chapters. Check the series page and connection.\"}";}
    });
    return token;
  }

  @JavascriptInterface
  public String seriesResult(String token){
    return watchToken.equals(token)?watchResult:"";
  }

  void close() {
    watches.shutdownNow();
    if(watchSource!=null)watchSource.cancel();
    cancelRetry();
    cancelPreview();
    inspector.shutdownNow();
  }
}
