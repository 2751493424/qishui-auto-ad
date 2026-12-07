package com.qishui.helper;

import android.content.Context;
import android.media.AudioManager;
import android.os.Build;
import android.provider.Settings;
import android.view.KeyEvent;

/** 和 PC 端对应的几个系统操作：静音媒体流、压亮度、拉起汽水音乐、暂停音乐 */
public class SysCtl {

    public static final String PKG = "com.luna.music";

    private static int savedVolume = -1;
    private static boolean muted = false;
    private static int savedBrightness = -1;
    private static int savedBrightnessMode = -1;
    private static boolean dimmed = false;

    /** 静音前的音量落盘用（进程被强杀也能还原） */
    private static final String PREFS = "sysctl";
    private static final String KEY_SAVED_VOLUME = "saved_volume";
    private static final String KEY_MUTED = "muted";

    private static android.content.SharedPreferences prefs(Context ctx) {
        return ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    private SysCtl() {
    }

    // ---------------- 静音（只动媒体流，铃声通知不受影响）----------------
    /**
     * 注意：汽水音乐会判定媒体音量过低并「停止计算时长」，此时「领时长」按钮点了没反应，
     * 且这个状态卡在 App 内部，必须清后台重启才恢复 —— 直接后果就是刷广告卡死。
     * 所以静音不能设到 0 或最低档（某些机型 setStreamVolume(1) 会让实际输出设备变成 0），
     * 而是设成「最大音量的 10%、且至少 1」——声音很小但汽水仍认为在播放，不影响领时长。
     */
    public static void mute(Context ctx) {
        try {
            AudioManager am = (AudioManager) ctx.getSystemService(Context.AUDIO_SERVICE);
            if (am == null || muted) {
                return;
            }
            int cur = am.getStreamVolume(AudioManager.STREAM_MUSIC);
            int max = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC);
            if (cur == 0) {
                return;
            }
            savedVolume = cur;
            // 保底非 0：max 的 10%，至少 1。别用 0/1 固定值，避免输出设备音量被压到 0。
            int low = Math.max(1, Math.round(max * 0.10f));
            am.setStreamVolume(AudioManager.STREAM_MUSIC, low, 0);
            muted = true;
            // 落盘：进程要是被强杀，unmute() 跑不到，音量就永久停在这个低档了
            prefs(ctx).edit().putInt(KEY_SAVED_VOLUME, savedVolume).putBoolean(KEY_MUTED, true).apply();
        } catch (Throwable ignore) {
        }
    }

