package com.qishui.helper;

import android.os.IBinder;

import android.os.ParcelFileDescriptor;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;

import moe.shizuku.server.IRemoteProcess;
import moe.shizuku.server.IShizukuService;
import rikka.shizuku.Shizuku;
import rikka.shizuku.ShizukuBinderWrapper;

/**
 * 用 Shizuku 拿到的 ADB(shell) 权限执行命令 —— 相当于把电脑上的 adb shell 搬到手机上。
 * 不注册无障碍服务、不开屏幕录制，注入来源就是 shell uid。
 */
public final class Sh {

    private Sh() {
    }

    public static boolean ready() {
        try {
            return Shizuku.pingBinder() && Shizuku.checkSelfPermission() == 0;
        } catch (Throwable t) {
            return false;
        }
    }

    private static IShizukuService service() {
        IBinder binder = Shizuku.getBinder();
        if (binder == null) {
            throw new IllegalStateException("Shizuku 未运行");
        }
        return IShizukuService.Stub.asInterface(new ShizukuBinderWrapper(binder));
    }

    /** 执行命令，返回 stdout 原始字节（截图用） */
    public static byte[] execBytes(String cmd, int timeoutMs) throws Exception {
        IRemoteProcess p = service().newProcess(new String[]{"sh", "-c", cmd}, null, null);
        ByteArrayOutputStream bos = new ByteArrayOutputStream();
        ParcelFileDescriptor pfd = p.getInputStream();
        InputStream in = new ParcelFileDescriptor.AutoCloseInputStream(pfd);
        byte[] buf = new byte[64 * 1024];
        long deadline = System.currentTimeMillis() + timeoutMs;
        try {
            int n;
            while ((n = in.read(buf)) > 0) {
                bos.write(buf, 0, n);
                if (System.currentTimeMillis() > deadline) {
                    break;
                }
            }
        } finally {
            try {
                in.close();
            } catch (Throwable ignore) {
            }
        }
        try {
            p.destroy();
        } catch (Throwable ignore) {
        }
        return bos.toByteArray();
    }

    /** 执行命令，返回文本 */
    public static String exec(String cmd, int timeoutMs) {
        try {
            byte[] b = execBytes(cmd, timeoutMs);
            return new String(b, "UTF-8").trim();
        } catch (Throwable t) {
            return "ERR: " + t;
        }
    }

    public static String uid() {
        return exec("id", 3000);
    }

    /** 取"最后一条非 null"的 mCurrentFocus —— 这个 ROM 会先打几条 null */
    public static String foreground() {
        String out = exec("dumpsys window | grep mCurrentFocus | grep -v '=null' | tail -1", 6000);
        if (out.isEmpty() || out.startsWith("ERR")) {
            // 兜底：用 topResumedActivity
            out = exec("dumpsys activity activities | grep topResumedActivity | tail -1", 6000);
        }
        return out.replace("mCurrentFocus=", "")
                .replace("topResumedActivity=", "")
                .trim();
    }

    /** 截屏，直接读 stdout 的 PNG 字节 */
    public static byte[] screenshot() throws Exception {
        return execBytes("screencap -p", 8000);
    }

    public static void tap(int x, int y) {
        exec("input tap " + x + " " + y, 5000);
    }
}
