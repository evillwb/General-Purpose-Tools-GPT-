package io.github.evillwb.gpthub.media;

import android.app.*;
import android.content.*;
import android.media.MediaMetadata;
import android.media.session.MediaSession;
import android.media.session.PlaybackState;
import android.os.IBinder;
import java.lang.ref.WeakReference;

/** Keep the local WebView player foreground while it owns playback. */
public final class Playback extends Service {
  static WeakReference<Main> owner = new WeakReference<>(null);
  private MediaSession session;
  private final BroadcastReceiver unplugged = new BroadcastReceiver() {
    @Override public void onReceive(Context context, Intent intent) {
      if (android.media.AudioManager.ACTION_AUDIO_BECOMING_NOISY.equals(intent.getAction())) command("pause");
    }
  };
  private static final String CHANNEL = "hub-playback";
  @Override public IBinder onBind(Intent intent) { return null; }
  @Override public void onCreate() {
    super.onCreate();
    getSystemService(NotificationManager.class).createNotificationChannel(
      new NotificationChannel(CHANNEL, "Offline player", NotificationManager.IMPORTANCE_LOW));
    session = new MediaSession(this, "Hub Player");
    session.setCallback(new MediaSession.Callback() {
      @Override public void onPlay() { command("play"); }
      @Override public void onPause() { command("pause"); }
      @Override public void onSkipToNext() { command("next"); }
      @Override public void onSkipToPrevious() { command("previous"); }
    });
    IntentFilter filter = new IntentFilter(android.media.AudioManager.ACTION_AUDIO_BECOMING_NOISY);
    if (android.os.Build.VERSION.SDK_INT >= 33) registerReceiver(unplugged, filter, Context.RECEIVER_NOT_EXPORTED);
    else registerReceiver(unplugged, filter);
    session.setActive(true);
  }
  void command(String action) {
    Main main = owner.get();
    if (main != null) main.control(action);
    else stopSelf();
  }
  @Override public int onStartCommand(Intent intent,int flags,int id) {
    if (intent == null || owner.get()==null) { stopSelf(); return START_NOT_STICKY; }
    if(intent.getAction()!=null){
      command(intent.getAction());
      return START_NOT_STICKY;
    }
    String title=intent.getStringExtra("title"),artist=intent.getStringExtra("artist");
    boolean playing=intent.getBooleanExtra("playing",false);
    session.setMetadata(new MediaMetadata.Builder()
      .putString(MediaMetadata.METADATA_KEY_TITLE,title)
      .putString(MediaMetadata.METADATA_KEY_ARTIST,artist).build());
    session.setPlaybackState(new PlaybackState.Builder().setActions(
      PlaybackState.ACTION_PLAY | PlaybackState.ACTION_PAUSE | PlaybackState.ACTION_PLAY_PAUSE |
      PlaybackState.ACTION_SKIP_TO_NEXT | PlaybackState.ACTION_SKIP_TO_PREVIOUS)
      .setState(playing?PlaybackState.STATE_PLAYING:PlaybackState.STATE_PAUSED,
        PlaybackState.PLAYBACK_POSITION_UNKNOWN,playing?1:0).build());
    Notification.Builder n=new Notification.Builder(this,CHANNEL)
      .setContentTitle(title).setContentText(artist).setSmallIcon(android.R.drawable.ic_media_play)
      .setContentIntent(PendingIntent.getActivity(this,0,new Intent(this,Main.class),PendingIntent.FLAG_IMMUTABLE))
      .setOnlyAlertOnce(true).setOngoing(playing)
      .setStyle(new Notification.MediaStyle().setMediaSession(session.getSessionToken()).setShowActionsInCompactView(0,1,2));
    String[] commands={"previous",playing?"pause":"play","next"};
    int[] icons={android.R.drawable.ic_media_previous,playing?android.R.drawable.ic_media_pause:android.R.drawable.ic_media_play,android.R.drawable.ic_media_next};
    for(int i=0;i<3;i++){
      Intent key=new Intent(this,Playback.class).setAction(commands[i]);
      n.addAction(icons[i],commands[i],PendingIntent.getService(this,0,key,PendingIntent.FLAG_IMMUTABLE));
    }
    startForeground(108,n.build());
    if(!playing) stopForeground(STOP_FOREGROUND_DETACH);
    return START_NOT_STICKY;
  }
  @Override public void onDestroy(){
    session.release();
    getSystemService(NotificationManager.class).cancel(108);
    unregisterReceiver(unplugged);
    super.onDestroy();
  }
}
