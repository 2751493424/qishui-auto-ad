package com.qishui.helper;

/**
 * 通道一：无障碍 —— 读可见节点的文字找目标，点击优先用 performAction，失败退回 dispatchGesture。
 *
 * 真机实测（PHZ110 / Android 16）：汽水音乐能被无障碍读到，播放页的「免费听」
 * 有 resource-id `com.luna.music:id/vs`。关键两点：
 *   1. 必须遍历 getWindows()，getRootInActiveWindow() 会拿到隐形的旧窗口
 *   2. 必须过滤 isVisibleToUser()，否则读到的是已经隐藏的上一页
 */
public class A11yInjector implements Injector {

    private static final long STARTER_COOLDOWN = 90_000L;

    private final Store store;
    private final android.content.Context ctx;
    private long nextStarterAt = 0;
    private String lastClicked = "";

    // 入口导航：点金币 → 点领时长 → 进广告。领时长点了没进广告（网络卡）就重试。
    private long lastLeadTapAt = 0;
    private int leadRetries = 0;
    private static final int LEAD_MAX_RETRY = 4;      // 最多重试 4 次
    private static final long LEAD_RETRY_MS = 2500;   // 每次重试间隔
    private long nextCoinAt = 0;                      // 两次进金币页之间的冷却
    private int backResets = 0;                       // 连续"返回首页重进"次数（防止死循环）
    public static final String NAV_BACK = "__BACK_HOME__";  // 特殊目标：让 Engine 按返回键

    public A11yInjector(android.content.Context ctx, Store store) {
        this.store = store;
        this.ctx = ctx.getApplicationContext();
    }

    @Override
    public String name() {
        return "无障碍";
    }

    @Override
    public boolean ready() {
        return QsA11yService.ready();
    }

    @Override
    public String hint() {
        return ready() ? "" : "无障碍服务未开启：设置 → 无障碍 → 汽水助手";
    }

    @Override
    public String foreground() {
        return QsA11yService.lastPackage();
    }

    /** 用 active 窗口判断前台，避开通知/锁屏事件对 lastPackage 的污染 */
    @Override
    public String foregroundTrusted() {
        String pkg = QsA11yService.activeWindowPackage();
        return pkg != null ? pkg : QsA11yService.lastPackage();
    }

    @Override
    public boolean dismissOverlay() {
        QsA11yService s = QsA11yService.get();
        return s != null && s.dismissOverlay();
    }

    @Override
    public void goBack() {
        QsA11yService s = QsA11yService.get();
        if (s != null) {
            s.goBack();
        }
    }

    @Override
    public boolean inAd() {
        QsA11yService s = QsA11yService.get();
        return s != null && s.adPlaying();
    }

    @Override
    public Target find() {
        QsA11yService s = QsA11yService.get();
        if (s == null) {
            return null;
        }
        // 手机端播放页的「免费听10天」是 VIP 促销标签，点了只会切歌，不是看广告入口
        // （和 PC 端真正的「免费听」广告入口语义不同）。默认不点，避免引擎离开奖励页。
        boolean allowStarter = store.flag("starter", false)
                && System.currentTimeMillis() >= nextStarterAt;
        Target t = s.findTarget(store.flag("skip", true), allowStarter);
        if (t != null) {
            lastClicked = t.name;
            if ("免费听".equals(t.name)) {
                nextStarterAt = System.currentTimeMillis() + STARTER_COOLDOWN;
            }
        }
        return t;
    }

    @Override
    public void tap(int x, int y) {
        QsA11yService s = QsA11yService.get();
        if (s == null) {
            return;
        }
        if (!s.clickLastHit()) {
            s.tap(x, y);      // 节点点击失败（自绘控件常见），退回到手势
        }
    }

    @Override
    public String pageKind() {
        QsA11yService s = QsA11yService.get();
        return s == null ? "?" : s.pageKind();
    }

    /**
     * 入口导航：播放页点金币 → 金币页点领时长 → 广告页交给正常 find()。
     * 「领时长」是自绘按钮，读不到节点，只能按标定/默认坐标点。
     * 网络卡住时点了没反应 → 隔 2.5s 重试，最多 4 次，然后退出这一轮冷却。
     */
    @Override
    public Target navigate() {
        QsA11yService s = QsA11yService.get();
        if (s == null) {
            return null;
        }
        String page = s.pageKind();
        long now = System.currentTimeMillis();

        // 核心保护：广告正在播时绝不导航、绝不触发"返回重进"。
        // 否则会把没看完的广告退掉 → 又点领时长 → 又退，形成死循环。
        // 广告期间只安静等 find() 命中"领取成功"节点去领奖。
        if (s.adPlaying() || "ad".equals(page)) {
            leadRetries = 0;
            lastLeadTapAt = 0;
            return null;
        }

        // 播放页：找金币入口，点它进金币任务页
        if ("player".equals(page)) {
            if (now < nextCoinAt) {
                return null;
            }
            Target coin = s.findCoinEntry();
            if (coin != null) {
                leadRetries = 0;
                lastLeadTapAt = 0;
                backResets = 0;   // 成功重进金币页，清零
                return coin;
            }
            return null;
        }

        // 金币任务页：点「领时长」坐标
        if ("coin".equals(page)) {
            if (lastLeadTapAt > 0 && now - lastLeadTapAt < LEAD_RETRY_MS) {
                return null;   // 等界面反应
            }
            if (leadRetries >= LEAD_MAX_RETRY) {
                // 重试耗尽：点了多次还没进广告，多半是汽水音乐内部状态卡住
                // （例如静音曾把音量压到 0，触发"音量过低→停止计算时长"，领时长失效）。
                // 用户实测：退回首页、重进金币页就能恢复。这里自动做同样的事，
                // 比强杀进程更轻量，也不需要 root/Shizuku。
                leadRetries = 0;
                lastLeadTapAt = 0;
                backResets++;
                if (backResets <= 3) {
                    // 返回首页；下次进金币页时重置 backResets
                    nextCoinAt = 0;
                    return new Target(NAV_BACK, 0, 0, "返回首页重进金币页");
                }
                // 连续 3 次重进都不行：真卡死了，长冷却后重试，并提醒用户
                backResets = 0;
                nextCoinAt = now + 15000;
                return null;
            }
            int[] size = realScreen();
            float[] p = store.leadPoint(size[0], size[1]);
            s.clearHit();      // 确保走坐标手势，不用上次命中的节点
            lastLeadTapAt = now;
            leadRetries++;
            String tag = leadRetries > 1 ? "领时长(重试" + leadRetries + ")" : "领时长";
            return new Target(tag, (int) p[0], (int) p[1], "自绘按钮·坐标");
        }

        // 广告页 / 未知：交给正常目标识别
        return null;
    }

    private int[] realScreen() {
        try {
            android.view.WindowManager wm = (android.view.WindowManager)
                    ctx.getSystemService(android.content.Context.WINDOW_SERVICE);
            android.util.DisplayMetrics dm = new android.util.DisplayMetrics();
            wm.getDefaultDisplay().getRealMetrics(dm);
            return new int[]{dm.widthPixels, dm.heightPixels};
        } catch (Throwable t) {
            return new int[]{1080, 2376};
        }
    }

    @Override
    public void release() {
        leadRetries = 0;
        lastLeadTapAt = 0;
        backResets = 0;
    }
}
