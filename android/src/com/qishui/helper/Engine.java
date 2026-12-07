package com.qishui.helper;

import android.content.Context;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.List;
import java.util.Random;

/**
 * 业务循环 —— 和通道无关，PC 端那套功能都在这：
 *   轮休、节奏随机化、点击前犹豫、偶尔发呆、前台守卫、空闲恢复、统计。
 */
public class Engine implements Runnable {

    public interface Listener {
        void onLog(String line);

        void onStats(int ads, int clicks, int rests, long elapsedMs, long workElapsedMs, String phase);

        void onStopped(String msg);
    }

    private static final String[] CLOSE = {"领取成功", "关闭广告", "跳过"};
    /** 点了这些会进入下一条广告，和「领时长」一样要上广告锁 */
    private static final String[] REWARD = {"再看1个", "再看2个", "领取奖励", "继续观看"};

    private final Context ctx;
    private final Store store;
    private final Injector inj;
    private final Listener listener;
    private final Random rnd = new Random();

    private volatile boolean running = false;
    private Thread thread;

    private int ads = 0;
    private int clicks = 0;
    private int rests = 0;
    private long startedAt = 0;
    private long workStartedAt = 0;
    private long workTargetMs = 0;
    private String phase = "空闲";

    private int idle = 0;
    // 点了"领时长"后锁定"广告中"状态一段时间：期间只等"领取成功"，绝不导航/返回。
    // 不依赖广告页节点能否读到（视频广告用 SurfaceView 时节点读不到），用时间锁最可靠。
    private long adUntil = 0;
    private static final long AD_LOCK_MS = 50_000L;
    private long lastCooldownAt = 0;
    private int daydreamDone = 0;
    private int daydreamEvery = 3;
    private long lastStatsAt = 0;

    public Engine(Context ctx, Store store, Injector inj, Listener l) {
        this.ctx = ctx.getApplicationContext();
        this.store = store;
        this.inj = inj;
        this.listener = l;
    }

    public boolean isRunning() {
        return running;
    }

    public void start() {
        if (running) {
            return;
        }
        running = true;
        ads = clicks = rests = idle = daydreamDone = 0;
        startedAt = System.currentTimeMillis();
        workStartedAt = startedAt;
        workTargetMs = store.num("work", 30) * 60_000L;
        daydreamEvery = 3 + rnd.nextInt(4);
        phase = "运行中";
        log("启动 · 通道 " + inj.name() + (store.flag("rotate", true)
                ? " · 轮休 " + store.num("work", 30) + "/" + store.num("rest", 5) + " 分" : " · 轮休关"));
        thread = new Thread(this, "engine");
        thread.start();
    }

    public void stop() {
        running = false;
    }

