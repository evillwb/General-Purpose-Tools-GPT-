package io.github.evillwb.gpthub.media;

import android.app.*;
import android.content.*;
import android.os.IBinder;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.*;
import java.util.regex.*;
import org.json.*;

public class Transfers extends Service {
    static final String API="/api/download-history";
    static final String KEY="[a-f0-9]{32}-[1-9][0-9]*";
    static final String CHANNEL="hub-media-downloads";
    static volatile Session session;
    static final Set<String> active=ConcurrentHashMap.newKeySet();
    static volatile List<Item> batch;
    private final ExecutorService worker=Executors.newSingleThreadExecutor();
    private NotificationManager manager;
    private volatile boolean closing;

    static class Session {
        volatile String base;
        final String tail;
        private volatile boolean verified;
        boolean paired(){return verified||cookie!=null;}
        private String pin;
        private volatile String cookie;
        Session(String url,String code) throws Exception {this(url,"",code);}
        Session(String url,String fallback,String code) throws Exception {
            if(!fallback.isEmpty()){
                if(!fallback.matches("https://[a-z0-9][a-z0-9-]{0,62}\\.[a-z0-9][a-z0-9-]{0,62}\\.ts\\.net(:[1-9][0-9]{0,4})?/?"))throw new IOException();
                URL remote=new URL(fallback);
                if(remote.getPort()>65535)throw new IOException();
                tail="https://"+remote.getAuthority();
                if(url.isEmpty()||code.isEmpty()){base=tail;return;}
            }else tail=null;
            if(!url.matches("http://[0-9.]+:[0-9]{1,5}/?")||!code.matches("[0-9]{12}"))
                throw new IOException();
            URL host=new URL(url);
            if(host.getPort()<1024||host.getPort()>65535)throw new IOException();
            String[] parts=host.getHost().split("\\.",-1);
            if(parts.length!=4)throw new IOException();
            for(String part:parts)
                if(!part.matches("0|[1-9][0-9]{0,2}")||Integer.parseInt(part)>255)throw new IOException();
            if(!InetAddress.getByName(host.getHost()).isSiteLocalAddress())throw new IOException();
            base="http://"+host.getAuthority();
            pin=code;
        }
        String cookie(){return cookie;}
        HttpURLConnection open(String path) throws IOException {
            HttpURLConnection c=(HttpURLConnection)new URL(base+path).openConnection(Proxy.NO_PROXY);
            c.setInstanceFollowRedirects(false);c.setUseCaches(false);
            c.setConnectTimeout(10000);c.setReadTimeout(20000);
            c.setRequestProperty("Accept-Encoding","identity");
            if(cookie!=null)c.setRequestProperty("Cookie",cookie);
            return c;
        }
        synchronized boolean authorize() throws IOException {
            if(paired())return true;
            if(tail!=null){
                if(!base.equals(tail)){
                    HttpURLConnection probe=open("/pair");
                    probe.setConnectTimeout(300);probe.setReadTimeout(300);
                    try{if(probe.getResponseCode()!=401)base=tail;}
                    catch(IOException e){base=tail;}
                    finally{probe.disconnect();}
                }
                if(base.equals(tail)){
                    // Tailscale Serve handles identity. Never forward LAN credentials.
                    pin=null;
                    HttpURLConnection check=open("/api/health");
                    try{
                        verified=check.getResponseCode()==200&&"application/json".equalsIgnoreCase(
                            String.valueOf(check.getContentType()).split(";")[0]);
                        return verified;
                    }finally{check.disconnect();}
                }
            }
            if(pin==null)return false;
            HttpURLConnection c=open("/pair");
            try{
                byte[] body=("pin="+pin).getBytes(StandardCharsets.US_ASCII);
                pin=null;
                c.setDoOutput(true);c.setRequestMethod("POST");
                c.setFixedLengthStreamingMode(body.length);
                c.setRequestProperty("Content-Type","application/x-www-form-urlencoded");
                try(OutputStream out=c.getOutputStream()){out.write(body);}
                String auth=c.getHeaderField("Set-Cookie");
                if(c.getResponseCode()!=303||auth==null)return false;
                String value=auth.split(";",2)[0];
                if(!value.matches("hub_pair=[A-Za-z0-9_-]{32,100}"))return false;
                cookie=value;
                return true;
            }finally{c.disconnect();}
        }
    }
    static class Item {
        final String key,name;
        final long size;
        Item(JSONObject json) throws Exception {
            key=json.getString("key");name=json.getString("name");size=json.getLong("size");
            if(!key.matches(KEY)||size<=0||name.length()>1024)throw new IOException();
        }
    }
    static File file(Context c,String key,boolean done){
        if(!key.matches(KEY))throw new IllegalArgumentException();
        return new File(c.getFilesDir(),key+(done?".ready":".partial"));
    }
    static synchronized boolean enqueue(Context context,String rows){
        if(batch!=null||session==null)return false;
        try{
            JSONArray list=new JSONArray(rows);
            List<Item> items=new ArrayList<>();
            for(int i=0;i<list.length();i++)items.add(new Item(list.getJSONObject(i)));
            if(items.isEmpty())return false;
            for(Item item:items)active.add(item.key);
            batch=items;
            context.startForegroundService(new Intent(context,Transfers.class));
            return true;
        }catch(Exception e){active.clear();batch=null;return false;}
    }
    Notification notification(String title,String line,int percent){
        PendingIntent open=PendingIntent.getActivity(this,0,new Intent(this,Main.class)
            .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP|Intent.FLAG_ACTIVITY_CLEAR_TOP),PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this,CHANNEL)
            .setSmallIcon(android.R.drawable.stat_sys_download).setContentTitle(title)
            .setContentText(line).setContentIntent(open).setOnlyAlertOnce(true)
            .setOngoing(percent>=0).setAutoCancel(percent<0)
            .setProgress(percent<0?0:100,Math.max(0,percent),false).build();
    }
    @Override public int onStartCommand(Intent intent,int flags,int startId){
        manager=getSystemService(NotificationManager.class);
        manager.createNotificationChannel(new NotificationChannel(CHANNEL,"Transfers",NotificationManager.IMPORTANCE_LOW));
        startForeground(1,notification("GPT Hub Media","Preparing downloads",0));
        final List<Item> items=batch;
        final Session source=session;
        worker.execute(()->{
            int count=0;
            try{
                if(items==null||source==null)throw new IOException();
                for(Item item:items){
                    transfer(source,item,(count+1)+" of "+items.size());
                    count++;
                    active.remove(item.key);
                }
                manager.notify(2,notification("Downloads complete","Open Media to view "+count+" files",-1));
            }catch(Exception e){
                manager.notify(2,notification("Transfer paused","Reopen Media and pair again to resume",-1));
            }finally{
                active.clear();batch=null;
                stopForeground(STOP_FOREGROUND_REMOVE);stopSelf(startId);
            }
        });
        return START_NOT_STICKY;
    }
    void transfer(Session source,Item item,String position) throws IOException {
        File partial=file(this,item.key,false),ready=file(this,item.key,true);
        if(ready.length()==item.size)return;
        long start=partial.length();
        if(start>item.size)throw new IOException();
        if(start<item.size){
            HttpURLConnection c=source.open(API+"/"+item.key.split("-")[1]+"/file");
            c.setRequestProperty("Range","bytes="+start+"-");
            try{
                int status=c.getResponseCode();
                String range="bytes "+start+"-"+(item.size-1)+"/"+item.size;
                if(status==206){
                    if(!range.equals(c.getHeaderField("Content-Range")))throw new IOException();
                }else if(status==200&&c.getContentLengthLong()==item.size)start=0;
                else throw new IOException();
                try(InputStream in=c.getInputStream();FileOutputStream out=new FileOutputStream(partial,start!=0)){
                    byte[] buf=new byte[65536];
                    long got=start,last=0;
                    int n;
                    while((n=in.read(buf))!=-1){
                        if(closing||n>item.size-got)throw new IOException();
                        out.write(buf,0,n);got+=n;
                        long now=android.os.SystemClock.elapsedRealtime();
                        if(now-last>700){
                            manager.notify(1,notification("Downloading "+position,item.name,(int)(100.0*got/item.size)));
                            last=now;
                        }
                    }
                }
            }finally{c.disconnect();}
        }
        if(partial.length()!=item.size||!partial.renameTo(ready))throw new IOException();
    }
    @Override public void onTimeout(int startId,int fgsType){closing=true;stopSelf(startId);}
    @Override public void onDestroy(){closing=true;worker.shutdownNow();super.onDestroy();}
    @Override public IBinder onBind(Intent intent){return null;}
}
