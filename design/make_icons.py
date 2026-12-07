# -*- coding: utf-8 -*-
"""汽水助手统一图标生成：一张母版 → 电脑端 .ico + 手机端自适应图标

用法：py -3 design/make_icons.py
输入：design/icon/icon_source.png   （AI 生成的 1024 原图，右下角带水印、全幅纯色背景）
输出：
  design/icon/icon_master.png                      1024 干净母版（去水印，全幅，无圆角）
  design/icon/icon_foreground.png                  1024 透明前景（抠掉背景，供 Android 前景/单色层）
  design/icon/preview.png                           电脑各尺寸 + 手机各蒙版的效果预览
  qishui/ui/icon.png                                电脑端界面左上角的品牌标记（128px 方形）
  qishui/app.ico                                   电脑端多尺寸图标（16~256）
  android/res/mipmap-anydpi-v26/ic_launcher*.xml  手机端自适应图标
  android/res/mipmap-xxxhdpi/ic_launcher_foreground.png / drawable-xxxhdpi/..._monochrome.png
  android/res/values/colors.xml                    图标背景色

设计约定（改图时别破坏）：
- 原图必须是「全幅纯色背景 + 不带文字 + 不预烘焙圆角」：手机系统会自己套蒙版，
  预烘焙的圆角叠上去会变成双层圆角。
- Android 自适应图标画布 108dp，安全区是中央直径 66dp 的圆。前景整体缩到 0.9 倍后
  主体最远像素（距中心 346/512）落在安全区内，圆形/圆角方/超椭圆蒙版都切不到。
- 电脑端 .ico 由脚本套 ~24% 圆角 + 四周留 6% 透明边。
"""
import math
import os
import shutil

from PIL import Image, ImageChops, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ICON_DIR = os.path.join(HERE, "icon")
SRC = os.path.join(ICON_DIR, "icon_source.png")
MASTER = os.path.join(ICON_DIR, "icon_master.png")
FOREGROUND = os.path.join(ICON_DIR, "icon_foreground.png")
PREVIEW = os.path.join(ICON_DIR, "preview.png")
OUT_ICO = os.path.join(ROOT, "qishui", "app.ico")
ANDROID_RES = os.path.join(ROOT, "android", "res")

BG = (92, 237, 153)            # 背景色，取自原图空白处；同时写进 colors.xml
BG_HEX = "#%02X%02X%02X" % BG
WATERMARK_BOX = (890, 950, 1024, 1024)   # AI 生成水印所在区域（右下角）
SCALE_FOR_ANDROID = 0.9        # 前景整体缩放，使主体落在 66dp 安全区内
ANDROID_DP = 432               # 108dp @ xxxhdpi(4x)
ICO_SIZES = [16, 24, 32, 48, 64, 128, 256]

SS = 4  # 蒙版超采样倍数


# ---------- 基础工具 ----------

def dist_to_bg(im):
    """每个像素与背景色的最大通道差（0=就是背景）"""
    return ImageChops.difference(im, Image.new("RGB", im.size, BG)).convert("L")


def rounded_mask(size, radius_ratio=0.24, ss=SS, inset=0.0):
    """圆角方形蒙版；inset 为四周留白比例（相对 size）"""
    big = size * ss
    m = Image.new("L", (big, big), 0)
    pad = int(big * inset)
    ImageDraw.Draw(m).rounded_rectangle(
        [pad, pad, big - 1 - pad, big - 1 - pad], radius=int((big - 2 * pad) * radius_ratio), fill=255)
    return m.resize((size, size), Image.LANCZOS)


def circle_mask(size, visible=1.0, ss=SS):
    """圆形蒙版；visible<1 时在画布中央只露出该比例（模拟 108dp 画布里的 72dp 可视区）"""
    big = size * ss
    m = Image.new("L", (big, big), 0)
    r = big * visible / 2
    c = big / 2
    ImageDraw.Draw(m).ellipse([c - r, c - r, c + r, c + r], fill=255)
    return m.resize((size, size), Image.LANCZOS)


