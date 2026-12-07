# -*- coding: utf-8 -*-
"""
汽水音乐自动看广告 —— 图形界面

双击 exe 就能用：自带 Python 运行时和 adb，不用装环境。
所有点击动作仍由 qishui_auto.py 里的引擎完成，这里只负责界面、开关和日志。
"""
import os
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox, ttk

import qishui_auto as core

# ---------------- 配色（浅色主题） ----------------
BG = "#F4F6F9"
CARD = "#FFFFFF"
BORDER = "#E3E8EF"
TEXT = "#1F2937"
MUTED = "#6B7280"
ACCENT = "#16A34A"
ACCENT_DK = "#12873D"
DANGER = "#DC2626"
DANGER_DK = "#B91C1C"
WARN = "#D97706"
LOG_BG = "#FBFCFE"
CHIP_OK = "#E7F6EC"

APP_TITLE = "汽水音乐自动看广告"
APP_VER = "v2.0"


def pick_font(size=10, bold=False):
    fam = "Microsoft YaHei UI"
    try:
        if fam not in tkfont.families():
            fam = "Microsoft YaHei" if "Microsoft YaHei" in tkfont.families() else "Segoe UI"
    except Exception:
        fam = "Segoe UI"
    return (fam, size, "bold") if bold else (fam, size)


class QueueWriter:
    """把引擎里的 print 搬进日志框"""

    def __init__(self, q):
        self.q = q

    def write(self, s):
        if not s:
            return
        for line in s.splitlines():
            if line.strip():
                self.q.put(("log", line))

    def flush(self):
        pass


