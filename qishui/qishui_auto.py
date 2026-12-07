# -*- coding: utf-8 -*-
"""
汽水音乐自动看广告（纯 UI 自动化）

通道：
  主通道 —— adb exec-out screencap + RapidOCR（视频广告是持续渲染的 SurfaceView，
            uiautomator 等不到 idle，实测必然失败，所以 OCR 才是主通道）
  可选   —— adb shell uiautomator dump（部分设备/静态页可用，启动时自动探测，
            连续失败会自动关闭）
  附加   —— 静音媒体流（只静音汽水音乐，不碰铃声/通知），退出恢复

声明：只点击界面上真实存在的按钮，不修改 App、不伪造广告观看进度、不加速播放。
      广告该播多久还是多久，本脚本只负责替你点“领取奖励 / 继续观看 / 跳过”。
"""
import json
import os
import random
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime

# Windows 控制台默认 GBK，强制 UTF-8 避免中文 print 报错
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# ================== 配置区 ==================
# 设备序列号：填 adb devices 第一列；留空则用 ANDROID_SERIAL 环境变量（多设备时必填）
SERIAL = "C6L7ZTZPCISSKF6H"
# 领奖目标（按优先级，先点靠前的）
# 实测（PHZ110 / 汽水音乐 2026-11 版）：领奖面板上的按钮是「再看1个 / 再看2个」，不是「领取奖励」
REWARD_TARGETS = ["再看1个", "再看2个", "再看1个提前领", "领取奖励", "继续观看"]
# 广告入口：播放页右下角「免费听 mm:ss」，点它才会开始看广告。
# 不加这个，脚本在播放主页上永远等不到领奖按钮（表现就是一直"等待中"）。
AD_STARTERS = ["免费听"]
STARTER_COOLDOWN = 90       # 两次点「免费听」的最小间隔（秒），避免疯狂开面板
APP_PACKAGE = "com.luna.music"   # 汽水音乐包名
IDLE_RECOVER_ROUNDS = int(os.environ.get("QS_IDLE_RECOVER", "40"))  # 连续这么多轮找不到按钮就重启 App（默认约 4 分钟）
# 这些目标必须「整段文字就是这几个字」，否则会把横幅「再看1个享全天免费听」也点掉
STRICT_TARGETS = {"再看1个", "再看2个"}
# 3 个字的目标一律不许模糊匹配（目标: 允许的最长识别结果），否则营销长句会被误判
SHORT_STRICT = {"免费听": 3, "再看1个": 3, "再看2个": 3}
# 关闭类目标：广告结束页右上角的「领取成功 ×」胶囊，点它才会关掉广告、弹出奖励弹窗
CLOSE_TARGETS = ["领取成功", "退出不看了"]
# 这类目标 OCR 框里可点的热区偏右（要打在「✕」上），所以点框右侧
RIGHT_EDGE_TARGETS = {"领取成功"}
# 「xx秒后 / xx s 后进入直播间 [取消]」：文字需同时含倒计时和「进入直播间」，
# 避免把普通横幅「点击进入直播间」也当成自动跳转

# 跳过目标（仅当广告本身允许跳过时才会出现）
SKIP_TARGETS = ["跳过广告", "跳过", "关闭广告"]
ENABLE_SKIP = True          # 提前点“跳过”有可能拿不到奖励，视情况关掉

USE_UIAUTOMATOR = False     # True / False / "auto"。默认关：它看不到弹窗等覆盖层，会抢占 OCR
OCR_SCORE = 0.5             # OCR 置信度下限
FUZZY = True                # 允许轻微识别误差
POLL_INTERVAL = 0.1         # 每轮间隔（截图+OCR 本身约 0.8~1.5s）
OCR_FALLBACK_INTERVAL = 2.5 # 保留：uiautomator 兜底时的最小间隔
CLICK_COOLDOWN = 0.4        # 点击后冷却；同坐标重复点击由 do_click 的 3s 去重兜底
MUTE_ON_START = True        # 广告期间静音：只把媒体流压到 0，铃声/通知/通话不受影响
DIM_ON_START = True         # 开跑时把屏幕亮度压到最低（几乎不发光，减少烧屏/损耗），退出恢复

# ------------------------- 省屏 / 静音 -------------------------
# 灭屏后 SurfaceFlinger 不再合成，screencap 只能拿到 AOD/黑屏，所以做不到"一直灭屏 + 识别"。
# duty 方案用"灭屏等待 + 到点唤醒瞟一眼"的占空比思路，但它有个硬前提：**手机没设指纹/密码锁**。
#   本机实测（PHZ110 / HyperOS）：唤醒后停在锁屏，上滑滑不进去（指纹锁），
#   而且 screen_off_timeout=30s 会让它自己再睡回去 → duty 在本机不可用。
# 所以默认走 dim。哪天换成无锁设备（或关了锁屏）再把 SCREEN_MODE 改成 duty / auto。
#   duty —— 灭屏等待 DUTY_WAIT_SEC 秒 → 唤醒 → 截一张图 → 有按钮就点 → 继续灭屏
#   dim  —— 不灭屏，只把亮度压到 1（默认，稳）
#   auto —— 先试 duty，跑不动（黑屏/锁屏/广告被系统暂停）自动退回 dim
SCREEN_MODE = "dim"
DUTY_WAIT_SEC = 20          # 每次灭屏等待多久再唤醒看一眼
DUTY_ENTER_IDLE = 2         # 连续几轮没东西可点就进入灭屏等待（别在还能点的时候灭屏）
DUTY_BLANK_LIMIT = 2        # 唤醒后连续几次截到黑屏/锁屏 → 判定灭屏不可用
DUTY_PAUSE_LIMIT = 2        # 连续几次唤醒倒计时不推进 → 判定广告被系统暂停
DUTY_MAX_SEC = 240          # 灭屏模式跑这么久一次都没点成功，也退回 dim
AUTO_PAUSE_MUSIC = True     # 打开汽水音乐后自动暂停播放，只看广告
MUSIC_CHECK_EVERY = 5       # 空闲时每 N 轮检查一次是否又在放歌

# ------------------------- 拟人化（降低风控特征） -------------------------
# 机器和人的差别不在"点没点对"，而在"每次都一样"：固定间隔、固定像素、连轴转。
# 下面三组参数就是把这种整齐感打散。
JITTER_ENABLED = True           # 节奏随机化：轮询间隔 / 点击冷却 / 轮休时长都抖一抖
JITTER_POLL = (0.08, 0.25)      # 每轮等待区间（原 0.1）
JITTER_CLICK = (0.35, 1.10)     # 点击后冷却区间（原 0.4）
JITTER_REST = (0.85, 1.15)      # 轮休时长抖动比例（30 分钟 → 25.5~34.5 分钟）
CLICK_POS_JITTER = 8            # 坐标微抖动 ±8px（限制在按钮范围内，不会点到外面）
HUMAN_MODE = True               # 真人痕迹：点击前犹豫一下 + 偶尔发呆
HUMAN_PRE_CLICK = (0.08, 0.35)  # 看到按钮到动手之间的延迟（秒）
HUMAN_DAYDREAM = (20, 90)       # 发呆时长范围（秒）
HUMAN_DAYDREAM_EVERY = (3, 6)   # 每领 3~6 条广告后发一次呆

OCR_MIN_WIDTH = 800        # OCR 缩放宽度的下限（太小会漏「取消」等小字）
OCR_WIDTH_RATIO = 0.75      # 按截图宽度比例取缩放宽度：1080→810、1440→1080、720→800

SAVE_CLICK_DEBUG = True     # 命中时保存标注截图
DUMP_PATH = "/sdcard/qishui_dump.xml"
UIA_TIMEOUT = 4             # uiautomator 单次超时；失败会浪费这么久，所以探测后就别频繁试
UIA_MAX_FAIL = 3            # 连续失败几次后自动关闭 uiautomator

