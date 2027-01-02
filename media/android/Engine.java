package io.github.evillwb.gpthub.media;

import android.content.Context;
import android.system.Os;
import java.io.*;
import java.nio.file.Files;
import java.util.concurrent.TimeUnit;
import java.util.zip.*;
import okhttp3.HttpUrl;
import org.json.*;

final class Engine {
  static boolean supports(String raw) throws IOException {
    return WebSource.videoSite(WebSource.checked(raw));
  }

  static boolean isPlaylist(String raw) throws IOException {
    if (raw.contains("\n") || !raw.startsWith("https://")) return false;
    HttpUrl url = WebSource.checked(raw);
    return url.host().matches("(.+\\.)?(youtube\\.com|youtu\\.be)")
        && url.queryParameter("list") != null;
  }

  static JSONArray options(String link) throws Exception {
    JSONArray choices = new JSONArray();
    for (String preset :
        new String[] {"1080", "exact1080", "720", "480", "360", "1440", "2160", "original", "mp3", "m4a"}) {
      String ext = preset.matches("mp3|m4a") ? preset : "mp4";
      String quality = preset.equals("exact1080") ? "1080p only · MP4" : preset.matches("[0-9]+") ? "MP4 up to " + preset + "p" : preset;
      choices.put(
          new JSONObject()
              .put("engine", preset)
              .put("link", link)
              .put("quality", quality)
              .put(
                  "name",
                  WebSource.checked(link).host()
                      + "-"
                      + Downloads.duplicateKey(link).replaceAll("[^a-zA-Z0-9]", "").substring(0, 8)
                      + "."
                      + ext)
              .put("type", "Public video · experimental")
              .put("size", -1));
    }
    return choices;
  }

  private static void remove(File file) {
    if (!Files.isSymbolicLink(file.toPath()) && file.isDirectory()) {
      File[] children = file.listFiles();
      if (children != null) for (File child : children) remove(child);
    }
    file.delete();
  }

  static synchronized File install(Context c) throws Exception {
    // Never execute downloaded code. Bind the extracted runtime to the signed package.
    String revision=Long.toString(c.getPackageManager().getPackageInfo(c.getPackageName(),0).getLongVersionCode());
    File root = new File(c.getFilesDir(), "engine-"+revision);
    // Existing installations already have the same pinned runtime. Refresh only the runner.
    File runner = new File(root, "run-50230.py");
    if (root.isDirectory()) {
      if (!runner.isFile()) {
        File next = new File(root, "runner.tmp");
        try (InputStream in = c.getAssets().open("engine/run.py")) {
          Files.copy(in, next.toPath(), java.nio.file.StandardCopyOption.REPLACE_EXISTING);
        }
        if (!next.renameTo(runner)) throw new IOException();
      }
      return root;
    }
    File stage = new File(c.getFilesDir(), "engine-install");
    remove(stage);
    if (!stage.mkdir()) throw new IOException();
    for (String name : new String[] {"library", "ffmpeg", "yt-dlp", "yt-dlp-ejs"}) {
      boolean nativeLib = name.equals("library") || name.equals("ffmpeg");
      File dir = nativeLib ? new File(stage, name) : stage;
      try (ZipInputStream in =
          new ZipInputStream(
              new BufferedInputStream(c.getAssets().open("engine/" + name + ".zip")))) {
        ZipEntry e;
        while ((e = in.getNextEntry()) != null) {
          File f = new File(dir, e.getName());
          if (!f.getCanonicalPath().startsWith(stage.getCanonicalPath() + "/"))
            throw new IOException();
          if (e.isDirectory()) continue;
          f.getParentFile().mkdirs();
          Files.copy(in, f.toPath());
        }
      }
      if (nativeLib)
        try (BufferedReader in =
            new BufferedReader(
                new InputStreamReader(c.getAssets().open("engine/" + name + ".links")))) {
          String line;
          while ((line = in.readLine()) != null) {
            String[] parts = line.split(" ", 2);
            File f = new File(dir, parts[0]);
            Files.delete(f.toPath());
            Os.symlink(parts[1], f.getPath());
          }
        }
    }
    try (InputStream in = c.getAssets().open("engine/run.py")) {
      Files.copy(in, new File(stage, runner.getName()).toPath());
    }
    for (String module : new String[]{"comic.py", "public_video.py", "video_options.py"}) {
      try (InputStream in = c.getAssets().open("engine/" + module)) {
        Files.copy(in, new File(stage,module).toPath());
      }
    }
    if (!stage.renameTo(root)) throw new IOException();
    File[] old=c.getFilesDir().listFiles();
    if(old!=null)for(File f:old)if(f.getName().matches("engine-[0-9]+")&&!root.equals(f)) remove(f);
    return root;
  }

  static JSONObject playlist(Context c, String raw, WebSource.Monitor monitor) throws Exception {
    String id = WebSource.checked(raw).queryParameter("list");
    if (!id.matches("[a-zA-Z0-9_-]{2,100}")) throw new WebSource.Rejected("Invalid playlist ID.");
    return run(c, "playlist", "https://www.youtube.com/playlist?list=" + id, null, monitor,null);
  }

  static JSONObject probe(Context c, String link, WebSource.Monitor monitor) throws Exception {
    return run(c, "probe", link, null, monitor,null);
  }

