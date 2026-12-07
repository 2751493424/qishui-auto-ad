package com.qishui.helper;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;

import java.util.ArrayList;
import java.util.List;

public class MainActivity extends Activity {

    private static final int C_BG = Color.rgb(246, 248, 251);
    private static final int C_CARD = Color.WHITE;
    private static final int C_TEXT = Color.rgb(16, 24, 40);
    private static final int C_SUB = Color.rgb(122, 132, 148);
    private static final int C_ACCENT = Color.rgb(22, 163, 74);
    private static final int C_DANGER = Color.rgb(220, 38, 38);

    private Store store;
    private Injector injector;

    private final Handler ui = new Handler(Looper.getMainLooper());
    private final List<View> lockables = new ArrayList<>();

    private TextView tvPhase;
    private TextView tvStats;
    private TextView tvChan;
    private TextView logView;
    private Button btnRun;
    private ScrollView logScroll;

    private boolean askedNoti = false;
    /** 用户点了开始、但无障碍没开 → 已经把他送去设置页，回来要复检一次 */
    private boolean waitingA11y = false;
    private long elapsedMs = 0;
    private long workElapsedMs = 0;
    private String lastPhase = "";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        try {
            getWindow().setStatusBarColor(C_BG);
            if (android.os.Build.VERSION.SDK_INT >= 30) {
                getWindow().getInsetsController().setSystemBarsAppearance(
                        android.view.WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS,
                        android.view.WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS);
            } else {
                getWindow().getDecorView().setSystemUiVisibility(
                        android.view.View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR);
            }
        } catch (Throwable ignore) {
        }
        store = new Store(this);
        // 上次静音后进程被强杀的话，媒体音量会停在 10%，这里补还原
        SysCtl.restoreVolumeIfNeeded(this);
        showLastCrash();
        if (store.channel().isEmpty()) {
            showPicker();
        } else {
            showMain();
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        syncFromService();
        // 无障碍可能是在设置里被打开/关掉的，每次回到界面都刷新徽标
        refreshChan();
        // 从无障碍设置页回来：再给一句明确的结果，别让用户自己猜到底开没开
        if (waitingA11y) {
            waitingA11y = false;
            toast(a11yOn() ? "无障碍已开启，可以点开始运行了" : "「汽水助手」的无障碍还没打开");
        }
        if (!askedNoti && android.os.Build.VERSION.SDK_INT >= 33) {
            askedNoti = true;
            if (checkSelfPermission("android.permission.POST_NOTIFICATIONS")
                    != android.content.pm.PackageManager.PERMISSION_GRANTED) {
                try {
                    requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 2001);
                } catch (Throwable ignore) {
                }
            }
        }
    }

    @Override
    protected void onDestroy() {
        // 引擎跑在 RunService 里，Activity 退出不影响它
        super.onDestroy();
    }

    /** 上次闪退的话，把堆栈直接摆在屏幕上，方便截图反馈 */
    private void showLastCrash() {
        String txt = App.lastCrash(this);
        if (txt == null) {
            return;
        }
        App.clearCrash(this);
        TextView tv = new TextView(this);
        tv.setText(txt);
        tv.setTextSize(9.5f);
        tv.setTextIsSelectable(true);
        tv.setTypeface(Typeface.MONOSPACE);
        ScrollView sc = new ScrollView(this);
        sc.addView(tv);
        new AlertDialog.Builder(this)
                .setTitle("上次崩溃的堆栈（已保存，发我可定位）")
                .setView(sc)
                .setPositiveButton("知道了", null)
                .show();
    }

    // ---------------------------------------------------------- 通道选择
    private void showPicker() {
        lockables.clear();
        ScrollView sc = new ScrollView(this);
        sc.setBackgroundColor(C_BG);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(18), dp(28), dp(18), dp(18));
        sc.addView(root, new ScrollView.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        TextView h = new TextView(this);
        h.setText("汽水助手");
        h.setTextSize(24);
        h.setTypeface(null, Typeface.BOLD);
        h.setTextColor(C_TEXT);
        root.addView(h);

        TextView s = new TextView(this);
        s.setText("选一套通道。两套功能完全一样，区别只在「怎么看见按钮、怎么点」。");
        s.setTextSize(12.5f);
        s.setTextColor(C_SUB);
        s.setPadding(0, dp(6), 0, dp(20));
        root.addView(s);

        root.addView(card("通道一 · 无障碍", "不用装任何东西，系统自带",
                new String[]{"直接读到按钮文字，最准", "点击用系统手势，10 ms 级",
                        "代价：系统设置里能看到这个服务（可一键停用）"},
                v -> chooseChannel("a11y")));

        root.addView(card("通道二 · Shizuku", "需要装 Shizuku 并用无线调试启动",
                new String[]{"ADB 级权限，注入来源是 shell", "截图 + 点击，和电脑版同一套机制",
                        "代价：每次手机重启要重新激活 Shizuku"},
                v -> chooseChannel("shizuku")));

        setContentView(sc);      // ← 之前漏了这句，界面建好却没挂上去，所以是空白
    }

    private View card(String title, String sub, String[] points, View.OnClickListener click) {
        LinearLayout c = new LinearLayout(this);
        c.setOrientation(LinearLayout.VERTICAL);
        c.setBackgroundColor(C_CARD);
        c.setPadding(dp(16), dp(16), dp(16), dp(16));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.bottomMargin = dp(12);
        c.setLayoutParams(lp);
        c.setOnClickListener(click);

        TextView t = new TextView(this);
        t.setText(title);
        t.setTextSize(16);
        t.setTypeface(null, Typeface.BOLD);
        t.setTextColor(C_TEXT);
        c.addView(t);

        TextView s = new TextView(this);
        s.setText(sub);
        s.setTextSize(12);
        s.setTextColor(C_ACCENT);
        s.setPadding(0, dp(3), 0, dp(8));
        c.addView(s);

        for (String p : points) {
            TextView b = new TextView(this);
            b.setText("· " + p);
            b.setTextSize(12);
            b.setTextColor(C_SUB);
            b.setPadding(0, dp(2), 0, dp(2));
            c.addView(b);
        }
        return c;
    }

    private void chooseChannel(String ch) {
        store.setChannel(ch);
        showMain();
    }

    // ---------------------------------------------------------- 主界面
    private void showMain() {
        lockables.clear();
        boolean a11y = "a11y".equals(store.channel());
        injector = a11y ? new A11yInjector(this, store) : new ShizukuInjector(this, store);

        ScrollView outer = new ScrollView(this);
        outer.setBackgroundColor(C_BG);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(16), dp(18), dp(16), dp(16));
        outer.addView(root, new ScrollView.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        setContentView(outer);

        // 顶部
        LinearLayout head = new LinearLayout(this);
        head.setOrientation(LinearLayout.HORIZONTAL);
        head.setGravity(Gravity.CENTER_VERTICAL);
        root.addView(head);

        TextView title = new TextView(this);
        title.setText("汽水助手");
        title.setTextSize(19);
        title.setTypeface(null, Typeface.BOLD);
        title.setTextColor(C_TEXT);
        head.addView(title);

        tvChan = new TextView(this);
        tvChan.setText(a11y ? "无障碍" : "Shizuku");
        tvChan.setTextSize(11);
        tvChan.setTextColor(C_ACCENT);
        tvChan.setPadding(dp(8), dp(2), dp(8), dp(2));
        LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        clp.leftMargin = dp(8);
        head.addView(tvChan, clp);
        tvChan.setOnClickListener(v -> {
            // 点徽标也能直接去设置页（无障碍没开时最好找的入口）
            if ("a11y".equals(store.channel()) && !a11yOn()) {
                waitingA11y = true;
                openA11ySettings();
            }
        });
        refreshChan();

        TextView switchCh = new TextView(this);
        switchCh.setText("切换");
        switchCh.setTextSize(11);
        switchCh.setTextColor(C_SUB);
        switchCh.setPadding(dp(10), dp(4), dp(4), dp(4));
        LinearLayout.LayoutParams slp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        slp.leftMargin = dp(8);
        switchCh.setLayoutParams(slp);
        head.addView(switchCh);
        switchCh.setOnClickListener(v -> {
            if (RunService.isRunning()) {
                toast("先停止再切换通道");
                return;
            }
            store.setChannel("");
            showPicker();
        });

        // 状态 + 主按钮
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout.LayoutParams rlp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        rlp.topMargin = dp(10);
        root.addView(row, rlp);

        btnRun = new Button(this);
        btnRun.setText("开始运行");
        btnRun.setTextSize(15);
        btnRun.setAllCaps(false);
        stylePrimary(btnRun, C_ACCENT);
        btnRun.setOnClickListener(v -> toggleRun());
        row.addView(btnRun, new LinearLayout.LayoutParams(dp(150), dp(52)));

        LinearLayout st = new LinearLayout(this);
        st.setOrientation(LinearLayout.VERTICAL);
        st.setPadding(dp(14), 0, 0, 0);
        row.addView(st);

        tvPhase = new TextView(this);
        tvPhase.setText("空闲");
        tvPhase.setTextSize(13);
        tvPhase.setTextColor(C_SUB);
        st.addView(tvPhase);

        tvStats = new TextView(this);
        tvStats.setText("00:00:00");
        tvStats.setTextSize(25);
        tvStats.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        tvStats.setTextColor(C_TEXT);
        st.addView(tvStats);

        // 统计
        TextView ads = addStatLine(root, "已领广告 0 · 点击 0 · 已休息 0");
        this.statLine = ads;

        // 开关
        addSection(root, "运行设置");
        addSwitch(root, "mute", "广告静音", "默认关：压到 10% 音量后汽水会判定「音量过低」停止计时，领时长失效、可能连声音都没了", false);
        addSwitch(root, "pause", "暂停音乐", "默认关：反复发暂停键后汽水可能把自己音轨静音（界面在播但没声音）", false);
        addSwitch(root, "skip", "自动点「跳过」", "提前跳可能拿不到奖励", true);
        addSwitch(root, "dim", "亮度压到最低", "需要「修改系统设置」权限", false);
        addSwitch(root, "launch", "自动打开汽水音乐", "不在前台就拉起", true);
        addSwitch(root, "guard", "前台守卫", "切到别的 App 就暂停点击", true);
        addSwitch(root, "jitter", "节奏随机化", "轮询 / 冷却 / 轮休都抖动", true);
        addSwitch(root, "human", "真人痕迹", "点击前犹豫 + 偶尔发呆", true);

        addSection(root, "轮休");
        LinearLayout rot = new LinearLayout(this);
        rot.setOrientation(LinearLayout.HORIZONTAL);
        rot.setGravity(Gravity.CENTER_VERTICAL);
        root.addView(rot);
        addSwitchInline(rot, "rotate", "开启  ", true);
        rot.addView(numField("work", 30));
        rot.addView(label("  分钟 → 休息  "));
        rot.addView(numField("rest", 5));
        rot.addView(label("  分钟"));

        if (!a11y) {
            addSection(root, "Shizuku 授权");
            TextView shNote = new TextView(this);
            shNote.setText("第一次用要点「申请权限」，在 Shizuku 的弹窗里选允许。");
            shNote.setTextSize(11.5f);
            shNote.setTextColor(C_SUB);
            root.addView(shNote);

            LinearLayout shRow = new LinearLayout(this);
            shRow.setOrientation(LinearLayout.HORIZONTAL);
            LinearLayout.LayoutParams shlp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, dp(44));
            shlp.topMargin = dp(6);
            root.addView(shRow, shlp);

            Button btnPerm = new Button(this);
            btnPerm.setText("申请 Shizuku 权限");
            btnPerm.setAllCaps(false);
            btnPerm.setTextSize(12);
            styleGhost(btnPerm);
            btnPerm.setOnClickListener(v -> {
                try {
                    if (!rikka.shizuku.Shizuku.pingBinder()) {
                        toast("Shizuku 没在运行，先去 Shizuku App 里启动");
                        pushLog("Shizuku 服务未运行");
                        return;
                    }
                    rikka.shizuku.Shizuku.addRequestPermissionResultListener((code, grant) -> ui.post(() -> {
                        pushLog("Shizuku 授权：" + (grant == android.content.pm.PackageManager.PERMISSION_GRANTED
                                ? "已允许" : "被拒绝"));
                        toast(grant == android.content.pm.PackageManager.PERMISSION_GRANTED
                                ? "授权成功" : "被拒绝");
                    }));
                    rikka.shizuku.Shizuku.requestPermission(1001);
                } catch (Throwable t) {
                    pushLog("请求权限失败: " + t);
                }
            });
            shRow.addView(btnPerm, new LinearLayout.LayoutParams(0, dp(44), 1f));

            Button btnShSelf = new Button(this);
            btnShSelf.setText("Shizuku 自检");
            btnShSelf.setAllCaps(false);
            btnShSelf.setTextSize(12);
            styleGhost(btnShSelf);
            btnShSelf.setOnClickListener(v -> shizukuTest());
            LinearLayout.LayoutParams slp2 = new LinearLayout.LayoutParams(0, dp(44), 1f);
            slp2.leftMargin = dp(8);
            shRow.addView(btnShSelf, slp2);

        }

        // 只有 Shizuku 通道需要标定；无障碍是读节点，不需要
        if (!a11y) {
        addSection(root, "标定三个按钮的位置");
        TextView note = new TextView(this);
        note.setText(Sh.ready()
                ? "点「开始标定」，会截一张当前屏幕，你在图上依次点【免费听】【领取奖励】【领取成功✕】。"
                : "没有 Shizuku 时截不了屏：请先按「音量下+电源」截一张汽水音乐的图，再点「从相册选截图」。");
        note.setTextSize(11.5f);
        note.setTextColor(C_SUB);
        root.addView(note);

        Button cal = new Button(this);
        cal.setText(Sh.ready() ? "开始标定（自动截屏）" : "从相册选截图");
        cal.setAllCaps(false);
        cal.setTextSize(13);
        styleGhost(cal);
        LinearLayout.LayoutParams cl = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(44));
        cl.topMargin = dp(8);
        root.addView(cal, cl);
        cal.setOnClickListener(v -> startCalibration());

        TextView markState = new TextView(this);
        markState.setText(store.hasMarks() ? "已标定 ✓（可重新标定覆盖）" : "还没标定");
        markState.setTextSize(11);
        markState.setTextColor(store.hasMarks() ? C_ACCENT : C_SUB);
        markState.setPadding(0, dp(4), 0, 0);
        root.addView(markState);

        Button perm = new Button(this);
        perm.setText("授予「修改系统设置」（压亮度用）");
        perm.setAllCaps(false);
        perm.setTextSize(12);
        styleGhost(perm);
        LinearLayout.LayoutParams pl = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(40));
        pl.topMargin = dp(6);
        root.addView(perm, pl);
        perm.setOnClickListener(v -> {
            try {
                Intent i = new Intent(Settings.ACTION_MANAGE_WRITE_SETTINGS,
                        Uri.parse("package:" + getPackageName()));
                startActivity(i);
            } catch (Throwable t) {
                toast("打开设置失败");
            }
        });
        }

        // 领时长是自绘按钮，无障碍读不到，靠坐标；别的机型点不中时在这里标定一次
        Button leadCal = new Button(this);
        leadCal.setText("标定「领时长」位置（点不中广告时用）");
        leadCal.setAllCaps(false);
        leadCal.setTextSize(12);
        styleGhost(leadCal);
        LinearLayout.LayoutParams lcl = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(42));
        lcl.topMargin = dp(8);
        root.addView(leadCal, lcl);
        leadCal.setOnClickListener(v -> startLeadCalibration());

        Button grab = new Button(this);
        grab.setText("抓取汽水音乐界面（无障碍真实能读到什么）");
        grab.setAllCaps(false);
        grab.setTextSize(12);
        styleGhost(grab);
        LinearLayout.LayoutParams glp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(42));
        glp.topMargin = dp(14);
        root.addView(grab, glp);
        grab.setOnClickListener(v -> grabTargetScreen());

        Button diag = new Button(this);
        diag.setText("诊断一下（把下面这段发我）");
        diag.setAllCaps(false);
        diag.setTextSize(12);
        styleGhost(diag);
        LinearLayout.LayoutParams dlp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(42));
        dlp.topMargin = dp(14);
        root.addView(diag, dlp);
        diag.setOnClickListener(v -> diagnose());

        // 日志
        addSection(root, "运行日志");
        logView = new TextView(this);
        logView.setTextSize(10.5f);
        logView.setTextColor(Color.rgb(40, 52, 68));
        logView.setTypeface(Typeface.MONOSPACE);
        logView.setBackgroundColor(Color.rgb(236, 241, 247));
        logView.setPadding(dp(10), dp(10), dp(10), dp(10));
        logView.setTextIsSelectable(true);
        logView.setFocusable(false);          // 不然外层 ScrollView 会自动滚到它，把标题顶出去
        logScroll = new ScrollView(this);
        logScroll.addView(logView);
        LinearLayout.LayoutParams llp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(150));
        llp.topMargin = dp(6);
        root.addView(logScroll, llp);

        pushLog("通道：" + injector.name() + (injector.ready() ? " · 就绪" : " · " + injector.hint()));
        outer.post(() -> outer.scrollTo(0, 0));
        startLogPump();
        syncFromService();
    }

    private TextView statLine;

    // ---------------------------------------------------------- 控件小工具
    private void addSection(LinearLayout root, String title) {
        TextView t = new TextView(this);
        t.setText(title);
        t.setTextSize(12.5f);
        t.setTypeface(null, Typeface.BOLD);
        t.setTextColor(C_ACCENT);
        t.setPadding(0, dp(14), 0, dp(2));
        root.addView(t);
    }

    private TextView addStatLine(LinearLayout root, String text) {
        TextView t = new TextView(this);
        t.setText(text);
        t.setTextSize(12);
        t.setTextColor(C_SUB);
        t.setPadding(0, dp(12), 0, 0);
        root.addView(t);
        return t;
    }

    private void addSwitch(LinearLayout root, String key, String title, String sub, boolean def) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(0, dp(3), 0, dp(3));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        root.addView(row, lp);

        LinearLayout texts = new LinearLayout(this);
        texts.setOrientation(LinearLayout.VERTICAL);
        row.addView(texts, new LinearLayout.LayoutParams(0,
                ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

        TextView t = new TextView(this);
        t.setText(title);
        t.setTextSize(13.5f);
        t.setTextColor(C_TEXT);
        texts.addView(t);

        TextView s = new TextView(this);
        s.setText(sub);
        s.setTextSize(11);
        s.setTextColor(C_SUB);
        texts.addView(s);

        Switch sw = new Switch(this);
        sw.setChecked(store.flag(key, def));
        sw.setPadding(0, 0, dp(6), 0);
        sw.setOnCheckedChangeListener((b, v) -> {
            store.setFlag(key, v);
            // 压亮度靠「修改系统设置」权限，没授权就当场把授权页打开，别等跑起来才发现没生效
            if (v && "dim".equals(key) && !SysCtl.canWriteSettings(this)) {
                toast("压亮度需要「修改系统设置」权限，已打开授权页");
                openWriteSettings();
            }
        });
        row.addView(sw);
        lockables.add(sw);
    }

    /** 跳「修改系统设置」授权页（压亮度用） */
    private void openWriteSettings() {
        try {
            Intent i = new Intent(Settings.ACTION_MANAGE_WRITE_SETTINGS,
                    Uri.parse("package:" + getPackageName()));
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(i);
        } catch (Throwable t) {
            toast("请手动打开：设置 → 应用 → 汽水助手 → 修改系统设置");
        }
    }

    private void addSwitchInline(LinearLayout parent, String key, String title, boolean def) {
        Switch sw = new Switch(this);
        sw.setText(title);
        sw.setTextSize(12);
        sw.setTextColor(C_SUB);
        sw.setChecked(store.flag(key, def));
        sw.setOnCheckedChangeListener((b, v) -> store.setFlag(key, v));
        parent.addView(sw);
        lockables.add(sw);
    }

    private TextView label(String s) {
        TextView t = new TextView(this);
        t.setText(s);
        t.setTextSize(11.5f);
        t.setTextColor(C_SUB);
        return t;
    }

    private EditText numField(String key, int def) {
        EditText e = new EditText(this);
        e.setText(String.valueOf(store.num(key, def)));
        e.setTextSize(13);
        e.setGravity(Gravity.CENTER);
        e.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);
        e.setBackgroundColor(Color.rgb(238, 243, 249));
        e.setPadding(dp(6), dp(4), dp(6), dp(4));
        e.setLayoutParams(new LinearLayout.LayoutParams(dp(54), dp(38)));
        e.addTextChangedListener(new android.text.TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int a, int b, int c) {
            }

            @Override
            public void onTextChanged(CharSequence s, int a, int b, int c) {
            }

            @Override
            public void afterTextChanged(android.text.Editable s) {
                try {
                    store.setNum(key, Integer.parseInt(s.toString().trim()));
                } catch (Throwable ignore) {
                }
            }
        });
        lockables.add(e);
        return e;
    }

    private void stylePrimary(Button b, int color) {
        b.setBackgroundColor(color);
        b.setTextColor(Color.WHITE);
    }

    private void styleGhost(Button b) {
        b.setBackgroundColor(Color.rgb(238, 243, 249));
        b.setTextColor(C_TEXT);
    }

    // ---------------------------------------------------------- 运行控制
    private void toggleRun() {
        if (RunService.isRunning()) {
            RunService.stopNow();
            btnRun.setText("停止中…");
            return;
        }
        if (injector == null) {
            return;
        }
        // 无障碍没开就先把人送到设置页，别只弹一句"去设置里开"让用户自己找
        if ("a11y".equals(store.channel()) && !a11yOn()) {
            waitingA11y = true;
            refreshChan();
            pushLog("无障碍没开 → 已打开无障碍设置；多数机型在「已下载的应用」里，开启后回来再点开始");
            toast("已打开无障碍设置：找到「汽水助手」并打开开关");
            openA11ySettings();
            return;
        }
        if (!injector.ready()) {
            toast(injector.hint());
            pushLog("通道未就绪：" + injector.hint());
            return;
        }
        if (!"a11y".equals(store.channel()) && !store.hasMarks()) {
            toast("先做一次标定");
            pushLog("Shizuku 通道需要先标定三个按钮的位置");
            return;
        }
        Intent svc = new Intent(this, RunService.class);
        if (android.os.Build.VERSION.SDK_INT >= 26) {
            startForegroundService(svc);
        } else {
            startService(svc);
        }
        btnRun.setText("停止");
        stylePrimary(btnRun, C_DANGER);
        setLocked(true);
        tvPhase.setText("启动中…");
        // 关键：先拉起汽水音乐，给它足够时间到前台，助手再退后台。
        // 旧写法 600ms 就 moveTaskToBack，汽水没起来就停在桌面。
        // bringApp 已加固（明确 ComponentName、去掉 RESET_TASK_IF_NEEDED）；
        // 这里延到 1.5s，并在退后台后补拉一次兜底（此时助手已不在前台，不会再互相盖）。
        SysCtl.bringApp(this);
        ui.postDelayed(() -> {
            moveTaskToBack(true);
            // 退到后台后再补拉一次：确保汽水在最上层，而不是停在桌面
            ui.postDelayed(() -> SysCtl.bringApp(getApplicationContext()), 700);
        }, 1500);
    }

    private void setLocked(boolean locked) {
        for (View v : lockables) {
            v.setEnabled(!locked);
        }
    }

    // ---------------------------------------------------------- 无障碍开关

    /**
     * 无障碍服务是否已被系统启用。
     * 先看服务实例，再退回看设置项 ENABLED_ACCESSIBILITY_SERVICES ——
     * 用户刚在设置页打开、服务还没绑定时，实例是 null，但设置项已经写了，这时不能算"没开"。
     */
    private boolean a11yOn() {
        if (QsA11yService.ready()) {
            return true;
        }
        try {
            String cur = Settings.Secure.getString(getContentResolver(),
                    Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES);
            if (cur == null || cur.isEmpty()) {
                return false;
            }
            String pkg = getPackageName();
            return cur.contains(pkg + "/" + QsA11yService.class.getName())
                    || cur.contains(pkg + "/.QsA11yService")
                    || cur.contains(pkg + "/" + pkg);
        } catch (Throwable t) {
            return false;
        }
    }

    /** 顶部通道徽标：无障碍没开时标红，别让人以为已经就绪 */
    private void refreshChan() {
        if (tvChan == null || store == null) {
            return;
        }
        boolean a11y = "a11y".equals(store.channel());
        if (a11y && !a11yOn()) {
            tvChan.setText("无障碍 未开启");
            tvChan.setTextColor(C_DANGER);
        } else {
            tvChan.setText(a11y ? "无障碍" : "Shizuku");
            tvChan.setTextColor(C_ACCENT);
        }
    }

    /**
     * 打开无障碍设置。优先直达本服务的详情页，不支持就退到无障碍列表，
     * 再不行退到本应用详情页；都失败才提示手动路径。
     */
    private void openA11ySettings() {
        String pkg = getPackageName();
        try {
            Intent i = new Intent("android.settings.ACCESSIBILITY_DETAILS_SETTINGS");
            i.setData(Uri.parse("package:" + pkg));
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            if (i.resolveActivity(getPackageManager()) != null) {
                startActivity(i);
                return;
            }
        } catch (Throwable ignore) {
        }
        try {
            Intent i = new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS);
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(i);
            return;
        } catch (Throwable ignore) {
        }
        try {
            Intent i = new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + pkg));
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(i);
            return;
        } catch (Throwable ignore) {
        }
        toast("请手动打开：设置 → 无障碍 → 汽水助手");
    }

    // ---------------------------------------------------------- 日志
    private void pushLog(String line) {
        RunService.log(line);
    }

    private void startLogPump() {
        ui.postDelayed(new Runnable() {
            @Override
            public void run() {
                if (logView != null) {
                    String txt = RunService.logs();
                    if (logView.getText().length() != txt.length()) {
                        logView.setText(txt);
                        if (logScroll != null) {
                            logScroll.post(() -> logScroll.fullScroll(View.FOCUS_DOWN));
                        }
                    }
                }
                syncFromService();
                ui.postDelayed(this, 700);
            }
        }, 300);
    }

    /** 从 Service 拉运行状态，刷新按钮/统计/阶段 */
    private void syncFromService() {
        if (btnRun == null || tvStats == null || tvPhase == null) {
            return;   // 还在通道选择页，主界面控件没建出来
        }
        boolean running = RunService.isRunning();
        if (running) {
            if (!"停止".contentEquals(btnRun.getText())) {
                btnRun.setText("停止");
                stylePrimary(btnRun, C_DANGER);
                setLocked(true);
            }
            if (statLine != null) {
                statLine.setText("已领广告 " + RunService.sAds + " · 点击 " + RunService.sClicks
                        + " · 已休息 " + RunService.sRests);
            }
            tvStats.setText(clock(RunService.sElapsed));
            if (!RunService.sPhase.equals(lastPhase)) {
                lastPhase = RunService.sPhase;
                tvPhase.setText(RunService.sPhase);
                tvPhase.setTextColor("运行中".equals(RunService.sPhase) ? C_ACCENT : C_SUB);
            }
        } else if ("停止".contentEquals(btnRun.getText()) || "停止中…".contentEquals(btnRun.getText())) {
            btnRun.setText("开始运行");
            stylePrimary(btnRun, C_ACCENT);
            setLocked(false);
            tvPhase.setText("空闲");
            tvPhase.setTextColor(C_SUB);
        }
    }


    // ---------------------------------------------------------- 标定（截屏 → 图上点）
    private static final int REQ_PICK_IMG = 3001;
    private static final int REQ_PICK_LEAD = 3002;

    /** 标定「领时长」：截一张金币页的图，在上面点一下按钮。无障碍通道没有截屏能力，走相册。 */
    private void startLeadCalibration() {
        toast("先截一张金币任务页的图，再在相册里选它");
        try {
            Intent i = new Intent(Intent.ACTION_PICK,
                    android.provider.MediaStore.Images.Media.EXTERNAL_CONTENT_URI);
            startActivityForResult(i, REQ_PICK_LEAD);
        } catch (Throwable t) {
            toast("打不开相册：" + t);
        }
    }

    private void startCalibration() {
        if (!Sh.ready()) {
            try {
                Intent i = new Intent(Intent.ACTION_PICK,
                        android.provider.MediaStore.Images.Media.EXTERNAL_CONTENT_URI);
                startActivityForResult(i, REQ_PICK_IMG);
                toast("选一张你刚截的汽水音乐截图");
            } catch (Throwable t) {
                toast("打不开相册：" + t);
            }
            return;
        }
        toast("正在截屏…");
        new Thread(() -> {
            try {
                byte[] png = Sh.screenshot();
                Bitmap bmp = BitmapFactory.decodeByteArray(png, 0, png.length);
                if (bmp == null) {
                    ui.post(() -> toast("截图解码失败"));
                    return;
                }
                ui.post(() -> {
                    final AlertDialog[] holder = new AlertDialog[1];
                    MarkView mv = new MarkView(bmp, () -> {
                        if (holder[0] != null) {
                            holder[0].dismiss();
                        }
                        toast("标定完成");
                        pushLog("标定完成：免费听 / 领取奖励 / 领取成功 三个点已记录");
                    });
                    holder[0] = new AlertDialog.Builder(MainActivity.this)
                            .setTitle("标定：依次点三个按钮")
                            .setView(mv)
                            .setNegativeButton("取消", null)
                            .create();
                    holder[0].show();
                });
            } catch (Throwable t) {
                ui.post(() -> toast("截图失败：" + t));
            }
        }).start();
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        if ((req != REQ_PICK_IMG && req != REQ_PICK_LEAD)
                || res != RESULT_OK || data == null || data.getData() == null) {
            return;
        }
        try {
            Bitmap bmp = android.provider.MediaStore.Images.Media
                    .getBitmap(getContentResolver(), data.getData());
            if (bmp == null) {
                toast("这张图读不出来");
                return;
            }
            if (req == REQ_PICK_LEAD) {
                showLeadMarkDialog(bmp);
            } else {
                showMarkDialog(bmp);
            }
        } catch (Throwable t) {
            toast("读取图片失败：" + t);
        }
    }

    /** 单点标定「领时长」：图上点一下，比例存进 Store.leadPoint */
    private void showLeadMarkDialog(Bitmap bmp) {
        final AlertDialog[] holder = new AlertDialog[1];
        MarkView mv = new MarkView(bmp, () -> {
            if (holder[0] != null) {
                holder[0].dismiss();
            }
            toast("领时长位置已标定");
            pushLog("领时长位置已标定，下次进广告用这个坐标");
        }, new String[]{"lead"}, new String[]{"在图上点一下【领时长】按钮"});
        holder[0] = new AlertDialog.Builder(this)
                .setTitle("标定领时长：截的是金币任务页的图")
                .setView(mv)
                .setNegativeButton("取消", null)
                .create();
        holder[0].show();
    }

    private void showMarkDialog(Bitmap bmp) {
        final AlertDialog[] holder = new AlertDialog[1];
        MarkView mv = new MarkView(bmp, () -> {
            if (holder[0] != null) {
                holder[0].dismiss();
            }
            toast("标定完成");
            pushLog("标定完成：免费听 / 领取奖励 / 领取成功 三个点已记录");
            showMain();
        });
        holder[0] = new AlertDialog.Builder(this)
                .setTitle("标定：依次点三个按钮")
                .setView(mv)
                .setNegativeButton("取消", null)
                .create();
        holder[0].show();
    }

    /** 显示截图，用户在图上的点击换算成屏幕比例存起来 */
    private class MarkView extends View {
        interface OnDone {
            void onDone();
        }

        private final Bitmap bmp;
        private final OnDone onDone;
        private final String[] names;
        private final String[] tips;
        private final RectF dst = new RectF();
        private int step = 0;
        private final Paint p = new Paint(Paint.ANTI_ALIAS_FLAG);

        MarkView(Bitmap b, OnDone done) {
            this(b, done, new String[]{"free", "reward", "claim"},
                    new String[]{"点一下【免费听】按钮", "点一下【领取奖励】按钮",
                            "点一下【领取成功】右侧的 ✕"});
        }

        /** 通用构造：names/tips 决定要标几个点（单点模式用来标「领时长」） */
        MarkView(Bitmap b, OnDone done, String[] names, String[] tips) {
            super(MainActivity.this);
            bmp = b;
            onDone = done;
            this.names = names;
            this.tips = tips;
            setBackgroundColor(Color.BLACK);
            setMinimumHeight(dp(520));
        }

        private void layout() {
            float vw = getWidth();
            float vh = getHeight();
            float scale = Math.min(vw / bmp.getWidth(), vh / bmp.getHeight());
            float w = bmp.getWidth() * scale;
            float h = bmp.getHeight() * scale;
            dst.set((vw - w) / 2, (vh - h) / 2, (vw + w) / 2, (vh + h) / 2);
        }

        @Override
        protected void onDraw(Canvas c) {
            layout();
            c.drawBitmap(bmp, null, dst, null);
            p.setColor(Color.argb(200, 16, 24, 40));
            c.drawRect(0, 0, getWidth(), dp(56), p);
            p.setColor(Color.WHITE);
            p.setTextSize(dp(15));
            c.drawText(tips[step], dp(14), dp(34), p);
            p.setColor(C_ACCENT);
            p.setTextSize(dp(12));
            c.drawText("（" + (step + 1) + "/" + names.length + "）",
                    getWidth() - dp(54), dp(34), p);
        }

        @Override
        public boolean onTouchEvent(MotionEvent e) {
            if (e.getAction() != MotionEvent.ACTION_UP) {
                return true;
            }
            layout();
            float rx = (e.getX() - dst.left) / dst.width();
            float ry = (e.getY() - dst.top) / dst.height();
            if (rx < 0 || rx > 1 || ry < 0 || ry > 1) {
                return true;
            }
            store.setMark(names[step], rx, ry);
            step++;
            if (step >= names.length) {
                if (onDone != null) {
                    onDone.onDone();
                }
                return true;
            }
            invalidate();
            return true;
        }
    }

    /** Shizuku 通道自检：shell 身份 / 前台 / 截图字节 */
    private void shizukuTest() {
        pushLog("---- Shizuku 自检 ----");
        new Thread(() -> {
            if (!Sh.ready()) {
                pushLog("Shizuku 未就绪");
                return;
            }
            pushLog("shell: " + Sh.uid());
            pushLog("前台: " + Sh.foreground());
            try {
                long t0 = System.currentTimeMillis();
                byte[] png = Sh.screenshot();
                long dt = System.currentTimeMillis() - t0;
                String head = png.length >= 4
                        ? String.format("%02X%02X%02X%02X", png[0], png[1], png[2], png[3]) : "空";
                pushLog(String.format("截图: %,d 字节 · 头 %s · %d ms", png.length, head, dt));
            } catch (Throwable t) {
                pushLog("截图失败: " + t);
            }
            pushLog("---- 结束 ----");
        }).start();
    }

    /**
     * 把汽水音乐拉到前台、自己退到后台，等 2.5 秒后用无障碍服务读一次它的界面。
     * 只有这样才能真正回答"无障碍能不能读到汽水音乐"。
     */
    private void grabTargetScreen() {
        pushLog("---- 抓取汽水音乐界面 ----");
        if (!QsA11yService.ready()) {
            pushLog("无障碍服务没连上");
            return;
        }
        SysCtl.bringApp(this);
        ui.postDelayed(() -> {
            moveTaskToBack(true);
            new Thread(() -> {
                try {
                    Thread.sleep(4000);      // 等汽水音乐真的起来
                } catch (InterruptedException ignore) {
                }
                QsA11yService s = QsA11yService.get();
                if (s == null) {
                    pushLog("等待期间无障碍服务断开了");
                    return;
                }
                pushLog("前台包名: " + QsA11yService.lastPackage());
                java.util.List<String> nodes = s.dumpNodes(30);
                pushLog("读到 " + nodes.size() + " 条带文字的节点");
                for (String n : nodes) {
                    pushLog("  " + n);
                }
                pushLog("---- 抓取结束 ----");
            }).start();
        }, 1200);
    }

    /** 一键把关键状态打到日志里，方便截图反馈 */
    private void diagnose() {
        pushLog("==== 诊断 ====");
        pushLog("通道: " + injector.name() + " / 就绪: " + injector.ready());
        if (!injector.ready()) {
            pushLog("原因: " + injector.hint());
        }
        String fg = injector.foreground();
        pushLog("前台: " + (fg == null || fg.isEmpty() ? "(拿不到)" : fg));
        if ("a11y".equals(store.channel())) {
            QsA11yService s = QsA11yService.get();
            if (s != null) {
                java.util.List<String> nodes = s.dumpAllWindows(40);
                pushLog("可见节点 " + nodes.size() + " 条:");
                for (String n : nodes) {
                    pushLog("  " + n);
                }
                Target t = s.findTarget(store.flag("skip", true), true);
                pushLog("当前命中: " + (t == null ? "无" : t.toString()));
            } else {
                pushLog("无障碍服务没连上");
            }
        } else {
            pushLog("标定: " + (store.hasMarks() ? "已完成" : "还没做"));
        }
        pushLog("==============");
    }

    // ---------------------------------------------------------- 杂项
    private String clock(long ms) {
        long s = Math.max(0, ms / 1000);
        return String.format("%02d:%02d:%02d", s / 3600, (s % 3600) / 60, s % 60);
    }

    private void toast(String s) {
        Toast.makeText(this, s, Toast.LENGTH_SHORT).show();
    }

    private int dp(int v) {
        return (int) TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v,
                getResources().getDisplayMetrics());
    }
}