class App:
    def __init__(self, root):
        self.root = root
        self.q = queue.Queue()
        self.worker = None
        self.running = False
        self._pending_start = False
        self.t0 = 0.0
        self.old_stdout = sys.stdout

        root.title(f"{APP_TITLE} {APP_VER}")
        root.geometry("940x880")
        root.minsize(880, 800)
        root.configure(bg=BG)
        try:
            root.iconbitmap(default=os.path.join(core.APP_DIR, "app.ico"))
        except Exception:
            pass

        self._build()
        self.root.after(150, self._pump)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._boot()

    # ---------------- 界面 ----------------
    def _card(self, parent, pad=16):
        wrap = tk.Frame(parent, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        inner = tk.Frame(wrap, bg=CARD)
        inner.pack(fill="both", expand=True, padx=pad, pady=pad)
        return wrap, inner

    def _build(self):
        # 顶部标题条
        head = tk.Frame(self.root, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        head.pack(fill="x", side="top")
        row = tk.Frame(head, bg=CARD)
        row.pack(fill="x", padx=18, pady=14)
        tk.Label(row, text="🎵", bg=CARD, fg=ACCENT, font=pick_font(18)).pack(side="left")
        tk.Label(row, text=APP_TITLE, bg=CARD, fg=TEXT,
                 font=pick_font(15, True)).pack(side="left", padx=(8, 6))
        tk.Label(row, text=APP_VER, bg=CARD, fg=MUTED, font=pick_font(9)).pack(side="left")

        self.chip = tk.Label(row, text="● 检测设备中…", bg=CHIP_OK, fg=ACCENT_DK,
                             font=pick_font(9, True), padx=10, pady=4)
        self.chip.pack(side="right")

        # 底栏先占位（先 pack 才不会被日志区挤掉）
        foot = tk.Frame(self.root, bg=BG)
        foot.pack(fill="x", side="bottom", padx=16, pady=(6, 10))
        self.lbl_adb = tk.Label(foot, text="", bg=BG, fg=MUTED, font=pick_font(8),
                                anchor="w", justify="left")
        self.lbl_adb.pack(side="left")
        self._mk_btn(foot, "把 ADB 加入系统 PATH", self.on_register_path,
                     ghost=True).pack(side="right")
        self._mk_btn(foot, "生成 config.json", self.on_dump_config,
                     ghost=True).pack(side="right", padx=(0, 6))

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=14, pady=12)

        # ---- 控制卡片 ----
        c1, i1 = self._card(body)
        c1.pack(fill="x")
        btns = tk.Frame(i1, bg=CARD)
        btns.pack(fill="x")

        self.btn_start = tk.Button(btns, text="▶  检测设备中…", command=self.on_start,
                                   bg="#D7DEE7", fg="#8A94A6", activebackground=ACCENT_DK,
                                   activeforeground="white", bd=0, relief="flat",
                                   font=pick_font(12, True), cursor="hand2",
                                   padx=26, pady=10, state="disabled")
        self.btn_start.pack(side="left")
        self.btn_stop = tk.Button(btns, text="■  停止", command=self.on_stop,
                                  bg="#EEF1F5", fg=MUTED, activebackground="#E2E8F0",
                                  bd=0, relief="flat", font=pick_font(12, True),
                                  cursor="hand2", padx=22, pady=10, state="disabled")
        self.btn_stop.pack(side="left", padx=(10, 0))

        self.lbl_phase = tk.Label(btns, text="状态：空闲", bg=CARD, fg=MUTED,
                                  font=pick_font(10))
        self.lbl_phase.pack(side="right")

        stats = tk.Frame(i1, bg=CARD)
        stats.pack(fill="x", pady=(14, 0))
        self.s_time = self._stat(stats, "已运行", "00:00:00")
        self.s_ads = self._stat(stats, "已领广告", "0")
        self.s_clicks = self._stat(stats, "点击次数", "0")
        self.s_rests = self._stat(stats, "已休息", "0")

        # ---- 设置卡片 ----
        c2, i2 = self._card(body)
        c2.pack(fill="x", pady=(12, 0))
        tk.Label(i2, text="运行设置", bg=CARD, fg=TEXT,
                 font=pick_font(11, True)).grid(row=0, column=0, columnspan=6, sticky="w")

        self.v_music = tk.BooleanVar(value=True)
        self.v_rotate = tk.BooleanVar(value=True)
        self.v_skip = tk.BooleanVar(value=True)
        self.v_dim = tk.BooleanVar(value=True)
        self.v_launch = tk.BooleanVar(value=True)
        self.v_jitter = tk.BooleanVar(value=True)
        self.v_posjit = tk.BooleanVar(value=True)
        self.v_human = tk.BooleanVar(value=True)
        self.v_mute = tk.BooleanVar(value=True)

        self.opt_widgets = []
        # 两列排，省下三行高度留给日志
        groups = [
            [("打开后自动暂停音乐，只看广告", self.v_music),
             ("启动时自动打开汽水音乐", self.v_launch)],
            [("自动点「跳过」（可能拿不到奖励）", self.v_skip),
             ("亮度压到最低（护屏）", self.v_dim)],
            [("节奏随机化（轮询/冷却/轮休都抖动）", self.v_jitter),
             ("坐标微抖动（按钮内 ±8px）", self.v_posjit)],
            [("真人痕迹（点击前犹豫 + 偶尔发呆）", self.v_human),
             ("广告静音（只静音媒体流）", self.v_mute)],
        ]
        row = 1
        for grp in groups:
            line = tk.Frame(i2, bg=CARD)
            line.grid(row=row, column=0, columnspan=3, sticky="w",
                      pady=(9 if row == 1 else 2, 2))
            line.grid_columnconfigure(0, minsize=238)   # 右列固定起点，避免每行错开
            for i, (text, var) in enumerate(grp):
                w = tk.Checkbutton(line, text=text, variable=var, bg=CARD, fg=TEXT,
                                   activebackground=CARD, selectcolor="white",
                                   font=pick_font(10), bd=0, anchor="w")
                w.grid(row=0, column=i, sticky="w")
                self.opt_widgets.append(w)
            row += 1

        # 轮休一行
        rot = tk.Frame(i2, bg=CARD)
        rot.grid(row=5, column=0, columnspan=6, sticky="w", pady=(10, 2))
        cb_rot = tk.Checkbutton(rot, text="运行", variable=self.v_rotate, bg=CARD, fg=TEXT,
                                activebackground=CARD, selectcolor="white", font=pick_font(10),
                                bd=0)
        cb_rot.pack(side="left")
        self.opt_widgets.append(cb_rot)
        self.sp_work = tk.Spinbox(rot, from_=5, to=180, increment=5, width=5,
                                  font=pick_font(10), relief="flat",
                                  highlightbackground=BORDER, highlightthickness=1,
                                  bg="white", justify="center")
        self.sp_work.delete(0, "end")
        self.sp_work.insert(0, "30")
        self.sp_work.pack(side="left", padx=(2, 4))
        self.opt_widgets.append(self.sp_work)
        tk.Label(rot, text="分钟 → 休息", bg=CARD, fg=TEXT, font=pick_font(10)).pack(side="left")
        self.sp_rest = tk.Spinbox(rot, from_=1, to=60, increment=1, width=5,
                                  font=pick_font(10), relief="flat",
                                  highlightbackground=BORDER, highlightthickness=1,
                                  bg="white", justify="center")
        self.sp_rest.delete(0, "end")
        self.sp_rest.insert(0, "5")
        self.sp_rest.pack(side="left", padx=(4, 4))
        self.opt_widgets.append(self.sp_rest)
        tk.Label(rot, text="分钟（降低持续点击的行为特征）", bg=CARD, fg=MUTED,
                 font=pick_font(9)).pack(side="left")

        # 设备一行
        dev = tk.Frame(i2, bg=CARD)
        dev.grid(row=6, column=0, columnspan=6, sticky="w", pady=(10, 0))
        tk.Label(dev, text="设备", bg=CARD, fg=TEXT, font=pick_font(10)).pack(side="left")
        self.cb_dev = ttk.Combobox(dev, width=34, state="readonly", font=pick_font(9))
        self.cb_dev.pack(side="left", padx=(8, 8))
        self.opt_widgets.append(self.cb_dev)
        self._mk_btn(dev, "刷新", self.refresh_devices, ghost=True).pack(side="left")
        self._mk_btn(dev, "打开汽水音乐", self.on_open_app, ghost=True).pack(side="left", padx=(8, 0))
        self._mk_btn(dev, "校准当前设备", self.on_calibrate, ghost=True).pack(side="left", padx=(8, 0))

        tk.Label(i2, text="脚本只点击界面上真实存在的按钮，不加速播放、不伪造观看进度；"
                          "退出时会自动恢复手机亮度与音量。",
                 bg=CARD, fg=MUTED, font=pick_font(9), anchor="w", justify="left").grid(
            row=7, column=0, columnspan=6, sticky="w", pady=(12, 0))

        # 右侧「使用步骤」——顺便把空白填上
        steps = tk.Frame(i2, bg="#F7F9FC", highlightbackground=BORDER, highlightthickness=1)
        steps.grid(row=1, column=3, rowspan=6, columnspan=3, sticky="nsew", padx=(18, 0), pady=(10, 0))
        inner = tk.Frame(steps, bg="#F7F9FC")
        inner.pack(fill="both", expand=True, padx=12, pady=10)
        tk.Label(inner, text="使用步骤", bg="#F7F9FC", fg=TEXT,
                 font=pick_font(10, True)).pack(anchor="w")
        for i, t in enumerate([
                "① 手机开「USB 调试」，连接后点下方「刷新」",
                "② 打开汽水音乐，停在播放页/广告页",
                "③ 点「开始运行」，之后不用管它",
                "④ 手机保持亮屏、汽水音乐留在前台",
                "⑤ 切到别的 App 会自动暂停，回来继续"], 1):
            tk.Label(inner, text=t, bg="#F7F9FC", fg=MUTED, font=pick_font(9),
                     justify="left", anchor="w", wraplength=250).pack(anchor="w", pady=(6 if i == 1 else 3, 0))

        # ---- 日志 ----
        c3, i3 = self._card(body, pad=12)
        c3.pack(fill="both", expand=True, pady=(12, 0))
        bar = tk.Frame(i3, bg=CARD)
        bar.pack(fill="x")
        tk.Label(bar, text="运行日志", bg=CARD, fg=TEXT,
                 font=pick_font(11, True)).pack(side="left")
        self._mk_btn(bar, "清空", self.clear_log, ghost=True).pack(side="right")
        self._mk_btn(bar, "导出", self.export_log, ghost=True).pack(side="right", padx=(0, 8))

        box = tk.Frame(i3, bg=LOG_BG, highlightbackground=BORDER, highlightthickness=1)
        box.pack(fill="both", expand=True, pady=(8, 0))
        self.txt = tk.Text(box, bg=LOG_BG, fg="#334155", bd=0, relief="flat",
                           font=("Consolas", 9), wrap="word", padx=8, pady=6,
                           insertbackground="#334155")
        sb = ttk.Scrollbar(box, command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.txt.pack(side="left", fill="both", expand=True)
        self.txt.tag_config("ok", foreground=ACCENT_DK)
        self.txt.tag_config("warn", foreground=WARN)
        self.txt.tag_config("err", foreground=DANGER)
        self.txt.tag_config("hit", foreground="#1D4ED8")
        self.txt.configure(state="disabled")

    def _mk_btn(self, parent, text, cmd, ghost=False, danger=False):
        if ghost:
            return tk.Button(parent, text=text, command=cmd, bg=CARD, fg=MUTED,
                             activebackground="#EEF2F7", activeforeground=TEXT,
                             bd=0, relief="flat", font=pick_font(9),
                             cursor="hand2", padx=10, pady=4)
        bgc = DANGER if danger else ACCENT
        return tk.Button(parent, text=text, command=cmd, bg=bgc, fg="white",
                         activebackground=DANGER_DK if danger else ACCENT_DK,
                         activeforeground="white", bd=0, relief="flat",
                         font=pick_font(10, True), cursor="hand2", padx=14, pady=6)

    def _stat(self, parent, title, value):
        cell = tk.Frame(parent, bg=CARD)
        cell.pack(side="left", expand=True, fill="x")
        tk.Label(cell, text=title, bg=CARD, fg=MUTED, font=pick_font(9)).pack(anchor="w")
        lb = tk.Label(cell, text=value, bg=CARD, fg=TEXT, font=pick_font(16, True))
        lb.pack(anchor="w")
        return lb

    def _set_options_enabled(self, flag):
        """跑起来以后把设置锁住，免得改了没生效还以为生效了"""
        for w in getattr(self, "opt_widgets", []):
            try:
                if isinstance(w, ttk.Combobox):
                    w.config(state="readonly" if flag else "disabled")
                else:
                    w.config(state="normal" if flag else "disabled")
            except Exception:
                pass

    # ---------------- 启动自检 ----------------
    def _boot(self):
        self.write(f"adb 路径：{core.adb_path() or '未找到'}")
        self.write(f"程序目录：{core.APP_DIR}")
        self.lbl_adb.config(text=f"adb: {core.adb_path() or '未找到'}   |   "
                                f"Python: {sys.version.split()[0]}   |   {APP_VER}")
        # config.json（存在就覆盖默认，并把界面开关同步成文件里的值，避免两边打架）
        applied = core.ensure_config()
        if applied:
            self.write(f"已读取 config.json：覆盖 {len(applied)} 项（界面已同步）", "ok")
        self._sync_from_config()
        # 首次运行自动把自带 platform-tools 写进用户 PATH
        try:
            ok, msg = core.register_path()
            if ok and "已在" not in msg:
                self.write(f"环境变量：{msg}")
        except Exception as e:
            self.write(f"环境变量配置跳过：{e}", "warn")
        self.refresh_devices()

    def _sync_from_config(self):
        """把引擎里最终生效的配置回填到界面控件"""
        c = core
        try:
            self.v_music.set(bool(c.AUTO_PAUSE_MUSIC))
            self.v_skip.set(bool(c.ENABLE_SKIP))
            self.v_dim.set(bool(c.DIM_ON_START))
            self.v_rotate.set(bool(c.ROTATE_ENABLED))
            self.v_jitter.set(bool(c.JITTER_ENABLED))
            self.v_posjit.set(int(c.CLICK_POS_JITTER) > 0)
            self._posjit_px = int(c.CLICK_POS_JITTER) or 8
            self.v_human.set(bool(c.HUMAN_MODE))
            self.v_mute.set(bool(c.MUTE_ON_START))
            for sp, val in ((self.sp_work, c.WORK_MIN), (self.sp_rest, c.REST_MIN)):
                sp.delete(0, "end")
                sp.insert(0, str(val))
        except Exception:
            pass

    def refresh_devices(self, retry=True):
        def work():
            try:
                core.adb(["start-server"], timeout=40)   # 冷启动 adb 服务约 5s，先预热
                devs = core.list_devices()
                models = {s: (core.device_model(s) or s) for s, st in devs}
                self.q.put(("devs", (devs, models, retry)))
            except Exception as e:
                self.q.put(("log", f"设备枚举失败：{e}"))
        threading.Thread(target=work, daemon=True).start()

    def _apply_devs(self, devs, models, retry=True):
        self.cb_dev["values"] = [f"{models[s]}  ({s})  {st}" for s, st in devs]
        online = [d for d in devs if d[1] == "device"]
        if online:
            self.cb_dev.current(devs.index(online[0]))
            self.chip.config(text=f"● 已连接 {models[online[0][0]]}", bg=CHIP_OK, fg=ACCENT_DK)
            if not self.running:
                self.btn_start.config(state="normal", bg=ACCENT, fg="white", text="▶  开始运行")
            self.write(f"检测到设备：{models[online[0][0]]}（{online[0][0]}）", "ok")
            if self._pending_start:
                self._pending_start = False
                self.write("设备已就绪，开始运行…", "ok")
                self.root.after(300, self.on_start)
            return
        # 没设备：禁用开始按钮，并每 3 秒自动重试（插上手机就自动认出来）
        if not self.running:
            self.btn_start.config(state="disabled", bg="#D7DEE7", fg="#8A94A6",
                                   text="▶  请先连接手机")
        if devs:
            self.chip.config(text="● 设备未授权", bg="#FEF3C7", fg=WARN)
            self.write("设备已连接但未授权：请在手机上点「允许 USB 调试」", "warn")
        else:
            self.chip.config(text="● 未连接设备", bg="#FEE2E2", fg=DANGER)
            if retry:
                self.write("未检测到设备：请用 USB 连手机并打开「USB 调试」，脚本会自动重试…", "warn")
        if retry:
            self.root.after(3000, self.refresh_devices)

    def _current_serial(self):
        if self.cb_dev.current() < 0 and self.cb_dev["values"]:
            self.cb_dev.current(0)
        idx = self.cb_dev.current()
        if idx < 0:
            return ""
        txt = self.cb_dev.get()
        if "(" in txt and ")" in txt:
            return txt.split("(")[-1].split(")")[0].strip()
        return ""

    # ---------------- 日志 ----------------
    def write(self, line, tag=None):
        self.txt.configure(state="normal")
        if tag is None:
            if "❌" in line or "失败" in line or "错误" in line:
                tag = "err"
            elif "⚠️" in line:
                tag = "warn"
            elif "✅" in line or "已暂停" in line:
                tag = "ok"
            elif ">>>" in line:
                tag = "hit"
        self.txt.insert("end", line.rstrip() + "\n", tag or "")
        self.txt.see("end")
        self.txt.configure(state="disabled")

    def clear_log(self):
        self.txt.configure(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.configure(state="disabled")

    def export_log(self):
        p = os.path.join(core.APP_DIR, f"log_{time.strftime('%Y%m%d_%H%M%S')}.txt")
        try:
            with open(p, "w", encoding="utf-8") as f:
                f.write(self.txt.get("1.0", "end"))
            self.write(f"日志已导出：{p}", "ok")
        except Exception as e:
            self.write(f"导出失败：{e}", "err")

    # ---------------- 动作 ----------------
    def on_open_app(self):
        s = self._current_serial()
        if s:
            core.apply_config(SERIAL=s)

        def work():
            self.q.put(("log", "正在打开汽水音乐…"))
            core.ensure_app_foreground()
            self.q.put(("log", "已打开（如果没反应，先看手机是否解锁）"))
        core.LAUNCH_ON_START = True
        threading.Thread(target=work, daemon=True).start()

    def on_register_path(self):
        ok, msg = core.register_path()
        self.write(("环境变量：" if ok else "环境变量失败：") + msg, "ok" if ok else "err")
        if ok:
            messagebox.showinfo("完成", msg + "\n\n已对之后新开的窗口生效。")

    def on_dump_config(self):
        p, err = core.dump_config()
        if p:
            self.write(f"已生成配置模板：{p}", "ok")
            self.write("　改完保存，重启程序生效；TARGET_ROI/ZONE_ROI 里都是 0~1 的比例。")
        else:
            self.write(f"生成失败：{err}", "err")

    def on_calibrate(self):
        """什么都不用开始，先看一眼这台设备上识别得对不对"""
        if self.running:
            self.write("正在运行中，先点停止再校准。", "warn")
            return
        s = self._current_serial()
        if not s:
            self.write("还没认到设备：插好手机、开 USB 调试。", "warn")
            self.refresh_devices()
            return
        core.apply_config(SERIAL=s)
        self.write("—" * 44)

        def work():
            self.q.put(("log", "开始校准：截屏 → 识别 → 判断落点…"))
            try:
                lines, img = core.calibrate()
                for ln in lines:
                    self.q.put(("log", ln))
                if img:
                    self.q.put(("open", img))
                self.q.put(("log", "校准完成：绿框=精确区间，橙框=语义分区，绿叉=能点，红叉=会被跳过"))
            except Exception as e:
                self.q.put(("log", f"❌ 校准失败：{e}"))
        threading.Thread(target=work, daemon=True).start()

    def on_start(self):
        if self.running:
            return
        s = self._current_serial()
        if not s:
            self._pending_start = True
            self.write("还没认到设备，已排队：设备一就绪就自动开始。", "warn")
            self.refresh_devices()
            return
        try:
            work = int(self.sp_work.get())
            rest = int(self.sp_rest.get())
        except Exception:
            work, rest = 30, 5

        core.apply_config(
            SERIAL=s,
            ENABLE_SKIP=bool(self.v_skip.get()),
            AUTO_PAUSE_MUSIC=bool(self.v_music.get()),
            DIM_ON_START=bool(self.v_dim.get()),
            LAUNCH_ON_START=bool(self.v_launch.get()),
            ROTATE_ENABLED=bool(self.v_rotate.get()),
            WORK_MIN=work,
            REST_MIN=rest,
            JITTER_ENABLED=bool(self.v_jitter.get()),
            CLICK_POS_JITTER=getattr(self, "_posjit_px", 8) if self.v_posjit.get() else 0,
            HUMAN_MODE=bool(self.v_human.get()),
            MUTE_ON_START=bool(self.v_mute.get()),
        )
        core.STOP.clear()
        core.reset_stats()

        self.running = True
        self.t0 = time.time()
        self._set_options_enabled(False)
        self.btn_start.config(state="disabled", bg="#BBF0CC", fg="#0B5F2C")
        self.btn_stop.config(state="normal", bg=DANGER, fg="white")
        self.lbl_phase.config(text="状态：启动中…", fg=ACCENT_DK)
        self.write("—" * 44)
        self.write(f"开始运行：{'跑 %d 分钟休 %d 分钟' % (work, rest) if self.v_rotate.get() else '不轮休'}")

        sys.stdout = QueueWriter(self.q)

        def work_fn():
            try:
                core.main()
            except Exception as e:
                import traceback
                self.q.put(("log", f"❌ 运行出错：{e}"))
                for ln in traceback.format_exc().splitlines()[-4:]:
                    self.q.put(("log", "   " + ln))
            finally:
                self.q.put(("done", None))

        self.worker = threading.Thread(target=work_fn, daemon=True)
        self.worker.start()

    def on_stop(self):
        if not self.running:
            return
        core.STOP.set()
        self.lbl_phase.config(text="状态：正在停止…", fg=DANGER)
        self.btn_stop.config(state="disabled", bg="#EEF1F5", fg=MUTED)

    def _finish(self):
        self.running = False
        self._set_options_enabled(True)
        sys.stdout = self.old_stdout
        self.btn_start.config(state="normal", bg=ACCENT, fg="white")
        self.btn_stop.config(state="disabled", bg="#EEF1F5", fg=MUTED)
        self.lbl_phase.config(text="状态：已停止", fg=MUTED)
        self.write("已停止，音量和亮度已恢复。", "ok")

    # ---------------- 事件泵 ----------------
    def _pump(self):
        try:
            for _ in range(200):
                kind, payload = self.q.get_nowait()
                if kind == "log":
                    self.write(payload)
                elif kind == "devs":
                    self._apply_devs(*payload)
                elif kind == "open":
                    try:
                        os.startfile(payload)
                    except Exception as e:
                        self.write(f"打开标注图失败：{e}", "warn")
                elif kind == "done":
                    self._finish()
        except queue.Empty:
            pass

        if self.running:
            el = int(time.time() - self.t0)
            self.s_time.config(text="%02d:%02d:%02d" % (el // 3600, el % 3600 // 60, el % 60))
            st = core.STATS
            self.s_ads.config(text=str(st["ads"]))
            self.s_clicks.config(text=str(st["clicks"]))
            self.s_rests.config(text=str(st["rests"]))
            ph = st.get("phase", "")
            if ph and ph != "空闲":
                color = ACCENT_DK if ph == "运行中" else (
                    WARN if ph in ("休息中", "发呆中") or ph.startswith("已暂停") else MUTED)
                extra = ""
                if ph == "发呆中" and core.daydream_left:
                    extra = f"（还剩 {int(core.daydream_left)} 秒）"
                elif core.ROTATE_ENABLED and ph == "运行中":
                    left_min = max(0, int(core.WORK_MIN * 60 - (time.time() - st["work_started"])) // 60)
                    extra = f"（下次休息还有 {left_min} 分钟）"
                self.lbl_phase.config(text=f"状态：{ph}{extra}", fg=color)
        self.root.after(200, self._pump)

    def _on_close(self):
        if self.running and not messagebox.askokcancel(
                "还在运行", "脚本还在跑，确定要退出吗？（会先停止并恢复亮度/音量）"):
            return
        core.STOP.set()
        time.sleep(0.3)
        self.root.destroy()


def init_streams():
    """--noconsole 打包后 sys.stdout/stderr 是 None，print 会直接炸，得先兜住"""
    logf = None
    for name in ("stdout", "stderr"):
        if getattr(sys, name, None) is None:
            if logf is None:
                try:
                    logf = open(os.path.join(core.APP_DIR, "run.log"), "a",
                                encoding="utf-8", buffering=1)
                except Exception:
                    logf = open(os.devnull, "w", encoding="utf-8")
            setattr(sys, name, logf)

    def hook(tp, val, tb):
        import traceback
        txt = "".join(traceback.format_exception(tp, val, tb))
        try:
            with open(os.path.join(core.APP_DIR, "run.log"), "a", encoding="utf-8") as f:
                f.write("\n[崩溃] " + time.strftime("%Y-%m-%d %H:%M:%S") + "\n" + txt)
        except Exception:
            pass
        messagebox.showerror("出错了", f"{val}\n\n详细堆栈已写入 run.log")

    sys.excepthook = hook


def selftest():
    """--selftest：不开界面，直接体检一遍并写 selftest.txt（打包后验证用）"""
    lines = [f"frozen = {getattr(sys, 'frozen', False)}",
             f"python = {sys.version.split()[0]}",
             f"APP_DIR = {core.APP_DIR}",
             f"BUNDLE_DIR = {core.BUNDLE_DIR}"]
    adbp = core.adb_path() or ""
    lines.append(f"adb = {adbp}  exists={os.path.exists(adbp)}")
    lines.append(f"OCR 依赖齐全 = {core.ocr_available()}")
    try:
        t0 = time.time()
        eng = core.get_ocr()
        lines.append(f"RapidOCR 初始化 OK ({time.time() - t0:.1f}s)")
    except Exception as e:
        lines.append(f"RapidOCR 初始化失败: {e}")
    try:
        lines.append(f"设备 = {core.list_devices()}")
    except Exception as e:
        lines.append(f"设备枚举失败: {e}")
    try:
        t0 = time.time()
        img = core.screenshot()
        lines.append(f"截图 = {None if img is None else img.shape} ({time.time() - t0:.1f}s)")
        t0 = time.time()
        nodes = core.ocr_nodes(img) if img is not None else []
        lines.append(f"OCR 识别 {len(nodes)} 条 ({time.time() - t0:.1f}s): "
                     + " / ".join(n[0] for n in nodes[:8]))
    except Exception as e:
        lines.append(f"识别链路失败: {e}")
    # 顺带验证校准链路（含中文路径下写标注图）
    try:
        lines.append("--- 校准 ---")
        cal_lines, cal_img = core.calibrate()
        lines.extend(cal_lines)
        lines.append(f"标注图可读 = {bool(cal_img) and os.path.exists(cal_img)}")
    except Exception as e:
        lines.append(f"校准失败: {e}")
    p = os.path.join(core.APP_DIR, "selftest.txt")
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return p


def main():
    init_streams()
    if "--selftest" in sys.argv:
        selftest()
        return
    root = tk.Tk()
    try:
        root.tk.call("tk", "scaling", 1.2)
    except Exception:
        pass
    app = App(root)
    # 居中显示（用固定的窗口尺寸，别用 winfo_width，它会把 geometry 覆盖回请求值）
    try:
        w, h = 940, 880
        root.geometry(f"{w}x{h}")
        root.update_idletasks()
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 2 - 24)}")
        # 从某些上下文（后台/快捷方式）启动时窗口会是最小化状态，这里强制显示并提到前面
        root.deiconify()
        root.lift()

        def force_show():
            """Tk 有时认为自己是 normal，但 Win32 那边是 iconic，直接调一次 SW_RESTORE 兜底"""
            try:
                import ctypes
                hwnd = int(root.wm_frame(), 16)
                u = ctypes.windll.user32
                if u.IsIconic(hwnd):
                    u.ShowWindow(hwnd, 9)
                u.SetForegroundWindow(hwnd)
            except Exception:
                pass

        root.after(300, force_show)
    except Exception:
        pass
    root.mainloop()


if __name__ == "__main__":
    main()
