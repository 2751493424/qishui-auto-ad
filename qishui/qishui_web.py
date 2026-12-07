# -*- coding: utf-8 -*-
"""
汽水音乐自动看广告 —— WebView2 界面

前端是 ui/index.html + style.css + app.js（HTML/CSS，比 tkinter 好打磨），
后端仍然是 qishui_auto.py 的引擎；这里只做三件事：
  1. 把引擎的 print 收进环形缓冲，供前端轮询
  2. 暴露 start / stop / calibrate / status 等 API
  3. 起 WebView2 窗口

如果 WebView2 或 pywebview 不可用，自动退回老的 tkinter 界面（qishui_gui.py）。
"""
import collections
import os
import sys
import threading
import time
import traceback

import qishui_auto as core

APP_VER = "v2.5"


# ------------------------- 日志环形缓冲 -------------------------
class LogRing:
    def __init__(self, maxlen=3000):
        self.items = collections.deque(maxlen=maxlen)
        self.seq = 0
        self.lock = threading.Lock()
        self._reset = False

    def write(self, text):
        for line in str(text).splitlines():
            if line.strip():
                self.write_line(line)

    def write_line(self, line):
        with self.lock:
            self.seq += 1
            self.items.append((self.seq, line))

    def since(self, after):
        with self.lock:
            return [[s, t] for s, t in self.items if s > after]

    def clear(self):
        with self.lock:
            self.items.clear()
            self._reset = True

    def take_reset(self):
        with self.lock:
            r, self._reset = self._reset, False
            return r


RING = None


class Tee:
    """引擎里的 print 同时进环形缓冲（有控制台时也照常打印）"""

    def __init__(self, ring, real=None):
        self.ring = ring
        self.real = real

    def write(self, s):
        if self.real:
            try:
                self.real.write(s)
            except Exception:
                pass
        self.ring.write(s)

    def flush(self):
        if self.real:
            try:
                self.real.flush()
            except Exception:
                pass


def ui_dir():
    for root in (core.BUNDLE_DIR, core.APP_DIR):
        p = os.path.join(root, "ui")
        if os.path.isfile(os.path.join(p, "index.html")):
            return p
    return None


