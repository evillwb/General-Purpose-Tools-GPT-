package io.github.evillwb.gpthub.media;

import android.app.Activity;
import android.content.*;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.*;
import android.util.Base64;
import android.view.*;
import android.webkit.*;
import android.widget.Toast;
import java.io.*;
import java.net.HttpURLConnection;
import java.util.*;

public class Main extends Activity {
    private static final String ORIGIN="https://media.gpt-hub.invalid";
    private WebView web;
    private DownloadBridge internet;
    private Updates updates;
    private Editor editor;
    private DocumentBridge documents, photos, office, scans;
    private boolean editPicker;
    private volatile boolean pendingScan;
    private boolean acceptScan(Intent intent){
        if(intent==null||!Intent.ACTION_SEND.equals(intent.getAction()))return false;
        String mime=intent.getType();
        if(mime==null||!(mime.startsWith("image/")||mime.equals("application/pdf")))return false;
        try{
            Uri uri=intent.getParcelableExtra(Intent.EXTRA_STREAM);
            int grant=Intent.FLAG_GRANT_READ_URI_PERMISSION;
            if(uri==null||!"content".equals(uri.getScheme())||uri.getAuthority()==null||
                uri.getAuthority().contains("@")||(intent.getFlags()&grant)==0||
                checkUriPermission(uri,android.os.Process.myPid(),android.os.Process.myUid(),grant)!=PackageManager.PERMISSION_GRANTED)
                throw new SecurityException();
            android.content.pm.ProviderInfo provider=getPackageManager().resolveContentProvider(uri.getAuthority(),0);
            if(provider==null||provider.applicationInfo.uid==getApplicationInfo().uid)throw new SecurityException();
            pendingScan=scans.receive(uri);
            if(!pendingScan)message("Finish the current scan first.");
        }catch(RuntimeException e){message("Cannot read that share. Select the file in Scan instead.");}
        return true;
    }
    void keepAwake(boolean value){runOnUiThread(()->web.setKeepScreenOn(value));}
    @Override protected void onNewIntent(Intent intent){
        super.onNewIntent(intent);
        boolean scan=acceptScan(intent);
        if(!scan)internet.accept(intent);
        if(tools!=null)closeTools("library");
        web.evaluateJavascript(scan?"window.receiveScan?.()":"window.receiveDownload?.()",null);
    }
    private android.widget.FrameLayout container;
    private WebChromeClient chooser;
    private Tools tools;
    private ValueCallback<Uri[]> picker;
    private File output;
    private FileOutputStream stream;
    private String title;
    private boolean choosing;

    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        web=new WebView(this);
        web.setBackgroundColor(0xff10121a);
        container=new android.widget.FrameLayout(this);
        container.addView(web);
        container.setOnApplyWindowInsetsListener((v,i)->{
            v.setPadding(i.getSystemWindowInsetLeft(),i.getSystemWindowInsetTop(),
                i.getSystemWindowInsetRight(),i.getSystemWindowInsetBottom());
            return i;
        });
        setContentView(container);
        WebSettings settings=web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        internet=new DownloadBridge(this);
        updates=new Updates(this);
        web.addJavascriptInterface(updates,"HubUpdates");
        documents=new DocumentBridge(this);
        web.addJavascriptInterface(documents,"HubFiles");
        photos=new DocumentBridge(this,12);
        web.addJavascriptInterface(photos,"HubPhotos");
        office=new DocumentBridge(this,13);
        web.addJavascriptInterface(office,"HubOffice");
        scans=new DocumentBridge(this,DocumentBridge.SCAN_SAVE);
        web.addJavascriptInterface(scans,"HubScans");
        if(state==null&&!acceptScan(getIntent()))internet.accept(getIntent());
        editor=new Editor(this);
        web.addJavascriptInterface(editor,"HubEditor");
        web.addJavascriptInterface(internet,"HubDownloads");
        web.addJavascriptInterface(new Bridge(),"HubMedia");
        web.setWebViewClient(new WebViewClient(){
            @Override public boolean onRenderProcessGone(WebView view,RenderProcessGoneDetail info){
                SharedPreferences prefs=getSharedPreferences("health",MODE_PRIVATE);
                long now=System.currentTimeMillis(),last=prefs.getLong("renderer",0);
                prefs.edit().putLong("renderer",now).putBoolean("crash",info.didCrash()).apply();
                container.removeView(view);
                if(now-last>60000){message("Player interrupted. Restoring your library.");recreate();}
                else{message("Renderer stopped twice. Reopen Hub to retry.");finish();}
                return true;
            }
            @Override public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest req){return true;}
            @Override public WebResourceResponse shouldInterceptRequest(WebView v,WebResourceRequest req){
                if(!req.getMethod().equals("GET")||!req.getUrl().toString().startsWith(ORIGIN+"/"))return error(403);
                String path=req.getUrl().getPath();
                try{
                    if(path.equals("/api/reader/translate"))return translate(req.getUrl());
                    if(path.matches("/spotify/[a-zA-Z0-9]{22}"))return spotify(path.substring(9));
                    if(path.matches("/internet/[a-f0-9-]{36}")){
                        String id=path.substring(10);
                        if(!"ready".equals(Downloads.read(Main.this,id).optString("state")))return error(404);
                        return response("application/octet-stream",new FileInputStream(Downloads.path(Main.this,id,".ready")));
                    }
                    if(path.startsWith("/scan/"))return scans.source(path.substring(6));
                    if(path.startsWith("/scan-page/"))return scans.raster(path.substring(11));
                    if(path.startsWith("/office/"))return office.source(path.substring(8));
                    if(path.startsWith("/slide/"))return office.raster(path.substring(7));
                    if(path.startsWith("/raster/"))return documents.raster(path.substring(8));
                    if(path.matches("/library-file/[a-f0-9-]{36}"))return documents.libraryFile(path.substring(14));
                    if(path.startsWith("/document/"))return documents.source(path.substring(10));
                    if(path.equals(Transfers.API)||path.equals("/api/library/sync-manifest")||path.matches("/api/library/lyrics/[a-f0-9]{64}")||path.matches("/api/jobs/[a-f0-9]{32}"))return history(path);
                    if(path.matches("/saved/"+Transfers.KEY)){
                        return response("application/octet-stream",new FileInputStream(Transfers.file(Main.this,path.substring(7),true)));
                    }
                    String type;
                    switch(path){
                        case "/index.html":type="text/html";break;
                        case "/whisper-node.wasm":case "/unrar.wasm":case "/qpdf.wasm":type="application/wasm";break;
                        case "/tiny.bin":case "/jpn.traineddata":case "/ocr-core.wasm":
                        case "/msa.traineddata":case "/chi_sim.traineddata":case "/eng.traineddata":type="application/octet-stream";break;
                        case "/speech-runtime.js":case "/whisper-node.js":case "/speech-worker.js":case "/book-worker.js":case "/bubble-worker.js":case "/qpdf.js":
                        case "/documents-worker.js":
                        case "/creative-worker.js":
                        case "/scan-worker.js":
                        case "/ocr-core.js":
                        case "/office-worker.js":
                        case "/text-reader.js":
                        case "/tools/qr.js":
                        case "/tools/pdf.js":
                        case "/media.js":type="application/javascript";break;
                        case "/media.css":type="text/css";break;
                        case "/icon.png":type="image/png";break;
                        default:return error(404);
                    }
                    return response(type,getAssets().open(path.substring(1)));
                }catch(Exception e){return error(502);}
            }
        });
        chooser=new WebChromeClient(){
            @Override public boolean onShowFileChooser(WebView w,ValueCallback<Uri[]> callback,FileChooserParams params){
                if(picker!=null)picker.onReceiveValue(null);
                picker=callback;
                boolean multi=params.getMode()==FileChooserParams.MODE_OPEN_MULTIPLE;
                boolean images=w==web&&multi&&Arrays.toString(params.getAcceptTypes()).contains("image/");
                boolean playlist=Arrays.toString(params.getAcceptTypes()).matches(".*(text/|csv|lrc|srt|json|zip).*");
                editPicker=w==web&&!multi&&Arrays.toString(params.getAcceptTypes()).contains("video/");
                Intent intent=new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                    .setType(w!=web||multi||playlist||editPicker?"*/*":"image/*").putExtra(Intent.EXTRA_ALLOW_MULTIPLE,multi);
                if(images)intent.setType("image/*");
                else if((multi||editPicker)&&w==web&&!playlist)intent.putExtra(Intent.EXTRA_MIME_TYPES,new String[]{"audio/*","video/*"});
                try{startActivityForResult(intent,1);}
                catch(Exception e){picker.onReceiveValue(null);picker=null;}
                return true;
            }
        };
        web.setWebChromeClient(chooser);
        web.loadUrl(ORIGIN+"/index.html");
    }
    private WebResourceResponse response(String mime,InputStream data){
        return new WebResourceResponse(mime,mime.startsWith("image")||mime.endsWith("stream")||mime.equals("application/wasm")?null:"UTF-8",
            200,"OK",Collections.singletonMap("Cache-Control","no-store"),data);
    }
    private WebResourceResponse error(int status){
        return new WebResourceResponse("text/plain","UTF-8",status,"Unavailable",null,new ByteArrayInputStream(new byte[0]));
    }
    private WebResourceResponse translate(Uri params){
        try{
            String from=params.getQueryParameter("from"),to=params.getQueryParameter("to"),q=params.getQueryParameter("q");
            if(!from.matches("ja|zh|en")||!to.matches("zh|en|ms|ja|es")||q.isEmpty()||q.getBytes("UTF-8").length>500)return error(422);
            okhttp3.HttpUrl url=okhttp3.HttpUrl.get("https://api.mymemory.translated.net/get").newBuilder()
                .addQueryParameter("q",q).addQueryParameter("langpair",from+"|"+to).build();
            okhttp3.Request request=new okhttp3.Request.Builder().url(url).build();
            try(okhttp3.Response r=WebSource.CLIENT.newBuilder().followRedirects(false).callTimeout(12,java.util.concurrent.TimeUnit.SECONDS).build().newCall(request).execute()){
                if(!r.isSuccessful())return error(502);
                org.json.JSONObject data=new org.json.JSONObject(r.peekBody(65536).string());
                if(data.getInt("responseStatus")!=200)return error(502);
                String text=data.getJSONObject("responseData").getString("translatedText");
                return response("application/json",new ByteArrayInputStream(new org.json.JSONObject().put("text",text).toString().getBytes("UTF-8")));
            }
        }catch(Exception e){return error(502);}
    }
    private WebResourceResponse spotify(String id) {
        okhttp3.Request request=new okhttp3.Request.Builder().url("https://open.spotify.com/embed/playlist/"+id).build();
        try(okhttp3.Response page=WebSource.CLIENT.newBuilder().followRedirects(false).callTimeout(15,java.util.concurrent.TimeUnit.SECONDS).build().newCall(request).execute()){
            if(!page.isSuccessful())return error(502);
            byte[] bytes=page.peekBody(4000001).bytes();
            if(bytes.length>4000000)return error(413);
            org.jsoup.nodes.Element script=org.jsoup.Jsoup.parse(new String(bytes,"UTF-8")).getElementById("__NEXT_DATA__");
            if(script==null)return error(404);
            org.json.JSONObject entity=new org.json.JSONObject(script.data()).getJSONObject("props").getJSONObject("pageProps").getJSONObject("state").getJSONObject("data").getJSONObject("entity");
            org.json.JSONArray items=entity.getJSONArray("trackList"), tracks=new org.json.JSONArray();
            for(int i=0;i<items.length() && i<3000;i++){
                org.json.JSONObject item=items.getJSONObject(i);
                String title=item.optString("title","");
                if(title.trim().isEmpty())continue;
                tracks.put(new org.json.JSONObject().put("title",title).put("artist",item.optString("subtitle","")).put("seconds",item.optLong("duration",0)/1000.0));
            }
            String json=new org.json.JSONObject().put("name",entity.optString("name",entity.optString("title","Spotify playlist"))).put("tracks",tracks).toString();
            return response("application/json",new ByteArrayInputStream(json.getBytes("UTF-8")));
        }catch(Exception unavailable){return error(502);}
    }
    private WebResourceResponse history(String path) throws IOException {
        Transfers.Session s=Transfers.session;
        if(s==null||!s.authorize())return error(401);
        HttpURLConnection c=s.open(path);
        try{
            if(c.getResponseCode()!=200)return error(c.getResponseCode()==401?401:502);
            try(InputStream in=c.getInputStream();ByteArrayOutputStream data=new ByteArrayOutputStream()){
                byte[] buf=new byte[32768];
                int n;
                while((n=in.read(buf))!=-1){
                    if(data.size()+n>16777216)return error(413);
                    data.write(buf,0,n);
                }
                return response("application/json",new ByteArrayInputStream(data.toByteArray()));
            }
        }finally{c.disconnect();}
    }
    void message(String msg){runOnUiThread(()->Toast.makeText(this,msg,Toast.LENGTH_LONG).show());}
    private void cleanup(){
        try{if(stream!=null)stream.close();}catch(IOException ignored){}
        stream=null;
        if(output!=null)output.delete();
        output=null;choosing=false;
    }
    void closeTools(String action){
        if(tools==null)return;
        Tools previous=tools;tools=null;
        container.removeView(previous);
        previous.dispose();
        web.setVisibility(View.VISIBLE);
        web.evaluateJavascript("window.returnFromTools("+org.json.JSONObject.quote(action)+")",null);
    }
    private final java.util.concurrent.ExecutorService libraryWorker =
        java.util.concurrent.Executors.newSingleThreadExecutor();

    private void sendLibrary(Transfers.Session session, String key, String path, String method, byte[] body) {
        int status = 502;
        String data = "{}";
        HttpURLConnection connection = null;
        try {
            if (session != Transfers.session || !session.paired()) throw new IOException();
            connection = session.open("/api/library/" + path);
            connection.setReadTimeout(60000);
            connection.setRequestMethod(method);
            connection.setRequestProperty("Content-Type", "application/json");
            connection.setDoOutput(true);
            connection.setFixedLengthStreamingMode(body.length);
            try (OutputStream out = connection.getOutputStream()) { out.write(body); }
            status = connection.getResponseCode();
            try (InputStream input = status >= 400 ? connection.getErrorStream() : connection.getInputStream();
                 ByteArrayOutputStream buffer = new ByteArrayOutputStream()) {
                if (input == null) throw new IOException();
                byte[] chunk = new byte[16384];
                int n;
                while ((n = input.read(chunk)) != -1) {
                    if (buffer.size() + n > 8388608) throw new IOException();
                    buffer.write(chunk, 0, n);
                }
                data = buffer.toString("UTF-8");
            }
        } catch (IOException e) {
            status = 502;
        } finally {
            if (connection != null) connection.disconnect();
        }
        String reply = "window.libraryReply('" + key + "'," + status + "," + org.json.JSONObject.quote(data) + ")";
        runOnUiThread(() -> {
            if (!isDestroyed() && session == Transfers.session) web.evaluateJavascript(reply, null);
        });
    }

    void control(String action){
        web.evaluateJavascript("window.playerCommand("+org.json.JSONObject.quote(action)+")",null);
    }
    public class Bridge {
        @JavascriptInterface public void playback(String song,String artist,boolean playing){
            if(song==null||artist==null)return;
            runOnUiThread(()->{
                if(isDestroyed())return;
                Intent update=new Intent(Main.this,Playback.class);
                if(song.isEmpty()){stopService(update);return;}
                Playback.owner=new java.lang.ref.WeakReference<>(Main.this);
                update.putExtra("title",song.substring(0,Math.min(song.length(),200)))
                    .putExtra("artist",artist.substring(0,Math.min(artist.length(),200))).putExtra("playing",playing);
                try{if(playing) startForegroundService(update);else startService(update);}
                catch(IllegalStateException e){message("Open Hub to resume background controls.");}
            });
        }
        @JavascriptInterface public boolean libraryRequest(String key,String path,String method,String data) {
            Transfers.Session session = Transfers.session;
            if (session == null || !session.paired() || key == null || !key.matches("[a-f0-9-]{36}")
                    || path == null || data == null || data.length() > 8388608) return false;
            boolean allowed = "POST".equals(method) && path.matches("lyrics/(lookup|generate|translate)|import/spotify/(preview|run)")
                || "PUT".equals(method) && path.matches("lyrics/[a-f0-9]{64}");
            if (!allowed) return false;
            byte[] body = data.getBytes(java.nio.charset.StandardCharsets.UTF_8);
            libraryWorker.execute(() -> sendLibrary(session, key, path, method, body));
            return true;
        }
        @JavascriptInterface public boolean takeScan(){
            boolean ready=pendingScan;pendingScan=false;return ready;
        }
        @JavascriptInterface public void phoneTools(){
            runOnUiThread(()->{
                Intent app=new Intent().setClassName(Main.this,"io.github.evillwb.gpthub.HubActivity");
                startActivity(app);
            });
        }
        @JavascriptInterface public void laptopTools(){openTool("");}
        @JavascriptInterface public void openTool(String id){
            if(id==null || !id.matches("[a-z0-9-]{0,64}"))return;
            runOnUiThread(()->{
                Transfers.Session session=Transfers.session;
                if(session==null||!session.paired()){message("Pair the laptop under Transfers first.");return;}
                if(tools!=null)return;
                tools=new Tools(Main.this,session,chooser,id);
                web.setVisibility(View.GONE);
                container.addView(tools);
            });
        }
        @JavascriptInterface public boolean paired(){
            Transfers.Session session=Transfers.session;
            return session!=null&&session.paired();
        }
        @JavascriptInterface public void disconnect(){
            if(Transfers.batch==null)Transfers.session=null;
        }
        @JavascriptInterface public boolean connect(String address,String pin){return connectDual(address,"",pin);}
        @JavascriptInterface public boolean connectDual(String address,String tail,String pin){
            if(Transfers.batch!=null)return false;
            try{
                Transfers.session=new Transfers.Session(address,tail,pin);
                if(Build.VERSION.SDK_INT>=33&&checkSelfPermission("android.permission.POST_NOTIFICATIONS")!=PackageManager.PERMISSION_GRANTED)
                    runOnUiThread(()->requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"},3));
                return true;
            }catch(Exception e){return false;}
        }
        @JavascriptInterface public boolean download(String rows){return Transfers.enqueue(Main.this,rows);}
        @JavascriptInterface public long status(String key,long size){
            File ready=Transfers.file(Main.this,key,true);
            if(ready.exists())return ready.length();
            if(!Transfers.active.contains(key))return ready.exists()?ready.length():-1;
            return Math.min(Transfers.file(Main.this,key,false).length(),size-1);
        }
        @JavascriptInterface public long partial(String key){return Transfers.file(Main.this,key,false).length();}
        @JavascriptInterface public void clear(String key){
            Transfers.file(Main.this,key,true).delete();
            if(!Transfers.active.contains(key))Transfers.file(Main.this,key,false).delete();
        }
        @JavascriptInterface public boolean startExport(String name){
            if(choosing||stream!=null)return false;
            cleanup();
            try{
                output=File.createTempFile("media-",".tmp",getCacheDir());
                stream=new FileOutputStream(output);title=name;
                return true;
            }catch(Exception e){cleanup();return false;}
        }
        @JavascriptInterface public boolean appendExport(String chunk){
            try{
                if(chunk.length()>32768||output.length()>520L*1024*1024)return false;
                stream.write(Base64.decode(chunk,Base64.NO_WRAP));return true;
            }catch(Exception e){return false;}
        }
        @JavascriptInterface public void cancelExport(){if(!choosing)cleanup();}
        @JavascriptInterface public boolean finishExport(){
            try{stream.close();stream=null;}catch(Exception e){cleanup();return false;}
            choosing=true;
            runOnUiThread(()->{
                try{
                    startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT)
                        .addCategory(Intent.CATEGORY_OPENABLE).setType(exportType(title)).putExtra(Intent.EXTRA_TITLE,title),2);
                }catch(Exception e){cleanup();message("No document picker available.");}
            });
            return true;
        }
    }
    private static String exportType(String name){
        if(name.endsWith(".srt"))return "application/x-subrip";
        if(name.endsWith(".zip"))return "application/zip";
        if(name.endsWith(".json"))return "application/json";
        if(name.endsWith(".m3u8"))return "audio/x-mpegurl";
        return "audio/mpeg";
    }
    private boolean content(Uri uri){return uri!=null&&"content".equals(uri.getScheme());}
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        boolean ok=result==RESULT_OK&&data!=null;
        if(request==Updates.SAVE){
            updates.destination(ok&&content(data.getData())?data.getData():null);
        }else if(request==DocumentBridge.SCAN_SAVE||request==DocumentBridge.SCAN_PICK){
            scans.result(request,ok?data:null);
        }else if(request==13||request==DocumentBridge.OFFICE){
            office.result(request,ok?data:null);
        }else if(request==12){
            photos.result(request,ok?data:null);
        }else if(request>=8&&request<=11){
            documents.result(request,ok?data:null);
        }else if(request==7){
            editor.destination(ok&&content(data.getData())?data.getData():null);
        }else if(request==5&&ok&&content(data.getData())){
            internet.selected(data);
        }else if(request==4&&tools!=null){
            tools.destination(ok&&content(data.getData())?data.getData():null);
        }else if(request==1&&picker!=null){
            List<Uri> files=new ArrayList<>();
            if(ok&&data.getClipData()!=null){
                ClipData clip=data.getClipData();
                for(int i=0;i<clip.getItemCount();i++){
                    Uri uri=clip.getItemAt(i).getUri();
                    if(content(uri))files.add(uri);
                }
            }else if(ok&&content(data.getData()))files.add(data.getData());
            if(editPicker)editor.picked(files.isEmpty()?null:files.get(0));
            editPicker=false;
            picker.onReceiveValue(files.isEmpty()?null:files.toArray(new Uri[0]));picker=null;
        }else if(request==2&&output!=null){
            if(!ok||!content(data.getData())){cleanup();return;}
            final File saved=output;output=null;
            new Thread(()->{
                try(FileInputStream in=new FileInputStream(saved);
                    OutputStream out=getContentResolver().openOutputStream(data.getData(),"wt")){
                    byte[] buf=new byte[65536];int n;
                    while((n=in.read(buf))!=-1)out.write(buf,0,n);
                    out.flush();message("Copy saved.");
                }catch(Exception e){message("Could not save the copy.");}
                finally{saved.delete();choosing=false;}
            }).start();
        }
    }
    @Override public void onBackPressed(){
        if(tools!=null){
            Tools current=tools;
            current.evaluateJavascript("(()=>{let d=document.querySelector('dialog[open]');if(d){d.close();return true}return false})()",
                result->{if(tools==current&&!"true".equals(result))closeTools("library");});
            return;
        }
        web.evaluateJavascript("(()=>{let d=document.querySelector('dialog');if(d?.open){d.close();return true}return window.hubBack?.()||false})()",
            result->{if(!"true".equals(result))moveTaskToBack(true);});
    }
    @Override protected void onDestroy(){stopService(new Intent(this,Playback.class));libraryWorker.shutdownNow();scans.close();office.close();photos.close();documents.close();editor.close();internet.close();updates.close();if(tools!=null)tools.dispose();cleanup();web.destroy();super.onDestroy();}
}
