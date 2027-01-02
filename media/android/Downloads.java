package io.github.evillwb.gpthub.media;

import android.app.*;
import android.content.*;
import android.media.*;
import android.net.*;
import android.os.*;
import android.provider.DocumentsContract;
import java.io.*;
import java.nio.ByteBuffer;
import java.util.*;
import java.util.concurrent.*;
import org.json.*;

/** Standalone download queue. Only explicitly selected items can reach the worker. */
public class Downloads extends Service {
  static final String CHANNEL = "hub-web-downloads", PREFIX = "job.";
  static final int NOTICE = 15;
  static final Object LOCK = new Object();
  static final Set<String> active = ConcurrentHashMap.newKeySet();
  private static volatile WebSource current;
  private static volatile String running;
  private static final ExecutorService worker = Executors.newSingleThreadExecutor();
  private volatile boolean closing;
  private NotificationManager notifications;

  static SharedPreferences store(Context c) {
    return c.getSharedPreferences("webDownloads", MODE_PRIVATE);
  }

  static File path(Context c, String id, String suffix) {
    if (!id.matches("[a-f0-9-]{36}")) throw new IllegalArgumentException();
    return new File(c.getFilesDir(), "net-" + id + suffix);
  }

  static JSONObject read(Context c, String id) throws JSONException {
    return new JSONObject(store(c).getString(PREFIX + id, "{}"));
  }

  static void save(Context c, JSONObject job) throws JSONException {
    if (!store(c).edit().putString(PREFIX + job.getString("id"), job.toString()).commit())
      throw new JSONException("Could not save queue. Check free space.");
  }

  static boolean wifi(Context c) {
    return store(c).getBoolean("wifi", false);
  }