# ------------------------- 前端可调用的接口 -------------------------
class Api:
    def __init__(self):
        self.dev_cache = {"devices": [], "selected": "", "online": False, "model": "", "ready": False}
        self.dev_busy = False
        self.running = False
        self.started_ts = 0.0
        self.stopped_ts = 0.0
        self.stop_msg = ""
        self.window = None

    # ---- 基础信息 ----
    def get_info(self):
        return {
            "adb": core.adb_path() or "未找到",
            "python": sys.version.split()[0],
            "version": APP_VER,
            "app_dir": core.APP_DIR,
            "config_loaded": os.path.exists(core.CONFIG_PATH),
            "options": {
                "music": bool(core.AUTO_PAUSE_MUSIC),
                "mute": bool(core.MUTE_ON_START),
                "skip": bool(core.ENABLE_SKIP),
                "dim": bool(core.DIM_ON_START),
                "launch": bool(core.LAUNCH_ON_START),
                "jitter": bool(core.JITTER_ENABLED),
                "posjit": int(core.CLICK_POS_JITTER) > 0,
                "human": bool(core.HUMAN_MODE),
                "rotate": bool(core.ROTATE_ENABLED),
                "work": core.WORK_MIN,
                "rest": core.REST_MIN,
            },
        }

    # ---- 设备 ----
    def _scan_devices(self):
        self.dev_busy = True
        try:
            try:
                core.adb(["start-server"], timeout=40)
            except Exception:
                pass
            devs = core.list_devices()
            items = []
            for serial, state in devs:
                items.append({
                    "serial": serial,
                    "state": state,
                    "model": core.device_model(serial) if state == "device" else "",
                })
            online = [d for d in items if d["state"] == "device"]
            self.dev_cache = {
                "devices": items,
                "selected": core.SERIAL or (online[0]["serial"] if online else ""),
                "online": bool(online),
                "model": online[0]["model"] if online else "",
                "ready": True,
            }
        except Exception as e:
            self.dev_cache = {"devices": [], "selected": "", "online": False,
                              "model": "", "ready": True, "error": str(e)}
        finally:
            self.dev_busy = False

    def refresh_devices(self):
        """不阻塞：启动后台扫描，前端轮询 devices() 拿结果"""
        if not self.dev_busy:
            self.dev_busy = True
            threading.Thread(target=self._scan_devices, daemon=True).start()
        return {"pending": True}

    def devices(self):
        return dict(self.dev_cache, busy=self.dev_busy)

    def open_app(self):
        devs = [d for d in core.list_devices() if d[1] == "device"]
        if not devs:
            return {"ok": False, "msg": "没检测到设备"}
        if not core.SERIAL:
            core.apply_config(SERIAL=devs[0][0])
        core.LAUNCH_ON_START = True
        threading.Thread(target=core.ensure_app_foreground, daemon=True).start()
        return {"ok": True}

    # ---- 运行 ----
    def start(self, opts=None):
        opts = opts or {}
        if self.running:
            return {"ok": True, "seq": RING.seq}
        devs = core.list_devices()
        online = [d for d in devs if d[1] == "device"]
        if not online:
            return {"ok": False, "msg": "没检测到设备：连好 USB、打开「USB 调试」再试"}

        serial = opts.get("serial") or (online[0][0])
        core.apply_config(
            SERIAL=serial,
            AUTO_PAUSE_MUSIC=bool(opts.get("music")),
            MUTE_ON_START=bool(opts.get("mute")),
            ENABLE_SKIP=bool(opts.get("skip")),
            DIM_ON_START=bool(opts.get("dim")),
            LAUNCH_ON_START=bool(opts.get("launch")),
            JITTER_ENABLED=bool(opts.get("jitter")),
            CLICK_POS_JITTER=8 if opts.get("posjit") else 0,
            HUMAN_MODE=bool(opts.get("human")),
            ROTATE_ENABLED=bool(opts.get("rotate")),
            WORK_MIN=int(opts.get("work") or 30),
            REST_MIN=int(opts.get("rest") or 5),
        )
        core.STOP.clear()
        self.running = True
        self.stop_msg = ""
        self.started_ts = time.time()

        def run():
            try:
                core.main()
            except Exception as e:
                RING.write_line(f"❌ 运行出错：{e}")
                for ln in traceback.format_exc().splitlines()[-3:]:
                    RING.write_line("   " + ln)
            finally:
                self.running = False
                self.stopped_ts = time.time()
                self.stop_msg = f"已停止：共关掉 {core.STATS['ads']} 条广告"

        threading.Thread(target=run, daemon=True).start()
        return {"ok": True, "seq": RING.seq}

    def stop(self):
        core.STOP.set()
        return {"ok": True}

    # ---- 轮询 ----
    def status(self, since=0):
        st = core.STATS
        now = time.time()
        end = self.stopped_ts if (not self.running and self.stopped_ts) else now
        started = st.get("started") or 0
        work_started = st.get("work_started") or 0
        return {
            "running": self.running,
            "phase": st.get("phase", "空闲"),
            "elapsed": (end - started) if started else 0,
            "work_elapsed": (end - work_started) if work_started else 0,
            "ads": st.get("ads", 0),
            "clicks": st.get("clicks", 0),
            "rests": st.get("rests", 0),
            "work_min": core.WORK_MIN,
            "rotate": bool(core.ROTATE_ENABLED),
            "logs": RING.since(since),
            "seq": RING.seq,
            "reset": RING.take_reset(),
            "stop_msg": self.stop_msg,
        }

    # ---- 工具 ----
    def calibrate(self):
        if self.running:
            return {"ok": False, "msg": "正在运行，先点停止再校准"}
        devs = [d for d in core.list_devices() if d[1] == "device"]
        if not devs:
            return {"ok": False, "msg": "没检测到设备"}
        if not core.SERIAL:
            core.apply_config(SERIAL=devs[0][0])
        lines, img = core.calibrate()
        for ln in lines:
            RING.write_line(ln)
        if img:
            self.open_path(img)
        return {"ok": True, "seq": RING.seq, "has_image": bool(img)}

    def open_path(self, path):
        try:
            os.startfile(path)
            return {"ok": True}
        except Exception as e:
            return {"ok": False, "msg": str(e)}

    def dump_config(self):
        p, err = core.dump_config()
        if p:
            RING.write_line(f"已生成配置模板：{p}")
            return {"ok": True, "msg": f"已生成 {p}"}
        return {"ok": False, "msg": f"生成失败：{err}"}

    def register_path(self):
        ok, msg = core.register_path()
        RING.write_line(("环境变量：" if ok else "环境变量失败：") + msg)
        return {"ok": ok, "msg": msg}

    def export_log(self, text=""):
        p = os.path.join(core.APP_DIR, time.strftime("log_%Y%m%d_%H%M%S.txt"))
        try:
            with open(p, "w", encoding="utf-8") as f:
                f.write(text or "")
            return {"ok": True, "msg": p}
        except Exception as e:
            return {"ok": False, "msg": str(e)}

    def clear_log(self):
        RING.clear()
        return {"ok": True, "seq": RING.seq}

    def quit(self):
        core.STOP.set()
        if self.window:
            self.window.destroy()


