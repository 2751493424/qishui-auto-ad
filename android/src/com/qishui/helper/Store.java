package com.qishui.helper;

import android.content.Context;
import android.content.SharedPreferences;

/** 所有开关与标定点都存在这里，下次打开 App 原样恢复 */
public class Store {

    private static final String SP = "qishui";

    private final SharedPreferences sp;

    public Store(Context ctx) {
        sp = ctx.getApplicationContext().getSharedPreferences(SP, Context.MODE_PRIVATE);
        // 一次性迁移：静音会让汽水判定"音量过低→停止计算时长→领时长失效"而卡死，
        // 老版本默认开着 mute=true，这里强制关一次（之后尊重用户手动选择）。
        if (!sp.getBoolean("migrated_mute_off_v1", false)) {
            sp.edit().putBoolean("mute", false)
                    .putBoolean("migrated_mute_off_v1", true).apply();
        }
        // 一次性迁移：真机发现反复给汽水发「暂停」媒体键后，它可能把自己音轨音量掉到 0
        // （界面显示还在播、进度也在走，但没声音，重启进程都恢复不了）。默认关掉。
        if (!sp.getBoolean("migrated_pause_off_v1", false)) {
            sp.edit().putBoolean("pause", false)
                    .putBoolean("migrated_pause_off_v1", true).apply();
        }
    }

    // ---- 通道：a11y / shizuku ----
    public String channel() {
        return sp.getString("channel", "");
    }

    public void setChannel(String c) {
        sp.edit().putString("channel", c).apply();
    }

    // ---- 开关 ----
    public boolean flag(String key, boolean def) {
        return sp.getBoolean(key, def);
    }

    public void setFlag(String key, boolean v) {
        sp.edit().putBoolean(key, v).apply();
    }

    public int num(String key, int def) {
        return sp.getInt(key, def);
    }

    public void setNum(String key, int v) {
        sp.edit().putInt(key, v).apply();
    }

    public float ratio(String key, float def) {
        return sp.getFloat(key, def);
    }

    public void setRatio(String key, float v) {
        sp.edit().putFloat(key, v).apply();
    }

    // ---- 标定点（Shizuku 通道用，按屏幕比例存，换分辨率不失真）----
    public boolean hasMarks() {
        return sp.getFloat("mark.free.x", -1f) > 0 && sp.getFloat("mark.reward.x", -1f) > 0
                && sp.getFloat("mark.claim.x", -1f) > 0;
    }

    public void setMark(String name, float xr, float yr) {
        sp.edit().putFloat("mark." + name + ".x", xr)
                .putFloat("mark." + name + ".y", yr).apply();
    }

    public float[] mark(String name, int w, int h) {
        float xr = sp.getFloat("mark." + name + ".x", -1f);
        float yr = sp.getFloat("mark." + name + ".y", -1f);
        if (xr < 0 || yr < 0) {
            return null;
        }
        return new float[]{xr * w, yr * h};
    }

    // ---- 入口导航的「领时长」按钮（金币任务页，自绘读不到，只能坐标）----
    // 真机 PHZ110 实测：1080x2376 下「领时长」≈ (927,1031)
    public static final float LEAD_X = 0.858f;
    public static final float LEAD_Y = 0.434f;

    public float[] leadPoint(int w, int h) {
        float xr = sp.getFloat("mark.lead.x", LEAD_X);
        float yr = sp.getFloat("mark.lead.y", LEAD_Y);
        return new float[]{xr * w, yr * h};
    }

    public void setLead(float xr, float yr) {
        sp.edit().putFloat("mark.lead.x", xr).putFloat("mark.lead.y", yr).apply();
    }

    public boolean hasLeadMark() {
        return sp.getFloat("mark.lead.x", -1f) > 0;
    }
}
