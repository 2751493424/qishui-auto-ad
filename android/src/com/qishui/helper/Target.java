package com.qishui.helper;

/** 命中的目标：名字 + 点击点（屏幕像素）+ 原始标签，日志里能看出是点了什么 */
public class Target {

    public final String name;
    public final int x;
    public final int y;
    public final String label;

    public Target(String name, int x, int y, String label) {
        this.name = name;
        this.x = x;
        this.y = y;
        this.label = label;
    }

    @Override
    public String toString() {
        return name + "「" + label + "」@(" + x + "," + y + ")";
    }
}
