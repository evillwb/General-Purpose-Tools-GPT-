package io.github.evillwb.gpthub.media;

import android.content.Intent;
import android.net.Uri;
import android.util.Base64;
import android.webkit.*;
import java.io.*;
import java.net.HttpURLConnection;
import java.util.Collections;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;
import org.json.JSONObject;

/** Separate dashboard renderer. No JavaScript interface or navigation to remote documents. */
final class Tools extends WebView {
    private final Main activity;
    private final Transfers.Session session;
    private final String base;
    private String download;
    private volatile boolean closed;
    private static final String FILE="/api/(jobs/[a-f0-9]+/(files/[0-9]+|zip)|shuttle/files/[a-zA-Z0-9_-]+|quick-drop/[a-f0-9]{32}/file|download-history/[0-9]+/file)";

    Tools(Main host, Transfers.Session source, WebChromeClient picker,String tool) {
        super(host);
        activity=host;
        session=source;
        base=source.base;
        setBackgroundColor(0xff10121a);
        WebSettings settings=getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setCacheMode(WebSettings.LOAD_NO_CACHE);
        setWebChromeClient(picker);
        setDownloadListener((url,agent,disposition,mime,length)->{
            if(!url.startsWith(base+"/"))return;
            String path=url.substring(base.length());
            if(path.matches(FILE))save(path,URLUtil.guessFileName(url,disposition,mime));
        });
        setWebViewClient(new WebViewClient(){
            @Override public boolean shouldOverrideUrlLoading(WebView view,WebResourceRequest request){
                Uri uri=request.getUrl();
                if(!request.isForMainFrame()||!uri.toString().startsWith(base+"/"))return true;
                String path=uri.getPath();
                if("/back-to-library".equals(path)){
                    String action=uri.getQueryParameter("action");
                    if("pair".equals(action)||"library".equals(action)||action!=null&&action.matches("[0-9]{1,15}"))
                        post(()->{if(!closed)activity.closeTools(action);});
                    return true;
                }
                if("/save-local".equals(path)){
                    String item=uri.getQueryParameter("item");
                    if(item!=null && (item.startsWith("blob:"+base+"/")||item.matches(FILE)))
                        save(item,uri.getQueryParameter("name"));
                    return true;
                }
                return true;
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView view,WebResourceRequest req){
                String url=req.getUrl().toString();
                if(!url.startsWith(base+"/"))return blocked();
                String path=req.getUrl().getPath();
                if(path.startsWith("/api/")){
                    if(req.isForMainFrame())return blocked();
                    return null;
                }
                if(!path.matches("/(index.html|device.js|device-worker.js|shuttle.js|player.js|recorder.js|qr.js|pdf.js|icon-192.png)"))
                    return blocked();
                String type=path.endsWith(".js")?"text/javascript":path.endsWith(".png")?"image/png":"text/html";
                String csp="default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; media-src 'self' blob:; connect-src 'self' blob:; object-src 'none'; frame-src 'none'; base-uri 'none'";
                try{
                    return new WebResourceResponse(type,path.endsWith(".png")?null:"UTF-8",200,"OK",
                        Collections.singletonMap("Content-Security-Policy",csp),host.getAssets().open("tools"+path));
                }catch(IOException e){return blocked();}
            }
        });
        if(session.cookie()==null){
            loadUrl(base+"/index.html"+(tool.isEmpty()?"":"?tool="+Uri.encode(tool)));
            return;
        }
        CookieManager.getInstance().setCookie(base+"/api/",session.cookie()+"; Path=/api/; HttpOnly; SameSite=Strict",
            accepted->{if(closed)return;if(accepted)loadUrl(base+"/index.html"+(tool.isEmpty()?"":"?tool="+Uri.encode(tool)));else host.message("Cannot start the paired session.");});
    }
    private WebResourceResponse blocked(){
        return new WebResourceResponse("application/json","UTF-8",403,"Offline",null,new ByteArrayInputStream(new byte[0]));
    }
    void dispose(){
        closed=true;
        if(session.cookie()!=null)CookieManager.getInstance().setCookie(base+"/api/","hub_pair=; Path=/api/; Max-Age=0; HttpOnly");
        stopLoading();
        destroy();
    }
    private void save(String item,String name){
        if(download!=null){activity.message("Finish the current save first.");return;}
        download=item;
        String filename=name==null?"Hub export":new File(name).getName();
        try{
            activity.startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                .setType("application/octet-stream").putExtra(Intent.EXTRA_TITLE,filename),4);
        }catch(Exception e){download=null;activity.message("No document picker available.");}
    }
    void destination(Uri target){
        final String item=download;
        if(target==null||item==null){download=null;return;}
        if(item.startsWith("blob:")){
            new Thread(()->saveBlob(item,target)).start();
        }else if(item.matches(FILE)){
            download=null;
            new Thread(()->{
                try{
                    HttpURLConnection c=session.open(item);
                    try{
                        if(c.getResponseCode()!=200)throw new IOException();
                        try(InputStream in=c.getInputStream();OutputStream out=activity.getContentResolver().openOutputStream(target,"wt")){
                            byte[] buf=new byte[65536];int n;
                            while((n=in.read(buf))!=-1)out.write(buf,0,n);
                        }
                    }finally{c.disconnect();}
                    activity.message("Saved to device.");
                }catch(Exception e){activity.message("File expired or connection lost. Try again.");}
            }).start();
        }
    }
    // Read one block at a time. The native picker grants access only to the selected output.
    private void saveBlob(String item,Uri target){
        ArrayBlockingQueue<String> results=new ArrayBlockingQueue<>(1);
        post(()->evaluateJavascript("window.exportData=null;fetch("+JSONObject.quote(item)+")"+
            ".then(r=>r.blob()).then(b=>{window.exportBlob=b;window.exportData='start'})"+
            ".catch(()=>window.exportData='error')",null));
        try(OutputStream out=activity.getContentResolver().openOutputStream(target,"wt")){
            long offset=0;
            int waits=0;
            while(true){
                if(closed)throw new IOException();
                post(()->{
                    if(closed)results.offer("null");
                    else evaluateJavascript("window.exportData",v->results.offer(v==null?"null":v));
                });
                String value=results.poll(5,TimeUnit.SECONDS);
                if(value==null||value.equals("\"error\""))throw new IOException();
                if(value.equals("null")){
                    if(++waits>200)throw new IOException();
                    Thread.sleep(50);continue;
                }
                waits=0;
                if(value.equals("\"done\""))break;
                if(!value.equals("\"start\"")){
                    byte[] bytes=Base64.decode(value.substring(1,value.length()-1),Base64.DEFAULT);
                    out.write(bytes);offset+=bytes.length;
                }
                final String next="(()=>{window.exportData=null;const b=window.exportBlob,n="+offset+";"+
                    "if(n>=b.size){window.exportData='done';return}const r=new FileReader();"+
                    "r.onload=()=>window.exportData=r.result.split(',')[1];r.onerror=()=>window.exportData='error';"+
                    "r.readAsDataURL(b.slice(n,n+196608))})()";
                post(()->{if(!closed)evaluateJavascript(next,null);});
            }
            out.flush();
            activity.message("Saved to device.");
        }catch(Exception e){activity.message("Export interrupted. Try saving again.");}
        finally{post(()->{
            download=null;
            if(!closed)evaluateJavascript("window.exportBlob=window.exportData=null",null);
        });}
    }
}
