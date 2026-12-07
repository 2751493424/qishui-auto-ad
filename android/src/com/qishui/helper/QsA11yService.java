package com.qishui.helper;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.content.Intent;
import android.graphics.Path;
import android.graphics.Rect;
import android.util.DisplayMetrics;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;

import java.util.ArrayList;
import java.util.List;

/**
 * 通道一：无障碍服务。读节点文字 → 精确点击，不需要 OCR。
 * 用完可以 disableSelf()，从系统里消失。
 */
public class QsA11yService extends AccessibilityService {

    /** 目标优先级（和 PC 端一致：先领奖，再关广告；跳过按开关来） */
    private static final String[] REWARD = {"再看1个", "再看2个", "领取奖励", "继续观看"};
    private static final String[] CLOSE = {"领取成功", "关闭广告", "跳过"};
    private static final String[] STARTER = {"免费听"};

    private static volatile QsA11yService instance;
    private static volatile String lastPackage = "";

    public static QsA11yService get() {
        return instance;
    }

    public static boolean ready() {
        return instance != null;
    }

    public static String lastPackage() {
        return lastPackage;
    }

    /**
     * 可信前台包名：取当前「active 窗口」的包名，而不是 lastPackage。
     * lastPackage 来自事件流，通知栏一弹、锁屏一闪就变 com.android.systemui，
     * 但那一刻汽水音乐窗口往往仍是 active、节点也读得到 —— 用它判断会误停。
     * @return active 窗口包名；拿不到返回 null（调用方应放行，别误停）
     */
    public static String activeWindowPackage() {
        QsA11yService s = instance;
        if (s == null) {
            return null;
        }
        try {
            List<android.view.accessibility.AccessibilityWindowInfo> wins = s.getWindows();
            if (wins == null || wins.isEmpty()) {
                return null;
            }
            // 优先取 active 窗口的包名（从根节点拿，SDK 兼容）
            for (android.view.accessibility.AccessibilityWindowInfo w : wins) {
                if (w.isActive()) {
                    AccessibilityNodeInfo r;
                    try {
                        r = w.getRoot();
                    } catch (Throwable t) {
                        continue;
                    }
                    if (r == null) {
                        continue;
                    }
                    CharSequence p = r.getPackageName();
                    r.recycle();
                    return p == null ? null : p.toString();
                }
            }
            return null;
        } catch (Throwable t) {
            return null;
        }
    }

    /**
     * 收起通知栏/下拉遮罩。前台守卫发现被系统遮罩挡住时可调用，让引擎自恢复。
     */
    public boolean dismissOverlay() {
        return goBack();
    }

    /** 按一次返回键 */
    public boolean goBack() {
        try {
            return performGlobalAction(AccessibilityService.GLOBAL_ACTION_BACK);
        } catch (Throwable t) {
            return false;
        }
    }

    @Override
    protected void onServiceConnected() {
        super.onServiceConnected();
        instance = this;
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent event) {
        if (event == null) {
            return;
        }
        CharSequence pkg = event.getPackageName();
        if (pkg != null && pkg.length() > 0) {
            lastPackage = pkg.toString();
        }
    }

    @Override
    public void onInterrupt() {
    }

    @Override
    public boolean onUnbind(Intent intent) {
        instance = null;
        return super.onUnbind(intent);
    }

    public void stopSelfAndDisable() {
        instance = null;
        try {
            disableSelf();
        } catch (Throwable ignore) {
        }
    }

    // ---------------------------------------------------------------- 找目标

    /** 按优先级找当前屏幕该点的东西；找不到返回 null */
    /** 最近一次命中的节点，供点击时优先用 performAction（不依赖坐标） */
    private volatile AccessibilityNodeInfo lastHit;

