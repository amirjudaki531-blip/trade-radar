import {
  S, digits, fmt, fmtPct, fmtR, esc, cls, tehTime, tehDateTime, persianToday, tehDayKey, dayLabel, countdown, ago,
  SESSIONS, sessionState, store, toast, scoreRing, isoNums, BIAS_FA, STATUS_FA, ZONE_FA, STYLE_FA, symLabel,
} from "./util.js";
import { RadarChart, lineChart } from "./chart.js";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const D = { report: null, journal: null, history: null, calendar: null, review: null, reviewHist: null, candles: {}, live: {}, liveSrc: null, fromCache: false };
const UI = { tab: "dashboard", setupFilter: "all", wlFilter: "crypto", calFilter: "today", calImportant: true,
  chart: { symbol: "BTCUSDT", tf: "H1", setupId: null, show: { ema: true, zones: true, sr: true, structure: true } },
  rvWindow: "30d", rvDim: "type", jTab: "signals" };
let chartObj = null;
const charts = [];

const FNG_FA = { "Extreme Fear": "ترس شدید", Fear: "ترس", Neutral: "خنثی", Greed: "طمع", "Extreme Greed": "طمع شدید" };
const BREAK_MAX = { htf_bias: 15, structure: 12, zone: 15, liquidity: 8, trigger: 8, confirmation: 10, rr: 7 };
const BREAK_FA = { htf_bias: "بایاس تایم بالا", structure: "ساختار بازار", zone: "کیفیت ناحیه", liquidity: "نقدینگی", trigger: "تریگر ورود", confirmation: "تأییدیه‌ها", rr: "نسبت ریسک به ریوارد" };
const SRC_NAMES = { fear_greed: "ترس و طمع", btc_dominance: "دامیننس", calendar: "تقویم", dxy: "DXY", derivatives: "فاندینگ/OI", review: "بازبینی" };
const FUND_FA = { news: "اخبار", dxy: "شاخص دلار", funding: "فاندینگ/OI", sentiment: "احساسات بازار" };
const TRIG_FA = { confirmed: ["تریگر تأیید شد", "good"], in_zone: ["قیمت در ناحیه", "amber"], waiting: ["سفارش لیمیت در انتظار", "neutral"] };

// ------------------------------------------------------------------ data
async function getJSON(path) {
  const res = await fetch(`${path}?t=${Math.floor(Date.now() / 60000)}`, { cache: "no-cache" });
  if (!res.ok) throw new Error(path + " " + res.status);
  if (res.headers.get("x-from-cache")) D.fromCache = true;
  return res.json();
}
async function loadAll() {
  D.fromCache = false;
  const files = { report: "data/report.json", journal: "data/journal.json", history: "data/history.json", calendar: "data/calendar.json", review: "data/review.json", reviewHist: "data/review_history.json" };
  await Promise.all(Object.entries(files).map(async ([k, p]) => { try { D[k] = await getJSON(p); } catch (e) { console.warn(e); } }));
  D.candles = {};
  $("#offlineBanner").classList.toggle("hidden", !(D.fromCache || !navigator.onLine));
  const r = D.report;
  $("#updatedAt").textContent = r ? `آخرین تحلیل: ${tehDateTime(r.generated)} (${ago(r.generated)})` : "داده‌ای موجود نیست";
}
async function loadCandles(sym) {
  if (!D.candles[sym]) D.candles[sym] = await getJSON(`data/candles/${sym}.json`);
  return D.candles[sym];
}
const symbols = () => (D.report?.symbols || []);
const symInfo = (s) => symbols().find((x) => x.symbol === s);
const allSetups = () => {
  const r = D.report || {};
  return [...(r.setups || []), ...(r.open_signals || [])];
};
const livePrice = (s) => (S.live && D.live[s] ? D.live[s].price : symInfo(s)?.price);

// ------------------------------------------------------------------ live prices (best effort, silent fallback)
const CG_IDS = { BTCUSDT: "bitcoin", ETHUSDT: "ethereum", SOLUSDT: "solana", BNBUSDT: "binancecoin", XRPUSDT: "ripple" };
async function timed(url, ms = 4500) {
  const ctl = new AbortController(); const t = setTimeout(() => ctl.abort(), ms);
  try { const r = await fetch(url, { signal: ctl.signal, cache: "no-store" }); if (!r.ok) throw 0; return await r.json(); } finally { clearTimeout(t); }
}
const LIVE_SOURCES = [
  ["Binance", async (syms) => {
    const j = await timed(`https://data-api.binance.vision/api/v3/ticker/24hr?symbols=${encodeURIComponent(JSON.stringify(syms))}`);
    return Object.fromEntries(j.map((x) => [x.symbol, { price: +x.lastPrice, change: +x.priceChangePercent }]));
  }],
  ["OKX", async (syms) => {
    const j = await timed("https://www.okx.com/api/v5/market/tickers?instType=SPOT");
    const out = {};
    for (const s of syms) { const t = j.data.find((x) => x.instId === s.replace("USDT", "-USDT")); if (t) out[s] = { price: +t.last, change: ((+t.last - +t.sodUtc0) / +t.sodUtc0) * 100 }; }
    return out;
  }],
  ["CoinGecko", async (syms) => {
    const j = await timed(`https://api.coingecko.com/api/v3/simple/price?ids=${syms.map((s) => CG_IDS[s]).join(",")}&vs_currencies=usd&include_24hr_change=true`);
    return Object.fromEntries(syms.map((s) => [s, j[CG_IDS[s]] ? { price: j[CG_IDS[s]].usd, change: j[CG_IDS[s]].usd_24h_change } : null]).filter((x) => x[1]));
  }],
];
async function refreshLive() {
  if (!S.live || document.hidden) return;
  const syms = Object.keys(CG_IDS);
  for (const [name, fn] of LIVE_SOURCES) {
    try {
      const res = await fn(syms);
      if (Object.keys(res).length) { D.live = res; D.liveSrc = name; D.liveAt = Date.now(); if (["watchlist", "dashboard"].includes(UI.tab)) render(); return; }
    } catch { /* try next */ }
  }
  D.liveSrc = null;
}

