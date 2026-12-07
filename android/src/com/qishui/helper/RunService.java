package com.qishui.helper;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Intent;
import android.os.Build;
import android.os.IBinder;

import java.util.ArrayDeque;

/**
 * 把引擎放进前台服务里跑。
 *
 * 为什么必须要有它：App 一退到后台就成了"可回收进程"，Android 11+ 的 Cached App Freezer
 * 会直接把它冻住，脚本就不动了。前台服务是最轻的保活手段（代价是通知栏有一条常驻通知）。
 *
 * 想完全不留通知就把 UI 里的「常驻通知」关掉——但那样切后台几十秒后大概率被冻结。
 */
public class RunService extends Service {

    private static final String CH_ID = "qs_run";
    private static final int NOTI_ID = 1001;

    private static final ArrayDeque<String> LOGS = new ArrayDeque<>();
    private static Engine engine;
    private static String lastMsg = "";

    static int sAds, sClicks, sRests;
    static long sElapsed, sWorkElapsed;
    static String sPhase = "空闲";

    public static boolean isRunning() {
        return engine != null && engine.isRunning();
    }

    public static void stopNow() {
        if (engine != null) {
            engine.stop();
        }
    }

    public static String logs() {
        StringBuilder sb = new StringBuilder();
        synchronized (LOGS) {
            for (String s : LOGS) {
                sb.append(s).append('\n');
            }
        }
        return sb.toString();
    }

    public static int logSize() {
        synchronized (LOGS) {
            return LOGS.size();
        }
    }

    static void log(String line) {
        String ts = String.format("%tH:%tM:%tS ", System.currentTimeMillis(),
                System.currentTimeMillis(), System.currentTimeMillis());
        synchronized (LOGS) {
            LOGS.addLast(ts + line);
            while (LOGS.size() > 300) {
                LOGS.removeFirst();
            }
        }
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        startForeground(NOTI_ID, notification());
        if (engine != null && engine.isRunning()) {
            return START_STICKY;
        }
        synchronized (LOGS) {
            LOGS.clear();
        }
        sAds = sClicks = sRests = 0;
        sElapsed = sWorkElapsed = 0;
        sPhase = "运行中";
        Store store = new Store(this);
        boolean a11y = "a11y".equals(store.channel());
        Injector inj = a11y ? new A11yInjector(this, store) : new ShizukuInjector(this, store);
        engine = new Engine(this, store, inj, new Engine.Listener() {
            @Override
            public void onLog(String line) {
                log(line);
            }

            @Override
            public void onStats(int ads, int clicks, int rests, long elapsed, long workElapsed,
                                String phase) {
                sAds = ads;
                sClicks = clicks;
                sRests = rests;
                sElapsed = elapsed;
                sWorkElapsed = workElapsed;
                sPhase = phase;
            }

            @Override
            public void onStopped(String msg) {
                lastMsg = msg;
                log(msg);
                stopSelf();
            }
        });
        engine.start();
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        if (engine != null) {
            engine.stop();
            engine = null;
        }
        SysCtl.unmute(this);
        SysCtl.undim(this);
        super.onDestroy();
    }

    private Notification notification() {
        NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
        if (Build.VERSION.SDK_INT >= 26 && nm != null) {
            NotificationChannel ch = new NotificationChannel(CH_ID, "运行状态",
                    NotificationManager.IMPORTANCE_MIN);
            ch.setShowBadge(false);
            ch.setSound(null, null);
            ch.enableVibration(false);
            nm.createNotificationChannel(ch);
        }
        Notification.Builder b = Build.VERSION.SDK_INT >= 26
                ? new Notification.Builder(this, CH_ID)
                : new Notification.Builder(this);
        b.setContentTitle("汽水助手运行中")
                .setContentText("正在自动看广告，点开可停止")
                .setSmallIcon(android.R.drawable.stat_notify_sync)
                .setOngoing(true)
                .setPriority(Notification.PRIORITY_MIN);
        return b.build();
    }
}
