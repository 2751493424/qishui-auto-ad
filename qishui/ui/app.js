/* 汽水音乐自动看广告 — 前端逻辑 */
const $ = (s) => document.querySelector(s);
const $$ = (s) => Array.from(document.querySelectorAll(s));

let logSeq = 0;
let isRunning = false;
let lastPhase = "";
let apiReady = false;

function showError(msg) {
  const el = document.getElementById("errbar");
  if (!el) return;
  el.textContent = msg;
  el.style.display = "block";
}

function toast(msg, isErr) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.toggle("err", !!isErr);
  t.classList.add("show");
  clearTimeout(t._h);
  t._h = setTimeout(() => t.classList.remove("show"), 2600);
}

async function call(name, ...args) {
  if (!apiReady || !window.pywebview) throw new Error("接口未就绪");
  return await window.pywebview.api[name](...args);
}

/* ---------------- 日志 ---------------- */
const LOG_CLASS = [
  [/❌|失败|错误|Traceback/, "err"],
  [/⚠️/, "warn"],
  [/✅|已暂停|已恢复|已静音|OK|完成/, "ok"],
  [/>>>|点击 #/, "hit"],
];

function classify(text) {
  for (const [re, cls] of LOG_CLASS) if (re.test(text)) return cls;
  return "";
}

function appendLog(seq, text) {
  const box = $("#log");
  const stick = box.scrollTop + box.clientHeight >= box.scrollHeight - 40;
  const row = document.createElement("div");
  const m = text.match(/^(\d{2}:\d{2}:\d{2})\s+(.*)$/);
  if (m) {
    const t = document.createElement("span");
    t.className = "t";
    t.textContent = m[1];
    row.appendChild(t);
    const body = document.createElement("span");
    body.className = classify(m[2]);
    body.textContent = m[2];
    row.appendChild(body);
  } else {
    row.className = classify(text);
    row.textContent = text;
  }
  box.appendChild(row);
  while (box.childElementCount > 1200) box.removeChild(box.firstChild);
  if (stick) box.scrollTop = box.scrollHeight;
}

/* ---------------- 渲染状态 ---------------- */
function setChip(html, cls) {
  const c = $("#chip");
  c.className = "chip" + (cls ? " " + cls : "");
  c.querySelector("span").textContent = html;
}

function setRunningUI(on) {
  isRunning = on;
  const b = $("#btnRun");
  b.classList.toggle("stop", on);
  b.innerHTML = on
    ? '<svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><rect x="7" y="6" width="10" height="12" rx="1.6"/></svg><span>停止</span>'
    : '<svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor"><path d="M8 5.5v13l11-6.5z"/></svg><span>开始运行</span>';
  $$("#switches input, .rotate-row input, #devSel, #workMin, #restMin").forEach((el) => {
    el.disabled = on;
  });
  $("#dot").className = "dot" + (on ? " live" : "");
}

function fmtClock(sec) {
  sec = Math.max(0, Math.floor(sec));
  const h = String(Math.floor(sec / 3600)).padStart(2, "0");
  const m = String(Math.floor((sec % 3600) / 60)).padStart(2, "0");
  const s = String(sec % 60).padStart(2, "0");
  return `${h}:${m}:${s}`;
}

function updateStats(st) {
  $("#clock").textContent = fmtClock(st.elapsed || 0);
  $("#sAds").textContent = st.ads ?? 0;
  $("#sClicks").textContent = st.clicks ?? 0;
  $("#sRests").textContent = st.rests ?? 0;

  const workSec = (st.work_min || 30) * 60;
  const left = Math.max(0, workSec - (st.work_elapsed || 0));
  $("#sNext").textContent = st.rotate ? Math.ceil(left / 60) + "′" : "关";

  const pct = st.rotate ? Math.min(100, ((st.work_elapsed || 0) / workSec) * 100) : 0;
  $("#meterFill").style.width = pct.toFixed(1) + "%";
  $("#meterText").textContent = st.rotate
    ? `${Math.floor((st.work_elapsed || 0) / 60)} / ${st.work_min || 30} 分钟`
    : "未开启轮休";

  const ph = st.phase || "空闲";
  if (ph !== lastPhase) {
    lastPhase = ph;
    $("#phase").textContent = ph;
    const dot = $("#dot");
    if (!isRunning) dot.className = "dot";
    else if (ph === "运行中") dot.className = "dot live";
    else dot.className = "dot warn";
  }
}

/* ---------------- 设备 ---------------- */
function fillDevices(list, selected) {
  const sel = $("#devSel");
  sel.innerHTML = "";
  if (!list.length) {
    const o = document.createElement("option");
    o.textContent = "未连接设备";
    o.value = "";
    sel.appendChild(o);
    return;
  }
  list.forEach((d) => {
    const o = document.createElement("option");
    o.value = d.serial;
    o.textContent = `${d.model || d.serial} · ${d.state === "device" ? "已连接" : d.state}`;
    if (d.serial === selected) o.selected = true;
    sel.appendChild(o);
  });
}

async function refreshDevices(manual) {
  const btn = $("#btnRefresh");
  btn.classList.add("spin");
  setChip("扫描中…", "muted");
  try {
    await call("refresh_devices");
    let r = { devices: [], selected: "" };
    for (let i = 0; i < 40; i++) {
      r = await call("devices");
      if (!r.busy) break;
      await new Promise((ok) => setTimeout(ok, 250));
    }
    fillDevices(r.devices || [], r.selected);
    if (r.online) setChip(`已连接 ${r.model || r.selected}`, "");
    else if ((r.devices || []).length) setChip("设备未授权", "warn");
    else setChip("未连接设备", "bad");
    if (manual) toast(r.online ? "设备已就绪" : "没找到可用设备", !r.online);
  } catch (e) {
    setChip("连接异常", "bad");
  } finally {
    btn.classList.remove("spin");
  }
}

/* ---------------- 启动 / 停止 ---------------- */
function collectOpts() {
  const on = (k) => document.querySelector(`input[data-key="${k}"]`).checked;
  return {
    music: on("music"), mute: on("mute"), skip: on("skip"), dim: on("dim"),
    launch: on("launch"), jitter: on("jitter"), posjit: on("posjit"), human: on("human"),
    rotate: on("rotate"),
    work: parseInt($("#workMin").value, 10) || 30,
    rest: parseInt($("#restMin").value, 10) || 5,
    serial: $("#devSel").value || "",
  };
}

async function toggleRun() {
  if (!isRunning) {
    const r = await call("start", collectOpts());
    if (!r.ok) {
      toast(r.msg || "启动失败", true);
      return;
    }
    logSeq = r.seq || logSeq;
    setRunningUI(true);
    toast("已开始运行");
  } else {
    await call("stop");
    toast("正在停止，正在恢复音量/亮度…");
  }
}

/* ---------------- 其他动作 ---------------- */
async function doCalibrate() {
  const btn = $("#btnCal");
  btn.disabled = true;
  btn.textContent = "校准中…";
  try {
    const r = await call("calibrate");
    if (!r.ok) toast(r.msg || "校准失败", true);
    else {
      toast(r.has_image ? "校准完成，已打开标注图" : "校准完成");
      logSeq = r.seq ?? logSeq;
    }
  } catch (e) {
    toast("校准异常：" + e.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "校准当前设备";
  }
}

async function doExport() {
  const text = Array.from($("#log").children).map((d) => d.innerText).join("\n");
  const r = await call("export_log", text);
  toast(r.ok ? "日志已导出" : r.msg, !r.ok);
}

async function doClear() {
  $("#log").innerHTML = "";
  const r = await call("clear_log");
  logSeq = r.seq ?? logSeq;
}

/* ---------------- 轮询 ---------------- */
async function poll() {
  try {
    const st = await call("status", logSeq);
    if (st.reset) {
      $("#log").innerHTML = "";
    }
    if (st.logs && st.logs.length) {
      st.logs.forEach(([s, t]) => appendLog(s, t));
    }
    logSeq = st.seq ?? logSeq;
    updateStats(st);
    if (isRunning && !st.running) {
      setRunningUI(false);
      toast(st.stop_msg || "已停止");
    }
  } catch (e) {
    /* 忽略瞬时错误 */
  }
  setTimeout(poll, 450);
}

/* ---------------- 初始化 ---------------- */
async function boot() {
  apiReady = true;
  let info = {};
  try {
    info = (await call("get_info")) || {};
  } catch (e) {
    showError("读取环境信息失败：" + (e && e.message));
  }
  $("#footText").textContent =
    `adb: ${info.adb || "未找到"}   |   Python ${info.python || "?"}   |   ${info.version || ""}`;
  // 用配置回填界面
  if (info.options) {
    Object.entries(info.options).forEach(([k, v]) => {
      const el = document.querySelector(`input[data-key="${k}"]`);
      if (el) el.checked = !!v;
    });
    if (info.options.work) $("#workMin").value = info.options.work;
    if (info.options.rest) $("#restMin").value = info.options.rest;
  }
  syncRotateInputs();
  await refreshDevices(false);
  poll();
}

function syncRotateInputs() {
  const on = document.querySelector('input[data-key="rotate"]').checked;
  $("#workMin").disabled = !on || isRunning;
  $("#restMin").disabled = !on || isRunning;
}

/* ---------------- 事件绑定 ---------------- */
window.addEventListener("pywebviewready", () => {
  window.addEventListener("error", (e) => showError("脚本异常：" + e.message));
  window.addEventListener("unhandledrejection", (e) => showError("接口异常：" + (e.reason && e.reason.message || e.reason)));
  $("#btnRun").addEventListener("click", toggleRun);
  $("#btnRefresh").addEventListener("click", () => refreshDevices(true));
  $("#btnOpenApp").addEventListener("click", async () => {
    toast("正在打开汽水音乐…");
    const r = await call("open_app");
    toast(r.ok ? "已发送打开指令" : r.msg, !r.ok);
  });
  $("#btnCal").addEventListener("click", doCalibrate);
  $("#btnExport").addEventListener("click", doExport);
  $("#btnClear").addEventListener("click", doClear);
  $("#btnDumpCfg").addEventListener("click", async () => {
    const r = await call("dump_config");
    toast(r.ok ? "已生成 config.json" : r.msg, !r.ok);
  });
  $("#btnPath").addEventListener("click", async () => {
    const r = await call("register_path");
    toast(r.msg, !r.ok);
  });
  document.querySelector('input[data-key="rotate"]').addEventListener("change", syncRotateInputs);
  $$("#switches input").forEach((el) =>
    el.addEventListener("change", () => {
      /* 仅本地状态，启动时下发 */
    })
  );
  boot();
});
