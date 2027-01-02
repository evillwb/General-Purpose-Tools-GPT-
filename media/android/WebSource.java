package io.github.evillwb.gpthub.media;

import java.io.*;
import java.net.*;
import java.util.*;
import java.util.concurrent.TimeUnit;
import java.util.regex.*;
import okhttp3.*;
import org.json.*;
import org.jsoup.Jsoup;
import org.jsoup.nodes.*;

/** Unauthenticated public files and progressive media explicitly exposed by a page. */
final class WebSource {
  static class Temporary extends IOException {
    Temporary(String reason) {
      super(reason);
    }
  }

  static class Rejected extends IOException {
    Rejected(String reason) {
      super(reason);
    }
  }

  static boolean publicAddress(InetAddress ip) {
    if (ip.isAnyLocalAddress()
        || ip.isLoopbackAddress()
        || ip.isLinkLocalAddress()
        || ip.isSiteLocalAddress()
        || ip.isMulticastAddress()) return false;
    byte[] b = ip.getAddress();
    int x = b[0] & 255, y = b[1] & 255, z = b[2] & 255;
    if (b.length == 16)
      return (x & 224) == 32
          && !(x == 32 && y == 2)
          && !(x == 32 && y == 1 && (z == 0 || (z == 13 && (b[3] & 255) == 184)));
    return x != 0
        && x < 224
        && !(x == 100 && y >= 64 && y <= 127)
        && !(x == 192 && (y == 0 || y == 88 && z == 99))
        && !(x == 198 && (y == 18 || y == 19 || y == 51 && z == 100))
        && !(x == 203 && y == 0 && z == 113);
  }

  static HttpUrl checked(String raw) throws Rejected {
    HttpUrl url = HttpUrl.parse(raw);
    if (raw.length() > 8192
        || url == null
        || !url.isHttps()
        || url.port() != 443
        || !url.username().isEmpty()
        || !url.password().isEmpty())
      throw new Rejected("Use a public HTTPS link without credentials.");
    String host = url.host();
    if (host.equals("localhost") || host.endsWith(".local") || host.endsWith(".localhost"))
      throw new Rejected("Private addresses are unavailable.");
    if (host.matches("[0-9.]+") || host.contains(":")) {
      try {
        if (!publicAddress(InetAddress.getByName(host)))
          throw new Rejected("Private address blocked.");
      } catch (UnknownHostException e) {
        throw new Rejected("Invalid host.");
      }
    }
    return url.newBuilder().fragment(null).build();
  }

  static boolean videoSite(HttpUrl url) {
    if (url.encodedPath().matches("(?i).*\\.(mp4|mov|webm|mp3|m4a|zip|pdf|cbz|mkv|flac|wav|ogg|aac|opus|m4v)$")) return false;
    return url.host().matches("([a-z0-9-]+\\.)*(youtube\\.com|youtube-nocookie\\.com|youtu\\.be|x\\.com|twitter\\.com|facebook\\.com|fb\\.watch|instagram\\.com|pornhub\\.(com|org|net)|tiktok\\.com|reddit\\.com|redd\\.it|xhamster\\d*\\.(com|one|desi)|xhms\\.pro|xhday\\.com|xhvid\\.com|vimeo\\.com|dailymotion\\.com|dai\\.ly|bilibili\\.com|b23\\.tv|twitch\\.tv|streamable\\.com|xvideos\\.com|xnxx\\.com|redgifs\\.com|rumble\\.com|(?:ies)?douyin\\.com|missav\\.(com|ws|ai|tv|live|plus|is)|bilibili\\.tv|pinterest\\.com|pin\\.it|tumblr\\.com|weibo\\.(com|cn)|kuaishou\\.com|kwai\\.com|snapchat\\.com|odysee\\.com|bluesky\\.social|bsky\\.app|t\\.co|fb\\.me|vk\\.com|coub\\.com|ted\\.com|imgur\\.com|v\\.qq\\.com|xiaohongshu\\.com|xhslink\\.com)");
  }