    public Target findTarget(boolean skipEnabled, boolean allowStarter) {
        DisplayMetrics dm = getResources().getDisplayMetrics();
        int sw = dm.widthPixels;
        int sh = dm.heightPixels;

        List<AccessibilityNodeInfo> labeled = collectActiveWindows();
        // 绝不遍历所有窗口去凑节点 —— 汽水音乐会留下 active=false 的旧窗口
        // （例如已领奖页的"再看2个"），把它们收进来会点到隐藏目标、点不中又反复点。
        // active 窗口读不到时退回系统认定的当前窗口即可，宁可等待也不误点。
        if (labeled.isEmpty()) {
            try {
                AccessibilityNodeInfo root = getRootInActiveWindow();
                if (root != null) {
                    collect(root, labeled, 0);
                }
            } catch (Throwable ignore) {
            }
        }
        if (labeled.isEmpty()) {
            return null;
        }

        // 1) 领奖类
        for (String name : REWARD) {
            Target t = pick(labeled, name, sw, sh);
            if (t != null) {
                return t;
            }
        }
        // 2) 关广告 / 领取成功
        for (String name : CLOSE) {
            if ("跳过".equals(name) && !skipEnabled) {
                continue;
            }
            Target t = pick(labeled, name, sw, sh);
            if (t != null) {
                return t;
            }
        }
        // 3) 播放页入口（空闲时才点，由 Engine 控制时机）
        if (allowStarter) {
            for (String name : STARTER) {
                Target t = pick(labeled, name, sw, sh);
                if (t != null) {
                    return t;
                }
            }
        }
        return null;
    }

    private Target pick(List<AccessibilityNodeInfo> nodes, String name, int sw, int sh) {
        AccessibilityNodeInfo best = null;
        int bestTop = Integer.MAX_VALUE;
        for (AccessibilityNodeInfo n : nodes) {
            String label = labelOf(n);
            if (label == null || !accept(label, name)) {
                continue;
            }
            Rect r = new Rect();
            n.refresh();
            n.getBoundsInScreen(r);
            if (r.width() <= 0 || r.height() <= 0 || r.bottom <= r.top) {
                continue;
            }
            int cx = r.centerX();
            int cy = r.centerY();
            if (!inRoi(name, cx, cy, sw, sh)) {
                continue;
            }
            if (r.top < bestTop) {
                bestTop = r.top;
                best = n;
            }
        }
        if (best == null) {
            return null;
        }
        Rect r = new Rect();
        best.getBoundsInScreen(r);
        int x = r.centerX();
        int y = r.centerY();

        // 文字节点常常自己不可点（自绘胶囊），真正的热区往往是右边的兄弟节点：
        // 实测「领取成功」{804,155,950,221} 的 ✕ 是 [id/vb]{950,153,1020,222}，·可点
        AccessibilityNodeInfo hitNode = best;
        if (!best.isClickable()) {
            AccessibilityNodeInfo c = clickableNeighbor(best, r);
            if (c != null) {
                hitNode = c;
                Rect cr = new Rect();
                c.getBoundsInScreen(cr);
                x = cr.centerX();
                y = cr.centerY();
            }
        }
        lastHit = hitNode;
        String label = labelOf(best);
        return new Target(name, x, y, label == null ? "?" : label);
    }

    /** 在同一父节点下找"靠右且竖直对齐"的可点子节点（胶囊右侧的 ✕ 就是这种） */
    private AccessibilityNodeInfo clickableNeighbor(AccessibilityNodeInfo node, Rect br) {
        try {
            AccessibilityNodeInfo parent = node.getParent();
            if (parent == null) {
                return null;
            }
            AccessibilityNodeInfo bestC = null;
            int bestDx = Integer.MAX_VALUE;
            for (int i = 0; i < parent.getChildCount(); i++) {
                AccessibilityNodeInfo c = parent.getChild(i);
                if (c == null || c == node || !c.isClickable()) {
                    continue;
                }
                Rect cr = new Rect();
                c.getBoundsInScreen(cr);
                if (cr.width() <= 0 || cr.height() <= 0) {
                    continue;
                }
                int dx = cr.left - br.right;
                boolean okRight = dx >= -40 && dx <= 220;
                boolean okSameRow = Math.abs(cr.centerY() - br.centerY()) <= 60;
                if (okRight && okSameRow && Math.abs(dx) < bestDx) {
                    bestDx = Math.abs(dx);
                    bestC = c;
                }
            }
            return bestC;
        } catch (Throwable t) {
            return null;
        }
    }

    /** 文字匹配：短目标不许模糊，避免「恭喜获得第8天免费时长畅听」被判成「免费听」 */
    private boolean accept(String label, String target) {
        String a = label.replace(" ", "").replace("\u00A0", "");
        String b = target;
        if (b.length() <= 3) {
            return a.length() <= b.length() + 3 && a.contains(b);
        }
        if (a.length() > b.length() + 6) {
            return false;
        }
        return a.contains(b);
    }