# ------------------------- 启动 -------------------------
def run_web():
    global RING
    import webview

    RING = LogRing()
    real_out = sys.stdout if sys.stdout else None
    sys.stdout = Tee(RING, real_out)
    sys.stderr = Tee(RING, real_out)

    core.ensure_config()          # 先读 config.json，后面界面上的选择优先

    api = Api()
    idx = os.path.join(ui_dir(), "index.html")
    window = webview.create_window(
        "汽水音乐自动看广告",
        url=idx,
        js_api=api,
        width=1010,
        height=850,
        min_size=(900, 700),
        background_color="#F7F9FC",
        text_select=True,
    )
    api.window = window

    def on_closing():
        core.STOP.set()
        time.sleep(0.2)
        return True

    try:
        window.events.closing += on_closing
    except Exception:
        pass

    webview.start(debug=False)
    return 0


def selftest():
    """--selftest：检查 UI 资源、adb、OCR、WebView2 依赖，写 web_selftest.txt"""
    lines = [f"frozen = {getattr(sys, 'frozen', False)}",
             f"python = {sys.version.split()[0]}",
             f"APP_DIR = {core.APP_DIR}",
             f"BUNDLE_DIR = {core.BUNDLE_DIR}",
             f"ui 目录 = {ui_dir()}",
             f"adb = {core.adb_path()}",
             f"OCR 依赖 = {core.ocr_available()}"]
    try:
        import webview
        lines.append("pywebview = OK")
    except Exception as e:
        lines.append(f"pywebview = 失败 {e}")
    try:
        import clr  # noqa
        lines.append("pythonnet = OK")
    except Exception as e:
        lines.append(f"pythonnet = 失败 {e}")
    try:
        lines.append(f"设备 = {core.list_devices()}")
    except Exception as e:
        lines.append(f"设备枚举失败 {e}")
    p = os.path.join(core.APP_DIR, "web_selftest.txt")
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return p


def main():
    if "--selftest" in sys.argv:
        selftest()
        return 0
    if "--classic" in sys.argv:
        import qishui_gui
        return qishui_gui.main()

    try:
        import webview  # noqa: F401
    except Exception as e:
        print(f"pywebview 不可用（{e}），改用经典界面")
        import qishui_gui
        return qishui_gui.main()

    if not ui_dir():
        print("找不到 ui/ 目录，改用经典界面")
        import qishui_gui
        return qishui_gui.main()

    return run_web()


if __name__ == "__main__":
    sys.exit(main() or 0)