    // ---------------------------------------------------------------- 主循环
    @Override
    public void run() {
        try {
            if (!inj.ready()) {
                log("通道未就绪：" + inj.hint());
                phase = "已停止";
                return;
            }
            // 静音默认关闭：它会让汽水判定"音量过低→停止计算时长→领时长失效"，
            // 且状态卡在 App 内部要清后台才恢复。只有用户明确开启才静音（且保底非0）。
            if (store.flag("mute", false)) {
                SysCtl.mute(ctx);
                if (SysCtl.isMuted()) {
                    log("已静音媒体流（铃声/通知不受影响）");
                }
            } else {
                SysCtl.ensureAudible(ctx);   // 兜底：恢复安全音量，别让"音量过低"卡住领时长
            }
            if (store.flag("dim", false)) {
                if (SysCtl.canWriteSettings(ctx)) {
                    SysCtl.dim(ctx);
                    log("亮度已压到最低");
                } else {
                    log("没有「修改系统设置」权限，跳过压亮度");
                }
            }
            // 启动时尝试拉起（bringApp 幂等）。
            // 不加 !isTargetForeground()：刚点开始时 active 窗口可能还没就绪，
            // 误判"在前台"会跳过拉起，导致助手退后台后停在桌面。
            // 但若用户此刻正在助手界面操作（比如马上要按停止），别把汽水顶回来盖掉助手。
            if (store.flag("launch", true) && !isHelperForeground()) {
                if (SysCtl.bringApp(ctx)) {
                    log("已拉起汽水音乐");
                    sleep(1500);
                }
            }

            while (running) {
                long now = System.currentTimeMillis();

                // 轮休
                if (store.flag("rotate", true) && now - workStartedAt >= workTargetMs) {
                    doRest();
                    if (!running) {
                        break;
                    }
                    continue;
                }

                // 前台守卫：切走了就原地等，不点、也不硬拉回来
                if (store.flag("guard", true) && !isTargetForeground()) {
                    if (!"已暂停（不在前台）".equals(phase)) {
                        log("不在汽水音乐前台 → 暂停点击（切回来自动继续）");
                        phase = "已暂停（不在前台）";
                        offForegroundSince = now;
                        offDismissTries = 0;
                    }
                    // 只是被通知栏/下拉遮罩挡住（不是切到别的 App）：尝试自动收起，自恢复。
                    // 限制次数，避免一直卡在遮罩上时反复按返回键。
                    String fg = inj.foregroundTrusted();
                    if (fg != null && fg.contains("systemui")
                            && now - offForegroundSince > 1500
                            && offDismissTries < 2) {
                        offDismissTries++;
                        if (inj.dismissOverlay()) {
                            log("检测到通知栏遮挡，自动收起（第 " + offDismissTries + " 次）");
                        }
                    }
                    idle = 0;
                    sleep(1000);
                    continue;
                }
                if ("已暂停（不在前台）".equals(phase)) {
                    phase = "运行中";
                    log("回到汽水音乐，继续");
                }

                Target t = inj.find();
                // 广告时间锁：点了领时长后的一段时间内只等"领取成功"，
                // 绝不再点领时长/返回（那些会打断广告、造成"进广告→退出→再点"死循环）。
                boolean inAdLock = now < adUntil;
                if (t == null && !inAdLock) {
                    // 没领奖目标：试试入口导航（播放页点金币 → 金币页点领时长）
                    t = inj.navigate();
                }
                if (t == null && inAdLock) {
                    // 广告锁内没找到领奖节点：纯等待，不打印吵人的日志
                    idle = 0;
                    sleep(pollMs());
                    stats();
                    continue;
                }
                if (t != null) {
                    idle = 0;
                    if (t.name.startsWith("金币入口") || t.name.startsWith("领时长")
                            || A11yInjector.NAV_BACK.equals(t.name)) {
                        doNavClick(t);
                    } else {
                        doClick(t);
                    }
                } else {
                    idle++;
                    if (idle % 6 == 0) {
                        log("等待中…（第 " + idle + " 轮）");
                        stats();
                    }
                    if (idle > 0 && idle % 20 == 0) {
                        // 空闲太久：可能是回到播放页了，重新拉一次。
                        // 但用户正在助手界面操作时不要拉（否则会把助手盖掉，没法按停止）。
                        if (store.flag("launch", true) && !isHelperForeground()) {
                            SysCtl.bringApp(ctx);
                        }
                    }
                    // 看到广告在播（有计时）时不暂停，避免连广告一起停
                    if (store.flag("pause", false) && idle % 8 == 0
                            && SysCtl.isMusicActive(ctx) && !looksLikeAdPlaying()) {
                        SysCtl.pauseMusic(ctx);
                        log("检测到音乐在放，已按暂停");
                    }
                    sleep(pollMs());
                }
                stats();
            }
        } catch (Throwable e) {
            log("运行出错：" + e);
        } finally {
            phase = "已停止";
            inj.release();
            SysCtl.unmute(ctx);
            SysCtl.undim(ctx);
            SysCtl.resumeMusic(ctx);   // 暂停过就恢复，别让用户的歌停在那儿
            stats();
            if (listener != null) {
                listener.onStopped("已停止：共关掉 " + ads + " 条广告，点击 " + clicks + " 次");
            }
            running = false;
        }
    }

    // ---------------------------------------------------------------- 入口导航点击
    private void doNavClick(Target t) {
        // 特殊目标：领时长点了没反应 → 退回首页、冷启动主界面，重进金币页刷新卡住的状态
        if (A11yInjector.NAV_BACK.equals(t.name)) {
            log("领时长无反应，退回首页重进金币页（刷新状态）");
            inj.goBack();              // 退掉金币页弹层 / 可能的评论浮层
            sleep(600);
            // 冷启动主界面（CLEAR_TOP），确保回到干净的首页而不是卡在评论/广告残留页
            if (store.flag("launch", true)) {
                SysCtl.bringApp(ctx);
            }
            sleep(1800);
            return;
        }
        if (store.flag("human", true)) {
            sleep(80 + rnd.nextInt(220));
        }
        inj.tap(t.x, t.y);
        clicks++;
        phase = "进入广告中";
        log("导航 " + t);
        // 点了「领时长」=接下来会进广告，上时间锁，期间只等领奖不导航
        if (t.name.startsWith("领时长")) {
            adUntil = System.currentTimeMillis() + AD_LOCK_MS;
            log("已进广告，锁定等待领奖 " + (AD_LOCK_MS / 1000) + " 秒");
        }
        sleep(500 + rnd.nextInt(400));
    }

    // ---------------------------------------------------------------- 点一下
    private String lastKey = "";
    private long lastKeyAt = 0;