# 各目标允许点击的区域（相对屏幕宽高 0~1）
TARGET_ROI = {
    "领取奖励": {"x": (0.20, 0.80), "y": (0.30, 0.78)},
    "继续观看": {"x": (0.20, 0.80), "y": (0.30, 0.78)},
    # 领奖面板三列按钮：+60 / +30 / 今日畅听，纵向约 0.73
    "再看1个": {"x": (0.15, 0.60), "y": (0.66, 0.79)},
    "再看2个": {"x": (0.60, 1.00), "y": (0.66, 0.79)},
    # 今日领满后出现的「明日畅听｜再看1个提前领」，在右列同一行
    "再看1个提前领": {"x": (0.58, 1.00), "y": (0.70, 0.78)},
    "去看视频": {"x": (0.15, 0.85), "y": (0.82, 0.92)},
    # 播放页右下角「免费听 mm:ss」入口
    "免费听": {"x": (0.62, 1.00), "y": (0.78, 0.90)},
    "领取成功": {"x": (0.55, 1.00), "y": (0.00, 0.20)},
    "退出不看了": {"x": (0.00, 1.00), "y": (0.80, 1.00)},
    "跳过广告": {"x": (0.55, 1.00), "y": (0.00, 0.20)},
    "跳过":     {"x": (0.55, 1.00), "y": (0.00, 0.20)},
    "关闭广告": {"x": (0.55, 1.00), "y": (0.00, 0.20)},
}
CENTER_TARGETS = {"领取奖励", "继续观看"}

# 语义分区：换机（比例不同/状态栏高度不同）时的宽容区。
# 命中逻辑 = 「精确 ROI」或「语义分区」，两者任一成立就算数。
# 分区比 ROI 粗，但目标文字本身还要过 accept_label（如「再看1个」必须整段就是这个词），
# 所以放宽的是位置容忍度，不是文字匹配。
ZONE_ROI = {
    # 领奖面板：屏幕中下部
    "再看1个": {"x": (0.08, 0.64), "y": (0.52, 0.90)},
    "再看2个": {"x": (0.36, 1.00), "y": (0.52, 0.90)},
    "再看1个提前领": {"x": (0.48, 1.00), "y": (0.52, 0.90)},
    "领取奖励": {"x": (0.08, 0.92), "y": (0.28, 0.88)},
    "继续观看": {"x": (0.08, 0.92), "y": (0.28, 0.88)},
    "去看视频": {"x": (0.08, 0.92), "y": (0.72, 0.96)},
    # 播放页右下角入口
    "免费听": {"x": (0.52, 1.00), "y": (0.68, 0.96)},
    # 广告结束页：顶部右侧那排胶囊
    "领取成功": {"x": (0.48, 1.00), "y": (0.00, 0.24)},
    "跳过广告": {"x": (0.48, 1.00), "y": (0.00, 0.24)},
    "跳过": {"x": (0.48, 1.00), "y": (0.00, 0.24)},
    "关闭广告": {"x": (0.48, 1.00), "y": (0.00, 0.24)},
    # 直播退出面板：底部
    "退出不看了": {"x": (0.00, 1.00), "y": (0.72, 1.00)},
}
# ===========================================

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
# 打包成 exe 后：__file__ 在临时解包目录里，真正的"程序目录"要用 exe 所在目录
APP_DIR = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else SCRIPT_DIR
BUNDLE_DIR = getattr(sys, "_MEIPASS", APP_DIR)   # PyInstaller 解包目录（未打包时等于程序目录）
DEBUG_DIR = os.path.join(APP_DIR, "debug_clicks")
CONFIG_PATH = os.path.join(APP_DIR, "config.json")   # 换机微调用，存在就覆盖同名配置
# 亮度备份文件：万一脚本被强杀没恢复，下次启动会自动还原
BRIGHT_BACKUP = os.path.join(APP_DIR, ".brightness_backup")
VOLUME_BACKUP = os.path.join(APP_DIR, ".volume_backup")
saved_brightness = None

# 轮休配置（GUI 可改）
ROTATE_ENABLED = False      # 跑 WORK_MIN 分钟休息 REST_MIN 分钟
WORK_MIN = 30
REST_MIN = 5
LAUNCH_ON_START = True      # 启动时如果汽水音乐不在前台，自动拉起来
FOREGROUND_GUARD = True     # 前台守卫：你切到别的 App 就暂停点击，不会误点

# 运行期状态（GUI 轮询这个字典刷界面）
STATS = {
    "phase": "空闲",        # 空闲 / 识别中 / 灭屏等待 / 休息中 / 已停止
    "started": 0.0,         # 本次开跑时间戳
    "work_started": 0.0,    # 当前工作段开始时间戳
    "ads": 0,               # 成功关掉的广告数（领取成功）
    "clicks": 0,            # 总点击次数
    "rests": 0,             # 已休息次数
    "last_hit": "",         # 最后一次命中的目标
    "device": "",           # 设备型号
}

import threading
STOP = threading.Event()
daydream_left = 0       # 发呆剩余秒数（GUI 显示用）

click_seq = 0
ocr_engine = None
last_ocr_ts = 0.0
screen_cache = None
muted = False
saved_volume = None
uia_ok = None
uia_fails = 0
last_click = {"target": None, "x": -1, "y": -1, "ts": 0.0}
last_starter_ts = 0.0


# ------------------------- 环境自检 / 配置 -------------------------
def _candidate_adb():
    """按优先级找 adb：环境变量 > 程序目录 > 解包目录 > 系统 PATH"""
    env = os.environ.get("QS_ADB")
    if env and os.path.exists(env):
        return env
    names = ("adb.exe", "adb") if os.name == "nt" else ("adb",)
    for root in (APP_DIR, BUNDLE_DIR):
        for sub in ("platform-tools", ""):
            for n in names:
                p = os.path.join(root, sub, n)
                if os.path.exists(p):
                    return p
    import shutil
    return shutil.which("adb")


def ensure_local_platform_tools():
    """单文件 exe 里 platform-tools 解在临时目录，每跑一次路径都变，adb 会反复重启服务。
    所以第一次运行时把它复制到 exe 旁边，之后固定用这份。"""
    dst = os.path.join(APP_DIR, "platform-tools")
    src = os.path.join(BUNDLE_DIR, "platform-tools")
    if os.path.isdir(dst) or os.path.abspath(src) == os.path.abspath(dst):
        return dst if os.path.isdir(dst) else None
    if not os.path.isdir(src):
        return None
    try:
        import shutil
        os.makedirs(dst, exist_ok=True)
        for n in ("adb.exe", "AdbWinApi.dll", "AdbWinUsbApi.dll", "libwinpthread-1.dll"):
            p = os.path.join(src, n)
            if os.path.exists(p):
                shutil.copy2(p, dst)
        return dst
    except Exception:
        return None


ADB = _candidate_adb()
if getattr(sys, "frozen", False):
    # 首次运行把 adb 挪到 exe 旁边（失败就算了，用解包目录也能跑）
    if ensure_local_platform_tools():
        ADB = _candidate_adb()


def adb_path():
    return ADB or "adb"


def register_path():
    """把自带 platform-tools 目录写进「当前用户」环境变量 PATH。
    只看注册表里的值判断是否已存在，避免每次启动都重复追加。"""
    if os.name != "nt":
        return False, "仅支持 Windows"
    d = os.path.join(APP_DIR, "platform-tools")
    if not os.path.isdir(d):
        d = os.path.join(BUNDLE_DIR, "platform-tools")
    if not os.path.isdir(d):
        return False, "没找到 platform-tools 目录"
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0,
                             winreg.KEY_READ | winreg.KEY_WRITE)
        try:
            old, typ = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            old, typ = "", winreg.REG_EXPAND_SZ
        parts = [p for p in (old or "").split(";") if p.strip()]
        if any(os.path.normcase(os.path.normpath(p.strip())) ==
               os.path.normcase(os.path.normpath(d)) for p in parts
               if "%" not in p):
            winreg.CloseKey(key)
            if d.lower() not in os.environ.get("PATH", "").lower():
                os.environ["PATH"] = os.environ.get("PATH", "") + ";" + d
            return True, "已在 PATH 中"
        new = ";".join(parts + [d])
        winreg.SetValueEx(key, "Path", 0, typ or winreg.REG_EXPAND_SZ, new)
        winreg.CloseKey(key)
        os.environ["PATH"] = os.environ.get("PATH", "") + ";" + d
        return True, f"已加入用户 PATH：{d}"
    except Exception as e:
        return False, f"写入失败：{e}"