// ------------------------------------------------------------------ navigation
function go(tab, push = true) {
  if (tab === "more") return openSheet("#moreSheet");
  closeSheets();
  UI.tab = tab;
  $$(".view").forEach((v) => (v.hidden = v.id !== "view-" + tab));
  const primary = ["dashboard", "setups", "chart", "watchlist"];
  $$("#tabbar button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab || (b.dataset.tab === "more" && !primary.includes(tab))));
  $$("#moreSheet button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  if (push) history.replaceState(null, "", "#" + tab);
  render();
  window.scrollTo({ top: 0 });
}
function openSheet(id) { $("#sheetBackdrop").classList.remove("hidden"); $(id).classList.remove("hidden"); }
function closeSheets() { $("#sheetBackdrop").classList.add("hidden"); $$(".sheet").forEach((s) => s.classList.add("hidden")); }

function render() {
  charts.splice(0).forEach((c) => { try { c.remove(); } catch {} });
  const fn = { dashboard: renderDashboard, setups: renderSetups, chart: renderChart, watchlist: renderWatchlist, calendar: renderCalendar, journal: renderJournal, review: renderReview, tools: renderTools }[UI.tab];
  const el = $("#view-" + UI.tab);
  if (!D.report && UI.tab !== "tools" && UI.tab !== "journal") {
    el.innerHTML = `<div class="skeleton"></div><div class="skeleton" style="margin-top:12px"></div>`;
    return;
  }
  fn(el);
}

// ------------------------------------------------------------------ components
const pill = (txt, c = "") => `<span class="pill ${c}">${txt}</span>`;
const dirPill = (d) => pill(d === "long" ? "▲ خرید" : "▼ فروش", d);
const statusPill = (s) => { const [t, c] = STATUS_FA[s] || [s, "neutral"]; return pill(t, c); };
const empty = (ico, txt) => `<div class="card empty"><span class="ico">${ico}</span>${txt}</div>`;
const price = (v, dec) => `<span class="num">${fmt(v, dec)}</span>`;

function setupCard(s, compact = false) {
  const dec = s.decimals ?? 2;
  const trig = TRIG_FA[s.trigger_state] || null;
  const adj = s.adjustment && s.adjustment.total ? s.adjustment : null;
  const bd = Object.entries(s.breakdown || {}).map(([k, v]) => bar(BREAK_FA[k] || k, v, BREAK_MAX[k] || 10)).join("");
  const fb = Object.entries(s.fund_breakdown || {}).filter(([, v]) => v).map(([k, v]) => `<div class="kpi-line"><span>${FUND_FA[k] || k}</span><span class="down num">${digits(v)}</span></div>`).join("");
  return `<article class="card setup" data-id="${esc(s.id)}">
  <div class="head" data-open-chart="${esc(s.symbol)}" data-setup="${esc(s.id)}">
    ${scoreRing(s.score)}
    <div style="flex:1;min-width:0">
      <div class="row between"><div class="title"><span class="sym">${symLabel(s.symbol)}</span> <span class="muted small" style="font-weight:500">${esc(s.name || "")}</span></div></div>
      <div class="meta">${dirPill(s.direction)}${pill(STYLE_FA[s.style] + " · " + s.timeframe)}${statusPill(s.status || "pending")}${s.carried ? pill("از گزارش قبلی") : ""}</div>
    </div>
  </div>
  <div class="levels">
    <div class="wide"><div class="k">ناحیه ورود (لیمیت در میانه: <span class="num">${fmt(s.entry, dec)}</span>)</div><div class="v en"><span class="num">${fmt(s.entry_low, dec)}</span> تا <span class="num">${fmt(s.entry_high, dec)}</span></div></div>
    <div><div class="k">حد ضرر</div><div class="v sl num">${fmt(s.sl, dec)}</div></div>
    <div><div class="k">TP1 <span class="num">(${digits(Number(s.rr_tp1).toFixed(1))}R)</span></div><div class="v tp num">${fmt(s.tp1, dec)}</div></div>
    <div><div class="k">TP2 <span class="num">(${digits(Number(s.rr_tp2).toFixed(1))}R)</span></div><div class="v tp num">${fmt(s.tp2, dec)}</div></div>
    <div><div class="k">ریسک به ریوارد</div><div class="v num">${digits("1:" + Number(s.rr).toFixed(1))}</div></div>
  </div>
  ${compact ? "" : `<div class="body">
    <div class="row wrap" style="gap:6px;margin-bottom:8px">${trig ? pill(trig[0], trig[1]) : ""}${pill("ناحیه: " + (ZONE_FA[s.zone_type] || s.zone_type) + " " + (s.zone_tf || ""), "blue")}${s.price_at_creation ? pill("قیمت هنگام تحلیل: " + fmt(s.price_at_creation, dec)) : ""}${pill("انقضا: " + tehDateTime(s.expires_ts))}</div>
    <ul class="reasons">${(s.reasons || []).map((r) => `<li>${isoNums(digits(esc(r)))}</li>`).join("")}</ul>
    ${(s.news_warning || []).length ? `<div class="newswarn">${s.news_warning.map((w) => `<div>⚠️ ${isoNums(digits(esc(w)))}</div>`).join("")}</div>` : ""}
    <details class="more"><summary>جزئیات امتیاز و ابطال ▾</summary>
      <div class="row between small" style="margin-top:8px"><span>تکنیکال</span><b class="num">${digits(s.technical)} / ${digits(75)}</b></div>
      <div class="bars">${bd}</div>
      <div class="row between small" style="margin-top:10px"><span>فاندامنتال</span><b class="num">${digits(s.fundamental)} / ${digits(25)}</b></div>
      ${fb || `<div class="muted xs">بدون کسر امتیاز فاندامنتال</div>`}
      ${adj ? `<div class="row between small" style="margin-top:10px"><span>تنظیم خودکار (بازبینی)</span><b class="num ${cls(adj.total)}">${digits((adj.total > 0 ? "+" : "") + adj.total)}</b></div>
        <div class="muted xs">${Object.entries(adj.parts).map(([k, v]) => `${ZONE_FA[k] || k}: ${digits((v > 0 ? "+" : "") + v)}`).join(" · ")}</div>` : ""}
      <div class="sep"></div>
      <div class="small"><b>ابطال:</b> ${esc(s.invalidation)}</div>
      <div class="muted xs" style="margin-top:6px">ایجاد: ${tehDateTime(s.created_ts)} · انقضا: ${tehDateTime(s.expires_ts)}</div>
      ${(s.data_notes || []).length ? `<div class="muted xs" style="margin-top:4px">داده ناقص: ${s.data_notes.map(esc).join("، ")}</div>` : ""}
      ${s.result_r !== null && s.result_r !== undefined ? `<div class="small" style="margin-top:6px">نتیجه: <b class="${cls(s.result_r)}">${fmtR(s.result_r)}</b></div>` : ""}
    </details>
    <div class="actions"><button class="btn sm" data-open-chart="${esc(s.symbol)}" data-setup="${esc(s.id)}">📈 نمایش روی چارت</button>
    <button class="btn sm ghost" data-calc='${esc(JSON.stringify({ symbol: s.symbol, entry: s.entry, sl: s.sl, tp: s.tp1 }))}'>🧮 محاسبه حجم</button></div>
  </div>`}
</article>`;
}
function bar(label, v, max, suffix = "") {
  if (v === null || v === undefined) return `<div class="bar"><span class="muted">${label}</span><div class="track"></div><span class="val">—</span></div>`;
  const pct = Math.max(0, Math.min(100, (Math.abs(v) / max) * 100));
  return `<div class="bar"><span class="muted">${label}</span><div class="track"><div class="fill ${v < 0 ? "neg" : ""}" style="width:${pct}%"></div></div><span class="val num">${digits(typeof v === "number" ? +v.toFixed(1) : v)}${suffix}</span></div>`;
}

// ------------------------------------------------------------------ dashboard
function renderDashboard(el) {
  const r = D.report; const m = r.macro || {};
  const fng = m.fear_greed, dom = m.btc_dominance, dxy = m.dxy;
  const mood = r.mood || {};
  const pos = Math.max(2, Math.min(98, 50 + (mood.score || 0) * 10));
  const top = (r.setups || [])[0];
  const now = Date.now() / 1000;
  const upcoming = (D.calendar?.events || []).filter((e) => e.impact === "High" && e.ts > now - 1800).slice(0, 3);
  el.innerHTML = `
  ${(r.notes || []).map((n) => `<div class="note">ℹ️ ${esc(n)}</div>`).join("")}
  <div class="card hero">
    <div class="row between"><span class="muted small">حال‌وهوای بازار</span>${pill(digits(r.stats?.published ?? 0) + " ستاپ فعال", "blue")}</div>
    <div class="label ${mood.tone === "bull" ? "up" : mood.tone === "bear" ? "down" : ""}">${esc(mood.label || "—")}</div>
    <div class="meter"><i style="right:${pos}%"></i></div>
    <div class="row between xs dim"><span>ریسک‌گریز</span><span>ریسک‌پذیر</span></div>
    ${(mood.details || []).length ? `<ul>${mood.details.map((d) => `<li>${isoNums(digits(esc(d)))}</li>`).join("")}</ul>` : ""}
  </div>
  <div class="grid g2 g4-md" style="margin-top:12px">
    <div class="stat"><div class="k">ترس و طمع</div><div class="v ${fng ? (fng.value < 45 ? "down" : fng.value > 55 ? "up" : "") : ""}">${fng ? digits(fng.value) : "—"}</div><div class="s">${fng ? (FNG_FA[fng.label] || fng.label) + (fng.prev != null ? " · دیروز " + digits(fng.prev) : "") : "در دسترس نیست"}</div></div>
    <div class="stat"><div class="k">دامیننس بیت‌کوین</div><div class="v num">${dom ? digits(dom.value.toFixed(2)) + "%" : "—"}</div><div class="s">${dom?.total_mcap_change_24h != null ? "مارکت‌کپ کل " + fmtPct(dom.total_mcap_change_24h) : "&nbsp;"}</div></div>
    <div class="stat"><div class="k">شاخص دلار DXY</div><div class="v num">${dxy ? fmt(dxy.price, 2) : "—"}</div><div class="s">${dxy ? `<span class="${cls(dxy.change_24h)}">${fmtPct(dxy.change_24h)}</span> · روند ${BIAS_FA[dxy.trend]}` : "در دسترس نیست"}</div></div>
    <div class="stat"><div class="k">گزارش بعدی</div><div class="v num" id="nextRunCd">${tehTime(r.next_run)}</div><div class="s">${countdown(r.next_run - now)} دیگر</div></div>
  </div>
  <h2 class="section">ساعت و سشن‌ها <span class="muted">به وقت تهران</span></h2>
  <div class="card">
    <div class="row between"><div><div class="clock num" id="tehClock">${tehTime(now, true)}</div><div class="muted small">${persianToday()}</div></div>
    <div class="small" style="text-align:left" id="sessCd"></div></div>
    <div class="sessions" id="sessGrid"></div>
  </div>
  <h2 class="section">برترین ستاپ <a class="muted small" href="#setups" data-go="setups">همه ستاپ‌ها ←</a></h2>
  ${top ? setupCard(top, true) : empty("🔍", "در این گزارش ستاپی با امتیاز ۷۰+ و ریسک به ریوارد ۱:۲+ پیدا نشد. صبر هم بخشی از معامله است.")}
  ${upcoming.length ? `<h2 class="section">اخبار پراهمیت پیش رو <a class="muted small" href="#calendar" data-go="calendar">تقویم ←</a></h2>
  <div class="card" style="padding:0">${upcoming.map(evRow).join("")}</div>` : ""}
  ${r.review_summary ? `<h2 class="section">بازبینی دیروز <a class="muted small" href="#review" data-go="review">جزئیات ←</a></h2>
  <div class="card">${r.review_summary.lessons.map((l) => `<div class="lesson"><span>🧭</span><span>${isoNums(digits(esc(l)))}</span></div>`).join("")}</div>` : ""}
  <div class="muted xs" style="margin-top:12px;text-align:center">منابع داده: ${Object.entries(r.sources || {}).map(([k, v]) => `${SRC_NAMES[k] || k} ${v === true || v === "ok" ? "✓" : v === "stale" ? "(قدیمی)" : "✗"}`).join(" · ")}</div>`;
  tickClock();
}
function tickClock() {
  const c = $("#tehClock"); if (!c) return;
  const now = new Date();
  c.textContent = tehTime(now / 1000, true);
  const grid = $("#sessGrid");
  const states = SESSIONS.map((s) => ({ s, st: sessionState(s, now) }));
  grid.innerHTML = states.map(({ s, st }) => `<div class="sess ${st.open ? "open" : ""}"><div class="n"><span class="dot"></span>${s.name}</div>
    <div class="t num">${st.openTeh}–${st.closeTeh}</div><div class="t">${st.open ? "باز · " + countdown((st.closeAt - now) / 1000) + " مانده" : "بسته"}</div></div>`).join("");
  const lon = states[1].st, ny = states[2].st;
  const line = (n, st) => st.open ? `<span class="up">${n} باز است</span>` : `${n}: ${countdown((st.next - now) / 1000)}`;
  $("#sessCd").innerHTML = `<div>${line("لندن", lon)}</div><div>${line("نیویورک", ny)}</div><div class="muted xs">تا بازگشایی</div>`;
}

// ------------------------------------------------------------------ setups
function renderSetups(el) {
  const r = D.report;
  const f = UI.setupFilter;
  const kindOk = (s) => f === "all" || (f === "crypto" ? s.symbol.endsWith("USDT") : !s.symbol.endsWith("USDT"));
  const list = allSetups().filter(kindOk);
  const near = (r.near || []).filter(kindOk);
  el.innerHTML = `
  <div class="row between wrap" style="gap:8px">
    <div class="seg" id="setupSeg">${[["all", "همه"], ["crypto", "کریپتو"], ["forex", "فارکس و طلا"]].map(([k, t]) => `<button data-k="${k}" class="${f === k ? "on" : ""}">${t}</button>`).join("")}</div>
    <span class="muted xs">حداقل امتیاز ${digits(r.thresholds?.min_score ?? 70)} · R:R ≥ ${digits("1:" + (r.thresholds?.min_rr ?? 2))}</span>
  </div>
  ${r.forex_closed ? `<div class="note" style="margin-top:12px">بازار فارکس و طلا تعطیل است؛ ستاپ‌های این بازار پس از بازگشایی (دوشنبه ۰۱:۳۰ بامداد تهران) صادر می‌شوند.</div>` : ""}
  <h2 class="section">ستاپ‌های معتبر <span class="muted">${digits(list.length)} مورد</span></h2>
  ${list.length ? list.map((s) => setupCard(s)).join("") : empty("🧘", "ستاپ معتبری در این دسته نیست.")}
  <h2 class="section">نزدیک به ستاپ <span class="muted">امتیاز ۵۵ تا ۶۹ — فقط زیر نظر</span></h2>
  ${near.length ? `<div class="card" style="padding:4px 14px">${near.map((s) => `<div class="li" data-open-chart="${s.symbol}" style="cursor:pointer">
     ${scoreRing(s.score, 42)}<div class="grow"><div class="sym">${symLabel(s.symbol)}</div><div class="muted xs">${STYLE_FA[s.style]} · ناحیه ${ZONE_FA[s.zone_type] || ""} ${s.zone_tf || ""} · <span class="num">${fmt(s.entry_low, s.decimals)}–${fmt(s.entry_high, s.decimals)}</span></div></div>
     <div style="text-align:left">${dirPill(s.direction)}<div class="muted xs num" style="margin-top:3px">R:R ${digits(Number(s.rr).toFixed(1))}</div></div></div>`).join("")}</div>` : empty("👀", "موردی نیست.")}
  <h2 class="section">بایاس نمادها</h2>
  <div class="card" style="padding:4px 14px">${symbols().filter((s) => !s.error).filter(kindOk).map((s) => `<div class="li"><div class="grow"><div class="sym">${symLabel(s.symbol)}</div><div class="muted xs">${esc(s.name)}</div></div>
    <div class="row" style="gap:4px">${["D1", "H4", "H1"].map((tf) => s.bias?.[tf] ? `<span class="tfb ${s.bias[tf]}">${tf} ${BIAS_FA[s.bias[tf]]}</span>` : "").join("")}</div></div>`).join("")}</div>`;
}

// ------------------------------------------------------------------ chart
async function renderChart(el) {
  const c = UI.chart;
  const syms = symbols().filter((s) => !s.error);
  const setupsFor = allSetups().filter((s) => s.symbol === c.symbol);
  if (c.setupId && !setupsFor.find((s) => s.id === c.setupId)) c.setupId = null;
  const setup = setupsFor.find((s) => s.id === c.setupId) || null;
  el.innerHTML = `
  <div class="chart-toolbar">
    <div class="row" style="gap:8px">
      <div class="field" style="flex:1"><select id="chartSym">${syms.map((s) => `<option value="${s.symbol}" ${s.symbol === c.symbol ? "selected" : ""}>${symLabel(s.symbol)} — ${esc(s.name)}</option>`).join("")}</select></div>
      <div class="seg" id="tfSeg">${["M15", "H1", "H4", "D1"].map((t) => `<button data-k="${t}" class="${c.tf === t ? "on" : ""}">${t}</button>`).join("")}</div>
    </div>
    <div class="row between wrap" style="gap:6px">
      <div class="chips" id="ovChips">${[["ema", "EMA"], ["zones", "نواحی"], ["sr", "S/R"], ["structure", "ساختار"]].map(([k, t]) => `<button class="chip ${c.show[k] ? "on" : ""}" data-k="${k}">${t}</button>`).join("")}</div>
      ${setupsFor.length ? `<div class="field"><select id="chartSetup"><option value="">بدون ستاپ</option>${setupsFor.map((s) => `<option value="${esc(s.id)}" ${s.id === c.setupId ? "selected" : ""}>${s.direction === "long" ? "خرید" : "فروش"} · ${STYLE_FA[s.style]} · ${digits(s.score)}</option>`).join("")}</select></div>` : ""}
    </div>
  </div>
  <div class="chart-box" dir="ltr" id="chartBox"></div>
  <div class="legend-keys"><span><i style="background:#38bdf8"></i>EMA20</span><span><i style="background:#f5a524"></i>EMA50</span><span><i style="background:#a78bfa"></i>EMA200</span>
  <span><i style="background:rgba(34,197,94,.4)"></i>OB</span><span><i style="background:rgba(139,92,246,.4)"></i>FVG</span><span><i style="background:rgba(56,189,248,.35)"></i>عرضه/تقاضا</span><span>زمان‌ها به وقت تهران</span></div>
  <div id="chartInfo"></div>`;
  if (chartObj) { chartObj.destroy(); chartObj = null; }
  try {
    const data = await loadCandles(c.symbol);
    if (UI.tab !== "chart") return;
    const tf = data.tf[c.tf] || data.tf.H1;
    chartObj = new RadarChart($("#chartBox"));
    chartObj.setData(tf, { decimals: data.decimals, show: c.show, levels: data.levels, setup, symbol: symLabel(c.symbol), tfName: data.tf[c.tf] ? c.tf : "H1" });
    const si = symInfo(c.symbol);
    $("#chartInfo").innerHTML = setup ? setupCard(setup, true) : si ? `<div class="card" style="margin-top:12px"><div class="row between"><b class="sym">${symLabel(si.symbol)}</b><span class="num bold">${fmt(si.price, si.decimals)}</span></div>
      <div class="row wrap" style="gap:4px;margin-top:8px">${Object.entries(si.bias || {}).map(([k, v]) => `<span class="tfb ${v}">${k} ${BIAS_FA[v]}</span>`).join("")}</div>
      <div class="muted small" style="margin-top:8px">حمایت: <span class="num">${fmt(si.support, si.decimals)}</span> · مقاومت: <span class="num">${fmt(si.resistance, si.decimals)}</span> · <span class="en">RSI(H1)</span>: <span class="num">${fmt(si.rsi_h1, 1)}</span></div>
      ${si.note ? `<div class="note" style="margin:8px 0 0">${esc(si.note)}</div>` : ""}</div>` : "";
  } catch (e) {
    $("#chartBox").innerHTML = `<div class="empty" style="padding-top:120px">داده چارت در دسترس نیست</div>`;
  }
}
function openChart(sym, setupId = null) {
  UI.chart.symbol = sym; UI.chart.setupId = setupId || null;
  const s = allSetups().find((x) => x.id === setupId);
  if (s) UI.chart.tf = s.style === "swing" ? "H4" : "H1";
  go("chart");
}

// ------------------------------------------------------------------ watchlist
function renderWatchlist(el) {
  const f = UI.wlFilter;
  const list = symbols().filter((s) => (f === "crypto" ? s.kind === "crypto" : s.kind === "forex"));
  el.innerHTML = `
  <div class="row between">
    <div class="seg" id="wlSeg">${[["crypto", "کریپتو"], ["forex", "فارکس و طلا"]].map(([k, t]) => `<button data-k="${k}" class="${f === k ? "on" : ""}">${t}</button>`).join("")}</div>
    <span class="muted xs">${f === "crypto" && D.liveSrc && S.live ? `زنده (${D.liveSrc})<span class="live-dot"></span>` : "داده آخرین گزارش"}</span>
  </div>
  ${f === "forex" && D.report.forex_closed ? `<div class="note" style="margin-top:12px">بازار فارکس و طلا تعطیل است — قیمت‌ها مربوط به آخرین معامله جمعه است.</div>` : ""}
  <div class="card" style="margin-top:12px;padding:2px 14px">
  ${list.map((s) => {
    if (s.error) return `<div class="wl-row"><div class="sym">${symLabel(s.symbol)}</div><div class="p muted small">${esc(s.error)}</div></div>`;
    const lv = S.live && D.live[s.symbol];
    const p = lv ? lv.price : s.price;
    const ch = lv ? lv.change : s.change_24h;
    const sd = s.support ? ((p - s.support) / p) * 100 : null, rd = s.resistance ? ((s.resistance - p) / p) * 100 : null;
    return `<div class="wl-row" data-open-chart="${s.symbol}">
      <div><div class="sym">${symLabel(s.symbol)}</div><div class="muted xs">${esc(s.name)}</div></div>
      <div><div class="p num">${fmt(p, s.decimals)}${lv ? '<span class="live-dot"></span>' : ""}</div><div class="num xs ${cls(ch)}" style="text-align:left">${fmtPct(ch)}</div></div>
      <div class="bias">${["D1", "H4", "H1", "M15"].map((tf) => s.bias?.[tf] ? `<span class="tfb ${s.bias[tf]}">${tf}</span>` : "").join("")}</div>
      <div class="dist">${sd != null ? `حمایت <span class="num">${fmt(s.support, s.decimals)}</span> (<span class="num">${digits(sd.toFixed(2))}%</span>)` : "حمایت —"}<br>${rd != null ? `مقاومت <span class="num">${fmt(s.resistance, s.decimals)}</span> (<span class="num">${digits(rd.toFixed(2))}%</span>)` : "مقاومت —"}</div>
    </div>`;
  }).join("")}
  </div>
  <div class="muted xs" style="margin-top:8px">رنگ برچسب‌ها: <span class="tfb bull">صعودی</span> <span class="tfb bear">نزولی</span> <span class="tfb range">رنج</span> — بر اساس ساختار بازار + EMA در هر تایم‌فریم.</div>`;
}

// ------------------------------------------------------------------ calendar
function evRow(e) {
  const now = Date.now() / 1000;
  const past = e.ts < now - 900;
  return `<div class="ev ${past ? "past" : ""}"><div class="tm num">${tehTime(e.ts)}</div>
  <div class="ttl"><span class="im ${e.impact}"></span><b class="en">${esc(e.country)}</b> · ${esc(e.title)}
   ${e.forecast || e.previous ? `<div class="muted xs en">${e.forecast ? "Forecast " + esc(e.forecast) : ""} ${e.previous ? " · Prev " + esc(e.previous) : ""}</div>` : ""}</div>
  <div class="cd">${past ? "گذشت" : e.ts - now < 0 ? "هم‌اکنون" : countdown(e.ts - now)}</div></div>`;
}
function renderCalendar(el) {
  const cal = D.calendar;
  const now = Date.now() / 1000;
  let ev = cal?.events || [];
  const today = tehDayKey(now);
  if (UI.calFilter === "today") ev = ev.filter((e) => tehDayKey(e.ts) === today);
  if (UI.calImportant) ev = ev.filter((e) => e.impact === "High" || e.impact === "Medium");
  const groups = {};
  for (const e of ev) (groups[tehDayKey(e.ts)] ||= []).push(e);
  el.innerHTML = `
  <div class="row between wrap" style="gap:8px">
    <div class="seg" id="calSeg">${[["today", "امروز"], ["week", "این هفته"]].map(([k, t]) => `<button data-k="${k}" class="${UI.calFilter === k ? "on" : ""}">${t}</button>`).join("")}</div>
    <button class="chip ${UI.calImportant ? "on" : ""}" id="calImp">فقط مهم و متوسط</button>
  </div>
  <div class="row wrap xs muted" style="gap:12px;margin-top:10px"><span><span class="im High ev-dot" style="display:inline-block;width:9px;height:9px;border-radius:50%"></span> پراهمیت</span><span><span class="im Medium" style="display:inline-block;width:9px;height:9px;border-radius:50%"></span> متوسط</span><span><span class="im Low" style="display:inline-block;width:9px;height:9px;border-radius:50%"></span> کم</span><span>همه زمان‌ها به وقت تهران</span></div>
  ${!cal || !cal.available ? `<div class="note" style="margin-top:12px">تقویم اقتصادی در آخرین اجرا در دسترس نبود (محدودیت منبع). در اجرای بعدی دوباره تلاش می‌شود.</div>` : cal.stale ? `<div class="note" style="margin-top:12px">نسخه قبلی تقویم نمایش داده می‌شود.</div>` : ""}
  ${Object.keys(groups).length ? Object.entries(groups).map(([k, list]) => `<div class="day-h">${dayLabel(list[0].ts)}${k === today ? " · امروز" : ""}</div><div class="card" style="padding:0">${list.map(evRow).join("")}</div>`).join("")
    : empty("📭", UI.calFilter === "today" ? "امروز رویداد مهمی ثبت نشده است." : "رویدادی برای نمایش نیست.")}`;
}

// ------------------------------------------------------------------ journal
function renderJournal(el) {
  el.innerHTML = `<div class="seg" id="jSeg">${[["signals", "کارنامه سیگنال‌ها"], ["mine", "معاملات من"]].map(([k, t]) => `<button data-k="${k}" class="${UI.jTab === k ? "on" : ""}">${t}</button>`).join("")}</div><div id="jBody"></div>`;
  const body = $("#jBody", el);
  UI.jTab === "signals" ? renderSignalsJournal(body) : renderMyTrades(body);
}
function statsTable(obj, labelFn = (k) => k) {
  const rows = Object.entries(obj || {});
  if (!rows.length) return `<div class="muted small">هنوز داده‌ای نیست</div>`;
  return `<div class="table-wrap"><table class="t"><thead><tr><th></th><th>تعداد</th><th>برد</th><th>میانگین R</th><th>PF</th></tr></thead><tbody>
  ${rows.map(([k, v]) => `<tr><td>${labelFn(k)}</td><td class="num">${digits(v.trades)}</td><td class="num">${v.win_rate != null ? digits(v.win_rate) + "%" : "—"}</td><td class="num ${cls(v.avg_r)}">${fmtR(v.avg_r)}</td><td class="num">${v.profit_factor != null ? digits(v.profit_factor) : "—"}</td></tr>`).join("")}</tbody></table></div>`;
}
function renderSignalsJournal(el) {
  const j = D.journal || { overall: {}, equity: [], counts: {} };
  const o = j.overall || {};
  const hist = [...(D.history?.signals || [])].sort((a, b) => b.created_ts - a.created_ts);
  const c = j.counts || {};
  el.innerHTML = `
  <div class="grid g2 g4-md" style="margin-top:12px">
    <div class="stat"><div class="k">نرخ برد</div><div class="v">${o.win_rate != null ? digits(o.win_rate) + "%" : "—"}</div><div class="s">${digits(o.trades || 0)} معامله بسته‌شده</div></div>
    <div class="stat"><div class="k">میانگین R</div><div class="v ${cls(o.avg_r)}">${fmtR(o.avg_r)}</div><div class="s">جمع ${fmtR(o.total_r)}</div></div>
    <div class="stat"><div class="k">Profit Factor</div><div class="v">${o.profit_factor != null ? digits(o.profit_factor) : "—"}</div><div class="s">سود ناخالص / زیان ناخالص</div></div>
    <div class="stat"><div class="k">در جریان</div><div class="v">${digits((c.pending || 0) + (c.active || 0) + (c.tp1 || 0))}</div><div class="s">منقضی ${digits(c.expired || 0)} · ازدست‌رفته ${digits(c.missed || 0)}</div></div>
  </div>
  <h2 class="section">منحنی سرمایه (R)</h2>
  <div class="card">${(j.equity || []).length >= 1 ? `<div id="eqChart"></div>` : `<div class="empty">پس از بسته شدن اولین سیگنال‌ها، منحنی سرمایه اینجا رسم می‌شود.</div>`}
    <div class="muted xs" style="margin-top:6px">قاعده: ورود لیمیت در وسط ناحیه، نیمی از حجم در TP1 و انتقال حد ضرر به نقطه ورود.</div></div>
  <h2 class="section">بر اساس نماد</h2><div class="card">${statsTable(j.by_symbol, symLabel)}</div>
  <h2 class="section">بر اساس نوع ستاپ</h2><div class="card">${statsTable(j.by_zone, (k) => ZONE_FA[k] || k)}${statsTable(j.by_style, (k) => STYLE_FA[k] || k)}</div>
  <h2 class="section">تاریخچه سیگنال‌ها <span class="muted">${digits(hist.length)}</span></h2>
  <div class="card">${hist.length ? `<div class="table-wrap"><table class="t"><thead><tr><th>تاریخ</th><th>نماد</th><th>جهت</th><th>سبک</th><th>امتیاز</th><th>وضعیت</th><th>R</th></tr></thead><tbody>
    ${hist.map((s) => `<tr data-open-chart="${s.symbol}" data-setup="${esc(s.id)}" style="cursor:pointer"><td class="num">${digits(s.created_at?.slice(5) || "")}</td><td class="sym">${symLabel(s.symbol)}</td><td>${s.direction === "long" ? '<span class="up">خرید</span>' : '<span class="down">فروش</span>'}</td><td>${STYLE_FA[s.style]}</td><td class="num">${digits(s.score)}</td><td>${statusPill(s.status)}</td><td class="num ${cls(s.result_r)}">${fmtR(s.result_r)}</td></tr>`).join("")}
  </tbody></table></div>` : `<div class="empty">هنوز سیگنالی ثبت نشده است.</div>`}</div>`;
  if ((j.equity || []).length) {
    const pts = [{ t: j.equity[0].t - 3600, v: 0 }, ...j.equity.map((e) => ({ t: e.t, v: e.r }))];
    charts.push(lineChart($("#eqChart"), pts, { height: 200 }));
  }
}

const MY_KEY = "tr.mytrades";
function myStats(trades) {
  const closed = trades.filter((t) => t.exit != null);
  const rs = closed.map((t) => tradeR(t)).filter((x) => x != null);
  const wins = rs.filter((r) => r > 0), losses = rs.filter((r) => r < 0);
  const gp = wins.reduce((a, b) => a + b, 0), gl = -losses.reduce((a, b) => a + b, 0);
  const pnl = closed.reduce((a, t) => a + (t.risk ? (tradeR(t) || 0) * t.risk : 0), 0);
  return { n: closed.length, open: trades.length - closed.length, wr: rs.length ? (100 * wins.length) / rs.length : null, avg: rs.length ? rs.reduce((a, b) => a + b, 0) / rs.length : null, total: rs.reduce((a, b) => a + b, 0), pf: gl > 0 ? gp / gl : null, pnl };
}
function tradeR(t) {
  const risk = Math.abs(t.entry - t.sl); if (!risk || t.exit == null) return null;
  return ((t.dir === "long" ? t.exit - t.entry : t.entry - t.exit) / risk);
}
function renderMyTrades(el) {
  const trades = store.get(MY_KEY, []);
  const st = myStats(trades);
  const syms = symbols().map((s) => s.symbol);
  el.innerHTML = `
  <div class="grid g2 g4-md" style="margin-top:12px">
    <div class="stat"><div class="k">نرخ برد</div><div class="v">${st.wr != null ? digits(st.wr.toFixed(0)) + "%" : "—"}</div><div class="s">${digits(st.n)} بسته · ${digits(st.open)} باز</div></div>
    <div class="stat"><div class="k">میانگین R</div><div class="v ${cls(st.avg)}">${fmtR(st.avg)}</div><div class="s">جمع ${fmtR(st.total)}</div></div>
    <div class="stat"><div class="k">Profit Factor</div><div class="v">${st.pf != null ? fmt(st.pf, 2) : "—"}</div><div class="s">&nbsp;</div></div>
    <div class="stat"><div class="k">سود/زیان ($)</div><div class="v ${cls(st.pnl)}">${fmt(st.pnl, 2)}</div><div class="s">بر اساس ریسک ثبت‌شده</div></div>
  </div>
  <h2 class="section">ثبت معامله جدید</h2>
  <form class="card" id="tradeForm">
    <div class="grid g2">
      <div class="field"><label>نماد</label><input name="symbol" list="symList" required placeholder="BTCUSDT" class="ltr"><datalist id="symList">${syms.map((s) => `<option value="${s}">`).join("")}</datalist></div>
      <div class="field"><label>جهت</label><select name="dir"><option value="long">خرید</option><option value="short">فروش</option></select></div>
      <div class="field"><label>قیمت ورود</label><input name="entry" type="number" step="any" required inputmode="decimal"></div>
      <div class="field"><label>حد ضرر</label><input name="sl" type="number" step="any" required inputmode="decimal"></div>
      <div class="field"><label>حد سود (اختیاری)</label><input name="tp" type="number" step="any" inputmode="decimal"></div>
      <div class="field"><label>مبلغ ریسک $ (اختیاری)</label><input name="risk" type="number" step="any" inputmode="decimal"></div>
    </div>
    <div class="field" style="margin-top:10px"><label>یادداشت</label><input name="note" placeholder="دلیل ورود، احساس، ..."></div>
    <button class="btn primary full" style="margin-top:12px">افزودن معامله</button>
  </form>
  <h2 class="section">معاملات <span class="row" style="gap:6px"><button class="btn sm ghost" id="exportBtn">خروجی JSON</button><label class="btn sm ghost">ورود JSON<input type="file" id="importFile" accept="application/json" hidden></label></span></h2>
  <div class="card" style="padding:4px 14px">${trades.length ? [...trades].reverse().map((t) => {
    const r = tradeR(t);
    return `<div class="li"><div class="grow"><div class="row" style="gap:6px"><b class="sym">${esc(t.symbol)}</b>${dirPill(t.dir)}${t.exit != null ? pill("بسته", "neutral") : pill("باز", "amber")}</div>
      <div class="muted xs num">ورود ${digits(t.entry)} · SL ${digits(t.sl)}${t.tp ? " · TP " + digits(t.tp) : ""}${t.exit != null ? " · خروج " + digits(t.exit) : ""} · ${digits(new Date(t.opened).toLocaleDateString("fa-IR-u-nu-latn"))}</div>
      ${t.note ? `<div class="xs dim">${esc(t.note)}</div>` : ""}</div>
      <div style="text-align:left">${r != null ? `<div class="bold num ${cls(r)}">${fmtR(r)}</div>` : ""}
      <div class="row" style="gap:4px;margin-top:4px">${t.exit == null ? `<button class="btn sm" data-close="${t.id}">بستن</button>` : ""}<button class="btn sm ghost danger" data-del="${t.id}">حذف</button></div></div></div>`;
  }).join("") : `<div class="empty">هنوز معامله‌ای ثبت نکرده‌اید. داده‌ها فقط روی همین دستگاه ذخیره می‌شوند.</div>`}</div>`;
  $("#tradeForm").onsubmit = (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    const t = { id: Date.now().toString(36), symbol: f.get("symbol").toUpperCase().trim(), dir: f.get("dir"), entry: +f.get("entry"), sl: +f.get("sl"), tp: f.get("tp") ? +f.get("tp") : null, risk: f.get("risk") ? +f.get("risk") : null, note: f.get("note"), opened: Date.now(), exit: null };
    if (t.entry === t.sl) return toast("حد ضرر نمی‌تواند با ورود برابر باشد");
    store.set(MY_KEY, [...trades, t]); toast("معامله ثبت شد"); render();
  };
  $$("[data-close]", el).forEach((b) => (b.onclick = () => {
    const v = prompt("قیمت خروج:"); if (v == null || v === "" || isNaN(+v)) return;
    store.set(MY_KEY, trades.map((t) => (t.id === b.dataset.close ? { ...t, exit: +v, closed: Date.now() } : t))); render();
  }));
  $$("[data-del]", el).forEach((b) => (b.onclick = () => { if (confirm("این معامله حذف شود؟")) { store.set(MY_KEY, trades.filter((t) => t.id !== b.dataset.del)); render(); } }));
  $("#exportBtn").onclick = () => {
    const blob = new Blob([JSON.stringify({ app: "trade-radar", version: 1, trades }, null, 2)], { type: "application/json" });
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `trade-radar-trades-${new Date().toISOString().slice(0, 10)}.json`; a.click();
  };
  $("#importFile").onchange = async (e) => {
    try {
      const j = JSON.parse(await e.target.files[0].text());
      const list = Array.isArray(j) ? j : j.trades;
      if (!Array.isArray(list)) throw 0;
      const ids = new Set(trades.map((t) => t.id));
      store.set(MY_KEY, [...trades, ...list.filter((t) => t && t.id && !ids.has(t.id) && isFinite(t.entry) && isFinite(t.sl))]);
      toast("وارد شد"); render();
    } catch { toast("فایل نامعتبر است"); }
  };
}

// ------------------------------------------------------------------ review
const DIM_FA = { type: "نوع ستاپ", symbol: "نماد", session: "سشن", style: "سبک", bucket: "بازه امتیاز", source: "منتشرشده / نزدیک" };
const SESSION_FA = { asia: "آسیا", london: "لندن", ny: "نیویورک", off: "خارج از سشن" };
const SRC_FA = { published: "منتشرشده", near: "نزدیک به ستاپ" };
function catLabel(dim, k) {
  if (dim === "type") return ZONE_FA[k] || k;
  if (dim === "symbol") return symLabel(k);
  if (dim === "session") return SESSION_FA[k] || k;
  if (dim === "style") return STYLE_FA[k] || k;
  if (dim === "source") return SRC_FA[k] || k;
  return digits(k);
}
function renderReview(el) {
  const rv = D.review;
  if (!rv) { el.innerHTML = empty("🧭", "بازبینی هنوز اجرا نشده است. اولین بازبینی صبح بعد از اولین روز تحلیل ساخته می‌شود."); return; }
  const y = rv.yesterday, w = rv.windows[UI.rvWindow] || {};
  const cats = (w.categories || {})[UI.rvDim] || {};
  const rule = rv.adjustment_rule || {};
  const hist = (D.reviewHist?.days || []).slice(-10).reverse();
  el.innerHTML = `
  <div class="card hero">
    <div class="muted small">کارنامه دیروز</div>
    <div class="label">${y.date ? digits(new Intl.DateTimeFormat("fa-IR-u-ca-persian-nu-latn", { weekday: "long", day: "numeric", month: "long" }).format(new Date(y.date + "T12:00:00+03:30"))) : "—"}</div>
    <div class="grid g3" style="margin-top:10px">
      <div><div class="muted xs">ستاپ‌ها</div><div class="bold">${digits(y.setups.n)}</div><div class="xs dim">${digits(y.published_n)} منتشر · ${digits(y.near_n)} نزدیک</div></div>
      <div><div class="muted xs">فعال‌شده</div><div class="bold">${digits(y.triggered_n)}</div><div class="xs dim">TP1 ${digits(y.tp_n)} · SL ${digits(y.sl_n)}</div></div>
      <div><div class="muted xs">سطوح نگه‌داشته</div><div class="bold">${y.levels.accuracy != null ? digits(y.levels.accuracy) + "%" : "—"}</div><div class="xs dim">${digits(y.levels.n)} تست</div></div>
    </div>
  </div>
  <h2 class="section">درس‌های امروز</h2>
  <div class="card">${(rv.lessons || []).map((l) => `<div class="lesson"><span>💡</span><span>${isoNums(digits(esc(l)))}</span></div>`).join("")}</div>
  <h2 class="section">دقت بایاس دیروز <span class="muted">جهت حرکت ۲۴ ساعت بعد</span></h2>
  <div class="card"><div class="bars">${Object.entries(y.bias_by_tf).map(([tf, v]) => bar(tf + (v.n ? ` (${digits(v.n)})` : ""), v.accuracy, 100, "%")).join("")}</div>
  ${(y.bias_items || []).length ? `<details class="more"><summary>جزئیات بایاس‌ها ▾</summary><div class="table-wrap"><table class="t"><thead><tr><th>نماد</th><th>TF</th><th>بایاس</th><th>حرکت</th><th>نتیجه</th></tr></thead><tbody>
    ${y.bias_items.map((b) => `<tr><td class="sym">${symLabel(b.symbol)}</td><td>${b.tf}</td><td><span class="tfb ${b.bias}">${BIAS_FA[b.bias]}</span></td><td class="num ${cls(b.move_pct)}">${b.move_pct != null ? fmtPct(b.move_pct) : "—"}</td><td>${{ correct: pill("درست", "good"), wrong: pill("غلط", "bad"), flat: pill("بی‌حرکت"), pending: pill("در انتظار"), no_data: pill("بدون داده") }[b.result] || b.result}</td></tr>`).join("")}
  </tbody></table></div></details>` : ""}</div>
  ${(y.items || []).length ? `<h2 class="section">نمره ستاپ‌های دیروز</h2><div class="card"><div class="table-wrap"><table class="t"><thead><tr><th>نماد</th><th>جهت</th><th>نوع</th><th>امتیاز</th><th>وضعیت</th><th>MFE</th><th>MAE</th><th>R</th></tr></thead><tbody>
    ${y.items.map((g) => `<tr><td class="sym">${symLabel(g.symbol)}</td><td>${g.direction === "long" ? '<span class="up">خرید</span>' : '<span class="down">فروش</span>'}</td><td>${g.published ? "منتشر" : "نزدیک"}</td><td class="num">${digits(g.score)}</td><td>${statusPill(g.status)}</td><td class="num up">${g.mfe_r != null ? digits(g.mfe_r) + "R" : "—"}</td><td class="num down">${g.mae_r != null ? digits(g.mae_r) + "R" : "—"}</td><td class="num ${cls(g.result_r)}">${fmtR(g.result_r)}</td></tr>`).join("")}
  </tbody></table></div></div>` : ""}
  <h2 class="section">دقت بر اساس دسته <div class="seg" id="rvWin">${[["7d", "۷ روز"], ["30d", "۳۰ روز"]].map(([k, t]) => `<button data-k="${k}" class="${UI.rvWindow === k ? "on" : ""}">${t}</button>`).join("")}</div></h2>
  <div class="card">
    <div class="seg" id="rvDim" style="margin-bottom:10px">${Object.entries(DIM_FA).map(([k, t]) => `<button data-k="${k}" class="${UI.rvDim === k ? "on" : ""}">${t}</button>`).join("")}</div>
    ${Object.keys(cats).length ? `<div class="bars">${Object.entries(cats).sort((a, b) => (b[1].win_rate ?? -1) - (a[1].win_rate ?? -1)).map(([k, v]) =>
      `<div>${bar(catLabel(UI.rvDim, k), v.win_rate, 100, "%")}<div class="xs dim" style="margin:-2px 104px 4px 0">${digits(v.resolved)} بسته از ${digits(v.n)} · میانگین ${fmtR(v.avg_r)} · فعال‌شدن ${v.trigger_rate != null ? digits(v.trigger_rate) + "%" : "—"}</div></div>`).join("")}</div>`
      : `<div class="empty">در این بازه داده‌ای نیست.</div>`}
    <div class="sep"></div>
    <div class="row between small"><span>کل ستاپ‌ها</span><span class="num">${digits(w.setups?.resolved ?? 0)} بسته · برد ${w.setups?.win_rate != null ? digits(w.setups.win_rate) + "%" : "—"} · ${fmtR(w.setups?.avg_r)}</span></div>
    <div class="row between small"><span>بایاس (همه تایم‌ها)</span><span class="num">${Object.entries(w.bias_by_tf || {}).map(([k, v]) => `${k}: ${v.accuracy != null ? digits(v.accuracy) + "%" : "—"}`).join(" · ") || "—"}</span></div>
    <div class="row between small"><span>نگه‌داشتن سطوح</span><span class="num">${w.levels?.accuracy != null ? digits(w.levels.accuracy) + "% (" + digits(w.levels.n) + ")" : "—"}</span></div>
  </div>
  <h2 class="section">تنظیم خودکار امتیاز <span class="muted">شفاف و محدود</span></h2>
  <div class="card">
    <div class="muted xs" style="margin-bottom:8px">بر اساس میانگین R ستاپ‌های بسته‌شده هر دسته در ${digits(rule.window_days || 30)} روز اخیر: ${digits(rule.points_per_r || 8)} امتیاز به ازای هر ۱R، فقط با حداقل ${digits(rule.min_samples || 10)} نمونه، و حداکثر ±${digits(rule.cap || 10)} امتیاز.</div>
    <div class="table-wrap"><table class="t"><thead><tr><th>دسته</th><th>نمونه</th><th>برد</th><th>میانگین R</th><th>تنظیم</th></tr></thead><tbody>
    ${Object.entries(rv.adjustments || {}).map(([k, a]) => `<tr><td>${ZONE_FA[k] || k}</td><td class="num">${digits(a.resolved)}</td><td class="num">${a.win_rate != null ? digits(a.win_rate) + "%" : "—"}</td><td class="num ${cls(a.avg_r)}">${fmtR(a.avg_r)}</td><td>${a.active ? `<b class="num ${cls(a.points)}">${digits((a.points > 0 ? "+" : "") + a.points)}</b>` : `<span class="muted xs">غیرفعال (${digits(a.resolved)}/${digits(rule.min_samples || 10)})</span>`}</td></tr>`).join("")}
    </tbody></table></div>
  </div>
  ${hist.length ? `<h2 class="section">روزهای گذشته</h2><div class="card"><div class="table-wrap"><table class="t"><thead><tr><th>تاریخ</th><th>ستاپ</th><th>فعال</th><th>TP</th><th>SL</th><th>بایاس H4</th><th>سطوح</th></tr></thead><tbody>
    ${hist.map((d) => `<tr><td class="num">${digits(d.date.slice(5))}</td><td class="num">${digits(d.setups)}</td><td class="num">${digits(d.triggered)}</td><td class="num up">${digits(d.tp)}</td><td class="num down">${digits(d.sl)}</td><td class="num">${d.bias_accuracy?.H4 != null ? digits(d.bias_accuracy.H4) + "%" : "—"}</td><td class="num">${d.level_hold != null ? digits(d.level_hold) + "%" : "—"}</td></tr>`).join("")}
  </tbody></table></div></div>` : ""}`;
}

// ------------------------------------------------------------------ tools
const INSTR = {
  EURUSD: { pip: 0.0001, type: "fx", quoteUsd: true }, GBPUSD: { pip: 0.0001, type: "fx", quoteUsd: true }, AUDUSD: { pip: 0.0001, type: "fx", quoteUsd: true },
  USDJPY: { pip: 0.01, type: "fx", baseUsd: true }, USDCAD: { pip: 0.0001, type: "fx", baseUsd: true },
  XAUUSD: { pip: 0.1, type: "gold" }, CRYPTO: { type: "crypto" },
};
function pipValuePerLot(sym, price) {
  const i = INSTR[sym];
  if (i.type === "gold") return 100 * i.pip;          // 100 oz × 0.1 = $10 per pip
  if (i.quoteUsd) return 100000 * i.pip;              // $10
  return (100000 * i.pip) / price;                    // USDJPY / USDCAD: converted with entry price
}
function renderTools(el) {
  const pre = UI.calcPrefill || {};
  const saved = store.get("tr.calc", { balance: 1000, risk: 1 });
  const instr = pre.symbol ? (pre.symbol.endsWith("USDT") ? "CRYPTO" : pre.symbol) : saved.instr || "EURUSD";
  el.innerHTML = `
  <h2 class="section">محاسبه حجم معامله</h2>
  <form class="card" id="psForm">
    <div class="grid g2">
      <div class="field"><label>موجودی حساب ($)</label><input name="balance" type="number" step="any" value="${saved.balance}" inputmode="decimal"></div>
      <div class="field"><label>ریسک هر معامله (%)</label><input name="risk" type="number" step="any" value="${saved.risk}" inputmode="decimal"></div>
      <div class="field"><label>نماد</label><select name="instr">${Object.keys(INSTR).map((k) => `<option value="${k}" ${k === instr ? "selected" : ""}>${k === "CRYPTO" ? "کریپتو (اسپات/فیوچرز)" : symLabel(k)}</option>`).join("")}</select></div>
      <div class="field"><label>قیمت ورود</label><input name="entry" type="number" step="any" value="${pre.entry ?? ""}" inputmode="decimal"></div>
      <div class="field"><label>حد ضرر</label><input name="sl" type="number" step="any" value="${pre.sl ?? ""}" inputmode="decimal"></div>
      <div class="field"><label>حد سود (اختیاری)</label><input name="tp" type="number" step="any" value="${pre.tp ?? ""}" inputmode="decimal"></div>
    </div>
    <div class="result-box" id="psOut"><span class="muted small">ورود و حد ضرر را وارد کنید.</span></div>
  </form>
  <h2 class="section">ماشین‌حساب ریسک به ریوارد</h2>
  <form class="card" id="rrForm">
    <div class="grid g2">
      <div class="field"><label>ورود</label><input name="entry" type="number" step="any" inputmode="decimal"></div>
      <div class="field"><label>حد ضرر</label><input name="sl" type="number" step="any" inputmode="decimal"></div>
      <div class="field"><label>TP1</label><input name="tp1" type="number" step="any" inputmode="decimal"></div>
      <div class="field"><label>TP2 (اختیاری)</label><input name="tp2" type="number" step="any" inputmode="decimal"></div>
    </div>
    <div class="result-box" id="rrOut"><span class="muted small">مقادیر را وارد کنید.</span></div>
  </form>
  <div class="muted xs" style="margin-top:10px">ارزش پیپ برای حساب دلاری: جفت‌ارزهای XXX/USD هر لات ۱۰ دلار؛ USD/JPY و USD/CAD با قیمت ورود تبدیل می‌شوند؛ طلا: هر لات ۱۰۰ اونس و هر پیپ ۰٫۱ دلار (برخی بروکرها متفاوت‌اند).</div>`;
  UI.calcPrefill = null;
  const ps = $("#psForm"), rr = $("#rrForm");
  const calcPS = () => {
    const f = Object.fromEntries(new FormData(ps));
    const bal = +f.balance, riskPct = +f.risk, entry = +f.entry, sl = +f.sl, tp = f.tp ? +f.tp : null;
    store.set("tr.calc", { balance: f.balance, risk: f.risk, instr: f.instr });
    const out = $("#psOut");
    if (!bal || !riskPct || !entry || !sl || entry === sl) { out.innerHTML = `<span class="muted small">ورود و حد ضرر را وارد کنید.</span>`; return; }
    const riskUsd = (bal * riskPct) / 100, dist = Math.abs(entry - sl);
    const rrTxt = tp ? `<div class="kpi-line"><span>ریسک به ریوارد</span><b class="num">${digits("1:" + (Math.abs(tp - entry) / dist).toFixed(2))}</b></div><div class="kpi-line"><span>سود بالقوه</span><b class="num up">$${fmt((Math.abs(tp - entry) / dist) * riskUsd, 2)}</b></div>` : "";
    if (f.instr === "CRYPTO") {
      const qty = riskUsd / dist, notional = qty * entry;
      out.innerHTML = `<div class="muted xs">مقدار</div><div class="big num">${fmt(qty, qty < 1 ? 6 : 4)}</div>
        <div class="kpi-line"><span>ارزش پوزیشن</span><b class="num">$${fmt(notional, 2)}</b></div>
        <div class="kpi-line"><span>اهرم لازم</span><b class="num">${digits((notional / bal).toFixed(2))}x</b></div>
        <div class="kpi-line"><span>مبلغ ریسک</span><b class="num down">$${fmt(riskUsd, 2)}</b></div>
        <div class="kpi-line"><span>فاصله حد ضرر</span><b class="num">${digits(((dist / entry) * 100).toFixed(2))}%</b></div>${rrTxt}`;
    } else {
      const i = INSTR[f.instr], pips = dist / i.pip, pv = pipValuePerLot(f.instr, entry);
      const lots = riskUsd / (pips * pv);
      const units = lots * (i.type === "gold" ? 100 : 100000);
      out.innerHTML = `<div class="muted xs">حجم (لات استاندارد)</div><div class="big num">${fmt(lots, 2)} <span class="small muted">lot</span></div>
        <div class="kpi-line"><span>واحد</span><b class="num">${fmt(units, 0)} ${i.type === "gold" ? "oz" : ""}</b></div>
        <div class="kpi-line"><span>مینی / میکرو لات</span><b class="num">${fmt(lots * 10, 1)} / ${fmt(lots * 100, 0)}</b></div>
        <div class="kpi-line"><span>فاصله حد ضرر</span><b class="num">${fmt(pips, 1)} pip</b></div>
        <div class="kpi-line"><span>ارزش هر پیپ (۱ لات)</span><b class="num">$${fmt(pv, 2)}</b></div>
        <div class="kpi-line"><span>مبلغ ریسک</span><b class="num down">$${fmt(riskUsd, 2)}</b></div>${rrTxt}`;
    }
  };
  const calcRR = () => {
    const f = Object.fromEntries(new FormData(rr));
    const e = +f.entry, s = +f.sl, t1 = +f.tp1, t2 = f.tp2 ? +f.tp2 : null, out = $("#rrOut");
    if (!e || !s || !t1 || e === s) { out.innerHTML = `<span class="muted small">مقادیر را وارد کنید.</span>`; return; }
    const risk = Math.abs(e - s), r1 = Math.abs(t1 - e) / risk, r2 = t2 ? Math.abs(t2 - e) / risk : null;
    const valid = (t1 - e) * (e - s) > 0;
    const managed = r2 ? 0.5 * r1 + 0.5 * r2 : r1;
    out.innerHTML = `${valid ? "" : `<div class="warn small">⚠️ جهت TP و SL با هم سازگار نیست.</div>`}
      <div class="kpi-line"><span>R:R تا TP1</span><b class="num">${digits("1:" + r1.toFixed(2))}</b></div>
      ${r2 ? `<div class="kpi-line"><span>R:R تا TP2</span><b class="num">${digits("1:" + r2.toFixed(2))}</b></div><div class="kpi-line"><span>نیمی در TP1، بقیه در TP2</span><b class="num">${fmtR(managed)}</b></div>` : ""}
      <div class="kpi-line"><span>نرخ برد لازم برای سربه‌سر</span><b class="num">${digits((100 / (1 + managed)).toFixed(1))}%</b></div>`;
  };
  ps.oninput = calcPS; rr.oninput = calcRR; ps.onsubmit = rr.onsubmit = (e) => e.preventDefault();
  calcPS();
}

// ------------------------------------------------------------------ events
document.addEventListener("click", (e) => {
  const t = e.target.closest("[data-tab],[data-go],[data-open-chart],[data-calc],#setupSeg button,#wlSeg button,#calSeg button,#calImp,#tfSeg button,#ovChips button,#jSeg button,#rvWin button,#rvDim button");
  if (!t) return;
  if (t.dataset.tab) return go(t.dataset.tab);
  if (t.dataset.go) { e.preventDefault(); return go(t.dataset.go); }
  if (t.dataset.calc) { UI.calcPrefill = JSON.parse(t.dataset.calc); return go("tools"); }
  if (t.dataset.openChart) { if (e.target.closest("details, summary")) return; return openChart(t.dataset.openChart, t.dataset.setup); }
  const p = t.parentElement.id;
  if (p === "setupSeg") UI.setupFilter = t.dataset.k;
  else if (p === "wlSeg") UI.wlFilter = t.dataset.k;
  else if (p === "calSeg") UI.calFilter = t.dataset.k;
  else if (t.id === "calImp") UI.calImportant = !UI.calImportant;
  else if (p === "tfSeg") UI.chart.tf = t.dataset.k;
  else if (p === "ovChips") UI.chart.show[t.dataset.k] = !UI.chart.show[t.dataset.k];
  else if (p === "jSeg") UI.jTab = t.dataset.k;
  else if (p === "rvWin") UI.rvWindow = t.dataset.k;
  else if (p === "rvDim") UI.rvDim = t.dataset.k;
  render();
});
document.addEventListener("change", (e) => {
  if (e.target.id === "chartSym") { UI.chart.symbol = e.target.value; UI.chart.setupId = null; render(); }
  if (e.target.id === "chartSetup") { UI.chart.setupId = e.target.value || null; render(); }
});
$("#sheetBackdrop").onclick = closeSheets;
$("#settingsBtn").onclick = () => openSheet("#settingsSheet");
$("#closeSettings").onclick = closeSheets;
$("#setFaDigits").checked = S.faDigits;
$("#setLive").checked = S.live;
$("#setFaDigits").onchange = (e) => { S.faDigits = e.target.checked; localStorage.setItem("tr.faDigits", S.faDigits ? "1" : "0"); render(); loadAll().then(render); };
$("#setLive").onchange = (e) => { S.live = e.target.checked; localStorage.setItem("tr.live", S.live ? "1" : "0"); if (S.live) refreshLive(); render(); };
$("#refreshBtn").onclick = async () => {
  const b = $("#refreshBtn"); b.classList.add("spin");
  await loadAll(); await refreshLive(); render(); b.classList.remove("spin"); toast("به‌روز شد");
};
window.addEventListener("online", () => $("#offlineBanner").classList.add("hidden"));
window.addEventListener("offline", () => $("#offlineBanner").classList.remove("hidden"));
window.addEventListener("hashchange", () => { const h = location.hash.slice(1); if (h && h !== UI.tab) go(h, false); });
document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshLive(); });

setInterval(() => { if (UI.tab === "dashboard") tickClock(); }, 1000);
setInterval(() => { if (UI.tab === "calendar") render(); }, 60000);
setInterval(refreshLive, 30000);

(async function init() {
  const h = location.hash.slice(1);
  const valid = ["dashboard", "setups", "chart", "watchlist", "calendar", "journal", "review", "tools"];
  render();
  await loadAll();
  go(valid.includes(h) ? h : "dashboard", false);
  refreshLive();
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
})();
