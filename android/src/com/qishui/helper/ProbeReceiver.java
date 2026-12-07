package com.qishui.helper;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

import java.io.File;
import java.io.FileOutputStream;
import java.util.List;

/**
 * 调试探针：adb 发一条广播，就把"当前前台包名 + 无障碍能读到的节点"写到外部文件里。
 * 用途：在汽水音乐处在前台时远程取一次真实数据（App 自己在后台，没法点按钮）。
 *   adb shell am broadcast -a com.qishui.helper.PROBE
 *   adb shell cat /sdcard/Android/data/com.qishui.helper/files/probe.txt
 */
public class ProbeReceiver extends BroadcastReceiver {

    @Override
    public void onReceive(Context ctx, Intent intent) {
        String act = intent != null && intent.getAction() != null ? intent.getAction() : "";
        if (act.endsWith(".STOP")) {
            if (RunService.isRunning()) {
                RunService.stopNow();
                write(ctx, "stop requested");
            }
            return;
        }
        if (act.endsWith(".CLICKABLE")) {
            dumpClickable(ctx);
            return;
        }
        if (act.endsWith(".CLICK")) {
            clickOnce(ctx);
            return;
        }
        if (act.endsWith(".PAGE")) {
            QsA11yService svc = QsA11yService.get();
            String kind = svc == null ? "no-a11y" : svc.pageKind();
            String fg = QsA11yService.activeWindowPackage();
            write(ctx, "pageKind=" + kind + "\nactivePkg=" + fg
                    + "\nlastPackage=" + QsA11yService.lastPackage());
            return;
        }
        if (act.endsWith(".LOG")) {
            write(ctx, "running=" + RunService.isRunning()
                    + "\nads=" + RunService.sAds + " clicks=" + RunService.sClicks
                    + " phase=" + RunService.sPhase + "\n"
                    + RunService.logs());
            return;
        }
        StringBuilder sb = new StringBuilder();
        sb.append("time=").append(System.currentTimeMillis()).append("\n");
        QsA11yService svc = QsA11yService.get();
        sb.append("a11y_bound=").append(svc != null).append("\n");
        sb.append("last_package=").append(QsA11yService.lastPackage()).append("\n");
        if (svc != null) {
            List<String> nodes = svc.dumpAllWindows(60);
            sb.append("node_count=").append(nodes.size()).append("\n");
            for (String n : nodes) {
                sb.append("  ").append(n).append("\n");
            }
        }
        write(ctx, sb.toString());
    }

    /** 远程 dump 当前界面全部可点节点（含无文字自绘按钮），用于定位「领时长」 */
    private void dumpClickable(Context ctx) {
        StringBuilder sb = new StringBuilder();
        QsA11yService svc = QsA11yService.get();
        sb.append("a11y_bound=").append(svc != null).append("\n");
        if (svc != null) {
            android.util.DisplayMetrics dm = svc.getResources().getDisplayMetrics();
            sb.append("screen=").append(dm.widthPixels).append("x").append(dm.heightPixels).append("\n");
            List<String> nodes = svc.dumpClickable(150);
            sb.append("clickable_count=").append(nodes.size()).append("\n");
            for (String n : nodes) {
                sb.append(n).append("\n");
            }
        }
        write(ctx, sb.toString());
    }

    /** 远程点一次第一个命中的目标（验证 performAction 是否有效） */
    private void clickOnce(Context ctx) {
        QsA11yService svc = QsA11yService.get();
        StringBuilder sb = new StringBuilder();
        if (svc == null) {
            sb.append("a11y_bound=false\n");
            write(ctx, sb.toString());
            return;
        }
        android.util.DisplayMetrics dm = svc.getResources().getDisplayMetrics();
        sb.append("screen=").append(dm.widthPixels).append("x").append(dm.heightPixels).append("\n");
        sb.append("windows=").append(svc.windowCount()).append("\n");
        sb.append("visible_labels=").append(svc.visibleLabels(6)).append("\n");
        Target t = svc.findTarget(true, true);
        sb.append("hit=").append(t == null ? "无" : t.toString()).append("\n");
        if (t != null) {
            boolean ok = svc.clickLastHit();
            sb.append("performAction=").append(ok).append("\n");
            if (!ok) {
                svc.tap(t.x, t.y);
                sb.append("fallback_gesture=sent\n");
            }
        }
        write(ctx, sb.toString());
    }

    private void write(Context ctx, String text) {
        if (ctx == null) {
            return;
        }
        File dir = ctx.getExternalFilesDir(null);
        if (dir == null) {
            return;
        }
        try {
            File f = new File(dir, "probe.txt");
            FileOutputStream out = new FileOutputStream(f, false);
            out.write(text.getBytes("UTF-8"));
            out.close();
            RunService.log("探针已写入 " + f.getName());
        } catch (Throwable ignore) {
        }
    }
}