  static boolean comicSite(HttpUrl url) {
    return url.host().matches("(www\\.)?(nhentai\\.net|mangafire\\.to)") &&
        !url.encodedPath().matches("(?i).*\\.(cbz|zip|pdf|jpg|webp|png)$");
  }

  static boolean landing(HttpUrl url) {
    return url.host().matches("([a-z0-9-]+\\.)*pornhub\\.(com|org|net)")
        && url.encodedPath().equals("/view_video.php");
  }

  // Use the same public, redirect-validated client as direct downloads. No WebView
  // access, browser cookies, authentication, or second attempt after a refusal.
  byte[] landingPage(HttpUrl page) throws IOException {
    try (Response response = open(page.toString(), 0, "")) {
      HttpUrl result = response.request().url();
      if (!landing(result) || !Objects.equals(page.queryParameter("viewkey"), result.queryParameter("viewkey"))
          || !page(mime(response)) || response.code()!=200)
        throw new Rejected("This video redirected to another page. Check public access.");
      byte[] html=response.peekBody(4194305).bytes();
      if (html.length>4194304) throw new Rejected("Video page exceeds 4 MB.");
      return html;
    }
  }

  // Collapse alternate public share URLs without rewriting arbitrary signed file URLs.
  static String mediaLink(HttpUrl url) throws Rejected {
    String host = url.host();
    List<String> path = url.pathSegments();
    if ((host.equals("onlyfans.com") || host.equals("www.onlyfans.com"))
        && url.encodedPath().equals("/"))
      throw new Rejected("OnlyFans homepages are not videos. Use a direct public file. Subscription posts are unsupported.");
    if (host.matches("((www|m)\\.)?(ies)?douyin\\.com")) {
      String id = url.queryParameter("modal_id");
      if (id != null && id.matches("[0-9]{5,25}")) return "https://www.douyin.com/video/" + id;
      if (path.size()>2 && path.get(0).equals("share") && path.get(1).equals("video") && path.get(2).matches("[0-9]{5,25}"))
        return "https://www.douyin.com/video/"+path.get(2);
    }
    // The single-video extractor requires viewkey as the first parameter.
    // Keep the original HTTPS authority, including regional domains.
    if (host.matches("([a-z0-9-]+\\.)*pornhub\\.(com|org|net)")
        && url.encodedPath().matches("/(view_video\\.php|video/show)/?")) {
      HttpUrl page = url.newBuilder().encodedQuery(
          url.encodedQuery() == null ? "" : url.encodedQuery().replace("&amp;", "&")).build();
      List<String> keys = page.queryParameterValues("viewkey");
      if (keys.size() != 1 || keys.get(0) == null || !keys.get(0).matches("[a-z0-9]{1,128}"))
        throw new Rejected("Copy a complete Pornhub video page link with one valid viewkey.");
      return page.newBuilder().encodedPath("/view_video.php").query(null)
          .addQueryParameter("viewkey", keys.get(0)).build().toString();
    }
    if (host.matches("(.+\\.)?(youtube\\.com|youtu\\.be|youtube-nocookie\\.com)")) {
      String id = null;
      if (host.equals("youtu.be") || host.equals("www.youtu.be")) id = path.get(0);
      else if (path.get(0).equals("watch")) id = url.queryParameter("v");
      else if (path.size() > 1 && path.get(0).matches("shorts|embed|live|v")) id = path.get(1);
      if (id != null && id.matches("[a-zA-Z0-9_-]{11}"))
        return "https://www.youtube.com/watch?v=" + id;
    }
    if (host.matches("(www\\.|mobile\\.)?(x|twitter)\\.com")
        && path.size() >= 3
        && path.get(0).matches("[a-zA-Z0-9_]+")
        && path.get(1).equals("status")
        && path.get(2).matches("[0-9]+")
        && (path.size() == 3 || path.size() == 4 && path.get(3).isEmpty()))
      return "https://x.com/" + path.get(0) + "/status/" + path.get(2);
    if (host.matches("(www\\.)?instagram\\.com")
        && path.size() >= 2
        && path.get(0).matches("reel|reels|p|tv")
        && path.get(1).matches("[a-zA-Z0-9_-]+")
        && url.queryParameter("img_index") == null
        && (path.size() == 2 || path.size() == 3 && path.get(2).isEmpty()))
      return "https://www.instagram.com/"
          + (path.get(0).equals("reels") ? "reel" : path.get(0))
          + "/"
          + path.get(1)
          + "/";
    if (host.matches("(m|mobile|www)\\.facebook\\.com")
        && path.size() >= 2
        && path.get(0).equals("reel")
        && path.get(1).matches("[0-9]+")) return "https://www.facebook.com/reel/" + path.get(1);
    return url.toString();
  }