def apply_config(**kw):
    """GUI 改配置走这里；只认已有的大写常量，避免手滑写错变量"""
    g = globals()
    for k, v in kw.items():
        if k in g and k.isupper():
            g[k] = v
    return True


# 允许被 config.json 覆盖的配置（换机微调时改文件，不用改代码重打包）
CONFIG_KEYS = [
    "SERIAL", "APP_PACKAGE", "REWARD_TARGETS", "AD_STARTERS", "CLOSE_TARGETS",
    "SKIP_TARGETS", "ENABLE_SKIP", "STRICT_TARGETS", "RIGHT_EDGE_TARGETS",
    "TARGET_ROI", "ZONE_ROI", "OCR_SCORE", "FUZZY", "OCR_MIN_WIDTH", "OCR_WIDTH_RATIO",
    "POLL_INTERVAL", "CLICK_COOLDOWN", "IDLE_RECOVER_ROUNDS", "STARTER_COOLDOWN",
    "SCREEN_MODE", "AUTO_PAUSE_MUSIC", "MUTE_ON_START", "DIM_ON_START",
    "JITTER_ENABLED", "CLICK_POS_JITTER", "HUMAN_MODE",
    "ROTATE_ENABLED", "WORK_MIN", "REST_MIN", "SAVE_CLICK_DEBUG",
]


def load_config(path=None):
    """读程序目录下的 config.json，覆盖同名大写配置。文件坏了只提示，不影响启动。"""
    p = path or CONFIG_PATH
    if not os.path.exists(p):
        return {}
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        print(f"⚠️  config.json 读取失败（已忽略）：{e}")
        return {}
    g = globals()
    applied = {}
    for k, v in data.items():
        if not (isinstance(k, str) and k.isupper() and k in g):
            continue
        if isinstance(g[k], tuple) and isinstance(v, list):
            v = tuple(v)
        elif isinstance(g[k], set) and isinstance(v, list):
            v = set(v)
        g[k] = v
        applied[k] = v
    if applied:
        print(f"· 已加载 config.json（{len(applied)} 项）：{p}")
    return applied


_config_loaded = False


def ensure_config():
    """只在第一次真正读盘：GUI 先读文件，用户再在界面上改，界面优先于文件"""
    global _config_loaded
    if _config_loaded:
        return {}
    _config_loaded = True
    return load_config()


