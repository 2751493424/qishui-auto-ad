package com.qishui.helper;

import android.app.Application;
import android.content.Context;

import java.io.File;
import java.io.FileWriter;
import java.io.PrintWriter;
import java.io.StringWriter;

/** 兜住所有未捕获异常：写进文件，下次打开 App 直接把堆栈弹出来 */
public class App extends Application {

    private static final String CRASH_FILE = "last_crash.txt";

    @Override
    public void onCreate() {
        super.onCreate();
        final Thread.UncaughtExceptionHandler prev = Thread.getDefaultUncaughtExceptionHandler();
        Thread.setDefaultUncaughtExceptionHandler((t, e) -> {
            try {
                StringWriter sw = new StringWriter();
                sw.write("thread: " + t.getName() + "\n");
                e.printStackTrace(new PrintWriter(sw));
                File f = new File(getFilesDir(), CRASH_FILE);
                FileWriter w = new FileWriter(f, false);
                w.write(sw.toString());
                w.close();
            } catch (Throwable ignore) {
            }
            if (prev != null) {
                prev.uncaughtException(t, e);
            }
        });
    }

    public static String lastCrash(Context ctx) {
        try {
            File f = new File(ctx.getFilesDir(), CRASH_FILE);
            if (!f.exists()) {
                return null;
            }
            byte[] b = new byte[(int) f.length()];
            java.io.FileInputStream in = new java.io.FileInputStream(f);
            int n = in.read(b);
            in.close();
            return n > 0 ? new String(b, 0, n, "UTF-8") : null;
        } catch (Throwable t) {
            return null;
        }
    }

    public static void clearCrash(Context ctx) {
        try {
            new File(ctx.getFilesDir(), CRASH_FILE).delete();
        } catch (Throwable ignore) {
        }
    }
}