  // Apply the check to the addresses used for the actual connection, including redirects.
  static final OkHttpClient CLIENT =
      new OkHttpClient.Builder()
          .proxy(Proxy.NO_PROXY)
          .dns(
              host -> {
                List<InetAddress> addresses = Dns.SYSTEM.lookup(host);
                for (InetAddress ip : addresses)
                  if (!publicAddress(ip)) throw new UnknownHostException("Private address");
                return addresses;
              })
          .followRedirects(false)
          .followSslRedirects(false)
          .retryOnConnectionFailure(false)
          .connectTimeout(12, TimeUnit.SECONDS)
          .readTimeout(25, TimeUnit.SECONDS)
          .build();

  interface Monitor {
    void check() throws IOException;

    void progress(String label, long n, long total);

    default void stage(String label) throws Exception {}
  }

  private final OkHttpClient client;
  final Monitor monitor;
  private volatile Call current;

  WebSource(OkHttpClient client, Monitor monitor) {
    this.client = client;
    this.monitor = monitor;
  }

  void cancel() {
    Call active = current;
    if (active != null) active.cancel();
  }

  Response open(String link, long start, String validator) throws IOException {
    for (int hop = 0; hop <= 5; hop++) {
      monitor.check();
      HttpUrl target = checked(link);
      Request.Builder request =
          new Request.Builder()
              .url(target)
              .header("Accept-Encoding", "identity")
              .header("User-Agent", "GPT-Hub-Android/5.2");
      if (start > 0) request.header("Range", "bytes=" + start + "-").header("If-Range", validator);
      current = client.newCall(request.build());
      Response r = current.execute();
      if (r.isRedirect()) {
        String next = r.header("Location");
        r.close();
        HttpUrl resolved = next == null ? null : target.resolve(next);
        if (resolved == null) throw new Rejected("Invalid redirect.");
        link = resolved.toString();
        continue;
      }
      int status = r.code();
      if (status == 200 || status == 206) return r;
      r.close();
      // The saved offset may have become stale. Request a complete response once.
      if (status == 416 && start > 0) {
        start = 0;
        validator = "";
        continue;
      }
      if (status == 403 && landing(target))
        throw new Rejected("This site refused the public page (403). Hub cannot use browser sessions. Use a download link provided by the site.");
      if (status == 429)
        throw new Rejected("The site is rate limiting requests. Wait before trying again.");
      if (status >= 500 || status == 408)
        throw new Temporary("Server returned " + status + ". Try again later.");
      throw new Rejected("Server returned " + status + ". Check access or refresh the link.");
    }
    throw new Rejected("Too many redirects.");
  }

  static String mime(Response r) {
    return r.header("Content-Type", "application/octet-stream")
        .split(";", 2)[0]
        .trim()
        .toLowerCase(Locale.ROOT);
  }

  static boolean page(String type) {
    return type.equals("text/html") || type.equals("application/xhtml+xml");
  }

  static boolean manifest(String type, HttpUrl url) {
    return type.contains("mpegurl")
        || type.contains("dash+xml")
        || url.encodedPath().matches("(?i).*\\.(m3u8|mpd)$");
  }

