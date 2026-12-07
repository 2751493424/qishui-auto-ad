# -*- coding: utf-8 -*-
"""汽水音乐自动看广告 —— 安装程序

单文件 exe：把 payload 里的主程序 + adb 铺到安装目录，创建快捷方式、写卸载信息。
  setup.exe                 图形安装向导
  setup.exe --silent [目录]  静默安装（默认 %LOCALAPPDATA%\\Programs\\汽水音乐自动看广告）
"""
import os
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import winreg
from tkinter import filedialog, font as tkfont, ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from shortcut import create_shortcut

APP_NAME = "汽水音乐自动看广告"
APP_EXE = f"{APP_NAME}.exe"
APP_VER = "2.5"
UNINSTALL_KEY = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_NAME}"

BG = "#F7F9FC"
CARD = "#FFFFFF"
TEXT = "#101828"
MUTED = "#8A94A6"
BORDER = "#E3E8EF"
ACCENT = "#16A34A"
ACCENT_DK = "#12873D"


def base_dir():
    return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))


def payload(*parts):
    return os.path.join(base_dir(), "payload", *parts)


def default_dir():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "Programs", APP_NAME)


def desktop_dir():
    return os.path.join(os.path.expanduser("~"), "Desktop")


def startmenu_dir():
    appdata = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs")


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def write_uninstall_bat(target):
    """卸载脚本：删快捷方式 + 注册表，再把自己所在的目录一起删掉
    编码用 GBK，免得到 cmd 里中文变乱码"""
    bat = os.path.join(target, "卸载.bat")
    q = '"'
    lines = [
        "@echo off",
        "chcp 936 >nul",
        f"title 卸载 {APP_NAME}",
        "echo.",
        f"echo   正在卸载 {APP_NAME} ...",
        "echo.",
        f"del /f /q {q}%USERPROFILE%\\Desktop\\{APP_NAME}.lnk{q} 2>nul",
        f"del /f /q {q}%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\{APP_NAME}.lnk{q} 2>nul",
        f"reg delete {q}HKCU\\{UNINSTALL_KEY}{q} /f >nul 2>&1",
        "echo   已删除快捷方式与卸载信息。",
        "echo   正在清理安装目录 ...",
        # %~dp0 自带结尾反斜杠，用 -f 强制防止 rmdir 二次确认
        f"start {q}{q} /min cmd /c {q}timeout /t 2 /nobreak >nul & rmdir /s /q "
        + q + "%~dp0" + q + q,
        "exit",
        "",
    ]
    with open(bat, "w", encoding="gbk", errors="replace") as f:
        f.write("\r\n".join(lines))
    return bat


def write_registry(target, size_kb=0):
    exe = os.path.join(target, APP_EXE)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
        winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, APP_VER)
        winreg.SetValueEx(k, "Publisher", 0, winreg.REG_SZ, "本地工具")
        winreg.SetValueEx(k, "DisplayIcon", 0, winreg.REG_SZ, exe)
        winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, target)
        winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ,
                          f'"{os.path.join(target, "卸载.bat")}"')
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
        if size_kb:
            winreg.SetValueEx(k, "EstimatedSize", 0, winreg.REG_DWORD, int(size_kb))