    private void doClick(Target t) {
        // 同一个目标 8 秒内不重复点（界面没来得及反应时很容易连点）。
        // 注意「再看N个」等进广告目标也保持 8 秒：真机实测刚回到前台时第一下常点不进，
        // 广告真在播时 active 窗口是广告页、读不到金币页按钮，所以锁内还能读到它
        // 就说明上一下没生效，8 秒后补一刀是必要的重试（拉长到 50 秒会白等一整条广告的时间）。
        long nowMs = System.currentTimeMillis();
        String key = t.name;
        if (key.equals(lastKey) && nowMs - lastKeyAt < 8000) {
            sleep(300);
            return;
        }
        lastKey = key;
        lastKeyAt = nowMs;

        // 点击前犹豫（真人痕迹）
        if (store.flag("human", true)) {
            sleep(80 + rnd.nextInt(280));
        }
        inj.tap(t.x, t.y);
        clicks++;
        phase = "运行中";
        log("点击 " + t);
        // 点「再看N个/领取奖励/继续观看」也会进下一条广告，同样上广告锁，
        // 否则第二条广告期间锁是空的，又会回到"进广告→退出→再点"的死循环。
        for (String r : REWARD) {
            if (r.equals(t.name)) {
                adUntil = System.currentTimeMillis() + AD_LOCK_MS;
                phase = "进入广告中";
                log("已进广告，锁定等待领奖 " + (AD_LOCK_MS / 1000) + " 秒");
                break;
            }
        }
        boolean isClose = false;
        for (String c : CLOSE) {
            if (c.equals(t.name)) {
                isClose = true;
                break;
            }
        }
        if (isClose) {
            ads++;
            adUntil = 0;   // 领到奖，解除广告锁，可以继续下一轮
            if (store.flag("pause", false)) {
                SysCtl.pauseMusic(ctx);
            }
            // 偶尔发呆
            if (store.flag("human", true)) {
                daydreamDone++;
                if (daydreamDone >= daydreamEvery) {
                    daydreamDone = 0;
                    daydreamEvery = 3 + rnd.nextInt(4);
                    daydream(20 + rnd.nextInt(71));
                }
            }
        }
        sleep(cooldownMs());
        lastCooldownAt = System.currentTimeMillis();
    }

    private void daydream(int seconds) {
        log("发呆 " + seconds + " 秒（像人在看手机，不做操作）");
        String old = phase;
        phase = "发呆中";
        long end = System.currentTimeMillis() + seconds * 1000L;
        while (running && System.currentTimeMillis() < end) {
            stats();
            sleep(500);
        }
        phase = old;
    }

    private void doRest() {
        int mins = Math.max(1, store.num("rest", 5));
        int secs = mins * 60;
        if (store.flag("jitter", true)) {
            secs = (int) (secs * (0.85 + rnd.nextDouble() * 0.30));
        }
        rests++;
        phase = "休息中";
        log("连续跑了 " + store.num("work", 30) + " 分钟，休息 " + (secs / 60) + " 分 " + (secs % 60) + " 秒");
        SysCtl.undim(ctx);
        SysCtl.unmute(ctx);
        long end = System.currentTimeMillis() + secs * 1000L;
        while (running && System.currentTimeMillis() < end) {
            stats();
            sleep(1000);
        }
        if (!running) {
            return;
        }
        if (store.flag("mute", false)) {
            SysCtl.mute(ctx);
        } else {
            SysCtl.ensureAudible(ctx);
        }
        if (store.flag("dim", false)) {
            SysCtl.dim(ctx);
        }
        workStartedAt = System.currentTimeMillis();
        workTargetMs = store.num("work", 30) * 60_000L;
        if (store.flag("jitter", true)) {
            workTargetMs = (long) (workTargetMs * (0.85 + rnd.nextDouble() * 0.30));
        }
        phase = "运行中";
    }

    // ---------------------------------------------------------------- 小工具
    private long offForegroundSince = 0;
    private int offDismissTries = 0;

    /** 用户是否正在助手自己的界面上（此时别把汽水音乐顶回来盖掉助手） */
    private boolean isHelperForeground() {
        String fg = inj.foregroundTrusted();
        return fg != null && fg.contains("com.qishui.helper");
    }

    private boolean isTargetForeground() {
        String fg = inj.foregroundTrusted();
        if (fg == null || fg.isEmpty()) {
            return true;   // 拿不到就当在前台，别整体停摆
        }
        return fg.contains(SysCtl.PKG);
    }

    /** 粗判广告是否在播：界面里有「领取成功/跳过」这类胶囊时不算（那是可操作状态） */
    private boolean looksLikeAdPlaying() {
        return inj.find() != null;
    }

    private long pollMs() {
        return store.flag("jitter", true) ? 90 + rnd.nextInt(180) : 150;
    }

    private long cooldownMs() {
        return store.flag("jitter", true) ? 400 + rnd.nextInt(700) : 600;
    }

    private void sleep(long ms) {
        try {
            Thread.sleep(Math.max(20, ms));
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }

    private void log(String s) {
        if (listener != null) {
            listener.onLog(s);
        }
    }

    private void stats() {
        if (listener == null) {
            return;
        }
        long now = System.currentTimeMillis();
        if (now - lastStatsAt < 400 && running) {
            return;
        }
        lastStatsAt = now;
        listener.onStats(ads, clicks, rests, now - startedAt, now - workStartedAt, phase);
    }
}