  static String ext(String type) {
    switch (type) {
      case "video/mp4":
        return "mp4";
      case "video/webm":
        return "webm";
      case "audio/mpeg":
        return "mp3";
      case "audio/mp4":
        return "m4a";
      case "audio/ogg":
        return "ogg";
      case "audio/wav":
        return "wav";
      case "audio/flac":
        return "flac";
      case "audio/aac":
        return "aac";
      case "application/pdf":
        return "pdf";
      case "image/jpeg":
        return "jpg";
      case "image/png":
        return "png";
      case "application/zip":
        return "zip";
      default:
        return "";
    }
  }

  static String name(Response r, String type) {
    HttpUrl url = r.request().url();
    String name = url.pathSegments().get(url.pathSize() - 1);
    Matcher m =
        Pattern.compile("(?i)filename=\"?([^\";]+)").matcher(r.header("Content-Disposition", ""));
    if (m.find()) name = m.group(1);
    name = name.replaceAll("[^\\p{L}\\p{N} ._()-]", "_").replaceAll("^[ .]+|[ .]+$", "");
    if (name.isEmpty()) name = "Download";
    if (name.length() > 112) name = name.substring(name.length() - 112);
    String extension = ext(type);
    if (!extension.isEmpty() && !name.toLowerCase(Locale.ROOT).endsWith("." + extension))
      name += "." + extension;
    return name;
  }

  static JSONObject option(Response r, String quality, boolean embedded) throws Exception {
    String type = mime(r);
    HttpUrl url = r.request().url();
    if (page(type) || manifest(type, url) || type.contains("application/x-mpegurl"))
      throw new Rejected("Use a direct file or a public post with a downloadable video.");
    if (embedded
        && !type.startsWith("video/")
        && !type.startsWith("audio/")
        && !type.equals("application/octet-stream"))
      throw new Rejected("No video or audio stream.");
    if (!"identity".equalsIgnoreCase(r.header("Content-Encoding", "identity")))
      throw new Rejected("Unsupported transfer encoding.");
    return new JSONObject()
        .put("link", url.toString())
        .put("host", url.host())
        .put("name", name(r, type))
        .put("size", r.body().contentLength())
        .put("type", type)
        .put("quality", quality);
  }

  static void candidate(Map<String, String> urls, String raw, String label) {
    if (urls.size() >= 8 || raw.isEmpty()) return;
    try {
      String target = checked(raw).toString();
      if (!urls.containsKey(target)) urls.put(target, label.length() > 45 ? "Original" : label);
    } catch (Rejected ignored) {
    }
  }

  static void structured(Object item, Map<String, String> urls, int depth) {
    if (depth > 5 || urls.size() >= 8) return;
    if (item instanceof JSONArray) {
      JSONArray list = (JSONArray) item;
      for (int i = 0; i < Math.min(40, list.length()); i++)
        structured(list.opt(i), urls, depth + 1);
    } else if (item instanceof JSONObject) {
      JSONObject node = (JSONObject) item;
      if (node.optString("@type").matches("VideoObject|AudioObject"))
        candidate(urls, node.optString("contentUrl"), "Original");
      for (String key : new String[] {"@graph", "video", "audio", "mainEntity"})
        structured(node.opt(key), urls, depth + 1);
    }
  }

  private String boundedText(Response response) throws IOException {
    return boundedText(response, false);
  }

  String boundedText(Response response, boolean requireComplete) throws IOException {
    ByteArrayOutputStream text = new ByteArrayOutputStream();
    InputStream in = response.body().byteStream();
    byte[] buf = new byte[16384];
    int limit = 2097152;
    for (int n;
        text.size() < limit
            && (n = in.read(buf, 0, Math.min(buf.length, limit - text.size()))) != -1; ) {
      monitor.check();
      text.write(buf, 0, n);
    }
    if (requireComplete && text.size() == limit && in.read() != -1)
      throw new Rejected("Playlist exceeds 2 MB. Paste a shorter list of links.");
    return text.toString("UTF-8");
  }

