package io.github.evillwb.gpthub.media;

import java.io.*;
import java.nio.file.Files;
import java.util.Arrays;
import okhttp3.*;
import org.json.*;

/** Exercise the real resolver and streaming code using synthetic responses, no external network. */
public class WebSourceTest {
  static final String ROOT = "https://example.org";
  static final byte[] data = {1, 2, 3, 4, 5, 6, 7, 8};
  static int ranges;

  static Response mock(Interceptor.Chain chain) throws IOException {
    Request req = chain.request();
    String path = req.url().encodedPath();
    Response.Builder res =
        new Response.Builder()
            .request(req)
            .protocol(Protocol.HTTP_1_1)
            .message("fixture")
            .code(200);
    byte[] body = data;
    String mime = "video/mp4";
    if (path.equals("/view_video.php")) {
      assert req.url().host().equals("de.pornhub.com");
      assert req.header("Cookie")==null;
      if ("denied".equals(req.url().queryParameter("viewkey")))res.code(403);
      body="<html>public fixture</html>".getBytes();
      mime="text/html";
    } else if (path.equals("/feed")) {
      mime = "application/rss+xml";
      body =
          ("<rss xmlns:media='http://search.yahoo.com/mrss/'><channel><title>Test feed</title>"
                  + "<item><title>Episode 1</title><enclosure url='test.mp4'/></item>"
                  + "<item><media:content url='/other.mp4'/></item>"
                  + "<item><enclosure url='test.mp4#duplicate'/></item>"
                  + "<item><enclosure url='https://127.0.0.1/hidden'/></item></channel></rss>")
              .getBytes();
    } else if (path.equals("/atom")) {
      mime = "application/atom+xml";
      body =
          "<feed><title>Series</title><entry><link rel='enclosure' href='/test.mp4'/></entry></feed>"
              .getBytes();
    } else if (path.equals("/forbidden.xml")) {
      mime = "application/xml";
      body =
          "<!DOCTYPE feed><feed><entry><link rel='enclosure' href='/test.mp4'/></entry></feed>"
              .getBytes();
    } else if (path.equals("/sample.m3u")) {
      mime = "audio/x-mpegurl";
      body =
          "\uFEFF#EXTM3U\n#PLAYLIST:Samples\n#EXTINF:12,Part One\ntest.mp4\nhttps://example.org/other.mp4\nhttp://example.org/no\n/live.m3u8"
              .getBytes("UTF-8");
    } else if (path.equals("/sample.pls")) {
      mime = "audio/x-scpls";
      body = "[playlist]\nFile2=/other.mp4\nFile1=test.mp4\nTitle1=First".getBytes();
    } else if (path.equals("/index")) {
      mime = "text/html";
      body =
          "<title>Files</title><a href='/test.mp4' download>Sample</a><a href='/ignore'>Next</a>"
              .getBytes();
    } else if (path.equals("/audio")) {
      mime = "text/html";
      body = "<meta property='og:audio:secure_url' content='/test.mp4'>".getBytes();
    } else if (path.equals("/api/v1/video-playlists/list")) {
      mime = "application/json";
      body = "{privacy:{id:1},displayName:'Series'}".getBytes();
    } else if (path.equals("/api/v1/video-playlists/list/videos")) {
      mime = "application/json";
      body =
          ("0".equals(req.url().queryParameter("start"))
                  ? "{total:2,data:[{video:{uuid:'sample', name:'Demo'}}]}"
                  : "{total:2,data:[{video:null}]}")
              .getBytes();
    } else if (path.equals("/api/v1/video-playlists/hidden")) {
      mime = "application/json";
      body = "{privacy:{id:2}}".getBytes();
    } else if (path.equals("/oversized")) {
      mime = "text/plain";
      body = new byte[2097153];
    } else if (path.equals("/@user/1")) {

      mime = "text/html";
      body = "<html></html>".getBytes();
    } else if (path.equals("/api/v1/statuses/1")) {
      mime = "application/json";
      body =
          ("{visibility:'public',media_attachments:[{type:'video',url:'" + ROOT + "/test.mp4'}]}")
              .getBytes();
    } else if (path.startsWith("/w/")) {
      mime = "text/html";
      body = "<my-app></my-app>".getBytes();
    } else if (path.equals("/api/v1/videos/blocked")) {
      mime = "application/json";
      body = "{downloadEnabled:false}".getBytes();
    } else if (path.equals("/api/v1/videos/sample")) {
      mime = "application/json";
      body =
          ("{downloadEnabled:true,privacy:{id:1},files:[{resolution:{label:'480p'},fileDownloadUrl:'"
                  + ROOT
                  + "/other.mp4'}]}")
              .getBytes();
    } else if (path.equals("/post")) {
      mime = "text/html; charset=UTF-8";
      body =
          ("<video><source src='/test.mp4' label='720p'></video><meta property='og:video'"
               + " content='https://127.0.0.1/bad'><script"
               + " type='application/ld+json'>{\"@type\":\"VideoObject\",\"contentUrl\":\"https://example.org/other.mp4\"}</script>")
              .getBytes();
    } else if (path.equals("/private")) {
      res.code(302).header("Location", "https://192.168.1.20/secret");
    } else if (path.equals("/live.m3u8")) {
      mime = "application/vnd.apple.mpegurl";
      body = "#EXTM3U\n#EXT-X-VERSION:3\nfile.ts".getBytes();
    } else if (path.equals("/error")) {
      res.code(403);
    } else if (path.equals("/stale.mp4")) {
      if (req.header("Range") != null) res.code(416);
    } else if (path.equals("/test.mp4") || path.equals("/other.mp4")) {
      res.header("ETag", "\"v1\"");
      if (req.header("Range") != null) {
        assert req.header("Range").equals("bytes=3-");
        assert req.header("If-Range").equals("\"v1\"");
        ranges++;
        if (path.equals("/test.mp4")) {
          res.code(206).header("Content-Range", "bytes 3-7/8");
          body = Arrays.copyOfRange(data, 3, 8);
        }
      }
    } else throw new AssertionError(req.url());
    return res.header("Content-Type", mime)
        .body(ResponseBody.create(MediaType.parse(mime), body))
        .build();
  }

