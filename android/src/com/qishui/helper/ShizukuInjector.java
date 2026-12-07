package com.qishui.helper;

import android.content.Context;
import android.util.DisplayMetrics;
import android.view.WindowManager;

/**
 * 通道二：Shizuku（ADB 级权限）。截屏 + input tap。
 *
 * 当前版本没有内置 OCR，所以用「标定」：用户先手动在三个按钮上各点一次，
 * 之后按 点免费听 → 点领取奖励 → 等广告播完 → 点领取成功 的节奏走。
 * OCR 就位后，只要把 find() 换成"截图 + 识别"即可，其余业务逻辑不用动。
 */
public class ShizukuInjector implements Injector {

    private static final int WAIT_PANEL_MS = 2500;   // 点了免费听到弹面板
    private static final int WAIT_AD_MS = 18000;     // 广告大约这么长
    private static final long STARTER_COOLDOWN = 90_000L;

    private final Context ctx;
    private final Store store;

    private int step = 0;                 // 0 点免费听 / 1 点领取奖励 / 2 点领取成功
    private long stepAt = 0;
    private long nextStarterAt = 0;

    public ShizukuInjector(Context ctx, Store store) {
        this.ctx = ctx.getApplicationContext();
        this.store = store;
    }

    @Override
    public String name() {
        return "Shizuku";
    }

    @Override
    public boolean ready() {
        return Sh.ready();
    }

    @Override
    public String hint() {
        if (Sh.ready()) {
            return "";
        }
        return "Shizuku 未连接或未授权：先装 Shizuku 并用无线调试启动，再回来自检页授权";
    }

    @Override
    public String foreground() {
        return Sh.foreground();
    }

    @Override
    public boolean dismissOverlay() {
        goBack();   // BACK 同时能收起通知栏/下拉遮罩
        return true;
    }

    @Override
    public void goBack() {
        try {
            Sh.exec("input keyevent 4", 3000);
        } catch (Throwable ignore) {
        }
    }

    @Override
    public Target find() {
        long now = System.currentTimeMillis();
        int[] size = screen();
        int w = size[0];
        int h = size[1];

        if (step == 0) {
            if (now < nextStarterAt) {
                return null;
            }
            float[] p = store.mark("free", w, h);
            if (p == null) {
                return null;
            }
            return new Target("免费听", (int) p[0], (int) p[1], "标定点");
        }
        if (step == 1) {
            if (now - stepAt < WAIT_PANEL_MS) {
                return null;
            }
            float[] p = store.mark("reward", w, h);
            return p == null ? null : new Target("领取奖励", (int) p[0], (int) p[1], "标定点");
        }
        if (now - stepAt < WAIT_AD_MS) {
            return null;
        }
        float[] p = store.mark("claim", w, h);
        return p == null ? null : new Target("领取成功", (int) p[0], (int) p[1], "标定点");
    }

    @Override
    public void tap(int x, int y) {
        Sh.tap(x, y);
        long now = System.currentTimeMillis();
        if (step == 0) {
            step = 1;
            stepAt = now;
            nextStarterAt = now + STARTER_COOLDOWN;
        } else if (step == 1) {
            step = 2;
            stepAt = now;
        } else {
            step = 0;
            stepAt = now;
        }
    }

    @Override
    public void release() {
        step = 0;
    }

    private int[] screen() {
        try {
            WindowManager wm = (WindowManager) ctx.getSystemService(Context.WINDOW_SERVICE);
            DisplayMetrics dm = new DisplayMetrics();
            wm.getDefaultDisplay().getRealMetrics(dm);
            return new int[]{dm.widthPixels, dm.heightPixels};
        } catch (Throwable t) {
            return new int[]{1080, 2400};
        }
    }
}