  static void download(Context c, JSONObject job, File part, WebSource.Monitor monitor)
      throws Exception {
    JSONObject result = run(c, job.optBoolean("comic") ? "comic" : job.getString("engine"), job.getString("link"), part, monitor,job);
    if (job.optBoolean("comic")) return;
    if (result.has("resolution")) job.put("resolution", result.getString("resolution"));
    job.remove("pendingName");
    job.put("videoTitle", result.optString("title"));
    job.put("name", result.getString("name")).put("type", result.getString("type"));
  }

  private static JSONObject run(
      Context c, String preset, String link, File part, WebSource.Monitor monitor,JSONObject job)
      throws Exception {
    // Apply the same validation to tasks saved by older versions.
    if (!preset.equals("playlist")) link = WebSource.mediaLink(WebSource.checked(link));
    monitor.check();
    File root;
    try {
      root = install(c);
    } catch (Exception e) {
      throw new WebSource.Rejected("Cannot prepare video tools. Check free storage and retry.");
    }
    String bin = c.getApplicationInfo().nativeLibraryDir;
    File work = new File(c.getFilesDir(), part == null ? "engine-review" : "engine-download");
    remove(work);
    if (!work.mkdir()) throw new IOException();
    Process child = null;
    try {
      monitor.check();
      HttpUrl page = WebSource.checked(link);
      if (!preset.equals("comic") && WebSource.landing(page)) {
        monitor.stage("Reading public video page");
        WebSource source = new WebSource(WebSource.CLIENT, monitor);
        Files.write(new File(work,"landing.html").toPath(),source.landingPage(page));
        monitor.check();
      }
      ProcessBuilder pb =
          new ProcessBuilder(bin + "/libpython.so", "-B", root + "/run-50230.py", bin, preset);
      pb.directory(work);
      if(job!=null){
        pb.environment().put("HUB_RATE",Integer.toString(job.optInt("rate")));
        pb.environment().put("HUB_FIT",Integer.toString(job.optInt("fit")));
        pb.environment().put("HUB_CAPTION",job.optString("caption",""));
        pb.environment().put("HUB_PARALLEL",job.optBoolean("parallel",true)?"4":"1");
        if(job.optBoolean("updates")) pb.environment().put("HUB_ENGINE",new File(c.getFilesDir(),"yt-updates").getPath());
      }
      pb.environment()
          .put("LD_LIBRARY_PATH", root + "/library/usr/lib:" + root + "/ffmpeg/usr/lib");
      pb.environment().put("PYTHONHOME", root + "/library/usr");
      pb.environment().put("SSL_CERT_FILE", root + "/library/usr/etc/tls/cert.pem");
      pb.environment().put("PYTHONUTF8", "1");
      pb.environment().put("HOME", work.getPath());
      pb.environment().put("TMPDIR", work.getPath());
      pb.redirectError(new File("/dev/null")).redirectOutput(new File("/dev/null"));
      child = pb.start();
      try (OutputStream in = child.getOutputStream()) {
        in.write(link.getBytes("UTF-8"));
      }
      File progress = new File(work, "progress");
      File identity = new File(work, "identity");
      boolean named = false;
      String previous = "";
      long deadline =
          android.os.SystemClock.elapsedRealtime() + (part == null ? 120000L : 21600000L);
      while (!child.waitFor(400, TimeUnit.MILLISECONDS)) {
        if (android.os.SystemClock.elapsedRealtime() > deadline)
          throw new WebSource.Rejected("Video operation timed out. Retry later.");
        if (work.getUsableSpace() < 32L * 1024 * 1024)
          throw new WebSource.Rejected("Free up space before retrying.");
        monitor.check();
        if (!named && job != null && identity.isFile() && identity.length() < 8192) {
          JSONObject info = new JSONObject(new String(Files.readAllBytes(identity.toPath()), "UTF-8"));
          job.put("videoTitle", info.getString("title")).put("pendingName", info.getString("name"));
          named = true;
        }
        if (part != null && progress.exists()) {
          String snapshot = new String(Files.readAllBytes(progress.toPath()), "UTF-8");
          if (snapshot.equals(previous)) continue;
          previous = snapshot;
          String[] n = snapshot.split(" ");
          switch (n[0]) {
            case "pages": monitor.stage("Saving page " + n[1] + " of " + n[2]); break;
            case "prepare": monitor.stage("Preparing file"); break;
            case "merge": monitor.stage("Combining video and audio"); break;
            case "extract": monitor.stage("Extracting audio"); break;
            case "convert": monitor.stage("Converting video"); break;
            default:
              String label = n[0].equals("audio") ? "Downloading audio"
                  : n[0].equals("video") ? "Downloading video" : "Downloading";
              monitor.progress(label, Long.parseLong(n[1]), Long.parseLong(n[2]));
          }
        }
      }
      monitor.check();
      File result = new File(work, "result.json");
      if (!result.exists())
        throw new WebSource.Rejected(
            "Video engine stopped. Check free storage and device compatibility.");
      JSONObject data = new JSONObject(new String(Files.readAllBytes(result.toPath()), "UTF-8"));
      if (part != null && data.optBoolean("retry"))
        throw new WebSource.Temporary(data.getString("error"));
      if (data.has("error")) throw new WebSource.Rejected(data.getString("error"));
      if (part != null && !new File(work, "finished").renameTo(part)) throw new IOException();
      return data;
    } finally {
      if (child != null && child.isAlive()) child.destroyForcibly();
      remove(work);
    }
  }
}