  private static void testLinkReview() throws Exception {
    LinkReview page = new LinkReview(3);
    assert page.result().isEmpty() && !page.finish();
    String link = "https://example.org/?private=secret";
    JSONArray choices = new JSONArray()
        .put(new JSONObject().put("engine", "exact1080").put("link", link))
        .put(new JSONObject().put("engine", "720").put("link", link));
    JSONObject matches = new JSONObject().put("720",
        new JSONObject().put("resolution", "720×1280").put("bytes", 500));
    page.add(new JSONObject(), link, "one", choices, matches, java.util.Collections.singleton("one:720"));
    assert page.choices().isEmpty();
    assert new JSONObject(page.result()).getInt("checked") == 1;
    page.error(new JSONObject(), "Public link unavailable");
    assert new JSONObject(page.result()).getInt("checked") == 2;
    assert page.finish();
    String done = page.result();
    assert !done.contains("secret") && !done.contains("exact1080");
    JSONArray rows = new JSONArray(done);
    assert rows.length() == 2 && rows.getJSONObject(1).has("error");
    JSONObject opt = rows.getJSONObject(0).getJSONArray("choices").getJSONObject(0);
    assert opt.getBoolean("duplicate") && opt.getLong("sourceBytes") == 500;
    assert page.choices().get(opt.getString("token")).getString("link").equals(link);
    page.error(new JSONObject(), "Late result");
    assert page.result().equals(done) && !page.finish();
    LinkReview ten = new LinkReview(10);
    for (int i = 0; i < 10; i++)
      ten.add(new JSONObject().put("index", i), link, "two", choices, matches, java.util.Collections.emptySet());
    assert ten.choices().size() == 10 && new JSONArray(ten.result()).getJSONObject(9).getInt("index") == 9;
    System.out.println("Batch progress, privacy, format filtering, early review and ten-link completion passed.");
  }

