package com.qishui.helper;

/**
 * 两条通道的唯一差异就在这里：
 *   · 看（找到按钮）—— 无障碍读节点 / Shizuku 截图 OCR（当前是标定坐标）
 *   · 点 —— dispatchGesture / input tap
 * 业务循环（轮询、冷却、抖动、发呆、轮休、前台守卫）与通道无关，写在 Engine 里。
 */
public interface Injector {

    String name();

    /** 通道是否就绪（服务已开 / 权限已给） */
    boolean ready();

    /** 找不到就绪的原因，用于界面提示 */
    String hint();

    /** 当前前台包名（事件流来源，可能被通知污染）；拿不到返回 "" */
    String foreground();

    /**
     * 可信前台包名：无障碍走 active 窗口扫描（不受通知事件污染），
     * 默认退回 foreground()。拿不到返回 null。
     */
    default String foregroundTrusted() {
        return foreground();
    }

    /**
     * 收起通知栏/下拉遮罩，让引擎在"被系统遮罩误挡"时能自恢复。
     * @return 是否执行了收起动作；不支持返回 false
     */
    default boolean dismissOverlay() {
        return false;
    }

    /** 按一次返回键（用于"点领时长无反应"时退回首页重进金币页刷新状态） */
    default void goBack() {
    }

    /** 当前是否正在播放领奖广告（广告期间引擎必须只等领奖，绝不点任何导航目标） */
    default boolean inAd() {
        return false;
    }

    /**
     * 找下一个该点的目标。
     * @return null 表示没找到；找到则返回目标与点击点（屏幕像素）
     */
    Target find();

    /** 点击屏幕坐标 */
    void tap(int x, int y);

    /**
     * 入口导航：找不到领奖目标时，判断当前页面并给出"进入广告"的下一步点击。
     * 返回 null 表示无需导航（或该通道不支持）。Shizuku 走自己的标定流程，返回 null。
     */
    default Target navigate() {
        return null;
    }

    /** 当前页面类型，仅用于日志；默认未知 */
    default String pageKind() {
        return "?";
    }

    /** 通道自己的清理（比如停用无障碍、恢复音量） */
    void release();
}
