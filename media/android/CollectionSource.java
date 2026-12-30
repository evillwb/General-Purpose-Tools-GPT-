package io.github.evillwb.gpthub.media;

import java.util.*;
import java.util.regex.*;
import okhttp3.*;
import org.json.*;
import org.jsoup.Jsoup;
import org.jsoup.nodes.*;
import org.jsoup.parser.Parser;

/** Read only the collection index. Individual entries go through WebSource on explicit review. */
final class CollectionSource {
  private static final int LIMIT = 200;
  private final WebSource source;
  private final Set<String> seen = new HashSet<>();
  private final JSONArray items = new JSONArray();
  private int skipped;
  private boolean capped;
  private String title = "";
  private HttpUrl base;

  CollectionSource(WebSource source) {
    this.source = source;
  }

  private static String shortTitle(String value) {
    value = value.trim();
    return value.substring(0, Math.min(value.length(), 140));
  }

  private void add(String raw, String label) throws JSONException {
    if (items.length() >= LIMIT) {
      capped = true;
      return;
    }
    raw = raw.trim();
    if (!raw.isEmpty() && raw.length() <= 8192 && !raw.startsWith("#")) {
      HttpUrl url = base == null ? HttpUrl.parse(raw) : base.resolve(raw);
      if (url != null) {
        try {
          url = WebSource.checked(url.toString());
          String link = WebSource.mediaLink(url);
          if (!WebSource.manifest("", url) && seen.add(link)) {
            if (label.trim().isEmpty()) label = url.pathSegments().get(url.pathSize() - 1);
            items.put(
                new JSONObject()
                    .put("title", shortTitle(label))
                    .put("link", link)
                    .put("host", url.host()));
            return;
          }
        } catch (WebSource.Rejected ignored) {
        }
      }
    }
    skipped++;
  }

  private void feed(String body) throws Exception {
    if (Pattern.compile("(?i)<!DOCTYPE|<!ENTITY").matcher(body).find())
      throw new WebSource.Rejected("Unsupported XML declaration.");
    Document doc = Jsoup.parse(body, base.toString(), Parser.xmlParser());
    Element heading = doc.selectFirst("channel > title, feed > title");
    if (heading != null) title = heading.text();
    for (Element entry : doc.select("item, entry")) {
      Element name = entry.selectFirst("title");
      Element enclosure = entry.selectFirst("enclosure[url],link[rel=enclosure][href]");
      if (enclosure == null) enclosure = entry.selectFirst("media|content[url]");
      if (enclosure == null) {
        skipped++;
        continue;
      }
      add(
          enclosure.attr(enclosure.hasAttr("href") ? "href" : "url"),
          name == null ? "" : name.text());
      if (capped) break;
    }
  }

  private void playlist(String body, boolean pasted) throws Exception {
    if (Pattern.compile("(?im)^[ \\t]*#EXT-X-").matcher(body).find())
      throw new WebSource.Rejected("Live and segmented playlists are unsupported.");
    String[] lines = body.split("\\r\\n?|\\n");
    boolean pls = body.trim().toLowerCase(Locale.ROOT).startsWith("[playlist]");
    if (pls) {
      Map<Integer, String> links = new TreeMap<>(), titles = new HashMap<>();
      Pattern field = Pattern.compile("(?i)(File|Title)([0-9]{1,6})=(.*)");
      for (String line : lines) {
        Matcher m = field.matcher(line.trim());
        if (m.matches())
          (m.group(1).equalsIgnoreCase("File") ? links : titles)
              .put(Integer.parseInt(m.group(2)), m.group(3));
      }
      for (Integer key : links.keySet()) {
        add(links.get(key), titles.getOrDefault(key, ""));
        if (capped) break;
      }
      return;
    }
    boolean relative =
        !pasted
            && (base.encodedPath().matches("(?i).*\\.m3u8?$") || body.trim().startsWith("#EXTM3U"));
    String label = "";
    for (String line : lines) {
      line = line.trim();
      if (line.isEmpty()) continue;
      if (line.startsWith("#EXTINF:") && line.contains(","))
        label = line.substring(line.indexOf(',') + 1);
      else if (line.startsWith("#PLAYLIST:")) title = line.substring(10);
      else if (!line.startsWith("#")) {
        if (relative || line.regionMatches(true, 0, "https://", 0, 8)) add(line, label);
        else skipped++;
        label = "";
        if (capped) break;
      }
    }
  }

  private void peerTube() throws Exception {
    String id = base.encodedPath().replaceFirst("/$", "").replaceFirst("^.*/", "");
    String api = "/api/v1/video-playlists/" + id;
    try (Response r = source.open(base.resolve(api).toString(), 0, "")) {
      JSONObject info = new JSONObject(source.boundedText(r, true));
      JSONObject privacy = info.optJSONObject("privacy");
      if (privacy == null || privacy.optInt("id") != 1)
        throw new WebSource.Rejected("Only public PeerTube playlists are supported.");
      title = info.optString("displayName");
    }
    int offset = 0;
    while (offset < LIMIT) {
      try (Response r =
          source.open(base.resolve(api + "/videos?count=100&start=" + offset).toString(), 0, "")) {
        JSONObject page = new JSONObject(source.boundedText(r, true));
        JSONArray entries = page.getJSONArray("data");
        for (int i = 0; i < entries.length() && offset < LIMIT; i++, offset++) {
          JSONObject video = entries.getJSONObject(i).optJSONObject("video");
          if (video == null || !video.optString("uuid").matches("[A-Za-z0-9_-]+")) {
            skipped++;
            continue;
          }
          add("/w/" + video.getString("uuid"), video.optString("name"));
        }
        if (entries.length() == 0 || offset >= page.optInt("total", offset)) break;
        if (offset >= LIMIT) capped = true;
      }
    }
  }

  JSONObject load(String raw) throws Exception {
    raw = raw.trim();
    if (raw.contains("\n") || raw.contains("\r")) playlist(raw, true);
    else {
      try (Response r = source.open(raw, 0, "")) {
        base = r.request().url();
        String type = WebSource.mime(r);
        if (type.startsWith("video/")
            || (type.startsWith("audio/") && !type.contains("mpegurl") && !type.contains("scpls")))
          throw new WebSource.Rejected("For a single media file use Check links.");
        String body = source.boundedText(r, true).replaceFirst("^\\uFEFF", "").trim();
        if (WebSource.page(type)) {
          Document doc = Jsoup.parse(body, base.toString());
          if (base.encodedPath().matches("/(?:w/p|videos/watch/playlist)/[A-Za-z0-9_-]+/?")
              && doc.selectFirst("my-app, peertube-root") != null) peerTube();
          else {
            title = doc.title();
            for (Element a : doc.select("a[download][href]")) {
              add(a.absUrl("href"), a.text());
              if (capped) break;
            }
          }
        } else if (body.startsWith("<")) feed(body);
        else if (type.startsWith("text/")
            || type.contains("mpegurl")
            || type.contains("scpls")
            || base.encodedPath().matches("(?i).*\\.(m3u8?|pls|txt)$")
            || body.startsWith("#EXTM3U")) playlist(body, false);
      }
    }
    if (items.length() == 0)
      throw new WebSource.Rejected(
          "No supported entries. Use a podcast feed, a file playlist or multiple HTTPS links.");
    return new JSONObject()
        .put("title", shortTitle(title))
        .put("items", items)
        .put("skipped", skipped)
        .put("capped", capped);
  }
}