  private JSONObject api(HttpUrl base, String path) throws IOException {
    String id = base.encodedPath().replaceFirst("/$", "").replaceFirst("^.*/", "");
    String target = base.newBuilder().encodedPath(path + id).query(null).build().toString();
    try (Response response = open(target, 0, "")) {
      if (!mime(response).contains("json")) return null;
      return new JSONObject(boundedText(response));
    } catch (JSONException e) {
      return null;
    }
  }

  private void mastodon(HttpUrl base, Map<String, String> urls) throws IOException {
    JSONObject post;
    try {
      post = api(base, "/api/v1/statuses/");
    } catch (IOException e) {
      return;
    }
    if (post == null) return;
    if (!"public".equals(post.optString("visibility")))
      throw new Rejected("Only public posts are supported.");
    JSONArray media = post.optJSONArray("media_attachments");
    if (media == null) return;
    for (int i = 0; i < Math.min(8, media.length()); i++) {
      JSONObject file = media.optJSONObject(i);
      if (file != null && file.optString("type").matches("video|gifv|audio"))
        candidate(urls, file.optString("url"), "Attachment " + (i + 1));
    }
  }

  private void peerTube(HttpUrl base, Map<String, String> urls) throws IOException {
    JSONObject video = api(base, "/api/v1/videos/");
    if (video == null
        || !video.optBoolean("downloadEnabled", false)
        || video.optJSONObject("privacy") == null
        || video.optJSONObject("privacy").optInt("id") != 1)
      throw new Rejected("This video has no enabled public download.");
    JSONArray files = video.optJSONArray("files");
    if (files == null) return;
    for (int i = 0; i < Math.min(files.length(), 8); i++) {
      JSONObject file = files.optJSONObject(i);
      if (file == null) continue;
      JSONObject resolution = file.optJSONObject("resolution");
      candidate(
          urls,
          file.optString("fileDownloadUrl"),
          resolution == null ? "Original" : resolution.optString("label", "Original"));
    }
  }

  JSONArray inspect(String raw) throws Exception {
    JSONArray options = new JSONArray();
    Map<String, String> urls = new LinkedHashMap<>();
    try (Response r = open(raw, 0, "")) {
      if (!page(mime(r))) return options.put(option(r, "Original", false));
      HttpUrl base = r.request().url();
      if (base.host().equals("youtu.be")
          || base.host().equals("youtube.com")
          || base.host().endsWith(".youtube.com"))
        throw new Rejected(
            "This player does not expose a direct file. Use a permitted download link.");
      // Parse a bounded document without loading page scripts, frames or external resources.
      Document doc = Jsoup.parse(boundedText(r), base.toString());
      boolean peer =
          base.encodedPath().matches("/(?:videos/watch|w)/[a-zA-Z0-9_-]+/?")
              && (doc.select("meta[property=og:site_name],meta[name=application-name]")
                      .eachAttr("content")
                      .toString()
                      .toLowerCase(Locale.ROOT)
                      .contains("peertube")
                  || doc.select("peertube-root, my-app").size() > 0);
      if (peer) {
        peerTube(base, urls);
      } else {
        if (base.encodedPath().matches("/@[a-zA-Z0-9_]+/[0-9]+/?")) mastodon(base, urls);
        if (!doc.select("video[controlslist*=nodownload], audio[controlslist*=nodownload]")
            .isEmpty()) throw new Rejected("This player has disabled downloads.");
        for (Element tag :
            doc.select(
                "video[src], audio[src], video source[src], audio source[src],"
                    + " meta[property=og:video], meta[property=og:video:url],"
                    + " meta[property=og:video:secure_url], meta[property=og:audio],"
                    + " meta[property=og:audio:url], meta[property=og:audio:secure_url],"
                    + " a[download][href], meta[name=twitter:player:stream]")) {
          String label = tag.attr("label");
          if (label.isEmpty()) label = tag.attr("data-quality");
          if (label.isEmpty() && tag.attr("height").matches("[0-9]{2,4}"))
            label = tag.attr("height") + "p";
          candidate(
              urls,
              tag.absUrl(tag.hasAttr("content") ? "content" : tag.hasAttr("href") ? "href" : "src"),
              label.isEmpty() ? "Original" : label);
        }
        for (Element script : doc.select("script[type=application/ld+json]")) {
          if (script.data().length() > 131072) continue;
          try {
            structured(new JSONTokener(script.data()).nextValue(), urls, 0);
          } catch (JSONException ignored) {
          }
        }
      }
    }
    for (Map.Entry<String, String> entry : urls.entrySet()) {
      monitor.check();
      try (Response r = open(entry.getKey(), 0, "")) {
        options.put(option(r, entry.getValue(), true));
      } catch (IOException ignored) {
      }
    }
    if (options.length() == 0)
      throw new Rejected(
          "No public downloadable file found. Login, protected and streaming-only pages are"
              + " unsupported.");
    return options;
  }