    /** 把媒体音量恢复到安全档（>0），用于「音量过低」卡死时自恢复 */
    public static void ensureAudible(Context ctx) {
        try {
            AudioManager am = (AudioManager) ctx.getSystemService(Context.AUDIO_SERVICE);
            if (am == null) {
                return;
            }
            int cur = am.getStreamVolume(AudioManager.STREAM_MUSIC);
            int max = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC);
            int low = Math.max(1, Math.round(max * 0.10f));
            if (cur < low) {
                am.setStreamVolume(AudioManager.STREAM_MUSIC, low, 0);
            }
        } catch (Throwable ignore) {
        }
    }

    public static void unmute(Context ctx) {
        if (!muted || savedVolume < 0) {
            return;
        }
        try {
            AudioManager am = (AudioManager) ctx.getSystemService(Context.AUDIO_SERVICE);
            if (am != null) {
                am.setStreamVolume(AudioManager.STREAM_MUSIC, savedVolume, 0);
            }
        } catch (Throwable ignore) {
        }
        muted = false;
        savedVolume = -1;
        prefs(ctx).edit().remove(KEY_SAVED_VOLUME).putBoolean(KEY_MUTED, false).apply();
    }

    /**
     * 上次静音后进程被强杀（或用户直接清后台），unmute() 没执行 —— 媒体音量会一直停在低档，
     * 表现就是"助手没运行，但汽水音乐没声音/音量莫名其妙很低"。启动时补一次还原。
     */
    public static void restoreVolumeIfNeeded(Context ctx) {
        int v;
        try {
            v = prefs(ctx).getInt(KEY_SAVED_VOLUME, -1);
        } catch (Throwable t) {
            return;
        }
        if (v < 0) {
            return;
        }
        try {
            AudioManager am = (AudioManager) ctx.getSystemService(Context.AUDIO_SERVICE);
            if (am != null) {
                am.setStreamVolume(AudioManager.STREAM_MUSIC, v, 0);
            }
        } catch (Throwable ignore) {
        }
        prefs(ctx).edit().remove(KEY_SAVED_VOLUME).putBoolean(KEY_MUTED, false).apply();
        muted = false;
        savedVolume = -1;
    }

    public static boolean isMuted() {
        return muted;
    }

    // ---------------- 亮度 ----------------
    public static boolean canWriteSettings(Context ctx) {
        return Build.VERSION.SDK_INT < 23 || Settings.System.canWrite(ctx);
    }

    public static void dim(Context ctx) {
        if (!canWriteSettings(ctx) || dimmed) {
            return;
        }
        try {
            // 先存原值。自动亮度开着时只写 SCREEN_BRIGHTNESS 是无效的（系统每次采样都会覆盖回去），
            // 必须把模式切成手动，否则用户看到的就是"开了压亮度但屏幕没变"。
            savedBrightness = Settings.System.getInt(ctx.getContentResolver(),
                    Settings.System.SCREEN_BRIGHTNESS, 120);
            savedBrightnessMode = Settings.System.getInt(ctx.getContentResolver(),
                    Settings.System.SCREEN_BRIGHTNESS_MODE,
                    Settings.System.SCREEN_BRIGHTNESS_MODE_AUTOMATIC);
            if (savedBrightnessMode != Settings.System.SCREEN_BRIGHTNESS_MODE_MANUAL) {
                Settings.System.putInt(ctx.getContentResolver(),
                        Settings.System.SCREEN_BRIGHTNESS_MODE,
                        Settings.System.SCREEN_BRIGHTNESS_MODE_MANUAL);
            }
            Settings.System.putInt(ctx.getContentResolver(),
                    Settings.System.SCREEN_BRIGHTNESS, 1);
            dimmed = true;
        } catch (Throwable ignore) {
        }
    }

    public static void undim(Context ctx) {
        if (!dimmed || savedBrightness < 0) {
            return;
        }
        try {
            Settings.System.putInt(ctx.getContentResolver(),
                    Settings.System.SCREEN_BRIGHTNESS, savedBrightness);
            // 恢复自动亮度（原来就是手动就不动），顺序要和 dim 相反：先写亮度再切回自动
            if (savedBrightnessMode == Settings.System.SCREEN_BRIGHTNESS_MODE_AUTOMATIC) {
                Settings.System.putInt(ctx.getContentResolver(),
                        Settings.System.SCREEN_BRIGHTNESS_MODE,
                        Settings.System.SCREEN_BRIGHTNESS_MODE_AUTOMATIC);
            }
        } catch (Throwable ignore) {
        }
        dimmed = false;
        savedBrightness = -1;
        savedBrightnessMode = -1;
    }

    // ---------------- 拉起汽水音乐 ----------------
    /**
     * 把汽水音乐顶到前台。
     * 注意：不要用 FLAG_ACTIVITY_RESET_TASK_IF_NEEDED —— 某些 ROM 上它会把被清理过的 task
     * 只"移前"却不真正 resume Activity，结果用户看到的是桌面。
     * 直接明确启动 MAIN Activity（NEW_TASK + CLEAR_TOP），最可靠。
     */
    public static boolean bringApp(Context ctx) {
        // 首选：明确的 MainActivity ComponentName
        try {
            android.content.Intent i = new android.content.Intent();
            i.setClassName(PKG, "com.luna.biz.main.main.MainActivity");
            i.addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK
                    | android.content.Intent.FLAG_ACTIVITY_CLEAR_TOP
                    | android.content.Intent.FLAG_ACTIVITY_SINGLE_TOP);
            ctx.startActivity(i);
            return true;
        } catch (Throwable ignore) {
        }
        // 兜底：LAUNCHER intent（不要 RESET_TASK_IF_NEEDED）
        try {
            android.content.Intent i = ctx.getPackageManager().getLaunchIntentForPackage(PKG);
            if (i != null) {
                i.setFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK);
                ctx.startActivity(i);
                return true;
            }
        } catch (Throwable ignore) {
        }
        return false;
    }

    // ---------------- 暂停音乐（不是静音，是让它别继续放）----------------
    public static boolean isMusicActive(Context ctx) {
        try {
            AudioManager am = (AudioManager) ctx.getSystemService(Context.AUDIO_SERVICE);
            return am != null && am.isMusicActive();
        } catch (Throwable t) {
            return false;
        }
    }

    private static boolean pausedByUs = false;

    public static void pauseMusic(Context ctx) {
        try {
            AudioManager am = (AudioManager) ctx.getSystemService(Context.AUDIO_SERVICE);
            if (am == null) {
                return;
            }
            long now = android.os.SystemClock.uptimeMillis();
            am.dispatchMediaKeyEvent(new KeyEvent(now, now, KeyEvent.ACTION_DOWN,
                    KeyEvent.KEYCODE_MEDIA_PAUSE, 0));
            am.dispatchMediaKeyEvent(new KeyEvent(now, now, KeyEvent.ACTION_UP,
                    KeyEvent.KEYCODE_MEDIA_PAUSE, 0));
            pausedByUs = true;
        } catch (Throwable ignore) {
        }
    }

    /** 我们暂停过就负责恢复 —— 否则引擎停了，用户的歌也跟着停在那儿 */
    public static void resumeMusic(Context ctx) {
        if (!pausedByUs) {
            return;
        }
        try {
            AudioManager am = (AudioManager) ctx.getSystemService(Context.AUDIO_SERVICE);
            if (am != null) {
                long now = android.os.SystemClock.uptimeMillis();
                am.dispatchMediaKeyEvent(new KeyEvent(now, now, KeyEvent.ACTION_DOWN,
                        KeyEvent.KEYCODE_MEDIA_PLAY, 0));
                am.dispatchMediaKeyEvent(new KeyEvent(now, now, KeyEvent.ACTION_UP,
                        KeyEvent.KEYCODE_MEDIA_PLAY, 0));
            }
        } catch (Throwable ignore) {
        }
        pausedByUs = false;
    }
}
