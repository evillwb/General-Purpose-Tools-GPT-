package io.github.evillwb.gpthub.media;

import android.content.*;
import android.database.Cursor;
import android.graphics.*;
import android.graphics.pdf.PdfRenderer;
import android.net.Uri;
import android.provider.DocumentsContract;
import android.provider.DocumentsContract.Document;
import android.util.Base64;
import android.webkit.*;
import java.io.*;
import java.util.*;
import java.util.concurrent.*;
import java.util.zip.*;
import org.json.*;

/** Short-lived picker grants. The bundled UI receives handles, never raw paths or grant URIs. */
public final class DocumentBridge {
  static final int OFFICE = 14, SCAN_SAVE = 15, SCAN_PICK = 16;
  private static final int FILES = 8, FOLDER = 9, SAVE = 10, COPY = 11;
  private static final String[] COLUMNS = {
    Document.COLUMN_DOCUMENT_ID,
    Document.COLUMN_DISPLAY_NAME,
    Document.COLUMN_SIZE,
    Document.COLUMN_MIME_TYPE
  };
  private final Main host;
  private final ContentResolver resolver;
  private final ExecutorService worker = Executors.newSingleThreadExecutor();
  private final Map<Item,Integer> duplicateGroups = new HashMap<>();
  private final Map<String, Item> items = new LinkedHashMap<>();
  private String state = "idle", message = "", name, type;
  private volatile boolean canceled, closed;
  private File temp;
  private Uri saved;
  private Item single;
  private OutputStream output;
  private ZipOutputStream pages;
  private long written;
  private int page;
  private String entrySuffix = ".pdf";
  private List<Item> pending;
  private String prefix;
  private boolean extract;
  private char[] pendingPassword;

  private static void wipe(char[] password) {
    if (password != null) Arrays.fill(password, (char) 0);
  }

  private static final class Item {
    final Uri uri;
    final String name, mime;
    final long size;

    Item(Uri source, String type, long bytes) {
      uri=source;
      mime=type;
      size=bytes;
      String ext = android.webkit.MimeTypeMap.getSingleton().getExtensionFromMimeType(type);
      name = type.equals("application/pdf") ? "Shared.pdf" : "Shared." + (ext == null ? "image" : ext);
    }

    Item(Uri uri, Cursor c) {
      this.uri = uri;
      String label = c.getString(1);
      name = DocumentFiles.name(label == null ? "File" : label);
      size = c.isNull(2) ? -1 : c.getLong(2);
      mime = c.getString(3) == null ? "application/octet-stream" : c.getString(3);
    }

    boolean pdf() {
      return mime.equals("application/pdf") || name.toLowerCase(Locale.ROOT).endsWith(".pdf");
    }
  }

  private final int saveRequest;

  DocumentBridge(Main host) {
    this(host, SAVE);
  }

  DocumentBridge(Main host, int request) {
    saveRequest = request;
    this.host = host;
    resolver = host.getContentResolver();
    File[] old = host.getCacheDir().listFiles((dir, n) -> n.startsWith("hub-docs-"));
    if (old != null)
      for (File f : old) if (f.lastModified() < System.currentTimeMillis() - 86400000L) f.delete();
  }

  private boolean idle() {
    return !closed && state.equals("idle");
  }

  @JavascriptInterface
  public synchronized String status() {
    try {
      JSONArray list = new JSONArray();
      for (Map.Entry<String, Item> e : items.entrySet()) {
        Item i = e.getValue();
        list.put(
            new JSONObject()
                .put("id", e.getKey())
                .put("name", i.name)
                .put("size", i.size)
                .put("duplicateGroup",duplicateGroups.get(i))
                .put("pdf", i.pdf()));
      }
      return new JSONObject()
          .put("items", list)
          .put("state", state)
          .put("message", message)
          .put("name", name)
          .put("bytes", temp == null ? 0 : temp.length())
          .put("share", saved != null)
          .toString();
    } catch (JSONException e) {
      return "{}";
    }
  }

  private void picker(Intent intent, int code) {
    state = "picking";
    host.runOnUiThread(
        () -> {
          try {
            host.startActivityForResult(intent, code);
          } catch (Exception e) {
            result(code, null);
            host.message("No compatible document picker.");
          }
        });
  }