  static void network(Context c) throws IOException {
    ConnectivityManager cm = c.getSystemService(ConnectivityManager.class);
    NetworkCapabilities cap = cm.getNetworkCapabilities(cm.getActiveNetwork());
    if (cap == null || !cap.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET))
      throw new IOException("Offline");
    if (wifi(c) && !cap.hasTransport(NetworkCapabilities.TRANSPORT_WIFI))
      throw new IOException("Waiting for Wi-Fi");
  }

  static String issue(Context c) {
    try {
      network(c);
      return "Connection interrupted. Retry to continue.";
    } catch (IOException e) {
      return e.getMessage() + ". Retry when connected.";
    }
  }

  static List<JSONObject> rows(Context c) throws JSONException {
    List<JSONObject> list = new ArrayList<>();
    for (Map.Entry<String, ?> e : store(c).getAll().entrySet()) {
      if (e.getKey().startsWith(PREFIX)) list.add(new JSONObject((String) e.getValue()));
    }
    list.sort(Comparator.comparingLong(j -> j.optLong("order",j.optLong("created"))));
    return list;
  }

  // Process death loses service ownership. Never silently start mobile data on relaunch.
  private static boolean recovered;

  private static void arm(Context c, long time) {
    PendingIntent wake=PendingIntent.getBroadcast(c, 92, new Intent(c,Wake.class),
        PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    AlarmManager alarm=c.getSystemService(AlarmManager.class);
    if(time==Long.MAX_VALUE) alarm.cancel(wake);
    else alarm.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP,time,wake);
  }

  static void dispatch(Context c) {
    boolean ready=false;
    synchronized(LOCK){
      long now=System.currentTimeMillis(),next=Long.MAX_VALUE;
      try{
        for(JSONObject job:rows(c)){
          if("scheduled".equals(job.optString("state"))){
            long at=job.getLong("startAt");
            if(at>now){next=Math.min(next,at);continue;}
            save(c,job.put("state","queued"));
          }
          if("queued".equals(job.optString("state"))) ready=true;
        }
        arm(c,next);
      }catch(JSONException ignored){return;}
    }
    if(ready)start(c);
  }

  public static final class Wake extends BroadcastReceiver {
    @Override public void onReceive(Context c, Intent intent){
      try{dispatch(c);}catch(RuntimeException blocked){
        NotificationManager nm=c.getSystemService(NotificationManager.class);
        nm.createNotificationChannel(new NotificationChannel(CHANNEL,"Internet downloads",NotificationManager.IMPORTANCE_DEFAULT));
        nm.notify(93,new Notification.Builder(c,CHANNEL).setSmallIcon(android.R.drawable.stat_sys_download)
          .setContentTitle("Scheduled downloads paused").setContentText("Open Downloads to resume.")
          .setAutoCancel(true).setContentIntent(PendingIntent.getActivity(c,93,
            new Intent(c,Main.class).setAction("hub.DOWNLOADS"),PendingIntent.FLAG_IMMUTABLE)).build());
      }
    }
  }

  static void recover(Context c) {
    synchronized (LOCK) {
      if (recovered) return;
      recovered = true;
      try {
        for (JSONObject job : rows(c)) {
          if (job.optString("state").equals("done")) purge(c, job.getString("id"));
          if (job.optString("state").matches("queued|running")) {
            save(
                c,
                job.put("state", "paused")
                    .put("saving", false)
                    .put("speed", 0)
                    .put("bytes", path(c, job.getString("id"), ".part").length())
                    .put("message", "Interrupted. Resume when ready."));
          }
        }
      } catch (JSONException ignored) {
      }
    }
    try {dispatch(c);}catch(RuntimeException ignored){}
  }

  static String snapshot(Context c) throws Exception {
    synchronized (LOCK) {
      JSONArray result = new JSONArray();
      for (JSONObject j : rows(c)) {
        String id = j.getString("id");
        if (!active.contains(id) && "running".equals(j.optString("state"))) {
          j.put("state", "paused").put("message", "Interrupted. Resume when ready.");
          save(c, j);
        }
        if (canChangeFormat(c, j)) j.put("canChangeFormat", true);
        j.remove("link");
        j.remove("folder");
        j.remove("linkKey");
        j.remove("sourceKey");
        result.put(j);
      }
      return new JSONObject()
          .put("jobs", result)
          .put("wifi", wifi(c))
          .put("folder", store(c).getString("directoryName", ""))
          .toString();
    }
  }

  static void start(Context c) {
    try {
      c.startForegroundService(new Intent(c, Downloads.class));
    } catch (RuntimeException error) {
      synchronized (LOCK) {
        try {
          for (JSONObject j : rows(c))
            if (j.optString("state").equals("queued"))
              save(c, j.put("state", "paused").put("message", "Open the app and retry."));
        } catch (JSONException ignored) {
        }
      }
      throw error;
    }
  }

  // Signed URLs can contain short-lived access parameters. Retain only duplicate keys after saving.
  static String duplicateKey(String url) throws Exception {
    byte[] digest =
        java.security.MessageDigest.getInstance("SHA-256")
            .digest(url.getBytes(java.nio.charset.StandardCharsets.UTF_8));
    return android.util.Base64.encodeToString(digest, android.util.Base64.NO_WRAP);
  }

  static void enqueue(Context c, JSONArray selections, Map<String, JSONObject> options)
      throws Exception {
    synchronized (LOCK) {
      if (selections.length() < 1 || selections.length() > 10)
        throw new Exception("Select up to ten files.");
      List<JSONObject> all = rows(c);
      List<JSONObject> additions = new ArrayList<>();
      for (int i = 0; i < selections.length(); i++) {
        JSONObject choice = selections.getJSONObject(i);
        JSONObject opt = options.get(choice.getString("token"));
        if (opt == null) throw new Exception("Refresh the preview first.");
        JSONObject job = new JSONObject(opt.toString());
        job.put("linkKey", duplicateKey(job.getString("link")));
        job.put("sourceKey", duplicateKey(job.getString("source")));
        job.remove("source");
        String mode = choice.getString("mode");
        if (job.optBoolean("comic") && !mode.equals("original"))
          throw new Exception("Choose Original for CBZ chapters.");
        if (!mode.matches("original|audio|mp4")) throw new Exception("Invalid output.");
        String name = job.getString("name");
        if (!mode.equals("original"))
          name = name.replaceFirst("\\.[^.]+$", "") + (mode.equals("audio") ? ".m4a" : ".mp4");
        for (JSONObject other : all)
          if (mode.equals(other.optString("mode"))
              && job.optString("engine").equals(other.optString("engine"))
              && (job.getString("linkKey").equals(other.optString("linkKey"))
                  || job.getString("sourceKey").equals(other.optString("sourceKey"))
                      && job.getString("quality").equals(other.optString("quality"))
                      && job.getString("name").equals(other.optString("inputName"))))
            throw new Exception(
                name + " is already in Downloads. Deselect it or remove its previous entry.");
        String folder = "";
        if (choice.getBoolean("toFolder")) {
          folder = store(c).getString("directory", "");
          if (folder.isEmpty()) throw new Exception("Choose a folder first.");
        } else if (!name.matches("(?i).+\\.(mp3|mp4|m4a|wav|ogg|opus|webm|flac|mkv|mov|aac|m4v|cbz)$"))
          throw new Exception("Choose a folder for non-media files.");
        String listId = choice.optString("listId", "");
        if (!listId.isEmpty()) {
          if(name.toLowerCase(Locale.ROOT).endsWith(".cbz"))throw new Exception("Chapters cannot be added to music playlists.");
          if (!folder.isEmpty() || !listId.matches("[0-9a-f]{32}"))
            throw new Exception("Choose a library playlist.");
          job.put("listId", listId);
        }
        long at=choice.optLong("startAt",0);
        if(job.has("engine")){
          int fit=choice.optInt("fit",0);
          String caption=choice.optString("caption","");
          if(fit<0||fit>8192||!caption.matches("en|ja|zh|ms|ko|fr|es|de|id|"))
            throw new Exception("Check the video size and language.");
          job.put("fit",fit).put("caption",caption).put("parallel",choice.optBoolean("parallel",true)).put("updates",choice.optBoolean("updates"));
        }
        int limit=choice.optInt("rate",0);
        if(at<0||at>System.currentTimeMillis()+30L*86400000||limit<0||limit>16384)
          throw new Exception("Choose a valid rate and time within 30 days.");
        job.put("rate",limit).put("startAt",at).put("id", UUID.randomUUID().toString())
            .put("created", System.currentTimeMillis() + i)
            .put("state", at>System.currentTimeMillis() ? "scheduled" : "queued")
            .put("inputName", job.getString("name"))
            .put("name", name)
            .put("mode", mode)
            .put("folder", folder)
            .put(
                "destination",
                folder.isEmpty() ? "Library" : store(c).getString("directoryName", "Folder"));
        all.add(job);
        additions.add(job);
      }
      SharedPreferences.Editor editor = store(c).edit();
      for (JSONObject j : additions) editor.putString(PREFIX + j.getString("id"), j.toString());
      if (!editor.commit()) throw new Exception("Could not save the queue. Check free space.");
    }
    dispatch(c);
  }

  static void purge(Context c, String id) {
    for (String s : new String[] {".part", ".tag", ".ready", ".output"}) path(c, id, s).delete();
  }

  private static boolean canChangeFormat(Context c, JSONObject job) throws JSONException {
    if (!FormatRetry.eligible(job)) return false;
    String id = job.getString("id");
    return !active.contains(id) && !path(c, id, ".part").exists() && !path(c, id, ".ready").exists();
  }

  static FormatRetry reviewFormat(Context c, String id) throws Exception {
    synchronized (LOCK) {
      JSONObject job = read(c, id);
      if (!canChangeFormat(c, job) || !Engine.supports(job.getString("link")))
        throw new Exception("Only stopped video tasks without a saved copy can change format.");
      return new FormatRetry(job);
    }
  }

  static void changeFormat(Context c, FormatRetry review, String engine) throws Exception {
    synchronized (LOCK) {
      JSONObject job = read(c, review.id);
      if (!canChangeFormat(c, job)) throw new Exception("This task changed. Check Downloads.");
      save(c, review.replacement(job, engine, rows(c)));
    }
    start(c);
  }

  static void command(Context c, String id, String action) throws Exception {
    synchronized (LOCK) {
      JSONObject j = read(c, id);
      String state = j.getString("state");
      if(action.equals("next") && state.equals("queued")){
        long first=System.currentTimeMillis();
        for(JSONObject pending:rows(c))
          if("queued".equals(pending.optString("state")))
            first=Math.min(first,pending.optLong("order",pending.optLong("created")));
        save(c,j.put("order",first-1).put("message","Next in queue"));
      } else if(action.equals("now") && state.equals("scheduled")){
        save(c,j.put("state","queued").put("startAt",0));
        dispatch(c);
      } else if (action.equals("pause") && (state.equals("queued") || state.equals("running"))) {
        if (j.optBoolean("saving")) throw new Exception("Finishing the selected file.");
        save(c, j.put("state", "paused").put("message", "Paused"));
        WebSource call = current;
        if (id.equals(running) && call != null) call.cancel();
      } else if (action.equals("resume") || action.equals("restart")) {
        if (!state.matches("paused|failed") || active.contains(id))
          throw new Exception("Wait for the task to pause.");
        if (action.equals("restart")) {
          purge(c, id);
          j.remove("completeBytes");
        }
        save(
            c,
            j.put("state", "queued")
                .put("message", "")
                .put("speed", 0)
                .put("bytes", path(c, id, ".part").length()));
        start(c);
      } else if (action.equals("imported") && state.equals("ready")) {
        save(c, j.put("state", "done").put("message", "Saved to library"));
        purge(c, id);
      } else if (action.equals("remove")) {
        if (active.contains(id)) throw new Exception("Pause the download first.");
        store(c).edit().remove(PREFIX + id).commit();
        purge(c, id);
      } else throw new Exception("Task state changed. Try again.");
    }
  }

  Notification notification(String title, String detail, int progress, boolean ongoing) {
    PendingIntent open =
        PendingIntent.getActivity(
            this,
            17,
            new Intent(this, Main.class)
                .setAction("hub.DOWNLOADS")
                .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP),
            PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    Notification.Builder builder = new Notification.Builder(this, CHANNEL)
        .setContentIntent(open)
        .setSmallIcon(
            ongoing
                ? android.R.drawable.stat_sys_download
                : android.R.drawable.stat_sys_download_done)
        .setContentTitle(title)
        .setContentText(detail)
        .setOnlyAlertOnce(true)
        .setOngoing(ongoing)
        .setAutoCancel(!ongoing)
        .setProgress(ongoing ? 100 : 0, Math.max(progress, 0), ongoing && progress < 0)
        .setStyle(new Notification.BigTextStyle().bigText(detail));
    String id = running;
    if (ongoing && id != null) {
      Intent action = new Intent(this, Downloads.class).setAction("hub.PAUSE")
          .setData(Uri.parse("hub:pause/" + id)).putExtra("job", id);
      builder.addAction(new Notification.Action.Builder(
          android.R.drawable.ic_media_pause, "Pause", PendingIntent.getService(
              this, 0, action, PendingIntent.FLAG_IMMUTABLE)).build());
    }
    return builder.build();
  }

  @Override
  public int onStartCommand(Intent intent, int flags, int startId) {
    if (intent != null && "hub.PAUSE".equals(intent.getAction())) {
      String id = intent.getStringExtra("job");
      if (id != null && id.equals(running)) {
        try { command(this, id, "pause"); } catch (Exception ignored) { /* Already saving. */ }
      }
    }
    notifications = getSystemService(NotificationManager.class);
    notifications.createNotificationChannel(
        new NotificationChannel(CHANNEL, "Internet downloads", NotificationManager.IMPORTANCE_LOW));
    startForeground(NOTICE, notification("Universal Downloader", "Preparing queue", -1, true));
    worker.execute(
        () -> {
          try {
            while (!closing) {
              JSONObject job = null;
              synchronized (LOCK) {
                for (JSONObject j : rows(this))
                  if (j.optString("state").equals("queued")) {
                    job = j;
                    break;
                  }
                if (job == null) break;
                running = job.getString("id");
                active.add(running);
                job.remove("order");
                save(this, job.put("state", "running").put("saving", false).put("speed", 0));
              }
              try {
                work(job);
              } finally {
                active.remove(running);
                running = null;
                current = null;
              }
            }
          } catch (Exception e) {
            notifications.notify(
                16, notification("Queue interrupted", "Open Downloads to retry.", 0, false));
          } finally {
            stopSelfResult(startId);
          }
        });
    return START_NOT_STICKY;
  }

  boolean paused(String id) {
    try {
      return closing || !read(this, id).optString("state").equals("running");
    } catch (Exception e) {
      return true;
    }
  }

  void update(JSONObject j, String message) throws Exception {
    synchronized (LOCK) {
      if (paused(j.getString("id"))) throw new InterruptedIOException();
      save(this, j.put("message", message));
    }
  }

  // Transfer counts describe one stream, never the entire job.
  void stage(JSONObject j, String label) throws Exception {
    update(j.put("transferring", false).put("speed", 0), label);
    notifications.notify(NOTICE, notification(j.optString("videoTitle", j.getString("name")), label, -1, true));
  }

  void work(JSONObject j) throws Exception {
    String id = j.getString("id"), name = j.getString("name");
    File part = path(this, id, ".part"),
        ready = path(this, id, ".ready"),
        output = path(this, id, ".output");
    String failure = null;
    try {
      if (!ready.exists()) {
        if (j.optLong("completeBytes", -1) != part.length() || !part.isFile()) {
          for (int attempt = 0; ; attempt++) {
            WebSource.Monitor monitor =
                new WebSource.Monitor() {
                  long last, prev, lastNetwork;

                  public void check() throws IOException {
                    if (closing || Thread.currentThread().isInterrupted())
                      throw new InterruptedIOException();
                    long now = SystemClock.elapsedRealtime();
                    if (now - lastNetwork > 350) {
                      if (paused(id)) throw new InterruptedIOException();
                      network(Downloads.this);
                      lastNetwork = now;
                    }
                  }

                  public void stage(String label) throws Exception {
                    last = 0;
                    Downloads.this.stage(j, label);
                  }

                  public void progress(String label, long bytes, long total) {
                    long now = SystemClock.elapsedRealtime();
                    if (!label.equals(j.optString("message"))) last = 0;
                    if (last != 0 && now - last < 650 && bytes != total) return;
                    try {
                      long rate =
                          last == 0 || bytes < prev
                              ? 0
                              : (bytes - prev) * 1000 / Math.max(1, now - last);
                      update(
                          j.put("transferring", true).put("bytes", bytes).put("size", total).put("speed", rate),
                          label);
                      int percent = total > 0 ? Math.min(100, (int) (100.0 * bytes / total)) : -1;
                      String info = label + (percent < 0 ? "" : " · " + percent + "%");
                      if (rate > 0) info += " · " + (rate / 1024) + " KB/s";
                      if (total > bytes && rate > 0) info += " · " + (total - bytes) / rate + "s left";
                      notifications.notify(NOTICE, notification(j.optString("videoTitle", name), info, percent, true));
                    } catch (Exception ignored) {
                    }
                    last = now;
                    prev = bytes;
                  }
                };
            try {
              stage(j, j.optBoolean("comic") ? "Reading chapter" : j.has("engine") ? "Checking video source" : "Connecting");
              current = new WebSource(WebSource.CLIENT, monitor);
              if (j.has("engine") || j.optBoolean("comic")) Engine.download(this, j, part, monitor);
              else current.copy(j, part, path(this, id, ".tag"));
              break;
            } catch (WebSource.Rejected permanent) {
              throw permanent;
            } catch (IOException interrupted) {
              if (paused(id)) throw interrupted;
              if (attempt >= 3) {
                if (interrupted instanceof WebSource.Temporary)
                  throw new WebSource.Rejected(interrupted.getMessage());
                throw interrupted;
              }
              int seconds = 2 << attempt;
              String waiting = "Retry " + (attempt + 1) + " of 3 in " + seconds + "s";
              stage(j, waiting);
              for (int t = 0; t < seconds * 4 && !paused(id); t++) Thread.sleep(250);
              if (paused(id)) throw new InterruptedIOException();
            }
          }
        }
        stage(
            j.put("bytes", part.length()).put("completeBytes", part.length()),
            "Preparing file");
        File source = part;
        if (!j.getString("mode").equals("original")) {
          remux(id, part, output, j.getString("mode").equals("audio"));
          source = output;
        }
        if (!source.renameTo(ready)) throw new IOException();
        path(this, id, ".tag").delete();
        part.delete();
      }
      boolean folder = !j.getString("folder").isEmpty();
      if (folder) {
        stage(j.put("saving", true), "Saving to folder");
        writeFolder(Uri.parse(j.getString("folder")), ready, j);
      }
      synchronized (LOCK) {
        if (paused(id)) return;
        j.remove("link");
        j.remove("folder");
        save(
            this,
            j.put("state", folder ? "done" : "ready")
                .put("speed", 0)
                .put("saving", false)
                .put("outputBytes", ready.length())
                .put("message", folder ? "Saved to folder" : "Open Hub to finish importing"));
        if (folder) ready.delete();
      }
      notifications.notify(
          id.hashCode(),
          notification(
              j.getString("name"),
              folder ? "Saved to folder" : "Open Hub to add to library",
              0,
              false));
    } catch (WebSource.Rejected e) {
      failure = e.getMessage();
    } catch (Exception e) {
      failure = ready.exists() ? "Cannot save. Check folder access and free space." : issue(this);
    }
    if (failure != null) {
      synchronized (LOCK) {
        if (paused(id)) return;
        save(
            this,
            j.put("speed", 0).put("saving", false).put("state", "failed").put("message", failure));
      }
      notifications.notify(id.hashCode(), notification(name, failure, 0, false));
    }
  }

  void writeFolder(Uri tree, File file, JSONObject j) throws Exception {
    ContentResolver resolver = getContentResolver();
    Uri parent =
        DocumentsContract.buildDocumentUriUsingTree(
            tree, DocumentsContract.getTreeDocumentId(tree));
    String mode = j.getString("mode");
    String mime =
        mode.equals("original")
            ? j.getString("type")
            : mode.equals("audio") ? "audio/mp4" : "video/mp4";
    Uri document = DocumentsContract.createDocument(resolver, parent, mime, j.getString("name"));
    if (document == null) throw new IOException();
    try (InputStream in = new FileInputStream(file);
        OutputStream out = resolver.openOutputStream(document, "wt")) {
      byte[] b = new byte[65536];
      int n;
      while ((n = in.read(b)) != -1) {
        if (closing) throw new InterruptedIOException();
        out.write(b, 0, n);
      }
    } catch (Exception e) {
      DocumentsContract.deleteDocument(resolver, document);
      throw e;
    }
  }

  // Stream-copy compatible codecs only. Never label transcoding or encrypted tracks as successful.
  void remux(String id, File src, File dst, boolean audioOnly) throws Exception {
    MediaExtractor reader = new MediaExtractor();
    MediaMuxer writer = null;
    try {
      reader.setDataSource(src.getPath());
      if (reader.getDrmInitData() != null) throw new IOException();
      writer = new MediaMuxer(dst.getPath(), MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4);
      Map<Integer, Integer> tracks = new HashMap<>();
      boolean audio = false, video = false;
      for (int i = 0; i < reader.getTrackCount(); i++) {
        MediaFormat format = reader.getTrackFormat(i);
        String mime = format.getString(MediaFormat.KEY_MIME);
        if ("audio/mp4a-latm".equals(mime) && !audio) audio = true;
        else if (!audioOnly && "video/avc".equals(mime) && !video) {
          video = true;
          if (format.containsKey(MediaFormat.KEY_ROTATION))
            writer.setOrientationHint(format.getInteger(MediaFormat.KEY_ROTATION));
        } else if (!audioOnly && mime.startsWith("audio/") && !audio) throw new IOException();
        else continue;
        reader.selectTrack(i);
        tracks.put(i, writer.addTrack(format));
      }
      if (audioOnly ? !audio : !video) throw new IOException();
      writer.start();
      ByteBuffer buf = ByteBuffer.allocateDirect(8 * 1024 * 1024);
      MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
      int count = 0;
      while (reader.getSampleTrackIndex() >= 0) {
        if (count++ % 64 == 0 && paused(id)) throw new InterruptedIOException();
        if (reader.getSampleSize() > buf.capacity()
            || (reader.getSampleFlags() & MediaExtractor.SAMPLE_FLAG_ENCRYPTED) != 0)
          throw new IOException();
        buf.clear();
        int n = reader.readSampleData(buf, 0);
        if (n < 0) break;
        info.set(
            0,
            n,
            reader.getSampleTime(),
            reader.getSampleFlags() & MediaExtractor.SAMPLE_FLAG_SYNC);
        writer.writeSampleData(tracks.get(reader.getSampleTrackIndex()), buf, info);
        reader.advance();
      }
      writer.stop();
    } catch (Exception e) {
      dst.delete();
      throw new WebSource.Rejected(
          "Cannot convert this file. Choose Original or check available space.");
    } finally {
      reader.release();
      if (writer != null) writer.release();
    }
  }

  @Override
  public void onTimeout(int startId, int type) {
    closing = true;
    stopSelf(startId);
  }

  @Override
  public void onDestroy() {
    closing = true;
    super.onDestroy();
  }

  @Override
  public IBinder onBind(Intent intent) {
    return null;
  }
}
