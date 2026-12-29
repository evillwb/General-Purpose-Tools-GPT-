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
    if (path.equals("/@user/1")) {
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
    } else if (path.equals("/error")) {
      res.code(403);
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

  public static void main(String[] args) throws Exception {
    WebSource source =
        new WebSource(
            WebSource.CLIENT.newBuilder().addInterceptor(WebSourceTest::mock).build(),
            new WebSource.Monitor() {
              public void check() {}

              public void progress(long size, long total) {
                assert size <= total;
              }
            });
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
    marker.delete();
    part.delete();
    System.out.println(
        "Public source validation, redirect blocks, page choices, range resume and restart"
            + " passed.");
  }
}