  @JavascriptInterface
  public synchronized void pick(String kind) {
    if (!idle()) return;
    message = "";
    saved = null;
    if (saveRequest == SCAN_SAVE)
      picker(
          new Intent(Intent.ACTION_OPEN_DOCUMENT)
              .addCategory(Intent.CATEGORY_OPENABLE)
              .setType("*/*")
              .putExtra(
                  Intent.EXTRA_MIME_TYPES,
                  new String[] {"application/pdf", "image/png", "image/jpeg", "image/webp"}),
          SCAN_PICK);
    else if (kind.equals("office") || kind.equals("office-pdf"))
      picker(
          new Intent(Intent.ACTION_OPEN_DOCUMENT)
              .addCategory(Intent.CATEGORY_OPENABLE)
              .setType(kind.equals("office-pdf") ? "application/pdf" : "*/*"),
          OFFICE);
    else if (kind.equals("folder")) picker(new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE), FOLDER);
    else
      picker(
          new Intent(Intent.ACTION_OPEN_DOCUMENT)
              .addCategory(Intent.CATEGORY_OPENABLE)
              .setType(kind.equals("pdf") ? "application/pdf" : "*/*")
              .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true),
          FILES);
  }

  private static boolean content(Uri u) {
    return u != null && "content".equals(u.getScheme());
  }

  synchronized boolean receive(Uri uri) {
    if (closed || !state.equals("idle") || saveRequest != SCAN_SAVE) return false;
    state="working";
    message="Opening shared document…";
    worker.execute(()->{
      try {
        String type=resolver.getType(uri);
        if(type==null||!(type.equals("application/pdf")||type.startsWith("image/")))throw new IOException();
        try(android.content.res.AssetFileDescriptor fd=resolver.openAssetFileDescriptor(uri,"r")){
          if(fd==null||fd.getLength()>DocumentFiles.PDF_LIMIT)throw new IOException();
          synchronized(this){
            items.clear();
            add(new Item(uri,type,fd.getLength()));
            message="Shared for offline OCR.";
          }
        }
      }catch(Exception e){
        synchronized(this){message="Cannot open this share. Choose an image or PDF.";}
      }finally{synchronized(this){state="idle";}}
    });
    return true;
  }

  synchronized void result(int code, Intent data) {
    if (!state.equals("picking") || closed) return;
    Uri uri = data == null ? null : data.getData();
    if (data == null || (code != FILES && !content(uri))) {
      state = code == saveRequest ? "ready" : "idle";
      message = "Selection canceled.";
      pending = null;
      wipe(pendingPassword);
      pendingPassword = null;
      return;
    }
    canceled = false;
    state = "working";
    if (code == OFFICE || code == SCAN_PICK) items.clear();
    if (code == saveRequest) {
      state = "saving";
      message = "Saving copy…";
      worker.execute(() -> saveTo(uri));
    } else if (code == COPY) {
      List<Item> files = pending;
      pending = null;
      char[] password = pendingPassword;
      pendingPassword = null;
      if (extract) worker.execute(() -> unpack(files.get(0), uri, password));
      else worker.execute(() -> process(files, prefix, uri, null));
    } else {
      message = "Reading selection…";
      worker.execute(() -> collect(code, data));
    }
  }

  private void check() throws IOException {
    if (canceled || closed) throw new InterruptedIOException();
  }

  private synchronized void add(Item item) {
    if (Document.MIME_TYPE_DIR.equals(item.mime)) return;
    for (Item other : items.values()) if (item.uri.equals(other.uri)) return;
    items.put(UUID.randomUUID().toString(), item);
  }

  private void collect(int code, Intent data) {
    int before = items.size();
    String issue = "";
    try {
      if (code == FOLDER) {
        Uri tree = data.getData();
        Uri children =
            DocumentsContract.buildChildDocumentsUriUsingTree(
                tree, DocumentsContract.getTreeDocumentId(tree));
        try (Cursor c = resolver.query(children, COLUMNS, null, null, null)) {
          if (c == null) throw new IOException();
          while (items.size() < DocumentFiles.MAX_FILES && c.moveToNext()) {
            check();
            add(new Item(DocumentsContract.buildDocumentUriUsingTree(tree, c.getString(0)), c));
          }
        }
      } else {
        ClipData clip = data.getClipData();
        for (int j = 0;
            j < (clip == null ? 1 : clip.getItemCount()) && items.size() < DocumentFiles.MAX_FILES;
            j++) {
          check();
          Uri uri = clip == null ? data.getData() : clip.getItemAt(j).getUri();
          if (!content(uri)) continue;
          try (Cursor c = resolver.query(uri, COLUMNS, null, null, null)) {
            if (c != null && c.moveToFirst()) add(new Item(uri, c));
            else issue = " Some files were unavailable.";
          } catch (RuntimeException e) {
            issue = " Some files were unavailable.";
          }
        }
      }
    } catch (Exception e) {
      issue = canceled ? " Stopped." : " Could not read the selection.";
    }
    synchronized (this) {
      state = "idle";
      message =
          (items.size() - before)
              + (items.size() - before == 1 ? " file added." : " files added.")
              + issue
              + (items.size() >= DocumentFiles.MAX_FILES ? " Limit of 200 reached." : "");
    }
  }

  WebResourceResponse libraryFile(String id) throws IOException {
    Item item;
    synchronized(this) { item=items.get(id); }
    if(item==null || item.size<=0 || item.size>128L*1024*1024 ||
        !item.name.toLowerCase(Locale.ROOT).matches(".*\\.(mp3|m4a|wav|flac|ogg|opus|aac|mp4|m4v|webm|mov|mkv)"))
      throw new IOException();
    return new WebResourceResponse("application/octet-stream",null,200,"OK",
        Collections.singletonMap("Cache-Control","no-store"),open(item));
  }

  WebResourceResponse source(String id) throws IOException {
    Item item;
    synchronized (this) {
      item = items.get(id);
    }
    if (item == null || (saveRequest == SAVE && !item.pdf()) || item.size > DocumentFiles.PDF_LIMIT)
      throw new IOException();
    Map<String, String> headers = new HashMap<>();
    headers.put("Cache-Control", "no-store");
    headers.put("X-Content-Type-Options", "nosniff");
    return new WebResourceResponse(
        "application/octet-stream", null, 200, "OK", headers, open(item));
  }

  private InputStream open(Item item) throws IOException {
    InputStream in = resolver.openInputStream(item.uri);
    if (in == null) throw new IOException();
    return in;
  }

  @JavascriptInterface
  public synchronized void remove(String id) {
    duplicateGroups.clear();
    if (!idle()) return;
    if (id.equals("*")) {
      items.clear();
      saved = null;
    } else items.remove(id);
    message = "";
  }

  private void cleanup() {
    try {
      if (output != null) output.close();
    } catch (IOException ignored) {
    }
    output = null;
    pages = null;
    if (temp != null) temp.delete();
    temp = null;
    single = null;
    name = null;
    type = null;
  }

  private synchronized void fail(String why) {
    cleanup();
    message = why;
    state = "idle";
  }

  private void prepare(String raw, String suffix, String mime) throws IOException {
    name = DocumentFiles.name(raw);
    if (!name.toLowerCase(Locale.ROOT).endsWith(suffix)) name += suffix;
    type = mime;
    temp = File.createTempFile("hub-docs-", suffix, host.getCacheDir());
  }

  @JavascriptInterface
  public synchronized String files(String mode, String ids, String title) {
    return operate(mode, ids, title, null);
  }

  @JavascriptInterface
  public synchronized String secureFiles(String mode, String ids, String title, String password) {
    if (!mode.equals("zip") && !mode.equals("extract")) return "Choose a ZIP action.";
    if (password.isEmpty()
        || password.length() > 128
        || (mode.equals("zip") && password.trim().length() < 8)) return "Check your ZIP password.";
    return operate(mode, ids, title, password);
  }

  private String operate(String mode, String ids, String title, String password) {
    if (!idle()) return "Finish the current task first.";
    try {
      JSONArray selected = new JSONArray(ids);
      List<Item> files = new ArrayList<>();
      for (int i = 0; i < selected.length(); i++) {
        Item item = items.get(selected.getString(i));
        if (item == null || files.contains(item)) return "Refresh the selection.";
        files.add(item);
      }
      if (files.size() > DocumentFiles.MAX_FILES) return "Select up to 200 files.";
      if (files.isEmpty()) return "Select at least one file.";
      saved = null;
      message = "";
      canceled = false;
      extract = mode.equals("extract");
      if (extract
          && (files.size() != 1 || !files.get(0).name.toLowerCase(Locale.ROOT).endsWith(".zip")))
        return "Select a single ZIP file.";
      if (mode.equals("duplicates")) {
        duplicateGroups.clear();
        state = "working";
        worker.execute(() -> duplicates(files));
      } else if (mode.equals("copy") || extract) {
        pendingPassword = password == null ? null : password.toCharArray();
        pending = files;
        prefix = title.trim();
        picker(new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE), COPY);
      } else if (mode.equals("zip")) {
        prepare(title, ".zip", "application/zip");
        state = "working";
        char[] secret = password == null ? null : password.toCharArray();
        worker.execute(() -> process(files, "", null, secret));
      } else if (mode.equals("save") && files.size() == 1) {
        single = files.get(0);
        name = single.name;
        type = single.mime;
        state = "ready";
        save();
      } else return "Choose one file for Save As.";
      return "";
    } catch (Exception e) {
      fail("Cannot prepare files. Check free storage.");
      return message;
    }
  }

  private void duplicates(List<Item> files) {
    Map<String,List<Item>> byHash = new LinkedHashMap<>();
    byte[] bytes = new byte[65536];
    long total=0;
    try {
      java.security.MessageDigest hash=java.security.MessageDigest.getInstance("SHA-256");
      for(Item file:files){
        check();
        try(InputStream in=open(file)){
          int n;
          while((n=in.read(bytes))!=-1){
            check();
            if((total+=n)>2L*1024*1024*1024)throw new IOException();
            hash.update(bytes,0,n);
          }
        }
        String key=Base64.encodeToString(hash.digest(),Base64.NO_WRAP);
        byHash.computeIfAbsent(key,k->new ArrayList<>()).add(file);
      }
      synchronized(this){
        int group=0;
        for(List<Item> duplicates:byHash.values()){
          if(duplicates.size()<2)continue;
          group++;
          for(Item file:duplicates)duplicateGroups.put(file,group);
        }
        state="idle";
        message=group+" duplicate groups found. No files were removed.";
      }
    }catch(Exception e){
      fail(canceled?"Canceled.":"Check folder access and select up to 2 GiB.");
    }
  }

  private void process(List<Item> files, String prefix, Uri tree, char[] password) {
    int done = 0;
    boolean archive = tree == null;
    Uri partial = null;
    try {
      Uri parent =
          archive
              ? null
              : DocumentsContract.buildDocumentUriUsingTree(
                  tree, DocumentsContract.getTreeDocumentId(tree));
      Set<String> names = new HashSet<>();
      try (OutputStream stream =
              archive ? new BufferedOutputStream(new FileOutputStream(temp)) : null;
          ZipOutputStream zip = archive && password == null ? new ZipOutputStream(stream) : null;
          SecureZip secure = password == null ? null : new SecureZip(stream, password)) {
        for (Item item : files) {
          check();
          String filename = DocumentFiles.unique(item.name, prefix, done + 1, names);
          synchronized (this) {
            message =
                (archive ? "Packing " : "Copying ")
                    + (done + 1)
                    + " of "
                    + files.size()
                    + " · "
                    + filename;
          }
          try (InputStream in = open(item)) {
            if (secure != null) secure.add(filename, in, this::check);
            else if (archive) DocumentFiles.zipEntry(zip, filename, in, this::check);
            else {
              Uri target = DocumentsContract.createDocument(resolver, parent, item.mime, filename);
              if (!content(target) || original(target)) throw new IOException();
              partial = target;
              try (OutputStream out = resolver.openOutputStream(target, "wt")) {
                DocumentFiles.copy(in, out, this::check);
              }
              partial = null;
            }
          }
          done++;
        }
      }
      synchronized (this) {
        if (closed || canceled) throw new IOException();
        state = archive ? "ready" : "idle";
        message =
            password != null
                ? "AES-256 ZIP ready to save."
                : archive ? "ZIP ready to save." : done + " copies saved.";
      }
    } catch (Exception e) {
      boolean left = false;
      if (partial != null)
        try {
          left = !DocumentsContract.deleteDocument(resolver, partial);
        } catch (Exception ignored) {
          left = true;
        }
      fail(
          (canceled ? "Canceled." : "Check storage and access to the selected files.")
              + (archive ? "" : " " + done + " copies saved.")
              + (left ? " Check the folder for a partial copy." : ""));
    } finally {
      wipe(password);
    }
  }

  private synchronized boolean original(Uri uri) {
    for (Item item : items.values()) if (item.uri.equals(uri)) return true;
    return false;
  }

  // Bound the generated data and allow only the output formats produced by the bundled workers.
  @JavascriptInterface
  public synchronized boolean beginAsset(String title, String ext, boolean archive) {
    if (!idle()) return false;
    String mime;
    switch (ext) {
      case "txt":
        mime = "text/plain";
        break;
      case "csv":
        mime = "text/csv";
        break;
      case "md":
        mime = "text/markdown";
        break;
      case "docx":
        mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
        break;
      case "xlsx":
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
        break;
      case "pptx":
        mime = "application/vnd.openxmlformats-officedocument.presentationml.presentation";
        break;
      case "jpg":
        mime = "image/jpeg";
        break;
      case "png":
        mime = "image/png";
        break;
      case "webp":
        mime = "image/webp";
        break;
      case "pdf":
        mime = "application/pdf";
        break;
      default:
        return false;
    }
    entrySuffix = "." + ext;
    try {
      saved = null;
      prepare(title, archive ? ".zip" : entrySuffix, archive ? "application/zip" : mime);
      output = new BufferedOutputStream(new FileOutputStream(temp));
      if (archive) output = pages = new ZipOutputStream(output);
      written = 0;
      page = 0;
      state = "building";
      message = "";
      return true;
    } catch (Exception e) {
      fail("Unable to create a working file.");
      return false;
    }
  }

  @JavascriptInterface
  public synchronized boolean begin(String title, boolean split) {
    return beginAsset(title, "pdf", split);
  }

  @JavascriptInterface
  public synchronized boolean append(String data, boolean first) {
    if (!state.equals("building")) return false;
    try {
      if (data.length() > 524288) throw new IOException();
      byte[] bytes = Base64.decode(data, Base64.NO_WRAP);
      written += bytes.length;
      if (written > 2 * DocumentFiles.PDF_LIMIT) throw new IOException();
      if (first && pages != null) {
        if (++page > 50) throw new IOException();
        pages.putNextEntry(
            new ZipEntry(String.format(Locale.ROOT, "page-%03d" + entrySuffix, page)));
      }
      output.write(bytes);
      return true;
    } catch (Exception e) {
      fail("Check free space or select fewer pages.");
      return false;
    }
  }

  @JavascriptInterface
  public synchronized void finish() {
    if (!state.equals("building")) return;
    try {
      output.close();
      output = null;
      pages = null;
      if (written == 0) throw new IOException();
      state = "ready";
      message = "Ready to save.";
    } catch (Exception e) {
      fail("Unable to finish. Check free space.");
    }
  }

  @JavascriptInterface
  public synchronized void cancel() {
    if (state.equals("working")) canceled = true;
    else if (state.equals("building") || state.equals("ready")) fail("Working copy discarded.");
  }

  @JavascriptInterface
  public synchronized void save() {
    if (!state.equals("ready")) return;
    picker(
        new Intent(Intent.ACTION_CREATE_DOCUMENT)
            .addCategory(Intent.CATEGORY_OPENABLE)
            .setType(type)
            .putExtra(Intent.EXTRA_TITLE, name),
        saveRequest);
  }

  private void saveTo(Uri uri) {
    try {
      if (original(uri)) throw new IOException();
      try (InputStream in = single == null ? new FileInputStream(temp) : open(single);
          OutputStream out = resolver.openOutputStream(uri, "wt")) {
        DocumentFiles.copy(in, out, () -> {});
      }
      synchronized (this) {
        saved = uri;
        savedType = type;
        message = "Saved " + name + ".";
        cleanup();
        state = "idle";
      }
    } catch (Exception e) {
      synchronized (this) {
        if (closed) cleanup();
        state = "ready";
        message = "Could not save. Check for a partial copy and try another location.";
      }
    }
  }

  private String savedType;

  @JavascriptInterface
  public synchronized void share() {
    if (!idle() || saved == null) return;
    Intent send =
        new Intent(Intent.ACTION_SEND)
            .setType(savedType)
            .putExtra(Intent.EXTRA_STREAM, saved)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
    send.setClipData(ClipData.newRawUri("Saved file", saved));
    host.runOnUiThread(
        () -> {
          try {
            host.startActivity(Intent.createChooser(send, "Share saved copy"));
          } catch (Exception e) {
            host.message("Try sharing from Files.");
          }
        });
  }

  synchronized void close() {
    wipe(pendingPassword);
    pendingPassword = null;
    closed = true;
    canceled = true;
    if (!state.equals("saving") && !state.equals("working")) cleanup();
    worker.shutdown();
  }

  WebResourceResponse raster(String path) throws IOException {
    String[] parts = path.split("/");
    if (parts.length != 3) throw new IOException();
    Item item;
    synchronized (this) {
      item = items.get(parts[0]);
    }
    if (item == null || !item.pdf() || item.size > DocumentFiles.PDF_LIMIT) throw new IOException();
    boolean compact = parts[2].equals("compact");
    boolean small=parts[2].equals("small"), clear=parts[2].equals("clear");
    int edge = small ? 950 : clear ? 1800 : compact || parts[2].equals("compare") ? 1300 : 2200;
    android.os.ParcelFileDescriptor fd = resolver.openFileDescriptor(item.uri, "r");
    if (fd == null) throw new IOException();
    PdfRenderer doc;
    try {
      doc = new PdfRenderer(fd);
    } catch (Exception e) {
      fd.close();
      throw new IOException(e);
    }
    try (PdfRenderer ignored = doc;
        PdfRenderer.Page page = doc.openPage(Integer.parseInt(parts[1]))) {
      double scale = Math.min(3, edge / (double) Math.max(page.getWidth(), page.getHeight()));
      Bitmap bmp =
          Bitmap.createBitmap(
              Math.max(1, (int) (page.getWidth() * scale)),
              Math.max(1, (int) (page.getHeight() * scale)),
              Bitmap.Config.ARGB_8888);
      try {
        bmp.eraseColor(Color.WHITE);
        page.render(bmp, null, null, PdfRenderer.Page.RENDER_MODE_FOR_PRINT);
        ByteArrayOutputStream data = new ByteArrayOutputStream();
        boolean lossless = parts[2].equals("redact");
        if (!bmp.compress(
            lossless ? Bitmap.CompressFormat.PNG : Bitmap.CompressFormat.JPEG,
            small ? 48 : clear ? 80 : compact ? 62 : 90,
            data)) throw new IOException();
        return new WebResourceResponse(
            lossless ? "image/png" : "image/jpeg",
            null,
            200,
            "OK",
            Collections.singletonMap("Cache-Control", "no-store"),
            new ByteArrayInputStream(data.toByteArray()));
      } finally {
        bmp.recycle();
      }
    }
  }

  private void unpack(Item item, Uri tree, char[] password) {
    int[] done = {0};
    try (InputStream input = open(item)) {
      Uri folder =
          DocumentsContract.buildDocumentUriUsingTree(
              tree, DocumentsContract.getTreeDocumentId(tree));
      DocumentFiles.EntryWriter writer =
          (filename, stream) -> {
            check();
            synchronized (this) {
              message = "Extracting " + filename;
            }
            Uri target =
                DocumentsContract.createDocument(
                    resolver, folder, "application/octet-stream", filename);
            if (!content(target) || original(target)) throw new IOException();
            try (OutputStream out = resolver.openOutputStream(target, "wt")) {
              DocumentFiles.copy(stream, out, this::check);
            } catch (Exception e) {
              try {
                DocumentsContract.deleteDocument(resolver, target);
              } catch (Exception ignored) {
              }
              throw new IOException(e);
            }
            done[0]++;
          };
      if (password == null) DocumentFiles.unpack(input, this::check, writer);
      else {
        synchronized (this) {
          message = "Verifying encrypted ZIP…";
        }
        SecureZip.unpack(input, host.getCacheDir(), password, this::check, writer);
      }
      synchronized (this) {
        state = "idle";
        message = done[0] + " files extracted.";
      }
    } catch (Exception e) {
      fail(
          (canceled
                  ? "Canceled."
                  : password != null
                      ? "Check the password, AES ZIP format, space and folder access."
                      : "Check ZIP format, safety limits and folder access.")
              + " "
              + done[0]
              + " files saved. Check for partial copies.");
    } finally {
      wipe(password);
    }
  }
}