def squircle_mask(size, visible=1.0, n=4.5, ss=SS):
    """超椭圆（≈iOS/部分安卓桌面）蒙版"""
    big = size * ss
    m = Image.new("L", (big, big), 0)
    r = big * visible / 2
    pts = []
    for i in range(1440):
        t = 2 * math.pi * i / 1440
        ct, st = math.cos(t), math.sin(t)
        x = math.copysign(abs(ct) ** (2 / n), ct) * r
        y = math.copysign(abs(st) ** (2 / n), st) * r
        pts.append((big / 2 + x, big / 2 + y))
    ImageDraw.Draw(m).polygon(pts, fill=255)
    return m.resize((size, size), Image.LANCZOS)


def apply_mask(im, mask):
    out = im.convert("RGBA").copy()
    out.putalpha(ImageChops.multiply(out.getchannel("A"), mask))
    return out


def keyed_foreground(master):
    """按背景色抠图：透明度 = 离背景色的距离；半透明边缘做「去色溢」，避免绿边"""
    rgb = master.convert("RGB")
    w, h = rgb.size
    src = rgb.load()
    d = dist_to_bg(rgb).load()
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    dst = out.load()
    lo, hi = 10.0, 60.0
    br, bg_, bb = BG
    for y in range(h):
        for x in range(w):
            v = d[x, y]
            if v <= lo:
                continue
            a = 1.0 if v >= hi else (v - lo) / (hi - lo)
            r, g, b = src[x, y]
            if a < 1.0:
                r = min(255, max(0, round(br + (r - br) / a)))
                g = min(255, max(0, round(bg_ + (g - bg_) / a)))
                b = min(255, max(0, round(bb + (b - bb) / a)))
            dst[x, y] = (r, g, b, int(round(a * 255)))
    return out


# ---------- 步骤 ----------

def build_master():
    """去水印：用左侧相邻的同尺寸背景块水平镜像盖过去，接缝处完全连续"""
    im = Image.open(SRC).convert("RGB")
    if im.size != (1024, 1024):
        im = im.resize((1024, 1024), Image.LANCZOS)
    x0, y0, x1, y1 = WATERMARK_BOX
    w = x1 - x0
    tile = im.crop((x0 - w, y0, x0, y1)).transpose(Image.FLIP_LEFT_RIGHT)
    im.paste(tile, (x0, y0))
    im.save(MASTER)
    return im


def build_windows_ico(master):
    base = apply_mask(master.resize((256, 256), Image.LANCZOS), rounded_mask(256, inset=0.06))
    base.save(OUT_ICO, format="ICO", sizes=[(s, s) for s in ICO_SIZES])
    return base


def build_android(fg, master):
    # 前景：画布 432px（108dp），主体整体缩到 SCALE_FOR_ANDROID 倍后居中
    inner = int(round(ANDROID_DP * SCALE_FOR_ANDROID))
    layer = fg.resize((inner, inner), Image.LANCZOS)
    canvas = Image.new("RGBA", (ANDROID_DP, ANDROID_DP), (0, 0, 0, 0))
    off = (ANDROID_DP - inner) // 2
    canvas.paste(layer, (off, off), layer)
    os.makedirs(os.path.join(ANDROID_RES, "mipmap-xxxhdpi"), exist_ok=True)
    os.makedirs(os.path.join(ANDROID_RES, "drawable-xxxhdpi"), exist_ok=True)
    canvas.save(os.path.join(ANDROID_RES, "mipmap-xxxhdpi", "ic_launcher_foreground.png"))

    # 单色层：安卓「主题图标」用，只取轮廓，统一纯色
    mono = Image.new("RGBA", canvas.size, (255, 255, 255, 0))
    mono.putalpha(canvas.getchannel("A"))
    mono.save(os.path.join(ANDROID_RES, "drawable-xxxhdpi", "ic_launcher_monochrome.png"))

    # 自适应图标 XML（圆形版与常规版用同一套图层，系统按 roundIcon 属性选）
    xml = """<?xml version="1.0" encoding="utf-8"?>
<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
    <background android:drawable="@color/ic_launcher_background" />
    <foreground android:drawable="@mipmap/ic_launcher_foreground" />
    <monochrome android:drawable="@drawable/ic_launcher_monochrome" />
</adaptive-icon>
"""
    os.makedirs(os.path.join(ANDROID_RES, "mipmap-anydpi-v26"), exist_ok=True)
    for name in ("ic_launcher.xml", "ic_launcher_round.xml"):
        with open(os.path.join(ANDROID_RES, "mipmap-anydpi-v26", name), "w", encoding="utf-8", newline="\n") as f:
            f.write(xml)

    colors = """<?xml version="1.0" encoding="utf-8"?>
<resources>
    <!-- 启动图标背景色，与 design/make_icons.py 的 BG 保持一致 -->
    <color name="ic_launcher_background">%s</color>
</resources>
""" % BG_HEX
    with open(os.path.join(ANDROID_RES, "values", "colors.xml"), "w", encoding="utf-8", newline="\n") as f:
        f.write(colors)
    return canvas