def dump_config(path=None):
    """把当前配置导出成 config.json，改完放回程序目录即可生效"""
    p = path or CONFIG_PATH
    data = {}
    for k in CONFIG_KEYS:
        if k not in globals():
            continue
        v = globals()[k]
        if isinstance(v, set):
            v = sorted(v)
        elif isinstance(v, tuple):
            v = list(v)
        elif isinstance(v, dict):
            v = {kk: ({a: list(b) for a, b in vv.items()} if isinstance(vv, dict) else vv)
                 for kk, vv in v.items()}
        data[k] = v
    data["_说明"] = ("改完保存，重启程序生效。TARGET_ROI/ZONE_ROI 里 x/y 都是 0~1 的比例，"
                    "换机后如果校准显示「落空」，把对应目标的区间放宽即可。")
    try:
        with open(p, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return p, None
    except Exception as e:
        return None, str(e)



def reset_stats():
    STATS.update(phase="空闲", started=0.0, work_started=0.0,
                 ads=0, clicks=0, rests=0, last_hit="")


# ------------------------- 拟人化 -------------------------
def rnd(rng, default=None):
    """在区间里取随机值；rng 不是二元组时原样返回"""
    if isinstance(rng, (tuple, list)) and len(rng) == 2:
        return random.uniform(rng[0], rng[1])
    return rng if rng is not None else default


def poll_sleep():
    """每轮之间的等待：机器是固定 0.1s，人不是一个节奏"""
    time.sleep(rnd(JITTER_POLL) if JITTER_ENABLED else POLL_INTERVAL)


def cooldown_sleep():
    """点完按钮后的冷却，带抖动"""
    time.sleep(rnd(JITTER_CLICK) if JITTER_ENABLED else CLICK_COOLDOWN)


def jitter_point(x, y, box=None):
    """坐标微抖动：±几像素，并且夹在按钮框里，保证还在热区上"""
    if not JITTER_ENABLED or CLICK_POS_JITTER <= 0:
        return x, y
    nx = x + random.randint(-CLICK_POS_JITTER, CLICK_POS_JITTER)
    ny = y + random.randint(-CLICK_POS_JITTER, CLICK_POS_JITTER)
    if box:
        x1, y1, x2, y2 = box
        inset = 6
        if x2 - x1 > inset * 2:
            nx = min(max(nx, x1 + inset), x2 - inset)
        if y2 - y1 > inset * 2:
            ny = min(max(ny, y1 + inset), y2 - inset)
    return int(nx), int(ny)


def daydream(seconds):
    """发呆：像人一样把手机放下一会儿，完全不操作"""
    global daydream_left
    print(f"🫥 真人痕迹：发呆 {seconds} 秒（不做任何操作）")
    STATS["phase"] = "发呆中"
    t0 = time.time()
    while time.time() - t0 < seconds:
        if STOP.is_set():
            break
        left = int(seconds - (time.time() - t0))
        daydream_left = left
        time.sleep(0.5)
    STATS["phase"] = "运行中"



# ------------------------- adb 基础 -------------------------
def adb(args, binary=False, timeout=20):
    """执行 adb 命令，失败/超时返回 None"""
    cmd = [adb_path()]
    if SERIAL:
        cmd += ["-s", SERIAL]
    try:
        r = subprocess.run(cmd + args, capture_output=True, timeout=timeout,
                           creationflags=0x08000000 if os.name == "nt" else 0)
        if r.returncode != 0:
            return None
        return r.stdout if binary else r.stdout.decode("utf-8", "ignore")
    except Exception:
        return None


def screen_size():
    """返回逻辑分辨率 (宽, 高)。
    注意：wm size 可能同时有 Physical 和 Override，screencap / input tap 用的是
    Override（逻辑分辨率），所以取最后一个匹配值。"""
    global screen_cache
    if screen_cache:
        return screen_cache
    out = adb(["shell", "wm", "size"]) or ""
    ms = re.findall(r"(\d+)x(\d+)", out)
    screen_cache = (int(ms[-1][0]), int(ms[-1][1])) if ms else (1080, 2400)
    return screen_cache


def set_screen_size(w, h):
    global screen_cache
    if w and h:
        screen_cache = (int(w), int(h))


# ------------------------- 文字匹配 -------------------------
def normalize_text(s):
    if not s:
        return ""
    s = s.strip().replace(" ", "").replace("\u3000", "")
    s = re.sub(r"[×xX✕✖·•\|丨\[\]【】()（）\d:：，,。.]+$", "", s)
    s = re.sub(r"^[×xX✕✖·•\|丨]+", "", s)
    s = s.replace("领収", "领取").replace("领职", "领取").replace("领敢", "领取")
    s = s.replace("奨", "奖").replace("奬", "奖").replace("勵", "励")
    return s


def text_match(recognized, target):
    a = normalize_text(recognized)
    b = normalize_text(target)
    if not a:
        return False
    if a == b or b in a:
        return True
    # 识别结果比目标短时，只允许 3 字以上的子串（避免“广告”误配“关闭广告”）
    if len(a) >= 3 and a in b:
        return True
    if not FUZZY:
        return False
    hit = sum(1 for ch in b if ch in a)
    return hit >= max(2, len(b) - 1)


def accept_label(label, target):
    """某个 OCR 文字是否算命中目标：各目标有自己的额外约束，避免误点横幅。"""
    a = normalize_text(label)
    b = normalize_text(target)
    if target == "再看1个提前领":
        # 「再看1个提前领」这类只认带「再看」「提前」的短句
        return 2 <= len(a) <= 10 and "再看" in a and "提前" in a
    cap = SHORT_STRICT.get(target)
    if cap is not None:
        # 短词（3 个字）不能走模糊匹配：不然「恭喜获得第8天免费时长畅听」会被判成「免费听」
        return len(a) <= cap + 3 and (a == b or b in a)
    if target in STRICT_TARGETS and len(a) > 6:
        return False
    return text_match(label, target)


def _in_box(cx, cy, sw, sh, box):
    (x0, x1), (y0, y1) = box["x"], box["y"]
    return x0 * sw <= cx <= x1 * sw and y0 * sh <= cy <= y1 * sh


def in_roi(cx, cy, sw, sh, target):
    """精确区间命中就点；没命中再看语义分区（给换机/异形屏留余量）。
    两个都没配置的目标不拦。"""
    roi = TARGET_ROI.get(target)
    if roi and _in_box(cx, cy, sw, sh, roi):
        return True
    zone = ZONE_ROI.get(target)
    if zone and _in_box(cx, cy, sw, sh, zone):
        return True
    return not roi and not zone


def roi_verdict(cx, cy, sw, sh, target):
    """校准用：这个点到底落在精确区间、语义分区，还是都不在"""
    roi = TARGET_ROI.get(target)
    zone = ZONE_ROI.get(target)
    if roi and _in_box(cx, cy, sw, sh, roi):
        return "精确"
    if zone and _in_box(cx, cy, sw, sh, zone):
        return "分区"
    return "落空" if (roi or zone) else "无限制"


# ------------------------- 通道一：OCR（主） -------------------------
def ocr_available():
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
        from rapidocr_onnxruntime import RapidOCR  # noqa: F401
        return True
    except Exception:
        return False


def get_ocr():
    global ocr_engine
    if ocr_engine is None:
        from rapidocr_onnxruntime import RapidOCR
        ocr_engine = RapidOCR()
    return ocr_engine


def screenshot():
    import cv2
    import numpy as np
    data = adb(["exec-out", "screencap", "-p"], binary=True, timeout=10)
    if not data:
        return None
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is not None:
        h, w = img.shape[:2]
        set_screen_size(w, h)  # 以真实截图为准，避免 wm size 分辨率不一致
    return img


def ocr_nodes(screen):
    """返回 [(label, cx, cy), ...]，坐标为原图像素"""
    import cv2
    import numpy as np
    h, w = screen.shape[:2]
    scale = 1.0
    img = screen
    # 自适应：宽屏（1440/1080）按比例放大，小屏不低于下限，别让「取消」这类小字糊掉
    target_w = max(OCR_MIN_WIDTH, int(w * OCR_WIDTH_RATIO))
    if w > target_w:
        scale = target_w / float(w)
        img = cv2.resize(screen, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    result, _ = get_ocr()(img, use_cls=False)
    if not result:
        return []
    inv = 1.0 / scale
    items = []
    for row in result:
        if not row or len(row) < 3:
            continue
        box, text, score = row[0], row[1], float(row[2])
        if score < OCR_SCORE:
            continue
        pts = np.array(box, dtype=np.float32)
        cx = float(pts[:, 0].mean()) * inv
        cy = float(pts[:, 1].mean()) * inv
        x1 = int(round(float(pts[:, 0].min()) * inv))
        x2 = int(round(float(pts[:, 0].max()) * inv))
        y1 = int(round(float(pts[:, 1].min()) * inv))
        y2 = int(round(float(pts[:, 1].max()) * inv))
        items.append((str(text), int(round(cx)), int(round(cy)), x1, y1, x2, y2))
    return items


# ------------------------- 通道二：uiautomator（可选） -------------------------
def dump_nodes(timeout=20):
    """返回 [(label, cx, cy), ...]；失败返回 None"""
    adb(["shell", "rm", "-f", DUMP_PATH], timeout=timeout)
    adb(["shell", "uiautomator", "dump", "--compressed", DUMP_PATH], timeout=timeout)
    xml = adb(["shell", "cat", DUMP_PATH], timeout=timeout)
    if not xml or "<hierarchy" not in xml:
        return None
    xml = xml[xml.find("<hierarchy"):]
    end = xml.rfind(">")
    if end > 0:
        xml = xml[: end + 1]
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None

    nodes = []
    for n in root.iter("node"):
        label = (n.get("text") or "").strip() or (n.get("content-desc") or "").strip()
        if not label:
            continue
        m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", n.get("bounds") or "")
        if not m:
            continue
        x1, y1, x2, y2 = map(int, m.groups())
        nodes.append((label, (x1 + x2) // 2, (y1 + y2) // 2, x1, y1, x2, y2))
    return nodes


def uia_available():
    """启动探测一次；失败则本次会话关闭。"""
    global uia_ok
    if uia_ok is not None:
        return uia_ok
    if USE_UIAUTOMATOR is False:
        uia_ok = False
    elif USE_UIAUTOMATOR is True:
        uia_ok = True
    else:
        print("· 探测 uiautomator …")
        t = time.time()
        uia_ok = dump_nodes(timeout=UIA_TIMEOUT) is not None
        print(f"  {'✅ 可用' if uia_ok else '❌ 不可用（等不到 idle），改用 OCR'}"
              f"（{time.time() - t:.1f}s）")
    return uia_ok


# ------------------------- 点击 -------------------------
def imwrite_u(path, img):
    """cv2.imwrite 遇到含中文的绝对路径会静默返回 False（文件根本没生成）。
    先用 imencode 编成内存数据，再用 numpy.tofile 落盘，绕开编码问题。"""
    import cv2
    ext = os.path.splitext(path)[1] or ".png"
    try:
        ok, buf = cv2.imencode(ext, img)
        if not ok:
            return False
        buf.tofile(path)
        return os.path.exists(path)
    except Exception:
        return False


def save_debug(screen, x, y, target, label):
    if not SAVE_CLICK_DEBUG or screen is None:
        return
    try:
        import cv2
        os.makedirs(DEBUG_DIR, exist_ok=True)
        vis = screen.copy()
        cv2.drawMarker(vis, (x, y), (0, 0, 255), cv2.MARKER_CROSS, 60, 3)
        cv2.circle(vis, (x, y), 28, (0, 0, 255), 3)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe = re.sub(r"[^\w\u4e00-\u9fff]+", "_", target)
        imwrite_u(os.path.join(DEBUG_DIR, f"{ts}_{click_seq:04d}_{safe}_{x}_{y}.png"), vis)
    except Exception:
        pass


def do_click(x, y, target, label, source, screen=None, box=None):
    """点击并抑制 8 秒内同一坐标的重复点击。
    真正落点的坐标会在按钮框内做 ±CLICK_POS_JITTER 的微抖动，
    动了手之前还会像人一样犹豫 HUMAN_PRE_CLICK 秒。"""
    global click_seq
    now = time.time()
    if (target == last_click["target"]
            and abs(x - last_click["x"]) < 20
            and abs(y - last_click["y"]) < 20
            and now - last_click["ts"] < 8.0):
        return False

    # 前台守卫：你切到别的 App 时，绝对不点（否则会点在别人的界面上）
    if FOREGROUND_GUARD and not in_foreground():
        if STATS["phase"] != "已暂停（不在前台）":
            print("⏸ 前台不是汽水音乐，本次点击已取消（避免点到别的 App）")
        STATS["phase"] = "已暂停（不在前台）"
        return False

    jx, jy = jitter_point(x, y, box)
    if HUMAN_MODE:
        d = rnd(HUMAN_PRE_CLICK)
        if d > 0:
            time.sleep(d)

    click_seq += 1
    last_click.update(target=target, x=x, y=y, ts=now)
    STATS["clicks"] += 1
    STATS["last_hit"] = target
    print(f"  >>> 点击 #{click_seq} [{datetime.now():%H:%M:%S}] "
          f"{target} <- 「{label}」 @({jx},{jy}) via {source}")
    adb(["shell", "input", "tap", str(jx), str(jy)])
    save_debug(screen, jx, jy, target, label)
    return True


# 「xx秒后 / xx s 后进入直播间 [取消]」：数字 + 秒/s/S + 后，且同段含「进入直播间」
LIVE_ENTER_RE = re.compile(r"\d+\s*[秒sSｓＳ]\s*后")


def try_cancel_live_enter(nodes, source):
    """检测到「4s后进入直播间」这类倒计时时，点「取消」拦下来，避免被自动带进直播间。"""
    if not nodes:
        return False

    def is_countdown(lbl):
        return bool(LIVE_ENTER_RE.search(lbl)) and ("进入直播间" in lbl)

    if not any(is_countdown(n[0]) for n in nodes):
        return False

    # 优先找独立的「取消」节点
    for n in nodes:
        if normalize_text(n[0]) == "取消":
            print(f"  >>> 拦截「进入直播间」，点取消 <- 「{n[0]}」 @({n[1]},{n[2]})")
            do_click(n[1], n[2], "取消", n[0], source)
            return True

    # 兜底：OCR 把「倒计时 + 取消」并成一段时，点该段右侧（取消在右边）
    for n in nodes:
        lbl = normalize_text(n[0])
        if "取消" in lbl and len(lbl) <= 12:
            x1, x2 = n[3], n[5]
            tx = int(x2 - (x2 - x1) * 0.12)
            print(f"  >>> 拦截「进入直播间」，点取消(合并段右侧) <- 「{n[0]}」 @({tx},{n[2]})")
            do_click(tx, n[2], "取消", n[0], source)
            return True

    return False


def match_and_click(nodes, source, screen=None):
    """在节点里找目标并点击。命中返回目标字符串，否则 None"""
    if not nodes:
        return None
    # 「xx秒后进入直播间 [取消]」优先拦下，别被带进直播间
    if try_cancel_live_enter(nodes, source):
        return "取消"
    sw, sh = screen_size()
    # 领奖优先，其次“领取成功 / 退出不看了”（关广告），再点「免费听」起新广告，最后才跳过
    targets = (REWARD_TARGETS + CLOSE_TARGETS + AD_STARTERS
               + (SKIP_TARGETS if ENABLE_SKIP else []))

    global last_starter_ts
    for target in targets:
        cands = []
        for node in nodes:
            label, cx, cy = node[0], node[1], node[2]
            if not accept_label(label, target):
                continue
            if not in_roi(cx, cy, sw, sh, target):
                continue
            cands.append(node)
        if not cands:
            continue

        if target in CENTER_TARGETS:
            midx, midy = sw * 0.5, sh * 0.5
            cands.sort(key=lambda c: (c[1] - midx) ** 2 + (c[2] - midy) ** 2)
        else:
            cands.sort(key=lambda c: (-c[1], c[2]))  # 偏右上

        node = cands[0]
        label, cx, cy = node[0], node[1], node[2]
        # 「免费听」是广告入口，点太勤会反复弹面板，加个冷却
        if target in AD_STARTERS:
            if time.time() - last_starter_ts < STARTER_COOLDOWN:
                continue
            last_starter_ts = time.time()
        # 「领取成功 ✕」热区在胶囊右侧的 ✕ 上，点 OCR 框中心会点空
        if target in RIGHT_EDGE_TARGETS and len(node) >= 7:
            x1, x2 = node[3], node[5]
            cx = int(x2 - (x2 - x1) * 0.10)
            cy = int((node[4] + node[6]) / 2)
        # 「领取成功 ×」是同一个胶囊按钮，整个都能点，直接点中心最稳
        do_click(cx, cy, target, label, source, screen,
                 box=(node[3], node[4], node[5], node[6]))
        return target

    return None


# ------------------------- 静音（只静音媒体流 = 只静音汽水音乐） -------------------------
# Android 把声音分"流"：媒体(STREAM_MUSIC) / 铃声 / 通知 / 通话 / 闹钟。
# 汽水音乐（包括它放的广告）只走媒体流，而且脚本启动时已经把歌暂停了，
# 所以跑广告期间媒体流上只有它在响 —— 把媒体流压到 0 就等于"只静音这个软件"，
# 铃声、微信通知、来电、闹钟一根毫毛都不会动。
# 实现上不用 keyevent 164（它是"切换"，盲切有风险），改成：读当前值 → 按一次 VOL_DOWN
# 量出步长 → 批量按到 0 → 读回校验；恢复时同理反向。
def get_music_volume():
    """返回媒体音量索引；失败 None"""
    out = adb(["shell", "cmd", "media_session", "volume", "--stream", "3", "--get"]) or ""
    m = re.search(r"volume is (\d+)", out)
    return int(m.group(1)) if m else None


def press_volume(down=True, times=1):
    """按音量键。input keyevent 支持一次给多个键码，比循环 adb 快得多"""
    codes = ["25" if down else "24"] * max(1, min(32, int(times)))
    adb(["shell", "input", "keyevent"] + codes)


def _vol_settle(sec=0.18):
    time.sleep(sec)


def _restore_volume_to(target):
    """把媒体音量调到目标值：先量一步的步长，再批量按，最后微调"""
    cur = get_music_volume()
    if cur is None or cur == target:
        return cur
    down = cur > target
    press_volume(down=down, times=1)
    _vol_settle()
    v1 = get_music_volume()
    if v1 is None or v1 == cur:
        return cur
    step = abs(cur - v1) or 1
    n = int(round(abs(v1 - target) / float(step)))
    if n > 0:
        press_volume(down=down, times=n)
        _vol_settle()
    for _ in range(4):            # 步长不是整除时补几下
        cur = get_music_volume()
        if cur is None or cur == target:
            break
        press_volume(down=cur > target, times=1)
        _vol_settle()
    return get_music_volume()


def mute_media():
    """静音媒体流（= 只静音汽水音乐的声音），退出时恢复"""
    global saved_volume
    if not MUTE_ON_START:
        return False

    # 上次被强杀没恢复的话，先把音量还原再重新静音
    if os.path.exists(VOLUME_BACKUP):
        try:
            with open(VOLUME_BACKUP, "r") as f:
                old = int(f.read().strip())
            _restore_volume_to(old)
            os.remove(VOLUME_BACKUP)
            print(f"🔊 上次退出时没恢复音量，已还原为 {old}")
        except Exception:
            pass

    v = get_music_volume()
    if v is None:
        print("⚠️  读不到媒体音量，跳过静音（不影响点击）")
        return False
    if v == 0:
        print("🔇 媒体音量已经是 0，跳过")
        return True

    base = v
    press_volume(down=True, times=1)
    _vol_settle()
    v1 = get_music_volume()
    if v1 is None or v1 >= base:
        # 这台机器上音量键没落在媒体流（可能落在铃声上），立刻放弃，绝不去动铃声
        print("⚠️  音量键没作用在媒体流上，放弃静音（不会去动铃声/通知）")
        return False

    step = max(1, base - v1)
    need = -(-v1 // step)          # 向上取整
    if need > 0:
        press_volume(down=True, times=need)
        _vol_settle()
    cur = get_music_volume()
    for _ in range(4):
        if cur == 0:
            break
        press_volume(down=True, times=1)
        _vol_settle()
        cur = get_music_volume()

    if cur != 0:
        print(f"⚠️  静音没到位（当前 {cur}），继续运行")
        return False

    saved_volume = base
    try:
        with open(VOLUME_BACKUP, "w") as f:
            f.write(str(base))
    except Exception:
        pass
    print(f"🔇 广告声音已静音：媒体流 {base} → 0（铃声/通知/通话不受影响，退出恢复）")
    return True


def unmute_media():
    """把媒体音量恢复成开跑前的值；用户自己调过就不抢"""
    global saved_volume
    if saved_volume is None:
        return
    cur = get_music_volume()
    if cur is not None and cur != 0:
        saved_volume = None
        try:
            os.remove(VOLUME_BACKUP)
        except Exception:
            pass
        return
    _restore_volume_to(saved_volume)
    print(f"🔊 已恢复媒体音量到 {saved_volume}")
    saved_volume = None
    try:
        os.remove(VOLUME_BACKUP)
    except Exception:
        pass


# ------------------------- 自动调暗 -------------------------
def get_screen_brightness():
    """当前亮度值；失败 None"""
    out = adb(["shell", "settings", "get", "system", "screen_brightness"]) or ""
    m = re.search(r"(\d+)", out)
    return int(m.group(1)) if m else None


def dim_screen():
    """把亮度压到 1：画面照常渲染、截图和 OCR 不受影响，但屏幕几乎不发光，减少损耗。"""
    global saved_brightness
    if not DIM_ON_START:
        return
    # 上一次被强杀没恢复的话，先还原
    if os.path.exists(BRIGHT_BACKUP):
        try:
            with open(BRIGHT_BACKUP, "r") as f:
                old = int(f.read().strip())
            adb(["shell", "settings", "put", "system", "screen_brightness", str(old)])
            print(f"🔅 上次退出时没恢复亮度，已还原为 {old}")
        except Exception:
            pass
        try:
            os.remove(BRIGHT_BACKUP)
        except Exception:
            pass

    v = get_screen_brightness()
    if v is None:
        print("⚠️  读不到亮度，跳过自动调暗（不影响点击）")
        return
    if v <= 10:
        print("🔅 亮度已经很低，跳过调暗")
        return
    saved_brightness = v
    try:
        with open(BRIGHT_BACKUP, "w") as f:
            f.write(str(v))
    except Exception:
        pass
    adb(["shell", "settings", "put", "system", "screen_brightness_mode", "0"])
    adb(["shell", "settings", "put", "system", "screen_brightness", "1"])
    print(f"🔅 亮度已压到最低（原 {v}，退出自动恢复）")


def undim_screen():
    """恢复原来亮度"""
    if not saved_brightness:
        return
    adb(["shell", "settings", "put", "system", "screen_brightness", str(saved_brightness)])
    adb(["shell", "settings", "put", "system", "screen_brightness_mode", "1"])
    try:
        os.remove(BRIGHT_BACKUP)
    except Exception:
        pass
    print(f"🔆 已恢复亮度到 {saved_brightness}")


# ------------------------- 省屏（灭屏等待 + 定时唤醒） -------------------------
AD_COUNTDOWN_RE = re.compile(r"(\d+)\s*[秒sSｓＳ]\s*后")


def ad_countdown_seconds(nodes):
    """广告页顶部的「15秒后可领取奖励」→ 15；没有倒计时返回 None。
    灭屏后倒计时不推进，就说明系统把视频暂停了，灭屏方案没意义。"""
    best = None
    for n in nodes or []:
        m = AD_COUNTDOWN_RE.search(n[0])
        if m:
            v = int(m.group(1))
            if best is None or v > best:
                best = v
    return best


def read_stayon():
    """读 STAY_ON_WHILE_PLUGGED_IN 原值（是否强制亮屏）"""
    out = adb(["shell", "dumpsys", "power"], timeout=15) or ""
    m = re.search(r"mStayOnWhilePluggedInSetting=(\d+)", out)
    return bool(int(m.group(1))) if m else None


stayon_backup = None


def set_stayon(on):
    adb(["shell", "svc", "power", "stayon", "true" if on else "false"], timeout=10)


def is_locked():
    out = adb(["shell", "dumpsys", "window"], timeout=10) or ""
    return "mDreamingLockscreen=true" in out


def is_blank(screen):
    """整屏接近纯黑：灭屏没真正唤醒、或者只截到 AOD"""
    try:
        return float(screen.mean()) < 6.0
    except Exception:
        return False


def screen_off():
    adb(["shell", "input", "keyevent", "26"], timeout=10)


def wake_and_unlock():
    """唤醒 + 上滑解锁。本机没设密码锁，滑一下就回到汽水音乐前台。"""
    adb(["shell", "input", "keyevent", "224"], timeout=10)  # WAKEUP
    time.sleep(0.4)
    if is_locked():
        sw, sh = screen_size()
        adb(["shell", "input", "swipe",
             str(int(sw * 0.5)), str(int(sh * 0.88)),
             str(int(sw * 0.5)), str(int(sh * 0.30)), "200"], timeout=10)
        time.sleep(0.6)


def nap():
    """灭屏等一会儿，再唤醒解锁；返回后主循环照常截图"""
    screen_off()
    time.sleep(DUTY_WAIT_SEC)
    wake_and_unlock()


def duty_should_abort(screen, nodes, st):
    """灭屏方案是否已判定不可用：黑屏 / 广告被暂停 / 太久没点成功"""
    if screen is None or is_blank(screen) or not nodes:
        st["blank"] += 1
        if st["blank"] >= DUTY_BLANK_LIMIT:
            print("⚠️  灭屏期间截到黑屏/锁屏，识别不到界面 → 退回「常亮 + 最低亮度」")
            return True
        return False
    st["blank"] = 0

    cd = ad_countdown_seconds(nodes)
    if cd is not None:
        last = st["last_cd"]
        if last is not None and cd >= last:
            st["pause"] += 1
            if st["pause"] >= DUTY_PAUSE_LIMIT:
                print("⚠️  灭屏后倒计时不再推进（视频被系统暂停）→ 退回「常亮 + 最低亮度」")
                return True
        else:
            st["pause"] = 0
        st["last_cd"] = cd

    if time.time() - st["ts"] > DUTY_MAX_SEC:
        print(f"⚠️  灭屏模式跑了 {DUTY_MAX_SEC}s 仍没有任何有效点击 → 退回「常亮 + 最低亮度」")
        return True
    return False


# ------------------------- 暂停音乐（只看广告） -------------------------
def music_playing():
    """汽水音乐的 MediaSession 是否在播放（state=PLAYING(3)）"""
    out = adb(["shell", "dumpsys", "media_session"], timeout=15) or ""
    for blk in re.split(r"(?=package=)", out):
        if f"package={APP_PACKAGE}" not in blk:
            continue
        m = re.search(r"state=PlaybackState \{state=(\w+)\((\d+)\)", blk)
        if m and m.group(2) == "3":
            return True
    return False


def pause_music(nodes=None):
    """暂停播放。只在没看到广告倒计时时动手，避免把广告视频一起暂停。"""
    if not AUTO_PAUSE_MUSIC:
        return False
    if nodes and ad_countdown_seconds(nodes) is not None:
        return False
    if not music_playing():
        return False
    adb(["shell", "cmd", "media_session", "dispatch", "pause"], timeout=10)
    print("⏸  已暂停汽水音乐播放（只看广告）")
    return True


# ------------------------- 设备 / 启动 App -------------------------
def list_devices():
    """返回 [(serial, state), ...]；不走 adb() 以免带上 SERIAL 过滤"""
    try:
        r = subprocess.run([adb_path(), "devices"], capture_output=True, timeout=20,
                           creationflags=0x08000000 if os.name == "nt" else 0)
        out = r.stdout.decode("utf-8", "ignore")
    except Exception:
        return []
    devs = []
    for line in out.splitlines()[1:]:
        line = line.strip()
        if "\t" not in line:
            continue
        serial, state = line.split("\t", 1)
        if state.strip() in ("device", "unauthorized", "offline"):
            devs.append((serial.strip(), state.strip()))
    return devs


def device_model(serial=None):
    s = serial or SERIAL
    if not s:
        return ""
    try:
        r = subprocess.run([adb_path(), "-s", s, "shell", "getprop", "ro.product.model"],
                           capture_output=True, timeout=15,
                           creationflags=0x08000000 if os.name == "nt" else 0)
        return r.stdout.decode("utf-8", "ignore").strip()
    except Exception:
        return ""


def current_package():
    """当前前台是哪个包。
    返回包名；"" = 明确不是普通 App（锁屏/息屏/通知栏）；None = 分辨不出来"""
    out = adb(["shell", "dumpsys", "window"], timeout=8) or ""
    m = re.search(r"mCurrentFocus=(.*)", out)
    if not m:
        return None
    line = m.group(1).strip()
    if "NotificationShade" in line or "Keyguard" in line:
        return ""
    mm = re.search(r"([\w.]+)/", line)
    return mm.group(1) if mm else None


def in_foreground():
    """汽水音乐是否在前台。拿不到信息时按"在"处理，宁可不点也别整体停摆"""
    pkg = current_package()
    if pkg is None:
        return True
    return pkg == APP_PACKAGE


def ensure_app_foreground():
    """汽水音乐不在前台就拉起来（只点脚本自己的 App，不碰别的东西）"""
    if not LAUNCH_ON_START:
        return False
    out = adb(["shell", "dumpsys", "window"], timeout=10) or ""
    m = re.search(r"mCurrentFocus=.*", out)
    if m and APP_PACKAGE in m.group(0):
        return False
    print("· 汽水音乐不在前台，正在拉起…")
    adb(["shell", "monkey", "-p", APP_PACKAGE,
         "-c", "android.intent.category.LAUNCHER", "1"], timeout=15)
    time.sleep(3)
    return True


# ------------------------- 轮休（跑 N 分钟休 M 分钟） -------------------------
def rest_phase():
    """休息期间恢复亮度、不点击，降低"长时间持续点击"的行为特征"""
    STATS["phase"] = "休息中"
    STATS["rests"] += 1
    secs = int(REST_MIN * 60)
    if JITTER_ENABLED:
        secs = int(secs * rnd(JITTER_REST))
    print(f"😴 已连续跑 {WORK_MIN} 分钟，休息 {secs // 60} 分 {secs % 60} 秒"
          f"（恢复亮度、暂停点击）")
    undim_screen()
    t0 = time.time()
    while time.time() - t0 < secs:
        if STOP.is_set():
            return False
        left = int(secs - (time.time() - t0))
        if left % 60 == 0:
            print(f"   休息中… 还剩 {left // 60} 分钟")
            time.sleep(1)
        else:
            time.sleep(0.5)
    print("▶ 休息结束，继续")
    dim_screen()
    STATS["phase"] = "运行中"
    return True


# ------------------------- 校准（换机体检） -------------------------
def active_targets():
    """当前真正会去点的目标（按优先级去重），校准只看这些"""
    seq = list(REWARD_TARGETS) + list(CLOSE_TARGETS) + list(AD_STARTERS)
    if ENABLE_SKIP:
        seq += list(SKIP_TARGETS)
    seen, out = set(), []
    for t in seq:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def calibrate():
    """拿当前屏幕做一次完整体检：识别到哪些字、每个目标的落点在哪、落在精确区间还是语义分区。
    返回 (文字行列表, 标注图路径)。换手机后先点这个，比看日志猜快得多。"""
    import cv2
    lines = []
    devs = list_devices()
    sw, sh = screen_size()
    lines.append(f"设备：{device_model() or (devs[0][0] if devs else '未连接')}")
    lines.append(f"分辨率：{sw}x{sh}")
    lines.append(f"OCR 缩放宽度：{max(OCR_MIN_WIDTH, int(sw * OCR_WIDTH_RATIO))}"
                 f"（原图宽 {sw}）")

    img = screenshot()
    if img is None:
        lines.append("❌ 截图失败：手机可能锁屏或断线")
        return lines, None
    h, w = img.shape[:2]
    lines.append(f"截图：{w}x{h}")
    nodes = ocr_nodes(img)
    lines.append(f"识别到 {len(nodes)} 条文字")
    if nodes:
        lines.append("  " + " / ".join(n[0] for n in nodes[:14]))

    vis = img.copy()
    found_any = False
    missed = []
    for target in active_targets():
        cands = [n for n in nodes if accept_label(n[0], target)]
        if not cands:
            continue
        found_any = True
        cands.sort(key=lambda c: (-c[1], c[2]))
        n = cands[0]
        x, y = n[1], n[2]
        if target in RIGHT_EDGE_TARGETS and len(n) >= 7:
            x = int(n[5] - (n[5] - n[3]) * 0.10)
            y = int((n[4] + n[6]) / 2)
        verdict = roi_verdict(x, y, sw, sh, target)
        ok = verdict != "落空"
        color = (0, 180, 0) if ok else (0, 0, 255)

        # 画精确区间（绿细线）和语义分区（橙细线），一眼看出松紧
        for box, col, tag in ((TARGET_ROI.get(target), (0, 180, 0), "roi"),
                              (ZONE_ROI.get(target), (200, 140, 0), "zone")):
            if not box:
                continue
            cv2.rectangle(vis, (int(box["x"][0] * w), int(box["y"][0] * h)),
                          (int(box["x"][1] * w), int(box["y"][1] * h)), col, 2)
        cv2.drawMarker(vis, (int(x), int(y)), color, cv2.MARKER_CROSS, 44, 4)
        cv2.putText(vis, f"{target} [{verdict}]", (int(n[3]), max(30, int(n[4]) - 12)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.75, color, 2)
        lines.append(f"  {target}: 「{n[0]}」→ 点 ({x},{y}) {verdict}")
        if not ok:
            missed.append(target)

    if not found_any:
        lines.append("  当前屏幕没有可点目标（正常：可能停在播放页，或广告正在播）")
    if missed:
        lines.append(f"⚠️ 落在区间外：{'、'.join(missed)}")
        lines.append("   换机后遇到这种，把 config.json 里对应目标的 x/y 放宽即可")

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out = os.path.join(DEBUG_DIR, f"calibrate_{ts}.png")
    try:
        os.makedirs(DEBUG_DIR, exist_ok=True)
        if imwrite_u(out, vis):
            lines.append(f"标注图：{out}")
        else:
            out = None
            lines.append("标注图保存失败（不影响校准结论）")
    except Exception as e:
        out = None
        lines.append(f"标注图保存失败：{e}")
    return lines, out


# ------------------------- 主循环 -------------------------
def keep_screen_on(force_on=True):
    """防止跑到一半手机自己息屏：息屏后 screencap 全黑，OCR 什么也识别不到。
    灭屏等待模式下必须把 stayon 关掉，否则 keyevent 26 会被系统顶回来。"""
    global stayon_backup
    stayon_backup = read_stayon()
    set_stayon(bool(force_on))
    power = adb(["shell", "dumpsys", "power"], timeout=15) or ""
    if "mWakefulness=Dozing" in power or "mWakefulness=Asleep" in power:
        wake_and_unlock()
        print("· 屏幕原本是熄的，已唤醒")


def main():
    global last_ocr_ts, uia_fails

    ensure_config()
    reset_stats()
    STATS["started"] = time.time()
    STATS["work_started"] = STATS["started"]
    STATS["phase"] = "启动中"
    STOP.clear()

    use_ocr = ocr_available()
    use_uia = uia_available()
    sw, sh = screen_size()

    duty = SCREEN_MODE in ("duty", "auto")
    screen_desc = (f"灭屏等待（灭 {DUTY_WAIT_SEC}s → 亮 1~2s 看一眼）" if duty
                   else "常亮 + 最低亮度")

    print("🚀 汽水音乐自动看广告 启动")
    print(f"   adb     : {adb_path()}")
    print(f"   OCR     : 缩放宽度 {max(OCR_MIN_WIDTH, int(sw * OCR_WIDTH_RATIO))}"
          f"（原图 {sw}），配置来自 {'config.json' if os.path.exists(CONFIG_PATH) else '内置默认'}")
    print(f"   分辨率  : {sw}x{sh}")
    print(f"   主通道  : {'OCR' if use_ocr else '（OCR 不可用）'}   "
          f"uiautomator: {'开' if use_uia else '关'}")
    print(f"   领奖目标: {REWARD_TARGETS}")
    print(f"   省屏模式: {screen_desc}")
    print(f"   静音    : {'开（只静音媒体流）' if MUTE_ON_START else '关'}")
    print(f"   暂停音乐: {'开' if AUTO_PAUSE_MUSIC else '关'}   "
          f"轮休: {f'{WORK_MIN} 分钟 / 休 {REST_MIN} 分钟' if ROTATE_ENABLED else '关'}")
    print(f"   拟人化  : 节奏抖动{'开' if JITTER_ENABLED else '关'} / "
          f"坐标±{CLICK_POS_JITTER}px / "
          f"点击前延迟{'开' if HUMAN_MODE else '关'} / 发呆{'开' if HUMAN_MODE else '关'}")
    print("-" * 50)

    if not use_ocr and not use_uia:
        print("❌ 没有可用识别通道")
        STATS["phase"] = "已停止"
        return

    devs = list_devices()
    if not devs:
        print("❌ 没检测到设备：请用 USB 连手机、打开「USB 调试」后重试")
        STATS["phase"] = "已停止"
        return

    STATS["device"] = device_model() or SERIAL
    print(f"   设备    : {STATS['device']}（{SERIAL or devs[0][0]}）")

    ensure_app_foreground()
    keep_screen_on(force_on=not duty)
    mute_media()
    dim_screen()
    STATS["phase"] = "运行中"

    idle = 0
    recover_tries = 0
    paused_once = False
    last_beat = 0.0
    # 轮休时长也抖一抖：25.5~34.5 分钟，别每天都精确到同一秒
    work_target = WORK_MIN * 60 * (rnd(JITTER_REST) if JITTER_ENABLED else 1.0)
    # 真人痕迹：每领 3~6 条广告发一次呆
    daydream_in = random.randint(*HUMAN_DAYDREAM_EVERY)
    daydream_done = 0
    # duty 自检状态：blank=唤醒后没画面次数，pause=倒计时不推进次数，ts=上次有效点击时间
    duty_st = {"blank": 0, "pause": 0, "last_cd": None, "ts": time.time()}
    try:
        while True:
            if STOP.is_set():
                print("⏹ 收到停止指令，正在收尾…")
                break

            # 轮休：跑够一段时间就停手休息，顺便把亮度还回去
            if ROTATE_ENABLED and time.time() - STATS["work_started"] >= work_target:
                if not rest_phase():
                    break
                STATS["work_started"] = time.time()
                work_target = WORK_MIN * 60 * (rnd(JITTER_REST) if JITTER_ENABLED else 1.0)

            clicked = False
            hit = None
            nodes = None
            shot_fail = False

            # 省屏：已经连续几轮没东西可点，就先灭屏睡一会儿，到点再唤醒看一眼
            if duty and idle >= DUTY_ENTER_IDLE:
                STATS["phase"] = "灭屏等待"
                nap()
                STATS["phase"] = "运行中"

            # 主通道：OCR。奖励弹窗等覆盖层 uiautomator 抓不到，必须靠 OCR
            if use_ocr:
                screen = screenshot()
                if screen is None:
                    shot_fail = True
                else:
                    nodes = ocr_nodes(screen)
                    if duty and duty_should_abort(screen, nodes, duty_st):
                        duty = False
                        set_stayon(True)
                        print("   ↪ 已切回「常亮 + 最低亮度」，继续跑")
                    if not paused_once and nodes is not None:
                        paused_once = True
                        pause_music(nodes)
                    hit = match_and_click(nodes, "ocr", screen)
                    if hit:
                        clicked = True

            # 兜底：OCR 没找到时才用 uiautomator
            if not clicked and use_uia:
                uia_nodes = dump_nodes(timeout=UIA_TIMEOUT)
                if uia_nodes is None:
                    uia_fails += 1
                    if uia_fails >= UIA_MAX_FAIL:
                        print(f"⚠️  uiautomator 连续失败 {uia_fails} 次，本次会话关闭")
                        use_uia = False
                else:
                    uia_fails = 0
                    hit = match_and_click(uia_nodes, "uia") or hit
                    if hit:
                        clicked = True

            if clicked:
                idle = 0
                recover_tries = 0
                duty_st["ts"] = time.time()
                duty_st["pause"] = 0
                duty_st["last_cd"] = None
                # 关掉广告 = 又白嫖一条；顺便把可能自己续上的音乐再按停
                if hit in CLOSE_TARGETS:
                    STATS["ads"] += 1
                    pause_music(nodes)
                    # 真人痕迹：领了几条之后发一会儿呆，别像机器一样连轴转
                    daydream_done += 1
                    if HUMAN_MODE and daydream_done >= daydream_in:
                        daydream_done = 0
                        daydream_in = random.randint(*HUMAN_DAYDREAM_EVERY)
                        daydream(random.randint(*HUMAN_DAYDREAM))
                        if STOP.is_set():
                            break
                cooldown_sleep()
                continue

            # 前台守卫：用户切走了就原地等，别乱点，也别把 App 硬拉回前台
            if FOREGROUND_GUARD and idle % 3 == 0 and not in_foreground():
                if STATS["phase"] != "已暂停（不在前台）":
                    print("⏸ 检测到前台不是汽水音乐 → 暂停操作（切回来会自动继续）")
                STATS["phase"] = "已暂停（不在前台）"
                idle = 0
                time.sleep(1.0)
                continue
            if STATS["phase"] == "已暂停（不在前台）":
                STATS["phase"] = "运行中"
                print("▶ 汽水音乐回到前台，继续")

            idle += 1
            now = time.time()
            if idle % 5 == 0 or (duty and now - last_beat >= 20):
                last_beat = now
                if shot_fail:
                    beat = "截图失败（手机可能息屏/断线）"
                else:
                    sample = " / ".join(n[0] for n in (nodes or [])[:6])
                    beat = f"识别 {len(nodes or [])} 条" + (f"：{sample}" if sample else "")
                tail = "（灭屏等待中）" if duty and idle >= DUTY_ENTER_IDLE else ""
                print(f"· 等待中…（{idle} 轮，{datetime.now():%H:%M:%S}）{beat}{tail}")
            # 空闲时顺手确认一下有没有又在放歌
            if AUTO_PAUSE_MUSIC and idle % 10 == 0:
                pause_music(nodes)
            # 灭屏模式每个循环要 20s+，重启阈值按比例缩小，免得半小时才动一次
            recover_rounds = max(4, IDLE_RECOVER_ROUNDS // 8) if duty else IDLE_RECOVER_ROUNDS
            if idle >= recover_rounds:
                recover_tries += 1
                if recover_tries > 3:
                    print("⏹ 连续 3 次重启后仍然没有可点按钮，今天的额度可能已经领满，脚本退出")
                    break
                print("↩ 长时间没找到按钮（可能被带到了搜索页/别的页面），重启汽水音乐回到播放页")
                adb(["shell", "am", "force-stop", APP_PACKAGE], timeout=15)
                time.sleep(1)
                adb(["shell", "monkey", "-p", APP_PACKAGE,
                     "-c", "android.intent.category.LAUNCHER", "1"], timeout=15)
                idle = 0
                duty_st["ts"] = time.time()
                time.sleep(4)
                if not duty:
                    set_stayon(True)
                continue
            poll_sleep()

    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        unmute_media()
        undim_screen()
        if stayon_backup is not None:
            set_stayon(stayon_backup)
        if duty:
            # 灭屏模式退出时如果屏幕还黑着，帮用户点亮
            adb(["shell", "input", "keyevent", "224"], timeout=10)
        STATS["phase"] = "已停止"
        print(f"✅ 本次共关掉 {STATS['ads']} 条广告，点击 {STATS['clicks']} 次")


if __name__ == "__main__":
    main()