    /** 位置必须落在合理区间（比例判定，换分辨率也成立） */
    private boolean inRoi(String name, int cx, int cy, int sw, int sh) {
        double xr = cx * 1.0 / sw;
        double yr = cy * 1.0 / sh;
        switch (name) {
            // 「再看N个提前领」这类文案出现在底部续听卡片，左右都可能，
            // 文案本身已带 1/2 区分，ROI 只需限定在下半屏卡片区，别再按左右切。
            case "再看1个":
            case "再看2个":
                return xr >= .08 && xr <= 1.0 && yr >= .52 && yr <= .93;
            case "领取奖励":
            case "继续观看":
                return xr >= .08 && xr <= .92 && yr >= .28 && yr <= .88;
            case "领取成功":
            case "跳过":
            case "关闭广告":
                return xr >= .48 && xr <= 1.0 && yr >= 0 && yr <= .24;
            case "免费听":
                return xr >= .52 && xr <= 1.0 && yr >= .68 && yr <= .96;
            default:
                return true;
        }
    }

    /**
     * 只从「active 窗口」收集可见节点。
     * 汽水音乐切广告/弹窗时会留下 active=false 的旧窗口（例如"未完成观看，暂未获得畅听权益"），
     * 如果连它们一起收，pageKind/find 会被残留节点带偏，导致在广告页误点"领时长"。
     */
    private List<AccessibilityNodeInfo> collectActiveWindows() {
        List<AccessibilityNodeInfo> out = new ArrayList<>();
        try {
            List<android.view.accessibility.AccessibilityWindowInfo> wins = getWindows();
            if (wins == null) {
                return out;
            }
            for (android.view.accessibility.AccessibilityWindowInfo w : wins) {
                if (!w.isActive()) {
                    continue;
                }
                AccessibilityNodeInfo r = w.getRoot();
                if (r != null) {
                    collect(r, out, 0);
                }
            }
        } catch (Throwable ignore) {
        }
        return out;
    }

    private void collect(AccessibilityNodeInfo node, List<AccessibilityNodeInfo> out, int depth) {
        if (node == null || depth > 40) {
            return;
        }
        boolean visible;
        try {
            visible = node.isVisibleToUser();
        } catch (Throwable t) {
            visible = true;
        }
        if (visible && labelOf(node) != null) {
            out.add(node);
        }
        for (int i = 0; i < node.getChildCount(); i++) {
            collect(node.getChild(i), out, depth + 1);
        }
    }

    private String labelOf(AccessibilityNodeInfo n) {
        CharSequence t = n.getText();
        if (t != null && t.length() > 0) {
            return t.toString().trim();
        }
        CharSequence d = n.getContentDescription();
        if (d != null && d.length() > 0) {
            return d.toString().trim();
        }
        return null;
    }

    // ---------------------------------------------------------------- 点击 / 调试

    /** 优先用节点自己的点击动作（不需要坐标，最准）；失败返回 false 让调用方退回手势 */
    public boolean clickLastHit() {
        AccessibilityNodeInfo n = lastHit;
        for (int i = 0; i < 4 && n != null; i++) {
            try {
                if (n.isClickable() && n.performAction(AccessibilityNodeInfo.ACTION_CLICK)) {
                    return true;
                }
                n = n.getParent();
            } catch (Throwable t) {
                return false;
            }
        }
        return false;
    }

    public boolean tap(int x, int y) {
        if (x < 0 || y < 0) {
            return false;
        }
        Path p = new Path();
        p.moveTo(x, y);
        GestureDescription.StrokeDescription stroke =
                new GestureDescription.StrokeDescription(p, 0, 60);
        try {
            return dispatchGesture(new GestureDescription.Builder().addStroke(stroke).build(),
                    null, null);
        } catch (Throwable t) {
            return false;
        }
    }

    public int windowCount() {
        try {
            List<android.view.accessibility.AccessibilityWindowInfo> w = getWindows();
            return w == null ? -1 : w.size();
        } catch (Throwable t) {
            return -2;
        }
    }