def build_preview(ico_base, fg_canvas):
    """效果预览：电脑各尺寸（直接从落盘的 .ico 读回）+ 手机各系统蒙版 + 主题图标"""
    font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 16)
    title = ImageFont.truetype("C:/Windows/Fonts/msyhbd.ttc", 20)
    W, H = 860, 440
    sheet = Image.new("RGB", (W, H), (247, 248, 250))
    d = ImageDraw.Draw(sheet)
    ink, muted = (25, 25, 30), (110, 112, 118)

    def tile(im, x, y, lab):
        sheet.paste(im, (x, y), im)
        d.text((x + im.width / 2, y + im.height + 6), lab, fill=muted, font=font, anchor="mt")

    # 电脑端：从 .ico 里按尺寸取回，确认落盘的就是这个样子
    d.text((24, 16), "电脑端 .ico", fill=ink, font=title)
    ico = Image.open(OUT_ICO)
    x = 24
    for s in [128, 64, 48, 32, 24, 16]:
        im = ico.ico.getimage((s, s)).convert("RGBA")
        tile(im, x, 52 + 128 - s, str(s))
        x += s + 22
    d.rectangle((W - 110, 76, W - 24, 160), fill=(32, 34, 40))      # 任务栏深色底
    sheet.paste(ico.ico.getimage((32, 32)).convert("RGBA"), (W - 92, 102))

    # 手机端：108dp 画布只露出中央 72dp，再套系统蒙版
    d.text((24, 226), "手机端自适应图标（同一张前景，不同系统蒙版）", fill=ink, font=title)
    visible = fg_canvas.crop((72, 72, 360, 360)).resize((144, 144), Image.LANCZOS)   # 72dp @4x
    comp = Image.new("RGBA", (144, 144), BG + (255,))
    comp.alpha_composite(visible)
    x = 24
    for mask, lab in ((circle_mask(144), "圆形"),
                      (rounded_mask(144, 0.27), "圆角方形"),
                      (squircle_mask(144), "超椭圆")):
        tile(apply_mask(comp, mask), x, 260, lab)
        x += 166
    mono = visible.getchannel("A")
    x += 20
    for bgc, fgc, lab in (((225, 238, 232), (60, 73, 65), "主题图标 · 浅色壁纸"),
                          ((48, 52, 60), (214, 226, 219), "主题图标 · 深色壁纸")):
        fg = Image.new("RGBA", (144, 144), fgc + (0,))
        fg.putalpha(mono)
        t = Image.new("RGBA", (144, 144), bgc + (255,))
        t.alpha_composite(fg)
        tile(apply_mask(t, circle_mask(144)), x, 260, lab)
        x += 166
    sheet.save(PREVIEW)


def build_ui_icon(master):
    """电脑端界面左上角的品牌标记：整幅方形（圆角交给 CSS），换图就同步更新"""
    dst = os.path.join(ROOT, "qishui", "ui", "icon.png")
    master.resize((128, 128), Image.LANCZOS).save(dst, optimize=True)
    return dst


def main():
    os.makedirs(ICON_DIR, exist_ok=True)
    if not os.path.isfile(SRC):
        raise SystemExit("缺少 " + SRC)
    master = build_master()
    fg = keyed_foreground(master)
    fg.save(FOREGROUND)
    ico_base = build_windows_ico(master)
    canvas = build_android(fg, master)
    build_preview(ico_base, canvas)
    ui_icon = build_ui_icon(master)
    print("OK")
    print("  母版      ", MASTER)
    print("  电脑 .ico ", OUT_ICO, "(%d 字节)" % os.path.getsize(OUT_ICO))
    print("  手机 res  ", ANDROID_RES)
    print("  界面标记  ", ui_icon)
    print("  预览      ", PREVIEW)


if __name__ == "__main__":
    main()