  private static void testFormatRetry() throws Exception {
    JSONObject old = new JSONObject().put("id", "job").put("state", "failed")
        .put("mode", "original").put("engine", "exact1080").put("linkKey", "hash")
        .put("link", "https://example.org/video?private=hidden")
        .put("folder", "content://saved/folder").put("created", 45).put("bytes", 123);
    assert FormatRetry.eligible(old);
    assert !FormatRetry.eligible(new JSONObject(old.toString()).put("state", "running"));
    assert !FormatRetry.eligible(new JSONObject(old.toString()).put("completeBytes", 123));
    assert !FormatRetry.eligible(new JSONObject(old.toString()).put("outputBytes", 123));
    JSONObject direct = new JSONObject(old.toString());
    direct.remove("engine");
    assert !FormatRetry.eligible(direct);
    JSONObject option = new JSONObject().put("engine", "720").put("quality", "MP4 up to 720p")
        .put("name", "new.mp4").put("size", -1).put("type", "video/mp4").put("link", old.get("link"));
    JSONObject match = new JSONObject().put("resolution", "720×1280").put("bytes", 10);
    JSONObject info = new JSONObject().put("title", "Test").put("matches",
        new JSONObject().put("720", match).put("exact1080", match));
    JSONArray presets = new JSONArray().put(option)
        .put(new JSONObject(option.toString()).put("engine", "exact1080"))
        .put(new JSONObject(option.toString()).put("engine", "2160"));
    FormatRetry review = new FormatRetry(old);
    review.prepare(info, presets, Arrays.asList(old));
    assert !review.result.contains("private") && !review.result.contains("content://");
    JSONArray choices = new JSONObject(review.result).getJSONArray("choices");
    assert choices.length() == 1 && choices.getJSONObject(0).getString("engine").equals("720");
    JSONObject next = review.replacement(old, "720", Arrays.asList(old));
    assert next.getString("id").equals("job") && next.getString("engine").equals("720");
    assert next.getLong("created") == 45 && next.getLong("bytes") == 0;
    assert next.getString("folder").equals(old.getString("folder"));
    assert old.getString("state").equals("failed") && next.getString("state").equals("queued");
    for (String engine : new String[] {"exact1080", "2160", "bad"}) {
      try {
        review.replacement(old, engine, Arrays.asList(old));
        throw new AssertionError("Accepted unavailable format");
      } catch (Exception expected) {
        assert expected.getMessage().contains("available");
      }
    }
    JSONObject duplicate = new JSONObject(next.toString()).put("id", "other");
    try {
      review.replacement(old, "720", Arrays.asList(old, duplicate));
      throw new AssertionError("Missed duplicate after preview");
    } catch (Exception expected) {
      assert expected.getMessage().contains("already");
    }
    try {
      review.replacement(next, "720", Arrays.asList(next));
      throw new AssertionError("Accepted stale preview");
    } catch (Exception expected) {
      assert expected.getMessage().contains("changed");
    }
    JSONObject paused = new JSONObject(old.toString()).put("state", "paused")
        .put("folder", "").put("listId", "list");
    FormatRetry playlist = new FormatRetry(paused);
    playlist.prepare(info, presets, Arrays.asList(paused));
    assert playlist.replacement(paused, "720", Arrays.asList(paused)).getString("listId").equals("list");
    System.out.println("Retry privacy, destinations, missing formats, duplicates and stale tasks passed.");
  }