def install(target, make_desktop=True, make_startmenu=True, log=None):
    """真正干活的部分；返回 (安装目录, 总大小)"""
    def say(msg):
        if log:
            log(msg)

    target = os.path.normpath(target)
    os.makedirs(target, exist_ok=True)
    say("复制主程序…")
    src_exe = payload(APP_EXE)
    if not os.path.isfile(src_exe):
        raise FileNotFoundError(f"安装包缺少 {APP_EXE}")
    dst_exe = os.path.join(target, APP_EXE)
    shutil.copy2(src_exe, dst_exe)

    say("复制 adb（platform-tools）…")
    src_pt = payload("platform-tools")
    if os.path.isdir(src_pt):
        shutil.copytree(src_pt, os.path.join(target, "platform-tools"), dirs_exist_ok=True)

    say("写入卸载信息…")
    write_uninstall_bat(target)
    total = sum(os.path.getsize(os.path.join(r, f))
                for r, _, fs in os.walk(target) for f in fs)
    write_registry(target, total // 1024)

    if make_desktop:
        say("创建桌面快捷方式…")
        try:
            create_shortcut(os.path.join(desktop_dir(), f"{APP_NAME}.lnk"), dst_exe,
                            workdir=target, icon=dst_exe, desc=f"{APP_NAME} v{APP_VER}")
        except Exception as e:
            say(f"桌面快捷方式创建失败（不影响使用）：{e}")

    if make_startmenu:
        say("创建开始菜单项…")
        try:
            os.makedirs(startmenu_dir(), exist_ok=True)
            create_shortcut(os.path.join(startmenu_dir(), f"{APP_NAME}.lnk"), dst_exe,
                            workdir=target, icon=dst_exe, desc=f"{APP_NAME} v{APP_VER}")
        except Exception as e:
            say(f"开始菜单创建失败（不影响使用）：{e}")

    say("完成")
    return target, total


# ------------------------- 图形安装向导 -------------------------
class SetupUI:
    def __init__(self, root):
        self.root = root
        self.installing = False
        root.title(f"{APP_NAME} 安装程序")
        root.geometry("560x400")
        root.resizable(False, False)
        root.configure(bg=BG)
        self._center()
        self._build()

    def _center(self):
        self.root.update_idletasks()
        w, h = 560, 400
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.root.geometry(f"{w}x{h}+{(sw - w) // 2}+{max(0, (sh - h) // 2 - 40)}")

    def font(self, size=10, bold=False):
        fam = "Microsoft YaHei UI" if "Microsoft YaHei UI" in tkfont.families() else "Segoe UI"
        return (fam, size, "bold") if bold else (fam, size)

    def _build(self):
        head = tk.Frame(self.root, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        head.pack(fill="x")
        tk.Label(head, text="🎵", bg=CARD, fg=ACCENT, font=self.font(20)).pack(side="left", padx=(18, 8), pady=16)
        box = tk.Frame(head, bg=CARD)
        box.pack(side="left", pady=14)
        tk.Label(box, text=f"安装 {APP_NAME}", bg=CARD, fg=TEXT, font=self.font(15, True)).pack(anchor="w")
        tk.Label(box, text=f"v{APP_VER} · 自带 Python 运行时与 adb，装完即用",
                 bg=CARD, fg=MUTED, font=self.font(9)).pack(anchor="w", pady=(2, 0))

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=18, pady=16)

        tk.Label(body, text="安装位置", bg=BG, fg=MUTED, font=self.font(9)).pack(anchor="w")
        row = tk.Frame(body, bg=BG)
        row.pack(fill="x", pady=(6, 14))
        self.var_dir = tk.StringVar(value=default_dir())
        tk.Entry(row, textvariable=self.var_dir, font=self.font(10), relief="flat",
                 bg=CARD, fg=TEXT, highlightbackground=BORDER, highlightthickness=1,
                 insertbackground=TEXT).pack(side="left", fill="x", expand=True, ipady=7, padx=(0, 8))
        tk.Button(row, text="浏览…", command=self.browse, bg=CARD, fg=TEXT, bd=0, relief="flat",
                  font=self.font(9), padx=12, pady=6, cursor="hand2",
                  activebackground="#EEF2F7").pack(side="left")

        self.v_desktop = tk.BooleanVar(value=True)
        self.v_menu = tk.BooleanVar(value=True)
        for text, var in (("创建桌面快捷方式", self.v_desktop), ("添加到开始菜单", self.v_menu)):
            tk.Checkbutton(body, text=text, variable=var, bg=BG, fg=TEXT, font=self.font(10),
                           activebackground=BG, selectcolor=CARD, bd=0).pack(anchor="w", pady=2)

        self.lbl_status = tk.Label(body, text="准备就绪，点「开始安装」即可（约 120 MB）",
                                   bg=BG, fg=MUTED, font=self.font(9), anchor="w")
        self.lbl_status.pack(fill="x", pady=(16, 6))

        style = ttk.Style()
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("qs.Horizontal.TProgressbar", troughcolor="#E8EEF6",
                        background=ACCENT, bordercolor="#E8EEF6", lightcolor=ACCENT,
                        darkcolor=ACCENT, thickness=8)
        self.bar = ttk.Progressbar(body, style="qs.Horizontal.TProgressbar", maximum=100)
        self.bar.pack(fill="x")

        foot = tk.Frame(self.root, bg=BG)
        foot.pack(fill="x", padx=18, pady=(0, 16))
        self.btn_run = tk.Button(foot, text="立即运行", command=self.run_app,
                                 bg="#EAF7EF", fg="#0B6B33", activebackground="#DCF3E5",
                                 bd=0, relief="flat", font=self.font(10, True),
                                 padx=18, pady=9, cursor="hand2")
        self.target_dir = ""
        self.btn_install = tk.Button(foot, text="开始安装", command=self.do_install,
                                     bg=ACCENT, fg="white", activebackground=ACCENT_DK,
                                     activeforeground="white", bd=0, relief="flat",
                                     font=self.font(11, True), padx=26, pady=9, cursor="hand2")
        self.btn_install.pack(side="right")

    def browse(self):
        d = filedialog.askdirectory(title="选择安装位置", initialdir=self.var_dir.get())
        if d:
            self.var_dir.set(os.path.join(d, APP_NAME) if os.path.basename(d) != APP_NAME else d)

    def say(self, msg):
        self.lbl_status.config(text=msg)

    def do_install(self):
        if self.installing:
            return
        self.installing = True
        self.btn_install.config(state="disabled", bg="#CFD8E3", text="安装中…")
        target = self.var_dir.get().strip() or default_dir()

        def run():
            try:
                self.root.after(0, lambda: self.bar.configure(value=15))
                tgt, total = install(target, self.v_desktop.get(), self.v_menu.get(),
                                     log=lambda m: self.root.after(0, self.say, m))
                for v in (55, 75, 100):
                    self.root.after(0, lambda v=v: self.bar.configure(value=v))
                    time.sleep(0.15)
                self.root.after(0, lambda: self.done(tgt, total))
            except Exception as e:
                msg = str(e)
                self.root.after(0, lambda: self.fail(msg))

        threading.Thread(target=run, daemon=True).start()

    def run_app(self):
        exe = os.path.join(self.target_dir, APP_EXE)
        try:
            subprocess.Popen([exe], cwd=self.target_dir)
            self.root.destroy()
        except Exception as e:
            self.say(f"启动失败：{e}")

    def done(self, target, total):
        self.installing = False
        self.target_dir = target
        self.say(f"安装完成，共 {human_size(total)}  ·  已创建快捷方式")
        self.btn_install.config(text="完成并退出", state="normal", bg=ACCENT,
                                command=self.root.destroy)
        self.btn_run.pack(side="right", padx=(0, 10))

    def fail(self, msg):
        self.installing = False
        self.say("安装失败：" + msg)
        self.btn_install.config(text="重试", state="normal", bg=ACCENT)


def _out(msg):
    try:
        print(msg)
    except Exception:
        pass


def silent(target):
    tgt, total = install(target, True, True, log=lambda m: _out("· " + m))
    _out(f"安装完成：{tgt}（{human_size(total)}）")
    return 0


def main():
    args = [a for a in sys.argv[1:]]
    if "--silent" in args:
        i = args.index("--silent")
        target = args[i + 1] if len(args) > i + 1 else default_dir()
        return silent(target)

    root = tk.Tk()
    try:
        root.tk.call("tk", "scaling", 1.2)
    except Exception:
        pass
    SetupUI(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