  static String validator(Response r) {
    String tag = r.header("ETag", "");
    if (tag.startsWith("\"") && tag.endsWith("\"")) return tag;
    return r.header("Last-Modified", "");
  }

  void copy(JSONObject job, File part, File marker) throws Exception {
    long offset = part.length();
    String tag = "";
    if (offset > 0 && marker.isFile()) {
      try (DataInputStream in = new DataInputStream(new FileInputStream(marker))) {
        tag = in.readUTF();
      } catch (IOException ignored) {
      }
    }
    if (tag.isEmpty()) offset = 0;
    try (Response r = open(job.getString("link"), offset, tag)) {
      String type = mime(r);
      if (!type.equals(job.getString("type"))
          || manifest(type, r.request().url())
          || page(type)
          || !"identity".equalsIgnoreCase(r.header("Content-Encoding", "identity")))
        throw new Rejected("The source changed. Check the link again.");
      long length = r.body().contentLength(), total = length;
      if (r.code() == 206) {
        Matcher m =
            Pattern.compile("bytes (\\d+)-(\\d+)/(\\d+)").matcher(r.header("Content-Range", ""));
        if (offset == 0
            || !tag.equals(validator(r))
            || !m.matches()
            || Long.parseLong(m.group(1)) != offset
            || Long.parseLong(m.group(2)) + 1 != (total = Long.parseLong(m.group(3)))
            || (length >= 0 && length != total - offset))
          throw new Rejected("Unexpected range. Restart this download.");
      } else offset = 0;
      long expected = job.optLong("size", -1);
      if (total >= 0 && expected >= 0 && expected != total)
        throw new Rejected("File size changed. Check the link again.");
      if (total < 0) total = expected;
      long reserve = 32L * 1024 * 1024;
      if (part.getParentFile().getUsableSpace() - reserve < total - offset)
        throw new Rejected("Free more space before retrying.");
      try (FileOutputStream out = new FileOutputStream(part, offset > 0);
          InputStream in = r.body().byteStream()) {
        try (DataOutputStream meta = new DataOutputStream(new FileOutputStream(marker))) {
          meta.writeUTF(validator(r));
        }
        byte[] buf = new byte[65536];
        long got = offset;
        int rate=job.optInt("rate",0);
        long began=System.nanoTime();
        monitor.progress("Downloading", got, total);
        for (int size; (size = in.read(buf)) != -1; ) {
          monitor.check();
          if (total >= 0 && size > total - got) throw new Rejected("Unexpected file size.");
          if (got / 1048576 != (got + size) / 1048576
              && part.getParentFile().getUsableSpace() < reserve)
            throw new Rejected("Storage is low. Free space to resume.");
          out.write(buf, 0, size);
          got += size;
          if(rate>0){
            long due=(got-offset)*1000/(rate*1024L);
            while(due>(System.nanoTime()-began)/1000000){
              monitor.check();
              Thread.sleep(25);
            }
          }
          monitor.progress("Downloading", got, total);
        }
        if (got == 0 || total >= 0 && got != total) throw new IOException("Incomplete download");
      }
    }
  }
}