  public static void main(String[] args) throws Exception {
    testLinkReview();
    testFormatRetry();
    WebSource source =
        new WebSource(
            WebSource.CLIENT.newBuilder().addInterceptor(WebSourceTest::mock).build(),
            new WebSource.Monitor() {
              public void check() {}

              public void progress(String label, long size, long total) {
                assert size <= total;
              }
            });
    assert WebSource.videoSite(WebSource.checked("https://xhamster.com/videos/fixture"));
    assert WebSource.videoSite(WebSource.checked("https://www.dailymotion.com/video/fixture"));
    assert !WebSource.videoSite(WebSource.checked("https://xhamster.com.example.org/"));
    assert !WebSource.videoSite(WebSource.checked("https://cdn.xhamster.com/fixture.mp4"));
    assert WebSource.comicSite(WebSource.checked("https://nhentai.net/g/1/"));
    assert WebSource.comicSite(WebSource.checked("https://mangafire.to/read/fixture"));
    assert !WebSource.comicSite(WebSource.checked("https://nhentai.net.example.org/g/1/"));
    String regional="https://de.pornhub.com/view_video.php?viewkey=";
    assert new String(source.landingPage(WebSource.checked(regional+"abc123"))).contains("public fixture");
    try {
      source.landingPage(WebSource.checked(regional+"denied"));
      throw new AssertionError("Allowed refusal");
    } catch(WebSource.Rejected e){ assert e.getMessage().contains("403"); }
    for (String addr :
        new String[] {
          "http://example.org",
          "file:///etc",
          "https://a:b@example.org",
          "https://127.0.0.1",
          "https://[::1]/",
          "https://[fc00::2]/",
          "https://169.254.169.254",
          "https://10.0.0.1",
          "https://100.64.0.1",
          ROOT + "/private",
          ROOT + "/w/blocked",
          ROOT + "/live.m3u8",
          ROOT + "/error"
        }) {
      try {
        source.inspect(addr);
        throw new AssertionError(addr);
      } catch (WebSource.Rejected expected) {
      }
    }
    assert source
        .inspect(ROOT + "/@user/1")
        .getJSONObject(0)
        .getString("quality")
        .equals("Attachment 1");
    assert source.inspect(ROOT + "/w/sample").getJSONObject(0).getString("quality").equals("480p");
    JSONArray review = source.inspect(ROOT + "/post");
    assert review.length() == 2 : review;
    assert review.getJSONObject(0).getString("quality").equals("720p");
    assert review.getJSONObject(0).getString("name").equals("test.mp4");
    JSONObject feed = new CollectionSource(source).load(ROOT + "/feed");
    assert feed.getString("title").equals("Test feed");
    assert feed.getJSONArray("items").length() == 2 : feed;
    assert feed.getInt("skipped") == 2;
    assert new CollectionSource(source).load(ROOT + "/atom").getJSONArray("items").length() == 1;
    JSONObject m3u = new CollectionSource(source).load(ROOT + "/sample.m3u");
    assert m3u.getInt("skipped") == 2 : m3u;
    assert m3u.getString("title").equals("Samples");
    assert m3u.getJSONArray("items").getJSONObject(0).getString("title").equals("Part One");
    assert m3u.getJSONArray("items").length() == 2;
    JSONObject first =
        new CollectionSource(source)
            .load(ROOT + "/sample.pls")
            .getJSONArray("items")
            .getJSONObject(0);
    assert first.getString("title").equals("First")
        && first.getString("link").equals(ROOT + "/test.mp4");
    JSONObject files = new CollectionSource(source).load(ROOT + "/index");
    assert files.getJSONArray("items").length() == 1;
    JSONObject peer = new CollectionSource(source).load(ROOT + "/w/p/list");
    assert peer.getInt("skipped") == 1
        && peer.getJSONArray("items").getJSONObject(0).getString("link").equals(ROOT + "/w/sample");
    for (String host : new String[]{"v.douyin.com","www.iesdouyin.com","b23.tv","m.bilibili.com",
        "missav.ws","tiktok.com","www.facebook.com","instagram.com","x.com","m.youtube.com",
        "www.pornhub.com","xhamster.com","vimeo.com","bsky.app","www.reddit.com","xhslink.com"}) {
      assert WebSource.videoSite(WebSource.checked("https://" + host + "/video/123")) : host;
      assert !WebSource.videoSite(WebSource.checked("https://" + host + "/file.mp4"));
      assert !WebSource.videoSite(WebSource.checked("https://" + host + ".example.org/page"));
    }
    String youtube = "https://www.youtube.com/watch?v=abcde123456";
    JSONObject aliases =
        new CollectionSource(source)
            .load(
                "https://youtu.be/abcde123456?si=share\nhttps://youtube.com/shorts/abcde123456\n"
                    + youtube);
    assert aliases.getJSONArray("items").length() == 1 && aliases.getInt("skipped") == 2;
    assert aliases.getJSONArray("items").getJSONObject(0).getString("link").equals(youtube);
    for (String[] fixture :
        new String[][] {
          {"https://de.pornhub.com/view_video.php?share=1&amp;viewkey=abc123",
            "https://de.pornhub.com/view_video.php?viewkey=abc123"},
          {"https://www.pornhub.com/video/show?list=2&viewkey=ph123",
            "https://www.pornhub.com/view_video.php?viewkey=ph123"},
          {"https://pornhub.com.example.org/view_video.php?x=1&viewkey=abc",
            "https://pornhub.com.example.org/view_video.php?x=1&viewkey=abc"},
          {"https://mobile.twitter.com/name/status/123?s=20", "https://x.com/name/status/123"},
          {
            "https://instagram.com/reels/abc123/?igsh=alias",
            "https://www.instagram.com/reel/abc123/"
          },
          {"https://m.facebook.com/reel/123?ref=share", "https://www.facebook.com/reel/123"},
          {"https://www.youtube-nocookie.com/embed/abcde123456", youtube},
          {"https://example.org/test.mp4?sig=abc", "https://example.org/test.mp4?sig=abc"}
        }) assert WebSource.mediaLink(WebSource.checked(fixture[0])).equals(fixture[1]);
    for (String query : new String[]{"share=1","viewkey=abc&viewkey=def","viewkey=bad%2Fkey"}) {
      try {
        WebSource.mediaLink(WebSource.checked("https://www.pornhub.com/view_video.php?" + query));
        throw new AssertionError("Invalid viewkey accepted");
      } catch (WebSource.Rejected expected) { assert expected.getMessage().contains("viewkey"); }
    }
    StringBuilder input = new StringBuilder();
    for (int i = 0; i < 201; i++) input.append(ROOT + "/unrequested/" + i + "\n");
    JSONObject capped = new CollectionSource(source).load(input.toString());
    assert capped.getBoolean("capped") && capped.getJSONArray("items").length() == 200;
    for (String invalid :
        new String[] {
          ROOT + "/private",
          ROOT + "/live.m3u8",
          ROOT + "/forbidden.xml",
          ROOT + "/oversized",
          ROOT + "/w/p/hidden",
          "#EXTM3U\n" + ROOT + "/segment.ts\n#EXT-X-ENDLIST"
        }) {
      try {
        new CollectionSource(source).load(invalid);
        throw new AssertionError(invalid);
      } catch (WebSource.Rejected expected) {
      }
    }
    assert source.inspect(ROOT + "/index").length() == 1;
    assert source.inspect(ROOT + "/audio").length() == 1;
    System.out.println("Feeds, HTML, PeerTube, M3U/PLS, pasted lists and safety limits passed.");
    File dir = new File(".build/testnet");
    dir.mkdirs();
    File part = new File(dir, "temporary"), marker = new File(dir, "tag");
    for (int i = 0; i < 2; i++) {
      JSONObject job = review.getJSONObject(i);
      Files.write(part.toPath(), Arrays.copyOfRange(data, 0, 3));
      try (DataOutputStream out = new DataOutputStream(new FileOutputStream(marker))) {
        out.writeUTF("\"v1\"");
      }
      source.copy(job, part, marker);
      assert Arrays.equals(data, Files.readAllBytes(part.toPath()));
    }
    assert ranges == 2;
    Files.write(part.toPath(), Arrays.copyOfRange(data, 0, 3));
    try (DataOutputStream out = new DataOutputStream(new FileOutputStream(marker))) {
      out.writeUTF("\"v1\"");
    }
    source.copy(
        new JSONObject().put("type", "video/mp4").put("link", ROOT + "/stale.mp4"), part, marker);
    assert Arrays.equals(data, Files.readAllBytes(part.toPath()));
    String hash = okio.ByteString.of(data).sha256().hex();
    Release latest =
        Release.latest(
            hash
                + "  GPT-Hub-5.2.10.apk\n"
                + hash
                + "  GPT-Hub-5.2.9.apk\n"
                + hash
                + "  ../GPT-Hub-9.9.9.apk");
    assert latest.code == 50210;
    latest.verify(part);
    Files.write(part.toPath(), new byte[] {0});
    try {
      latest.verify(part);
      throw new AssertionError("Accepted damaged APK");
    } catch (IOException expected) {
    }
    System.out.println(
        "Public share links, stale range recovery, version selection and checksum rejection"
            + " passed.");
    marker.delete();
    part.delete();
    System.out.println(
        "Public source validation, redirect blocks, page choices, range resume and restart"
            + " passed.");
  }
}
