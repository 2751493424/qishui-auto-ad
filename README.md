# 汽水音乐自动看广告

帮你在「汽水音乐」里自动走完 **金币任务 → 领时长 → 看完广告 → 领取奖励** 这一串操作，电脑和手机各一套实现。

纯 UI 自动化：只点击界面上真实存在的按钮，**不修改 App、不伪造广告观看进度、不加速播放**。
广告时长一秒都不会缩短，脚本只是替你点「领时长 / 领取成功 / 再看 N 个 / 跳过」。

## 两端对比

| | 电脑端（`qishui/`） | 安卓端（`android/`） |
|---|---|---|
| 形态 | Windows 桌面程序（PyInstaller 单文件 exe） | 手机 App（约 120 KB） |
| 界面 | HTML/CSS + WebView2，缺运行库自动退回 tkinter | 原生 Java |
| 怎么看到界面 | 截屏 + OCR / 坐标 | 无障碍服务读节点，读不到的用坐标点 |
| 需要什么 | 电脑 + adb + 数据线（无线调试也行） | 手机上装个 App，不用连电脑 |
| 适合 | 想看着它跑、随时改配置 | 挂着睡觉刷 |

两端的设置项基本一致：广告静音、暂停音乐、自动跳过、亮度压到最低、自动拉起、前台守卫、节奏随机化、真人痕迹、轮休。

## 目录

```
qishui/                电脑端
  qishui_web.py        WebView2 界面版主程序
  qishui_auto.py       自动化核心（OCR + 点击）
  qishui_gui.py        经典 tkinter 界面（WebView2 不可用时兜底）
  ui/                  界面（index.html / style.css / app.js / icon.png）
  installer/           安装程序（把主程序 + adb 铺到安装目录、建快捷方式、写卸载项）
android/               安卓端
  src/                 Java 源码（无障碍服务 + 引擎 + 界面）
  res/                 图标等资源（由 design/ 生成）
  build.py             不用 Gradle 的构建脚本：aapt2 → javac → d8 → 对齐 → 签名
design/                图标生成（一张母版出电脑 .ico 和安卓自适应图标）
generated-images/      图标候选稿
```

各自的使用、构建、踩坑记录看子目录里的 README：

- [qishui/README.md](qishui/README.md) —— 电脑端安装、绿色版、重新打包 exe
- [android/README.md](android/README.md) —— 安卓端构建、真机调试、无障碍与音量的坑

## 快速开始

**电脑端**（需要 Python 3.10+ 和 adb）：

```bash
pip install -r qishui/requirements.txt
python qishui/qishui_web.py
```

**安卓端**（需要 Android SDK 的 build-tools 和 platform，不需要 Gradle）：

```bash
python android/build.py        # 产物：android/out/qishui-helper.apk
adb install -r android/out/qishui-helper.apk
```

装好后在手机「设置 → 无障碍」里开启「汽水助手」（服务藏在「已下载的应用」里），
回 App 点「开始运行」即可；没开无障碍时点开始会自动跳到设置页。

## 应用图标

电脑和手机用同一套（汽水杯 + 循环箭头，薄荷绿）。母版在 `design/icon/icon_source.png`，
跑一遍脚本就会同时生成 `qishui/app.ico`、`qishui/ui/icon.png` 和安卓的自适应图标：

```bash
python design/make_icons.py
```

## 已知限制

- 汽水音乐的界面文案、按钮位置会随版本变。失效时改 `qishui/qishui_auto.py` 顶部的配置区，
  或安卓端的 `MainActivity` / `Engine` 里的目标文字。
- 无障碍通道读不到 Flutter 自绘的按钮（金币任务页就是个全屏自绘容器），
  「领时长」只能按坐标点，换机型可能需要标定一次。
- 反复给汽水音乐发「暂停」媒体键，会让它把自己的音轨音量降到 0（界面在播但没声音），
  所以「暂停音乐」默认关闭，详见 `android/README.md`。

## 下载现成安装包

不想自己编译的话，到 [Releases](../../releases/latest) 页面下载：

| 文件 | 说明 |
|---|---|
| `qishui-auto-ad-2.5-setup.exe` | 电脑端安装程序，约 134 MB（含 adb、OCR 模型） |
| `qishui-auto-ad-2.5-win64.exe` | 电脑端绿色版，单文件双击即用，约 117 MB |
| `qishui-helper-0.8-android.apk` | 安卓端，约 120 KB（装完要在系统设置里开启无障碍） |

Windows 版免管理员权限；安装程序会建桌面快捷方式、写卸载项。

## 声明

仅供个人学习和技术研究使用。自动化操作第三方 App 可能违反其用户协议，账号风险自负；
请遵守平台规则，不要用于批量、商业或盈利目的。

## 许可证

本项目采用 [GNU General Public License v3.0](LICENSE) 授权，Copyright (C) 2026 FrostStone。

你可以自由使用、修改、分发，但**分发时必须同样以 GPL-3.0 开放源代码**并保留版权声明；
本软件不含任何担保。完整条款见 [LICENSE](LICENSE)。