    public String visibleLabels(int max) {
        try {
            List<AccessibilityNodeInfo> all = new ArrayList<>();
            List<android.view.accessibility.AccessibilityWindowInfo> wins = getWindows();
            if (wins != null) {
                for (android.view.accessibility.AccessibilityWindowInfo w : wins) {
                    AccessibilityNodeInfo r = w.getRoot();
                    if (r != null) {
                        collect(r, all, 0);
                    }
                }
            }
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < all.size() && i < max; i++) {
                sb.append("[").append(labelOf(all.get(i))).append("]");
            }
            return all.size() + " " + sb;
        } catch (Throwable t) {
            return "ERR " + t;
        }
    }

    /** 遍历所有窗口抓文字（getRootInActiveWindow 有时拿到的是隐形的旧窗口） */
    public List<String> dumpAllWindows(int limit) {
        List<String> out = new ArrayList<>();
        List<android.view.accessibility.AccessibilityWindowInfo> wins;
        try {
            wins = getWindows();
        } catch (Throwable t) {
            out.add("getWindows 失败: " + t);
            return out;
        }
        if (wins == null || wins.isEmpty()) {
            out.add("没有窗口（getWindows 为空）");
            return out;
        }
        out.add("窗口数=" + wins.size());
        for (android.view.accessibility.AccessibilityWindowInfo w : wins) {
            AccessibilityNodeInfo root;
            try {
                root = w.getRoot();
            } catch (Throwable t) {
                continue;
            }
            if (root == null) {
                continue;
            }
            CharSequence pkg = root.getPackageName();
            List<AccessibilityNodeInfo> nodes = new ArrayList<>();
            collect(root, nodes, 0);
            if (nodes.isEmpty()) {
                continue;
            }
            out.add("== 窗口 type=" + w.getType() + " active=" + w.isActive()
                    + " pkg=" + (pkg == null ? "?" : pkg) + " 文字节点=" + nodes.size());
            for (AccessibilityNodeInfo n : nodes) {
                if (out.size() >= limit) {
                    return out;
                }
                android.graphics.Rect rr = new android.graphics.Rect();
                try {
                    n.getBoundsInScreen(rr);
                } catch (Throwable ignore) {
                }
                out.add("   " + labelOf(n)
                        + (n.isClickable() ? " ·可点" : "")
                        + " [" + n.getViewIdResourceName() + "]"
                        + " {" + rr.left + "," + rr.top + "," + rr.right + "," + rr.bottom + "}"
                        + " 中心(" + rr.centerX() + "," + rr.centerY() + ")");
            }
        }
        return out;
    }

    /** dump 全部"可点"节点（含无文字的自绘按钮），用来定位「领时长」这类 Flutter 按钮 */
    public List<String> dumpClickable(int limit) {
        List<String> out = new ArrayList<>();
        List<android.view.accessibility.AccessibilityWindowInfo> wins;
        try {
            wins = getWindows();
        } catch (Throwable t) {
            out.add("getWindows 失败: " + t);
            return out;
        }
        if (wins == null || wins.isEmpty()) {
            out.add("没有窗口");
            return out;
        }
        for (android.view.accessibility.AccessibilityWindowInfo w : wins) {
            AccessibilityNodeInfo root;
            try {
                root = w.getRoot();
            } catch (Throwable t) {
                continue;
            }
            if (root == null) {
                continue;
            }
            CharSequence pkg = root.getPackageName();
            List<AccessibilityNodeInfo> cs = new ArrayList<>();
            collectClickable(root, cs, 0);
            if (cs.isEmpty()) {
                continue;
            }
            out.add("== 窗口 type=" + w.getType() + " active=" + w.isActive()
                    + " pkg=" + (pkg == null ? "?" : pkg) + " 可点节点=" + cs.size());
            for (AccessibilityNodeInfo n : cs) {
                if (out.size() >= limit) {
                    return out;
                }
                android.graphics.Rect rr = new android.graphics.Rect();
                try {
                    n.getBoundsInScreen(rr);
                } catch (Throwable ignore) {
                }
                String label = labelOf(n);
                out.add("   " + (label == null ? "(无文字)" : label)
                        + " [" + n.getViewIdResourceName() + "]"
                        + " {" + rr.left + "," + rr.top + "," + rr.right + "," + rr.bottom + "}"
                        + " 中心(" + rr.centerX() + "," + rr.centerY() + ")");
            }
        }
        return out;
    }

    private void collectClickable(AccessibilityNodeInfo node, List<AccessibilityNodeInfo> out,
                                  int depth) {
        if (node == null || depth > 40) {
            return;
        }
        boolean visible, clickable;
        try {
            visible = node.isVisibleToUser();
        } catch (Throwable t) {
            visible = true;
        }
        try {
            clickable = node.isClickable();
        } catch (Throwable t) {
            clickable = false;
        }
        if (visible && clickable) {
            out.add(node);
        }
        for (int i = 0; i < node.getChildCount(); i++) {
            collectClickable(node.getChild(i), out, depth + 1);
        }
    }

    // ---------------------------------------------------------------- 入口导航

    /** 当前处于哪个页面：ad(广告) / player(播放页) / coin(金币任务页) / ? */
    /**
     * 是否正在播放"领奖励"广告。用激励广告特有的元素判定，比文字更可靠：
     * id/vh=秒后可领奖励、id/vi=倒计时数字，以及"领取成功"（广告播完的领奖节点）。
     * 广告期间引擎必须只等"领取成功"，绝不导航/返回，否则会把没看完的广告退掉。
     */
    public boolean adPlaying() {
        if (hasViewId("com.luna.music:id/vh") || hasViewId("com.luna.music:id/vi")) {
            return true;
        }
        if (hasText("秒后可领奖励") || hasText("领取成功") || hasText("关闭广告")) {
            return true;
        }
        return false;
    }

    public String pageKind() {
        if (adPlaying()) {
            return "ad";
        }
        if (hasViewId("com.luna.music:id/c5v") || hasText("金币入口")) {
            return "player";
        }
        if (hasText("浏览低价商品") || hasText("本次得") || hasViewId("com.luna.music:id/b5h")) {
            return "coin";
        }
        return "?";
    }

    private List<AccessibilityNodeInfo> visibleNodes() {
        List<AccessibilityNodeInfo> all = collectActiveWindows();
        if (!all.isEmpty()) {
            return all;
        }
        // 兜底：只退回系统认定的当前窗口，不遍历 inactive 残留窗口
        try {
            AccessibilityNodeInfo root = getRootInActiveWindow();
            if (root != null) {
                collect(root, all, 0);
            }
        } catch (Throwable ignore) {
        }
        return all;
    }

    private boolean hasText(String s) {
        for (AccessibilityNodeInfo n : visibleNodes()) {
            String label = labelOf(n);
            if (label != null && label.contains(s)) {
                return true;
            }
        }
        return false;
    }

    private boolean hasViewId(String id) {
        for (AccessibilityNodeInfo n : visibleNodes()) {
            String vid = n.getViewIdResourceName();
            if (vid != null && vid.equals(id)) {
                return true;
            }
        }
        return false;
    }

    /** 找播放页的「金币入口」按钮，返回可用 performAction 点的目标 */
    public Target findCoinEntry() {
        for (AccessibilityNodeInfo n : visibleNodes()) {
            String vid = n.getViewIdResourceName();
            String label = labelOf(n);
            boolean isCoin = (vid != null && vid.equals("com.luna.music:id/c5v"))
                    || (label != null && label.contains("金币入口"));
            if (!isCoin || !n.isClickable()) {
                continue;
            }
            Rect r = new Rect();
            n.refresh();
            n.getBoundsInScreen(r);
            lastHit = n;
            return new Target("金币入口", r.centerX(), r.centerY(),
                    label == null ? "金币入口" : label);
        }
        return null;
    }

    /** 清掉上次命中节点，让接下来的 tap 走坐标手势（点自绘按钮用） */
    public void clearHit() {
        lastHit = null;
    }

    /** 自检用：当前界面所有带文字的节点 */
    public List<String> dumpNodes(int limit) {
        List<String> out = new ArrayList<>();
        AccessibilityNodeInfo root;
        try {
            root = getRootInActiveWindow();
        } catch (Throwable t) {
            out.add("读取窗口失败: " + t);
            return out;
        }
        if (root == null) {
            out.add("root 为空（这个界面的内容读不到）");
            return out;
        }
        List<AccessibilityNodeInfo> nodes = new ArrayList<>();
        collect(root, nodes, 0);
        for (AccessibilityNodeInfo n : nodes) {
            if (out.size() >= limit) {
                break;
            }
            Rect r = new Rect();
            n.refresh();
            n.getBoundsInScreen(r);
            String id = n.getViewIdResourceName();
            out.add(String.format("%s | %s | [%d,%d][%d,%d]%s",
                    labelOf(n),
                    id == null ? "-" : id.replace("com.luna.music:id/", ""),
                    r.left, r.top, r.right, r.bottom,
                    n.isClickable() ? " ·可点" : ""));
        }
        return out;
    }
}
