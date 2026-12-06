import {
  S, digits, fmt, fmtPct, fmtR, fmtToman, esc, cls, tehTime, tehDateTime, persianToday, tehDayKey, dayLabel, countdown, ago,
  SESSIONS, sessionState, store, toast, scoreRing, isoNums, BIAS_FA, STATUS_FA, ZONE_FA, STYLE_FA, symLabel, isIran, kindOf,
  icon, applyTheme, parts, TEH, tomanRange,
} from "./util.js";
import { RadarChart, lineChart } from "./chart.js";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const D = { report: null, journal: null, history: null, calendar: null, review: null, reviewHist: null, backtest: null, learning: null, rulesLog: null, candles: {}, live: {}, liveSrc: null, fromCache: false };
const UI = { tab: "dashboard", setupFilter: "all", wlFilter: "crypto", calFilter: "today", calImportant: true, irTab: "prices",
  chart: { symbol: "BTCUSDT", tf: "H1", setupId: null, mtf: false, show: { ema: true, zones: true, sr: true, structure: true } },
  rvWindow: "30d", rvDim: "type", jTab: "signals", btDim: "market", btPeriod: "oos", toolsTab: "size" };
let chartObj = null;
const charts = [];
const miniCharts = [];

const FNG_FA = { "Extreme Fear": "ترس شدید", Fear: "ترس", Neutral: "خنثی", Greed: "طمع", "Extreme Greed": "طمع شدید" };
const BREAK_MAX = { htf_bias: 15, structure: 12, zone: 15, liquidity: 8, trigger: 8, confirmation: 10, rr: 7, cost: 7 };
const BREAK_FA = { htf_bias: "بایاس تایم بالا", structure: "ساختار بازار", zone: "کیفیت ناحیه", liquidity: "نقدینگی", trigger: "تریگر ورود", confirmation: "تأییدیه‌ها", rr: "ریسک به ریوارد", cost: "کارایی هزینه" };
const SRC_NAMES = { fear_greed: "ترس و طمع", btc_dominance: "دامیننس", calendar: "تقویم", dxy: "DXY", derivatives: "فاندینگ/OI", review: "بازبینی", iran: "tgju" };
const FUND_FA = { news: "اخبار", dxy: "شاخص دلار", funding: "فاندینگ/OI", positioning: "نسبت لانگ/شورت", sentiment: "احساسات بازار", ons: "روند انس", dollar: "روند دلار", valuation: "حباب/ارزش‌گذاری", quote: "کهنگی قیمت" };
const TRIG_FA = { confirmed: ["تریگر تأیید شد", "accent"], in_zone: ["قیمت در ناحیه", "accent"], waiting: ["لیمیت در انتظار", ""] };
const MARKET_FA = { crypto: "کریپتو", forex: "فارکس و طلا", iran: "بازار ایران" };
const SQUEEZE_FA = { longsqueeze: "ریسک لانگ‌اسکوئیز", shortsqueeze: "ریسک شورت‌اسکوئیز" };

// ------------------------------------------------------------------ data
async function getJSON(path) {
  const res = await fetch(`${path}?t=${Math.floor(Date.now() / 60000)}`, { cache: "no-cache" });
  if (!res.ok) throw new Error(path + " " + res.status);
  if (res.headers.get("x-from-cache")) D.fromCache = true;
  return res.json();
}
async function loadAll() {
  D.fromCache = false;
  const files = { report: "data/report.json", journal: "data/journal.json", history: "data/history.json", calendar: "data/calendar.json", review: "data/review.json", reviewHist: "data/review_history.json", backtest: "data/backtest.json", learning: "data/learning.json", rulesLog: "data/rules_log.json" };
  await Promise.all(Object.entries(files).map(async ([k, p]) => { try { D[k] = await getJSON(p); } catch (e) { console.warn(e); } }));
  D.candles = {};
  $("#offlineBanner").classList.toggle("hidden", !(D.fromCache || !navigator.onLine));
  const r = D.report;
  $("#updatedAt").textContent = r ? `آخرین تحلیل ${ago(r.generated)} · ${tehTime(r.generated)}` : "داده‌ای موجود نیست";
}
async function loadCandles(sym) {
  if (!D.candles[sym]) D.candles[sym] = await getJSON(`data/candles/${sym}.json`);
  return D.candles[sym];
}
const symbols = () => (D.report?.symbols || []);
const symInfo = (s) => symbols().find((x) => x.symbol === s);
const allSetups = () => { const r = D.report || {}; return [...(r.setups || []), ...(r.open_signals || [])]; };
const iranQ = (k) => (D.report?.iran?.quotes || []).find((q) => q.key === k);
const usdToman = () => iranQ("price_dollar_rl")?.price || null;

// ------------------------------------------------------------------ live crypto prices (best effort, silent fallback)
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
      if (Object.keys(res).length) { D.live = res; D.liveSrc = name; D.liveAt = Date.now(); if (UI.tab === "watchlist") render(); return; }
    } catch { /* try next */ }
  }
  D.liveSrc = null;
}

// ------------------------------------------------------------------ navigation
const PRIMARY = ["dashboard", "setups", "iran", "chart", "watchlist"];
const VALID = [...PRIMARY, "calendar", "journal", "review", "backtest", "tools"];
function go(tab, push = true) {
  if (tab === "more") return openSheet("#moreSheet");
  closeSheets();
  UI.tab = tab;
  $$(".view").forEach((v) => (v.hidden = v.id !== "view-" + tab));
  $$("#tabbar button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab || (b.dataset.tab === "more" && !PRIMARY.includes(tab))));
  $$("#moreSheet button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  if (push) history.replaceState(null, "", "#" + tab);
  render();
  window.scrollTo({ top: 0 });
}
function openSheet(id) { $("#sheetBackdrop").classList.remove("hidden"); $(id).classList.remove("hidden"); }
function closeSheets() { $("#sheetBackdrop").classList.add("hidden"); $$(".sheet").forEach((s) => s.classList.add("hidden")); }

function render() {
  charts.splice(0).forEach((c) => { try { c.remove(); } catch {} });
  miniCharts.splice(0).forEach((c) => { try { c.destroy(); } catch {} });
  const fn = { dashboard: renderDashboard, setups: renderSetups, iran: renderIran, chart: renderChart, watchlist: renderWatchlist, calendar: renderCalendar, journal: renderJournal, review: renderReview, backtest: renderBacktest, tools: renderTools }[UI.tab];
  const el = $("#view-" + UI.tab);
  if (!D.report && !["tools", "journal"].includes(UI.tab)) {
    el.innerHTML = `<div class="skeleton"></div><div class="skeleton" style="margin-top:12px"></div><div class="skeleton" style="margin-top:12px"></div>`;
    return;
  }
  fn(el);
}

// ------------------------------------------------------------------ components
const chip = (txt, c = "") => `<span class="chip ${c}">${txt}</span>`;
const dirChip = (d) => chip(d === "long" ? "▲ خرید" : "▼ فروش", d);
const statusChip = (s) => { const [t, c] = STATUS_FA[s] || [s, ""]; return chip(t, { good: "up", bad: "down", blue: "accent", amber: "accent", neutral: "" }[c] ?? ""); };
const empty = (ic, title, txt = "") => `<div class="card empty"><span class="ico">${ic.length > 3 ? icon(ic) : ic}</span><b>${title}</b>${txt}</div>`;
const sec = (title, { count = null, sub = "", link = null } = {}) => `<div class="sec"><h2>${title}${count !== null ? ` <span class="count num">${digits(count)}</span>` : ""}${sub ? ` <span class="sub">${sub}</span>` : ""}</h2>${link ? `<a href="#${link[0]}" data-go="${link[0]}">${link[1]} ${icon("arrow", "sm")}</a>` : ""}</div>`;
const kv = (k, v) => `<div class="kv"><span>${k}</span><span>${v}</span></div>`;
const exp = (summary, inner, open = false) => `<details class="exp" ${open ? "open" : ""}><summary>${summary}</summary><div class="in">${inner}</div></details>`;
const unitT = `<span class="unit">تومان</span>`;
function px(v, s) {  // price formatter that knows Iranian (toman) assets
  if (isIran(s?.symbol || "")) return `<span class="num">${fmtToman(v)}</span>`;
  return `<span class="num">${fmt(v, s?.decimals ?? 2)}</span>`;
}
function segLabel(k) {
  const [kind, a, b] = String(k).split(":");
  if (kind === "type") return `${MARKET_FA[a] || a} · ${STYLE_FA[b] || b}`;
  if (kind === "sym") return symLabel(a);
  if (kind === "tag") return ZONE_FA[a] || a;
  return ZONE_FA[k] || k;
}
const faDate = (ts, o = { year: "numeric", month: "short" }) => digits(new Intl.DateTimeFormat("fa-IR-u-ca-persian-nu-latn", { timeZone: "Asia/Tehran", ...o }).format(new Date(ts * 1000)));
const pctTxt = (n, dec = 2) => (n === null || n === undefined ? "—" : digits((n > 0 ? "+" : "") + Number(n).toFixed(dec) + "%"));

function setupCard(s, compact = false) {
  const trig = s.entry_mode === "confirm" && s.trigger_state === "waiting" ? ["در انتظار تأیید", ""] : (TRIG_FA[s.trigger_state] || null);
  const adjSrc = s.learning || s.adjustment;
  const adj = adjSrc && adjSrc.total ? adjSrc : null;
  const plan = s.exit_plan;
  const tpP = s.tp1_price || s.tp_partial;
  const bd = Object.entries(s.breakdown || {}).map(([k, v]) => bar(BREAK_FA[k] || k, v, BREAK_MAX[k] || 10)).join("");
  const fb = Object.entries(s.fund_breakdown || {}).filter(([, v]) => v).map(([k, v]) => kv(FUND_FA[k] || k, `<b class="down num">${digits(v)}</b>`)).join("");
  const lockNow = s.news_lock?.locked_now;
  const locks = (s.news_lock?.windows || []);
  const warnN = (s.news_warning || []).length + (s.correlation || []).length;
  const ir = isIran(s.symbol);
  const conf = s.entry_mode === "confirm";
  const flags = [];
  if (conf && (s.status || "pending") === "pending") flags.push(`<div class="flag">${icon("info", "sm")}<span>ورود تأییدی: صبر کنید قیمت ناحیه را لمس کند و یک کندل M15 ${s.direction === "long" ? "بالای" : "زیر"} لبه ناحیه بسته شود؛ ورود در قیمت بسته شدن. اگر قبل از آن حد ضرر خورد، ستاپ باطل است.</span></div>`);
  if (lockNow) flags.push(`<div class="flag">${icon("lock", "sm")}<span>قفل خبری فعال است — تا پایان پنجره خبر وارد نشوید.</span></div>`);
  (s.correlation || []).forEach((c) => flags.push(`<div class="flag">${icon("layers", "sm")}<span>${isoNums(digits(esc(c)))}</span></div>`));
  return `<article class="card setup" data-id="${esc(s.id)}">
  <div class="head" data-open-chart="${esc(s.symbol)}" data-setup="${esc(s.id)}">
    ${scoreRing(s.score)}
    <div style="flex:1;min-width:0">
      <div class="title"><span class="${ir ? "" : "sym"}">${symLabel(s.symbol)}</span><span class="nm">${esc(ir ? "" : s.name || "")}</span></div>
      <div class="meta">${dirChip(s.direction)}${chip(STYLE_FA[s.style] + " · " + s.timeframe)}${chip("R:R " + digits(Number(s.rr).toFixed(1)), "ghost")}${statusChip(s.status || "pending")}</div>
    </div>
  </div>
  <div class="lv ${ir ? "rows" : ""}">
    ${ir ? `<div class="wide"><div class="zr"><span class="k">ناحیه ورود (تومان)</span><span class="v">${px(s.entry_low, s)} – ${px(s.entry_high, s)}</span></div><div class="zr"><span class="k">لیمیت در میانه</span><span class="v">${px(s.entry, s)}</span></div></div>`
    : conf ? `<div class="wide"><div><div class="k">ناحیه ورود</div><div class="v">${px(s.entry_low, s)} – ${px(s.entry_high, s)}</div></div><div style="text-align:left"><div class="k">${s.fill_price ? "ورود تأییدشده" : s.direction === "long" ? "تأیید: بسته شدن بالای" : "تأیید: بسته شدن زیر"}</div><div class="v">${px(s.fill_price || s.confirm_level, s)}</div></div></div>`
    : `<div class="wide"><div><div class="k">ناحیه ورود</div><div class="v">${px(s.entry_low, s)} – ${px(s.entry_high, s)}</div></div><div style="text-align:left"><div class="k">لیمیت</div><div class="v">${px(s.entry, s)}</div></div></div>`}
    <div><div class="k">حد ضرر</div><div class="v sl">${px(s.sl, s)}</div></div>
    ${plan && tpP ? `<div><div class="k">TP1 · ${digits(plan.tp1_r)}R · ⅓</div><div class="v tp">${px(tpP, s)}</div></div>
    <div><div class="k">هدف نهایی · ${digits(Number(s.rr_tp2).toFixed(1))}R</div><div class="v tp">${px(s.tp2, s)}</div></div>`
    : `<div><div class="k">TP1 · ${digits(Number(s.rr_tp1).toFixed(1))}R</div><div class="v tp">${px(s.tp1, s)}</div></div>
    <div><div class="k">TP2 · ${digits(Number(s.rr_tp2).toFixed(1))}R</div><div class="v tp">${px(s.tp2, s)}</div></div>`}
  </div>
  ${flags.length ? `<div class="flags">${flags.join("")}</div>` : ""}
  ${compact ? "" : `
  ${exp(`<span>چرا این ستاپ؟</span><span class="chips">${trig ? chip(trig[0], trig[1]) : ""}</span>`, `
    <div class="chips" style="margin-bottom:8px">${chip("ناحیه: " + (ZONE_FA[s.zone_type] || s.zone_type) + " " + (s.zone_tf || ""))}${s.price_at_creation ? chip("قیمت هنگام تحلیل " + (ir ? fmtToman(s.price_at_creation) : fmt(s.price_at_creation, s.decimals))) : ""}</div>
    <ul class="reasons">${(s.reasons || []).map((r) => `<li>${isoNums(digits(esc(r)))}</li>`).join("")}</ul>`)}
  ${warnN ? exp(`<span>هشدارها</span>${chip(digits(warnN), "warn")}`, `<div class="stack">${(s.news_warning || []).map((w) => `<div class="flag">${icon("warn", "sm")}<span>${isoNums(digits(esc(w)))}</span></div>`).join("")}
     ${locks.length ? `<div class="muted xs">پنجره‌های قفل خبری (±۳۰ دقیقه): ${locks.map((w) => `${esc(w.country)} ${esc(w.title)} ${tehTime(w.from_ts)}–${tehTime(w.to_ts)}`).join("، ")}</div>` : ""}</div>`) : ""}
  ${exp("<span>امتیاز، ابطال و زمان‌ها</span>", `
    <div class="kv"><span>تکنیکال</span><b class="num">${digits(s.technical)} / ${digits(75)}</b></div>
    <div class="bars" style="margin-bottom:8px">${bd}</div>
    <div class="kv"><span>فاندامنتال</span><b class="num">${digits(s.fundamental)} / ${digits(25)}</b></div>
    ${fb || `<div class="muted xs" style="padding:4px 0">بدون کسر امتیاز فاندامنتال</div>`}
    ${adj ? kv("یادگیری خودکار", `<b class="num ${cls(adj.total)}">${digits((adj.total > 0 ? "+" : "") + adj.total)}</b>`) + `<div class="muted xs">${Object.entries(adj.parts).map(([k, v]) => `${segLabel(k)}: ${digits((v > 0 ? "+" : "") + v)}`).join(" · ")}</div>` : ""}
    ${plan ? kv("برنامه معامله", `<span class="small" style="text-align:left">⅓ در TP1 (${digits(plan.tp1_r)}R)، سپس حد ضرر به ورود؛ ⅔ تا هدف نهایی</span>`) : ""}
    ${s.momentum && s.kind === "crypto" ? kv("هم‌جهتی مومنتوم", `<span class="num">${digits(s.momentum.count)} / ${digits(4)}</span>`) : ""}
    ${s.cost_r != null ? kv("هزینه تخمینی معامله", `<span class="num">${digits(Number(s.cost_r).toFixed(2))}R</span>`) : ""}
    ${kv("ابطال", `<span class="small" style="text-align:left">${isoNums(digits(esc(s.invalidation)))}</span>`)}
    ${kv("ایجاد", tehDateTime(s.created_ts))}${kv(conf ? "انقضای انتظار تأیید" : "انقضای لیمیت", tehDateTime(s.expires_ts))}
    ${(s.data_notes || []).length ? `<div class="muted xs" style="margin-top:6px">داده ناقص: ${s.data_notes.map(esc).join("، ")}</div>` : ""}
    ${s.result_r !== null && s.result_r !== undefined ? kv("نتیجه", `<b class="${cls(s.result_r)}">${fmtR(s.result_r)}</b>`) : ""}`)}
  <div class="foot"><button class="btn sm grow" data-open-chart="${esc(s.symbol)}" data-setup="${esc(s.id)}">${icon("chart", "sm")} چارت</button>
    <button class="btn sm grow" data-mtf="${esc(s.symbol)}" data-setup="${esc(s.id)}">${icon("layers", "sm")} چند تایم‌فریم</button>
    <button class="btn sm ghost" data-calc='${esc(JSON.stringify({ symbol: s.symbol, entry: s.entry, sl: s.sl, tp: plan ? s.tp2 : s.tp1 }))}' aria-label="محاسبه حجم">${icon("calc", "sm")}</button></div>`}
</article>`;
}
function bar(label, v, max, suffix = "") {
  if (v === null || v === undefined) return `<div class="bar"><span class="muted">${label}</span><div class="track"></div><span class="val">—</span></div>`;
  const pct = Math.max(0, Math.min(100, (Math.abs(v) / max) * 100));
  return `<div class="bar"><span class="muted">${label}</span><div class="track"><div class="fill ${v < 0 ? "neg" : ""}" style="width:${pct}%"></div></div><span class="val num">${digits(typeof v === "number" ? +v.toFixed(1) : v)}${suffix}</span></div>`;
}

// ------------------------------------------------------------------ dashboard ("today at a glance")
function keyAlerts() {
  const r = D.report, now = Date.now() / 1000, out = [];
  const ll = lossLimitState();
  if (ll.breached.length) out.push(["w", "shield", `<b>حد زیان ${ll.breached.join(" و ")} شما پر شده است.</b> امروز معامله جدید باز نکنید.`]);
  for (const c of r.correlation || []) out.push(["w", "layers", isoNums(digits(esc(c.message)))]);
  const locked = allSetups().filter((s) => s.news_lock?.locked_now);
  if (locked.length) out.push(["w", "lock", `قفل خبری روی ${locked.map((s) => symLabel(s.symbol)).join("، ")} — تا پایان پنجره خبر وارد نشوید.`]);
  const ev = (D.calendar?.events || []).find((e) => e.impact === "High" && e.ts > now - 900);
  if (ev) out.push(["a", "cal", `خبر مهم بعدی: <b class="en">${esc(ev.country)}</b> ${esc(ev.title)} — ساعت <span class="num">${tehTime(ev.ts)}</span> (${ev.ts > now ? countdown(ev.ts - now) + " دیگر" : "هم‌اکنون"})`]);
  const sq = symbols().filter((s) => s.derivatives?.squeeze);
  if (sq.length) out.push(["w", "warn", sq.map((s) => `${SQUEEZE_FA[s.derivatives.squeeze]} در ${symLabel(s.symbol)}`).join("، ")]);
  const ir = r.iran;
  if (ir?.market) out.push(["", "coin", `بازار ایران: ${esc(ir.market.label)}${(ir.quotes || []).some((q) => q.stale && q.key !== "ons") ? " · برخی قیمت‌ها قدیمی هستند" : ""}`]);
  for (const n of r.notes || []) out.push(["", "info", esc(n)]);
  return out;
}
function renderDashboard(el) {
  const r = D.report; const m = r.macro || {};
  const fng = m.fear_greed, dom = m.btc_dominance, dxy = m.dxy;
  const mood = r.mood || {};
  const pos = Math.max(3, Math.min(97, 50 + (mood.score || 0) * 10));
  const top = (r.setups || [])[0];
  const now = Date.now() / 1000;
  const g18 = iranQ("geram18"), coin = iranQ("sekee"), usd = iranQ("price_dollar_rl");
  const bub = (r.iran?.valuation?.items || []).find((i) => i.key === "sekee");
  const alerts = keyAlerts();
  const onboard = !store.get("tr.onboarded", false);
  el.innerHTML = `
  ${onboard ? `<div class="card onboard" style="margin-bottom:12px">
    <div class="card-h"><span class="t">به رادار معامله خوش آمدید 👋</span><button class="icon-btn" style="width:34px;height:34px" id="dismissOnboard" aria-label="بستن">${icon("x", "sm")}</button></div>
    <div class="small muted">در یک نگاه:</div>
    <ol><li>«خانه» خلاصه امروز است: حال بازار، بهترین ستاپ و هشدارهای مهم.</li>
    <li>در «ستاپ‌ها» روی هر کارت بزنید تا روی چارت ببینید؛ دلیل‌ها و امتیاز در بخش‌های بازشونده است.</li>
    <li>«بازار ایران» قیمت طلا، سکه و دلار به تومان، حباب سکه و تحلیل روزانه را دارد.</li>
    <li>برای اعلان روی گوشی، از «بیشتر ← هشدار تلگرام» ربات خود را وصل کنید. برای تازه‌سازی صفحه را پایین بکشید.</li></ol></div>` : ""}
  <div class="card hero">
    <div class="row-b" style="display:flex;justify-content:space-between;align-items:center;gap:8px"><span class="date">${persianToday()}</span>${chip(digits(r.stats?.published ?? 0) + " ستاپ فعال", "accent")}</div>
    <div class="muted small" style="margin-top:8px">حال‌وهوای بازار</div>
    <div class="mood ${mood.tone === "bull" ? "up" : mood.tone === "bear" ? "down" : ""}">${esc(mood.label || "—")}</div>
    <div class="meter"><i style="right:${pos}%"></i></div>
    <div style="display:flex;justify-content:space-between" class="xs dim"><span>ریسک‌گریز</span><span>ریسک‌پذیر</span></div>
    <div class="glance">
      <div><div class="k">ترس و طمع</div><div class="v num">${fng ? digits(fng.value) : "—"}</div><div class="xs muted">${fng ? FNG_FA[fng.label] || fng.label : ""}</div></div>
      <div><div class="k">طلای ۱۸ عیار</div><div class="v">${g18 ? fmtToman(g18.price, true) : "—"}</div><div class="xs ${cls(g18?.change_pct)} num">${g18 ? pctTxt(g18.change_pct) : ""}</div></div>
      <div><div class="k">دلار آزاد</div><div class="v">${usd ? fmtToman(usd.price, true) : "—"}</div><div class="xs ${cls(usd?.change_pct)} num">${usd ? pctTxt(usd.change_pct) : ""}</div></div>
    </div>
    ${(mood.details || []).length ? `<div class="xs muted" style="margin-top:10px">${mood.details.map((d) => isoNums(digits(esc(d)))).join(" · ")}</div>` : ""}
  </div>

  ${sec("هشدارهای کلیدی", { count: alerts.length })}
  <div class="card tight">${alerts.length ? alerts.map(([c, ic, t]) => `<div class="alert ${c}"><span class="ic">${icon(ic, "sm")}</span><span>${t}</span></div>`).join("") : `<div class="alert"><span class="ic">${icon("shield", "sm")}</span><span>هشدار خاصی نیست. 🌿</span></div>`}</div>

  ${sec("بهترین ستاپ", { link: ["setups", "همه ستاپ‌ها"] })}
  ${top ? setupCard(top, true) : empty("🧘", "فعلاً ستاپ معتبری نیست", "هیچ ستاپی به امتیاز ۷۰+ و ریسک به ریوارد ۱:۲ نرسید. صبر هم بخشی از معامله است.")}

  ${r.iran ? `${sec("بازار ایران", { sub: "تومان", link: ["iran", "جزئیات"] })}
  <div class="card tight">${[["geram18", "طلای ۱۸ عیار (گرم)"], ["sekee", "سکه امامی"], ["price_dollar_rl", "دلار آزاد"]].map(([k, n]) => { const q = iranQ(k); return q ? `<div class="li tap" data-go="iran"><div class="grow"><div class="bold">${n}</div><div class="xs muted">${q.time_tehran ? "به‌روزرسانی " + digits(q.time_tehran.slice(11, 16)) : ""}${q.stale ? " · قدیمی" : ""}</div></div><div class="end"><div class="bold num">${fmtToman(q.price)}</div><div class="xs num ${cls(q.change_pct)}">${pctTxt(q.change_pct)}</div></div></div>` : ""; }).join("")}
    ${bub ? `<div class="li"><div class="grow"><div class="bold">حباب سکه امامی</div><div class="xs muted">نسبت به ارزش ذاتی (انس × دلار)</div></div><div class="end">${chip(pctTxt(bub.pct, 1), bub.pct > 10 ? "warn" : "accent")}</div></div>` : ""}</div>` : ""}

  ${sec("شاخص‌های کلان")}
  <div class="grid g2 g4-md">
    <div class="kpi"><div class="k">ترس و طمع</div><div class="v num">${fng ? digits(fng.value) : "—"}</div><div class="s">${fng ? (FNG_FA[fng.label] || fng.label) + (fng.prev != null ? " · دیروز " + digits(fng.prev) : "") : "در دسترس نیست"}</div></div>
    <div class="kpi"><div class="k">دامیننس بیت‌کوین</div><div class="v num">${dom ? digits(dom.value.toFixed(2)) + "%" : "—"}</div><div class="s">${dom?.total_mcap_change_24h != null ? "مارکت‌کپ کل " + fmtPct(dom.total_mcap_change_24h) : "&nbsp;"}</div></div>
    <div class="kpi"><div class="k">شاخص دلار DXY</div><div class="v num">${dxy ? fmt(dxy.price, 2) : "—"}</div><div class="s">${dxy ? `<span class="${cls(dxy.change_24h)}">${fmtPct(dxy.change_24h)}</span> · ${BIAS_FA[dxy.trend]}` : "در دسترس نیست"}</div></div>
    <div class="kpi"><div class="k">گزارش بعدی</div><div class="v num">${tehTime(r.next_run)}</div><div class="s">${countdown(r.next_run - now)} دیگر</div></div>
  </div>

  ${sec("ساعت و سشن‌ها", { sub: "به وقت تهران" })}
  <div class="card">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:10px"><div><div class="clock num" id="tehClock">${tehTime(now, true)}</div><div class="muted small">${persianToday()}</div></div>
    <div class="small" style="text-align:left" id="sessCd"></div></div>
    <div class="sessions" id="sessGrid"></div>
  </div>

  ${r.review_summary ? `${sec("بازبینی دیروز", { link: ["review", "جزئیات"] })}
  <div class="card exp-card">${r.review_summary.lessons.length ? `<div style="padding:14px 16px 4px"><div class="lesson" style="border:0"><span class="b"></span><span>${isoNums(digits(esc(r.review_summary.lessons[0])))}</span></div></div>
    ${r.review_summary.lessons.length > 1 ? exp(`<span>${digits(r.review_summary.lessons.length - 1)} درس دیگر</span>`, r.review_summary.lessons.slice(1).map((l) => `<div class="lesson"><span class="b"></span><span>${isoNums(digits(esc(l)))}</span></div>`).join("")) : ""}` : ""}</div>` : ""}
  <div class="muted xs" style="margin-top:16px;text-align:center">منابع داده: ${Object.entries(r.sources || {}).map(([k, v]) => `${SRC_NAMES[k] || k} ${v === true || v === "ok" ? "✓" : v === "stale" ? "(قدیمی)" : "✗"}`).join(" · ")}</div>`;
  const d = $("#dismissOnboard"); if (d) d.onclick = () => { store.set("tr.onboarded", true); render(); };
  tickClock();
}
function tickClock() {
  const c = $("#tehClock"); if (!c) return;
  const now = new Date();
  c.textContent = tehTime(now / 1000, true);
  const states = SESSIONS.map((s) => ({ s, st: sessionState(s, now) }));
  $("#sessGrid").innerHTML = states.map(({ s, st }) => `<div class="sess ${st.open ? "open" : ""}"><div class="n"><span class="dot"></span>${s.name}</div>
    <div class="t num">${st.openTeh}–${st.closeTeh}</div><div class="t">${st.open ? "باز · " + countdown((st.closeAt - now) / 1000) : "بسته"}</div></div>`).join("");
  const lon = states[1].st, ny = states[2].st;
  const line = (n, st) => st.open ? `<span class="up">${n} باز است</span>` : `${n}: ${countdown((st.next - now) / 1000)}`;
  $("#sessCd").innerHTML = `<div>${line("لندن", lon)}</div><div>${line("نیویورک", ny)}</div><div class="muted xs">تا بازگشایی</div>`;
}

// ------------------------------------------------------------------ setups
function renderSetups(el) {
  const r = D.report;
  const f = UI.setupFilter;
  const kindOk = (s) => f === "all" || kindOf(s.symbol) === f;
  const list = allSetups().filter(kindOk);
  const near = (r.near || []).filter(kindOk);
  const closed = (r.recent_closed || []).filter(kindOk);
  el.innerHTML = `
  <div class="sticky-bar"><div class="seg" id="setupSeg">${[["all", "همه"], ["crypto", "کریپتو"], ["forex", "فارکس و طلا"], ["iran", "ایران"]].map(([k, t]) => `<button data-k="${k}" class="${f === k ? "on" : ""}">${t}</button>`).join("")}</div></div>
  <div class="muted xs" style="margin:4px 4px 0">${r.rules_version ? chip("قوانین " + esc(r.rules_version), "accent") + " " : ""}${r.rules ? `کریپتو: امتیاز ≥ ${digits(r.rules.markets.crypto.min_score)} با ورود تأییدی · فارکس/طلا: ≥ ${digits(r.rules.markets.forex.min_score)} (سوئینگ) · ایران: ≥ ${digits(r.rules.markets.iran.min_score)} فقط خرید · همه: R:R ≥ ${digits("1:" + r.rules.min_rr)}، هزینه ≤ ${digits("0.2")}R، نوسان کافی` : `قانون انتشار: امتیاز ≥ ${digits(r.thresholds?.min_score ?? 70)} و ریسک به ریوارد ≥ ${digits("1:" + (r.thresholds?.min_rr ?? 2))}`} · انقضا ${digits(24)}/${digits(72)} ساعت (ایران ${digits(5)} روز).</div>
  ${r.forex_closed && f !== "crypto" && f !== "iran" ? `<div class="note" style="margin-top:12px">${icon("info", "sm")}<span>بازار فارکس و طلا تعطیل است؛ ستاپ‌های این بازار پس از بازگشایی (دوشنبه ۰۱:۳۰ بامداد تهران) صادر می‌شوند.</span></div>` : ""}
  ${sec("ستاپ‌های معتبر", { count: list.length })}
  ${list.length ? `<div class="stack">${list.map((s) => setupCard(s)).join("")}</div>` : empty("🧘", "ستاپ معتبری در این دسته نیست", "گزارش بعدی ساعت " + tehTime(r.next_run) + " منتشر می‌شود.")}
  ${sec("زیر نظر", { count: near.length, sub: `زیر آستانه یا ردشده توسط قوانین ${esc(r.rules_version || "")} · معامله نکنید` })}
  ${near.length ? `<div class="card tight">${near.map((s) => `<div class="li tap" data-open-chart="${s.symbol}">
     ${scoreRing(s.score, 36)}<div class="grow"><div class="bold">${symLabel(s.symbol)}</div><div class="muted xs">${STYLE_FA[s.style]} · ${ZONE_FA[s.zone_type] || ""} ${s.zone_tf || ""} · ${px(s.entry_low, s)}–${px(s.entry_high, s)}</div>
     ${(s.blocked || []).length ? `<div class="xs muted" style="margin-top:4px">${isoNums(digits(esc(s.blocked[0])))}</div>` : ""}</div>
     <div class="end">${dirChip(s.direction)}<div class="muted xs num" style="margin-top:4px">R:R ${digits(Number(s.rr).toFixed(1))}</div></div></div>`).join("")}</div>` : `<div class="card empty" style="padding:18px">موردی نیست.</div>`}
  ${shadowSection(r, kindOk)}
  ${closed.length ? `${sec("اخیراً بسته‌شده", { count: closed.length, sub: "۴۸ ساعت اخیر" })}
  <div class="card tight">${closed.map((s) => `<div class="li tap" data-open-chart="${s.symbol}" data-setup="${esc(s.id)}"><div class="grow"><div class="bold">${symLabel(s.symbol)} <span class="xs muted">${STYLE_FA[s.style] || s.style}</span></div><div class="xs muted">${s.closed_at ? tehDateTime(s.closed_at) : ""}</div></div><div class="end">${statusChip(s.status)}${s.result_r != null ? `<div class="xs bold ${cls(s.result_r)}" style="margin-top:4px">${fmtR(s.result_r)}</div>` : ""}</div></div>`).join("")}</div>` : ""}
  ${sec("بایاس نمادها")}
  <div class="card exp-card">${exp(`<span>بایاس D1 / H4 / H1 (و W1 / D1 برای ایران)</span>`, symbols().filter((s) => !s.error).filter(kindOk).map((s) => `<div class="li"><div class="grow"><div class="bold">${symLabel(s.symbol)}</div><div class="muted xs">${esc(s.name)}</div></div>
    <div class="chips">${(isIran(s.symbol) ? ["W1", "D1"] : ["D1", "H4", "H1"]).map((tf) => s.bias?.[tf] ? `<span class="tfb ${s.bias[tf]}">${tf} ${BIAS_FA[s.bias[tf]]}</span>` : "").join("")}</div></div>`).join(""))}</div>`;
}

// ------------------------------------------------------------------ Iranian market
function renderIran(el) {
  const ir = D.report.iran;
  if (!ir) { el.innerHTML = empty("coin", "داده بازار ایران هنوز ساخته نشده", "پس از اجرای بعدی تحلیل (۰۸:۰۰ یا ۱۶:۰۰ تهران) اینجا پر می‌شود."); return; }
  const t = UI.irTab;
  const ms = ir.market || {};
  const lastTs = Math.max(0, ...(ir.quotes || []).filter((q) => q.key !== "ons").map((q) => q.ts || 0));
  el.innerHTML = `
  <div class="card" style="display:flex;align-items:center;gap:12px;padding:12px 14px">
    <span class="score sm" style="background:${ms.open ? "var(--up-bg)" : "var(--surface-2)"};color:${ms.open ? "var(--up)" : "var(--muted)"}">${icon("clock", "sm")}</span>
    <div style="flex:1;min-width:0"><div class="bold">${esc(ms.label || "—")}</div><div class="xs muted">منبع: tgju.org${lastTs ? " · آخرین قیمت " + tehDateTime(lastTs) : ""} · قیمت‌ها به تومان</div></div>
  </div>
  <div class="sticky-bar" style="margin-top:4px"><div class="seg" id="irSeg">${[["prices", "قیمت‌ها"], ["value", "حباب و ارزش"], ["analysis", "تحلیل"], ["setups", "ستاپ‌ها"]].map(([k, n]) => `<button data-k="${k}" class="${t === k ? "on" : ""}">${n}</button>`).join("")}</div></div>
  <div id="irBody"></div>`;
  const body = $("#irBody", el);
  ({ prices: irPrices, value: irValue, analysis: irAnalysis, setups: irSetups })[t](body, ir);
}
function irPrices(el, ir) {
  const q = ir.quotes || [];
  const main = ["geram18", "sekee", "price_dollar_rl", "mesghal"], rest = q.filter((x) => !main.includes(x.key));
  const row = (x) => `<div class="li ${x.key !== "ons" ? "" : ""}"><div class="grow"><div class="bold">${esc(x.name)}</div>
      <div class="xs muted">${x.time_tehran ? "ساعت " + digits(x.time_tehran.slice(11, 16)) : ""}${x.low && x.high && x.low !== x.high ? ` · بازه روز ${x.unit === "USD" ? `<span class="num">${fmt(x.low, 1)}–${fmt(x.high, 1)}</span>` : tomanRange(x.low, x.high)}` : ""}${x.stale ? ` · <span class="warn">قدیمی</span>` : ""}</div></div>
      <div class="end"><div class="bold num">${x.unit === "USD" ? "$" + fmt(x.price, 2) : fmtToman(x.price)}</div><div class="xs num ${cls(x.change_pct)}">${pctTxt(x.change_pct)}</div></div></div>`;
  const big = q.filter((x) => main.includes(x.key)).sort((a, b) => main.indexOf(a.key) - main.indexOf(b.key));
  el.innerHTML = `
  ${sec("قیمت‌های اصلی")}
  <div class="grid g2">${big.map((x) => `<div class="kpi" data-open-chart="${({ geram18: "IR_GERAM18", sekee: "IR_SEKEE", price_dollar_rl: "IR_USD", mesghal: "IR_MESGHAL" })[x.key]}" style="cursor:pointer">
    <div class="k">${esc(x.name)}</div><div class="v">${fmtToman(x.price, true)}</div><div class="s"><span class="num ${cls(x.change_pct)}">${pctTxt(x.change_pct)}</span>${x.stale ? ` · <span class="warn">قدیمی</span>` : ""}</div></div>`).join("")}</div>
  ${sec("همه نرخ‌ها", { count: q.length })}
  <div class="card tight">${big.map(row).join("")}${rest.map(row).join("")}</div>
  <div class="note" style="margin-top:12px">${icon("info", "sm")}<span>${(ir.notes || []).map(esc).join(" ")} قیمتی که بیش از ۴ ساعت در ساعات باز بازار تغییر نکرده باشد «قدیمی» علامت می‌خورد.</span></div>`;
}
function irValue(el, ir) {
  const v = ir.valuation || {};
  const bh = ir.bubble_history;
  const items = v.items || [];
  const prem = items.filter((i) => i.kind === "premium"), coins = items.filter((i) => i.kind === "bubble");
  const d = ir.drivers || {};
  el.innerHTML = `
  ${!v.available ? `<div class="note w">${icon("warn", "sm")}<span>${esc(v.note || "ارزش‌گذاری در دسترس نیست")}</span></div>` : ""}
  ${sec("محرک‌ها")}
  <div class="grid g2">
    <div class="kpi"><div class="k">انس جهانی</div><div class="v num">${d.ons ? "$" + fmt(d.ons, 0) : "—"}</div><div class="s">روند ${d.ons_trend ? `<span class="tfb ${d.ons_trend}">${BIAS_FA[d.ons_trend]}</span>` : "—"} <span class="dim">(${esc(d.ons_source || "—")})</span></div></div>
    <div class="kpi"><div class="k">دلار آزاد</div><div class="v">${d.usd ? fmtToman(d.usd) : "—"}</div><div class="s">روند ${d.usd_trend ? `<span class="tfb ${d.usd_trend}">${BIAS_FA[d.usd_trend]}</span>` : "—"}</div></div>
  </div>
  ${v.available ? `
  ${sec("طلای ۱۸ عیار: قیمت نظری")}
  <div class="card">
    <div style="display:flex;justify-content:space-between;align-items:flex-end;gap:10px">
      <div><div class="muted xs">قیمت بازار</div><div class="price-big num">${fmtToman(prem[0]?.market)}</div></div>
      <div style="text-align:left"><div class="muted xs">قیمت نظری</div><div class="bold num">${fmtToman(v.gram18_theory)}</div></div></div>
    <div class="kv" style="margin-top:8px"><span>${(v.gram18_premium_pct ?? 0) >= 0 ? "گران‌تر از قیمت نظری (پریمیوم)" : "ارزان‌تر از قیمت نظری (دیسکانت)"}</span>${chip(pctTxt(v.gram18_premium_pct), Math.abs(v.gram18_premium_pct) > 3 ? "warn" : "accent")}</div>
    ${prem[1] ? kv("مثقال طلا (۷۰۵)", `${fmtToman(prem[1].market, true)} · ${chip(pctTxt(prem[1].pct), "ghost")}`) : ""}
    ${v.implied_usd ? kv("دلار ضمنی از قیمت طلا", `<span class="num">${fmtToman(v.implied_usd)}</span>`) : ""}
    <div class="muted xs" style="margin-top:6px">فرمول: ${esc(v.formula?.gram18 || "")}</div>
  </div>
  ${sec("حباب سکه", { sub: "بازار در برابر ارزش ذاتی" })}
  <div class="card tight"><div class="table-wrap"><table class="t"><thead><tr><th>سکه</th><th class="n">قیمت بازار</th><th class="n">ارزش ذاتی</th><th class="n">حباب</th></tr></thead><tbody>
    ${coins.map((i) => `<tr><td class="bold">${esc(i.name)}</td><td class="n">${fmtToman(i.market, true)}</td><td class="n">${fmtToman(i.intrinsic, true)}</td><td class="n"><b class="num ${i.pct > 10 ? "warn" : ""}">${pctTxt(i.pct, 1)}</b></td></tr>`).join("")}
  </tbody></table></div>
  <div class="muted xs" style="padding:8px 0 12px">ارزش ذاتی = ${esc(v.formula?.coin || "")}؛ برای نیم و ربع به نسبت وزن. حباب نسبت به طلای ۱۸ بازار: ${coins.filter((i) => i.vs_gram_pct != null).map((i) => `${esc(i.name)} ${pctTxt(i.vs_gram_pct, 1)}`).join("، ")}.</div></div>` : ""}
  ${bh ? `${sec("تاریخچه حباب سکه امامی", { sub: digits(bh.days) + " روز" })}
  <div class="card"><div id="bubbleChart"></div>
    <div class="grid g3" style="margin-top:10px">
      <div><div class="xs muted">میانگین</div><div class="bold num">${pctTxt(bh.avg, 1)}</div></div>
      <div><div class="xs muted">کمینه / بیشینه</div><div class="bold num">${pctTxt(bh.min, 1)} / ${pctTxt(bh.max, 1)}</div></div>
      <div><div class="xs muted">صدک فعلی</div><div class="bold num">${digits(bh.pctile)}</div></div></div>
    <div class="muted xs" style="margin-top:8px">بر اساس قیمت پایانی روزانه سکه، انس و دلار (tgju). آخرین مقدار پایانی ${pctTxt(bh.last, 1)}. ${bh.premium_avg != null ? `میانگین پریمیوم طلای ۱۸ در همین دوره ${pctTxt(bh.premium_avg, 1)}.` : ""}</div></div>` : ""}`;
  if (bh?.series?.length) charts.push(lineChart($("#bubbleChart"), bh.series.map(([t, v]) => ({ t, v })), { height: 170 }));
}
function irAnalysis(el, ir) {
  const list = symbols().filter((s) => isIran(s.symbol));
  el.innerHTML = `<div class="note" style="margin-top:12px">${icon("info", "sm")}<span>تحلیل پرایس‌اکشن روی کندل‌های روزانه و هفتگی (روند، سوئینگ، BOS/CHoCH، حمایت/مقاومت، EMA، RSI، ATR). داده درون‌روزی عمومی برای بازار ایران وجود ندارد.</span></div>
  ${list.map((s) => s.error ? `<div class="card" style="margin-top:12px"><b>${symLabel(s.symbol)}</b><div class="muted small">${esc(s.error)}</div></div>` : `
  <div class="card exp-card" style="margin-top:12px">
    <div style="padding:14px 16px 6px;display:flex;justify-content:space-between;gap:10px;align-items:flex-start" data-open-chart="${s.symbol}">
      <div><div class="bold">${esc(s.name)}</div><div class="chips" style="margin-top:6px">${["W1", "D1"].map((tf) => s.bias?.[tf] ? `<span class="tfb ${s.bias[tf]}">${tf} ${BIAS_FA[s.bias[tf]]}</span>` : "").join("")}${chip("کلی: " + BIAS_FA[s.htf_bias], s.htf_bias === "bull" ? "up" : s.htf_bias === "bear" ? "down" : "")}</div></div>
      <div style="text-align:left"><div class="bold num">${fmtToman(s.price)}</div><div class="xs num ${cls(s.change_24h)}">${pctTxt(s.change_24h)}</div></div></div>
    <div style="padding:0 16px 8px">
      ${kv("حمایت نزدیک", s.support ? `<span class="num">${fmtToman(s.support)}</span> <span class="xs muted num">(${pctTxt(-s.support_dist_pct)})</span>` : "—")}
      ${kv("مقاومت نزدیک", s.resistance ? `<span class="num">${fmtToman(s.resistance)}</span> <span class="xs muted num">(${pctTxt(s.resistance_dist_pct)})</span>` : "—")}
    </div>
    ${exp("<span>جزئیات اندیکاتورها و ساختار</span>", `
      ${kv("آخرین رویداد ساختار (D1)", s.last_event ? `${s.last_event.type} ${s.last_event.dir === "bull" ? "صعودی" : "نزولی"} در <span class="num">${fmtToman(s.last_event.level)}</span>` : "—")}
      ${kv("RSI(14) روزانه", `<span class="num">${s.rsi_d1 != null ? digits(s.rsi_d1) : "—"}</span>`)}
      ${kv("ATR(14) روزانه", `<span class="num">${fmtToman(s.atr_d1)}</span>`)}
      ${kv("EMA 20 / 50 / 200 (میلیون)", `<span class="num">${["ema20", "ema50", "ema200"].map((k) => (s.ema?.[k] ? digits((s.ema[k] / 1e6).toFixed(s.ema[k] >= 1e8 ? 1 : 3)) : "—")).join(" / ")}</span>`)}
      ${kv("آخرین کندل روزانه", tehDateTime(s.last_bar).split(" · ")[0])}
      ${s.note ? `<div class="note" style="margin-top:8px">${esc(s.note)}</div>` : ""}`)}
  </div>`).join("")}`;
}
function irSetups(el) {
  const r = D.report;
  const list = allSetups().filter((s) => isIran(s.symbol));
  const near = (r.near || []).filter((s) => isIran(s.symbol));
  el.innerHTML = `${sec("ستاپ‌های بازار ایران", { count: list.length, sub: "سوئینگ روزانه" })}
  ${list.length ? `<div class="stack">${list.map((s) => setupCard(s)).join("")}</div>` : empty("🧘", "ستاپ معتبری برای بازار ایران نیست", "قوانین همان است: امتیاز ۷۰+ و ریسک به ریوارد ۱:۲.")}
  ${near.length ? `${sec("زیر نظر", { count: near.length, sub: "منتشر نشده" })}<div class="card tight">${near.map((s) => `<div class="li tap" data-open-chart="${s.symbol}">${scoreRing(s.score, 36)}<div class="grow"><div class="bold">${symLabel(s.symbol)}</div><div class="xs muted">${px(s.entry_low, s)} – ${px(s.entry_high, s)}</div>${(s.blocked || []).length ? `<div class="xs muted" style="margin-top:4px">${isoNums(digits(esc(s.blocked[0])))}</div>` : ""}</div>${dirChip(s.direction)}</div>`).join("")}</div>` : ""}
  <div class="note" style="margin-top:12px">${icon("calc", "sm")}<span>برای محاسبه مقدار خرید (گرم/عدد) با سرمایه تومانی از «ابزارها ← حجم معامله» استفاده کنید.</span></div>`;
}

// ------------------------------------------------------------------ chart (single + multi-timeframe)
const TF_ORDER = ["W1", "D1", "H4", "H1", "M15"];
async function renderChart(el) {
  const c = UI.chart;
  const syms = symbols().filter((s) => !s.error);
  const setupsFor = allSetups().filter((s) => s.symbol === c.symbol);
  if (c.setupId && !setupsFor.find((s) => s.id === c.setupId)) c.setupId = null;
  const setup = setupsFor.find((s) => s.id === c.setupId) || null;
  const groups = ["crypto", "forex", "iran"].map((k) => [k, syms.filter((s) => s.kind === k)]).filter(([, l]) => l.length);
  el.innerHTML = `
  <div class="chart-toolbar">
    <div class="field"><select id="chartSym" aria-label="نماد">${groups.map(([k, l]) => `<optgroup label="${MARKET_FA[k]}">${l.map((s) => `<option value="${s.symbol}" ${s.symbol === c.symbol ? "selected" : ""}>${symLabel(s.symbol)}${isIran(s.symbol) ? "" : " — " + esc(s.name)}</option>`).join("")}</optgroup>`).join("")}</select></div>
    <div style="display:flex;gap:8px;align-items:center"><div class="seg" id="tfSeg" style="flex:1"></div>
      <button class="toggle ${c.mtf ? "on" : ""}" id="mtfBtn">${icon("layers", "sm")} چند TF</button></div>
    <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center" id="ovChips">${[["ema", "EMA"], ["zones", "نواحی"], ["sr", "S/R"], ["structure", "ساختار"]].map(([k, t]) => `<button class="toggle ${c.show[k] ? "on" : ""}" data-k="${k}">${t}</button>`).join("")}</div>
    ${setupsFor.length ? `<div class="field"><select id="chartSetup" aria-label="ستاپ"><option value="">بدون نمایش ستاپ</option>${setupsFor.map((s) => `<option value="${esc(s.id)}" ${s.id === c.setupId ? "selected" : ""}>${s.direction === "long" ? "خرید" : "فروش"} · ${STYLE_FA[s.style]} · امتیاز ${digits(s.score)}</option>`).join("")}</select></div>` : ""}
  </div>
  <div id="chartArea"></div>
  <div class="legend-keys"><span><i style="background:rgba(124,147,255,.9)"></i>EMA20</span><span><i style="background:rgba(231,176,74,.85)"></i>EMA50</span><span><i style="background:rgba(160,130,250,.8)"></i>EMA200</span>
  <span><i style="background:rgba(34,197,94,.4)"></i>OB</span><span><i style="background:rgba(139,92,246,.4)"></i>FVG</span><span>زمان‌ها به وقت تهران${isIran(c.symbol) ? " · قیمت به تومان" : ""}</span></div>
  <div id="chartInfo"></div>`;
  if (chartObj) { chartObj.destroy(); chartObj = null; }
  try {
    const data = await loadCandles(c.symbol);
    if (UI.tab !== "chart") return;
    const tfs = TF_ORDER.filter((t) => data.tf[t]);
    if (!data.tf[c.tf]) c.tf = setup ? (setup.timeframe in data.tf ? setup.timeframe : tfs[0]) : (data.tf.H1 ? "H1" : tfs[tfs.length - 1]);
    $("#tfSeg").innerHTML = tfs.map((t) => `<button data-k="${t}" class="${!c.mtf && c.tf === t ? "on" : ""}">${t}</button>`).join("");
    const area = $("#chartArea");
    const opts = (tf) => ({ decimals: data.decimals, show: c.show, levels: data.levels, setup, symbol: symLabel(c.symbol), tfName: tf });
    if (c.mtf) {
      area.innerHTML = tfs.slice(-4).map((t) => `<div class="mtf-label">${t}</div><div class="chart-box mini" dir="ltr" data-tf="${t}"></div>`).join("");
      for (const t of tfs.slice(-4)) {
        const ch = new RadarChart($(`[data-tf="${t}"]`, area), { compact: true });
        ch.setData(data.tf[t], opts(t));
        miniCharts.push(ch);
      }
    } else {
      area.innerHTML = `<div class="chart-box" dir="ltr" id="chartBox"></div>`;
      chartObj = new RadarChart($("#chartBox"));
      chartObj.setData(data.tf[c.tf], opts(c.tf));
    }
    const si = symInfo(c.symbol);
    $("#chartInfo").innerHTML = setup ? `<div style="margin-top:12px">${setupCard(setup, true)}</div>` : si ? `<div class="card" style="margin-top:12px">
      <div style="display:flex;justify-content:space-between;align-items:center"><b>${symLabel(si.symbol)}</b><span class="bold">${px(si.price, si)}</span></div>
      <div class="chips" style="margin-top:8px">${Object.entries(si.bias || {}).map(([k, v]) => `<span class="tfb ${v}">${k} ${BIAS_FA[v]}</span>`).join("")}</div>
      ${kv("حمایت", px(si.support, si))}${kv("مقاومت", px(si.resistance, si))}
      ${kv(isIran(si.symbol) ? "RSI روزانه" : "RSI(H1)", `<span class="num">${fmt(si.rsi_h1 ?? si.rsi_d1, 1)}</span>`)}
      ${si.note ? `<div class="note" style="margin:8px 0 0">${esc(si.note)}</div>` : ""}</div>` : "";
  } catch (e) {
    console.warn(e);
    $("#chartArea").innerHTML = `<div class="card empty">${icon("chart")}<b>داده چارت در دسترس نیست</b>پس از اجرای بعدی تحلیل دوباره امتحان کنید.</div>`;
  }
}
function openChart(sym, setupId = null, mtf = false) {
  UI.chart.symbol = sym; UI.chart.setupId = setupId || null; UI.chart.mtf = mtf;
  const s = allSetups().find((x) => x.id === setupId);
  if (s) UI.chart.tf = s.timeframe;
  else if (isIran(sym)) UI.chart.tf = "D1";
  go("chart");
}

// ------------------------------------------------------------------ watchlist
function renderWatchlist(el) {
  const f = UI.wlFilter;
  const list = symbols().filter((s) => s.kind === f);
  el.innerHTML = `
  <div class="sticky-bar"><div style="display:flex;gap:8px;align-items:center">
    <div class="seg" id="wlSeg" style="flex:1">${[["crypto", "کریپتو"], ["forex", "فارکس و طلا"], ["iran", "ایران"]].map(([k, t]) => `<button data-k="${k}" class="${f === k ? "on" : ""}">${t}</button>`).join("")}</div></div>
    <div class="muted xs" style="margin-top:4px">${f === "crypto" && D.liveSrc && S.live ? `قیمت زنده از ${D.liveSrc}<span class="live-dot"></span>` : f === "iran" ? "قیمت به تومان · منبع tgju" : "قیمت آخرین گزارش"}</div></div>
  ${f === "forex" && D.report.forex_closed ? `<div class="note" style="margin-top:8px">${icon("info", "sm")}<span>بازار فارکس و طلا تعطیل است — قیمت‌ها مربوط به آخرین معامله جمعه است.</span></div>` : ""}
  <div class="card tight" style="margin-top:8px">
  ${list.length ? list.map((s) => {
    if (s.error) return `<div class="wl"><div class="bold">${symLabel(s.symbol)}</div><div class="muted small">${esc(s.error)}</div></div>`;
    const lv = S.live && D.live[s.symbol];
    const p = lv ? lv.price : s.price;
    const ch = lv ? lv.change : s.change_24h;
    const sd = s.support ? ((p - s.support) / p) * 100 : null, rd = s.resistance ? ((s.resistance - p) / p) * 100 : null;
    const tfl = isIran(s.symbol) ? ["W1", "D1"] : ["D1", "H4", "H1", "M15"];
    return `<div class="wl" data-open-chart="${s.symbol}">
      <div><div class="bold">${symLabel(s.symbol)} <span class="xs muted" style="font-weight:500">${isIran(s.symbol) ? "" : esc(s.name)}</span></div>
        <div class="sub" style="margin-top:4px">${tfl.map((tf) => s.bias?.[tf] ? `<span class="tfb ${s.bias[tf]}">${tf}</span>` : "").join("")}${s.derivatives?.squeeze ? chip(SQUEEZE_FA[s.derivatives.squeeze], "warn") : ""}${s.stale ? chip("قدیمی", "warn") : ""}</div></div>
      <div><div class="p">${px(p, s)}${lv ? '<span class="live-dot"></span>' : ""}</div><div class="num xs ${cls(ch)}" style="text-align:left">${pctTxt(ch)}</div></div>
      <div class="dist" style="grid-column:1/-1;text-align:right;margin-top:4px">${sd != null ? `حمایت ${px(s.support, s)} <span class="num">(${digits(sd.toFixed(2))}%)</span>` : "حمایت —"} · ${rd != null ? `مقاومت ${px(s.resistance, s)} <span class="num">(${digits(rd.toFixed(2))}%)</span>` : "مقاومت —"}
      ${s.derivatives && (s.derivatives.ls_ratio != null || s.derivatives.oi_change_24h != null) ? `<br>لانگ/شورت <span class="num">${s.derivatives.ls_ratio != null ? digits(s.derivatives.ls_ratio) : "—"}</span> · تغییر OI ۲۴س <span class="num">${s.derivatives.oi_change_24h != null ? pctTxt(s.derivatives.oi_change_24h * 100, 1) : "—"}</span> · فاندینگ <span class="num">${s.derivatives.funding != null ? digits((s.derivatives.funding * 100).toFixed(4)) + "%" : "—"}</span>` : ""}</div>
    </div>`;
  }).join("") : `<div class="empty">نمادی در این دسته نیست.</div>`}
  </div>
  <div class="muted xs" style="margin-top:10px">برچسب‌ها: <span class="tfb bull">صعودی</span> <span class="tfb bear">نزولی</span> <span class="tfb range">رنج</span> — بر اساس ساختار بازار + EMA در هر تایم‌فریم. روی هر ردیف بزنید تا چارت باز شود.</div>`;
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
  <div class="sticky-bar"><div style="display:flex;gap:8px;align-items:center">
    <div class="seg" id="calSeg" style="flex:1">${[["today", "امروز"], ["week", "این هفته"]].map(([k, t]) => `<button data-k="${k}" class="${UI.calFilter === k ? "on" : ""}">${t}</button>`).join("")}</div>
    <button class="toggle ${UI.calImportant ? "on" : ""}" id="calImp">فقط مهم</button></div></div>
  <div class="chips xs muted" style="margin:6px 2px"><span><span class="im High"></span>پراهمیت</span><span><span class="im Medium"></span>متوسط</span><span><span class="im Low"></span>کم</span><span>· زمان‌ها به وقت تهران · ستاپ‌های فارکس/طلا ۳۰ دقیقه قبل و بعد از خبر پراهمیت قفل می‌شوند</span></div>
  ${!cal || !cal.available ? `<div class="note w">${icon("warn", "sm")}<span>تقویم اقتصادی در آخرین اجرا در دسترس نبود (محدودیت منبع). در اجرای بعدی دوباره تلاش می‌شود.</span></div>` : cal.stale ? `<div class="note">${icon("info", "sm")}<span>نسخه قبلی تقویم نمایش داده می‌شود.</span></div>` : ""}
  ${Object.keys(groups).length ? Object.entries(groups).map(([k, list]) => `<div class="day-h">${dayLabel(list[0].ts)}${k === today ? " · امروز" : ""}</div><div class="card" style="padding:0">${list.map(evRow).join("")}</div>`).join("")
    : empty("cal", UI.calFilter === "today" ? "امروز خبر مهمی نیست" : "رویدادی برای نمایش نیست", UI.calFilter === "today" ? "برای دیدن کل هفته «این هفته» را بزنید." : "")}`;
}

// ------------------------------------------------------------------ journal
function renderJournal(el) {
  el.innerHTML = `<div class="sticky-bar"><div class="seg" id="jSeg">${[["signals", "کارنامه سیگنال‌ها"], ["mine", "معاملات من"], ["insights", "بینش‌ها"]].map(([k, t]) => `<button data-k="${k}" class="${UI.jTab === k ? "on" : ""}">${t}</button>`).join("")}</div></div><div id="jBody"></div>`;
  const body = $("#jBody", el);
  ({ signals: renderSignalsJournal, mine: renderMyTrades, insights: renderInsights })[UI.jTab](body);
}
function statsTable(obj, labelFn = (k) => k) {
  const rows = Object.entries(obj || {});
  if (!rows.length) return `<div class="muted small" style="padding:10px 0">هنوز داده‌ای نیست</div>`;
  return `<div class="table-wrap"><table class="t"><thead><tr><th></th><th class="n">تعداد</th><th class="n">برد</th><th class="n">میانگین R</th><th class="n">PF</th></tr></thead><tbody>
  ${rows.map(([k, v]) => `<tr><td class="bold">${labelFn(k)}</td><td class="n num">${digits(v.trades)}</td><td class="n num">${v.win_rate != null ? digits(v.win_rate) + "%" : "—"}</td><td class="n num ${cls(v.avg_r)}">${fmtR(v.avg_r)}</td><td class="n num">${v.profit_factor != null ? digits(v.profit_factor) : "—"}</td></tr>`).join("")}</tbody></table></div>`;
}
function renderSignalsJournal(el) {
  const j = D.journal || { overall: {}, equity: [], counts: {} };
  const o = j.overall || {};
  const hist = [...(D.history?.signals || [])].sort((a, b) => b.created_ts - a.created_ts);
  const c = j.counts || {};
  el.innerHTML = `
  <div class="grid g2 g4-md" style="margin-top:12px">
    <div class="kpi"><div class="k">نرخ برد</div><div class="v">${o.win_rate != null ? digits(o.win_rate) + "%" : "—"}</div><div class="s">${digits(o.trades || 0)} معامله بسته‌شده</div></div>
    <div class="kpi"><div class="k">میانگین R</div><div class="v ${cls(o.avg_r)}">${fmtR(o.avg_r)}</div><div class="s">جمع ${fmtR(o.total_r)}</div></div>
    <div class="kpi"><div class="k">Profit Factor</div><div class="v">${o.profit_factor != null ? digits(o.profit_factor) : "—"}</div><div class="s">سود ÷ زیان ناخالص</div></div>
    <div class="kpi"><div class="k">در جریان</div><div class="v">${digits((c.pending || 0) + (c.active || 0) + (c.tp1 || 0))}</div><div class="s">منقضی ${digits(c.expired || 0)} · باطل ${digits(c.missed || 0)}</div></div>
  </div>
  ${sec("منحنی سرمایه (R)")}
  <div class="card">${(j.equity || []).length >= 1 ? `<div id="eqChart"></div>` : `<div class="empty" style="padding:16px">پس از بسته شدن اولین سیگنال‌ها، منحنی سرمایه اینجا رسم می‌شود.</div>`}
    <div class="muted xs" style="margin-top:6px">قاعده: ورود لیمیت در وسط ناحیه، نیمی از حجم در TP1 و انتقال حد ضرر به نقطه ورود.</div></div>
  ${sec("تفکیک نتایج")}
  <div class="card exp-card">${exp("<span>بر اساس نماد</span>", statsTable(j.by_symbol, symLabel), true)}${exp("<span>بر اساس نوع ناحیه</span>", statsTable(j.by_zone, (k) => ZONE_FA[k] || k))}${exp("<span>بر اساس سبک</span>", statsTable(j.by_style, (k) => STYLE_FA[k] || k))}</div>
  ${sec("تاریخچه سیگنال‌ها", { count: hist.length })}
  <div class="card tight">${hist.length ? `<div class="table-wrap"><table class="t"><thead><tr><th>تاریخ</th><th>نماد</th><th>جهت</th><th>سبک</th><th class="n">امتیاز</th><th>وضعیت</th><th class="n">R</th></tr></thead><tbody>
    ${hist.map((s) => `<tr data-open-chart="${s.symbol}" data-setup="${esc(s.id)}" style="cursor:pointer"><td class="num">${digits(s.created_at?.slice(5) || "")}</td><td class="bold">${symLabel(s.symbol)}</td><td>${s.direction === "long" ? '<span class="up">خرید</span>' : '<span class="down">فروش</span>'}</td><td>${STYLE_FA[s.style] || s.style}</td><td class="n num">${digits(s.score)}</td><td>${statusChip(s.status)}</td><td class="n num ${cls(s.result_r)}">${fmtR(s.result_r)}</td></tr>`).join("")}
  </tbody></table></div>` : `<div class="empty">هنوز سیگنالی ثبت نشده است.</div>`}</div>`;
  if ((j.equity || []).length) {
    const pts = [{ t: j.equity[0].t - 3600, v: 0 }, ...j.equity.map((e) => ({ t: e.t, v: e.r }))];
    charts.push(lineChart($("#eqChart"), pts, { height: 200 }));
  }
}

const MY_KEY = "tr.mytrades";
const LL_KEY = "tr.losslimit";
function tradeR(t) {
  const risk = Math.abs(t.entry - t.sl); if (!risk || t.exit == null) return null;
  return ((t.dir === "long" ? t.exit - t.entry : t.entry - t.exit) / risk);
}
function myStats(trades) {
  const closed = trades.filter((t) => t.exit != null);
  const rs = closed.map((t) => tradeR(t)).filter((x) => x != null);
  const wins = rs.filter((r) => r > 0), losses = rs.filter((r) => r < 0);
  const gp = wins.reduce((a, b) => a + b, 0), gl = -losses.reduce((a, b) => a + b, 0);
  const pnl = closed.reduce((a, t) => a + (t.risk ? (tradeR(t) || 0) * t.risk : 0), 0);
  return { n: closed.length, open: trades.length - closed.length, wr: rs.length ? (100 * wins.length) / rs.length : null, avg: rs.length ? rs.reduce((a, b) => a + b, 0) / rs.length : null, total: rs.reduce((a, b) => a + b, 0), pf: gl > 0 ? gp / gl : null, pnl };
}
function signalRelation(symbol, dir) {
  const s = allSetups().filter((x) => x.symbol === symbol);
  if (!s.length) return "none";
  return s.some((x) => x.direction === dir) ? "follow" : "against";
}
const REL_FA = { follow: "هم‌جهت با سیگنال اپ", against: "خلاف سیگنال اپ", none: "بدون سیگنال اپ" };
function renderMyTrades(el) {
  const trades = store.get(MY_KEY, []);
  const st = myStats(trades);
  const syms = symbols().map((s) => s.symbol);
  el.innerHTML = `
  <div class="grid g2 g4-md" style="margin-top:12px">
    <div class="kpi"><div class="k">نرخ برد</div><div class="v">${st.wr != null ? digits(st.wr.toFixed(0)) + "%" : "—"}</div><div class="s">${digits(st.n)} بسته · ${digits(st.open)} باز</div></div>
    <div class="kpi"><div class="k">میانگین R</div><div class="v ${cls(st.avg)}">${fmtR(st.avg)}</div><div class="s">جمع ${fmtR(st.total)}</div></div>
    <div class="kpi"><div class="k">Profit Factor</div><div class="v">${st.pf != null ? fmt(st.pf, 2) : "—"}</div><div class="s">&nbsp;</div></div>
    <div class="kpi"><div class="k">سود/زیان ($)</div><div class="v ${cls(st.pnl)}">${fmt(st.pnl, 2)}</div><div class="s">بر اساس ریسک ثبت‌شده</div></div>
  </div>
  ${lossLimitBanner()}
  ${sec("ثبت معامله جدید")}
  <form class="card" id="tradeForm">
    <div class="grid g2">
      <div class="field"><label>نماد</label><input name="symbol" list="symList" required placeholder="BTCUSDT" class="ltr"><datalist id="symList">${syms.map((s) => `<option value="${s}">`).join("")}</datalist></div>
      <div class="field"><label>جهت</label><select name="dir"><option value="long">خرید</option><option value="short">فروش</option></select></div>
      <div class="field"><label>قیمت ورود</label><input name="entry" type="number" step="any" required inputmode="decimal"></div>
      <div class="field"><label>حد ضرر</label><input name="sl" type="number" step="any" required inputmode="decimal"></div>
      <div class="field"><label>حد سود (اختیاری)</label><input name="tp" type="number" step="any" inputmode="decimal"></div>
      <div class="field"><label>مبلغ ریسک $ (اختیاری)</label><input name="risk" type="number" step="any" inputmode="decimal"></div>
      <div class="field"><label>نوع ستاپ</label><select name="stype"><option value="">—</option>${Object.entries(ZONE_FA).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}<option value="other">سایر</option></select></div>
      <div class="field"><label>یادداشت</label><input name="note" placeholder="دلیل ورود، حس…"></div>
    </div>
    <div class="muted xs" style="margin-top:8px">رابطه با سیگنال‌های اپ (هم‌جهت/خلاف/بدون سیگنال) هنگام ثبت خودکار ذخیره می‌شود.</div>
    <button class="btn primary full" style="margin-top:12px">${icon("plus", "sm")} افزودن معامله</button>
  </form>
  ${sec("معاملات", { count: trades.length })}
  <div style="display:flex;gap:8px;margin-bottom:10px"><button class="btn sm ghost" id="exportBtn">خروجی JSON</button><label class="btn sm ghost">ورود JSON<input type="file" id="importFile" accept="application/json" hidden></label></div>
  <div class="card tight">${trades.length ? [...trades].reverse().map((t) => {
    const r = tradeR(t);
    return `<div class="li"><div class="grow"><div class="chips"><b class="sym">${esc(t.symbol)}</b>${dirChip(t.dir)}${t.exit != null ? chip("بسته") : chip("باز", "accent")}${t.signal ? chip(REL_FA[t.signal], "ghost") : ""}</div>
      <div class="muted xs num" style="margin-top:4px">ورود ${digits(t.entry)} · SL ${digits(t.sl)}${t.tp ? " · TP " + digits(t.tp) : ""}${t.exit != null ? " · خروج " + digits(t.exit) : ""} · ${digits(new Date(t.opened).toLocaleDateString("fa-IR-u-nu-latn"))}</div>
      ${t.note ? `<div class="xs dim">${esc(t.note)}</div>` : ""}</div>
      <div class="end">${r != null ? `<div class="bold num ${cls(r)}">${fmtR(r)}</div>` : ""}
      <div style="display:flex;gap:4px;margin-top:4px">${t.exit == null ? `<button class="btn sm" data-close="${t.id}">بستن</button>` : ""}<button class="btn sm ghost danger" data-del="${t.id}" aria-label="حذف">${icon("x", "sm")}</button></div></div></div>`;
  }).join("") : `<div class="empty"><b>هنوز معامله‌ای ثبت نکرده‌اید</b>داده‌ها فقط روی همین دستگاه ذخیره می‌شوند. با ثبت چند معامله، بخش «بینش‌ها» الگوهای شما را نشان می‌دهد.</div>`}</div>`;
  $("#tradeForm").onsubmit = (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    const sym = f.get("symbol").toUpperCase().trim();
    const t = { id: Date.now().toString(36), symbol: sym, dir: f.get("dir"), entry: +f.get("entry"), sl: +f.get("sl"), tp: f.get("tp") ? +f.get("tp") : null, risk: f.get("risk") ? +f.get("risk") : null, note: f.get("note"), stype: f.get("stype") || null, signal: signalRelation(sym, f.get("dir")), opened: Date.now(), exit: null };
    if (t.entry === t.sl) return toast("حد ضرر نمی‌تواند با ورود برابر باشد");
    store.set(MY_KEY, [...trades, t]); toast("معامله ثبت شد"); render();
  };
  $$("[data-close]", el).forEach((b) => (b.onclick = () => {
    const v = prompt("قیمت خروج:"); if (v == null || v === "" || isNaN(+v)) return;
    store.set(MY_KEY, trades.map((t) => (t.id === b.dataset.close ? { ...t, exit: +v, closed: Date.now() } : t))); render();
  }));
  $$("[data-del]", el).forEach((b) => (b.onclick = () => { if (confirm("این معامله حذف شود؟")) { store.set(MY_KEY, trades.filter((t) => t.id !== b.dataset.del)); render(); } }));
  $("#exportBtn").onclick = () => {
    const blob = new Blob([JSON.stringify({ app: "trade-radar", version: 2, trades }, null, 2)], { type: "application/json" });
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
function groupR(trades, keyFn) {
  const g = {};
  for (const t of trades) { const r = tradeR(t); if (r == null) continue; const k = keyFn(t); if (k == null) continue; (g[k] ||= []).push(r); }
  return Object.entries(g).map(([k, rs]) => ({ k, n: rs.length, wr: (100 * rs.filter((x) => x > 0).length) / rs.length, avg: rs.reduce((a, b) => a + b, 0) / rs.length })).sort((a, b) => b.avg - a.avg);
}
function renderInsights(el) {
  const trades = store.get(MY_KEY, []).filter((t) => t.exit != null);
  if (trades.length < 3) { el.innerHTML = `<div style="margin-top:12px">${empty("💡", "برای بینش، حداقل ۳ معامله بسته‌شده لازم است", "معاملات خود را در «معاملات من» ثبت و پس از خروج «بستن» کنید.")}</div>`; return; }
  const hourOf = (t) => parts(new Date(t.opened), TEH).h;
  const bucket = (h) => (h < 6 ? "۰۰–۰۶" : h < 10 ? "۰۶–۱۰" : h < 14 ? "۱۰–۱۴" : h < 18 ? "۱۴–۱۸" : h < 22 ? "۱۸–۲۲" : "۲۲–۲۴");
  const dims = [
    ["ساعت ورود (تهران)", groupR(trades, (t) => bucket(hourOf(t)))],
    ["نماد", groupR(trades, (t) => t.symbol)],
    ["نوع ستاپ", groupR(trades, (t) => (t.stype ? ZONE_FA[t.stype] || "سایر" : null))],
    ["رابطه با سیگنال اپ", groupR(trades, (t) => (t.signal ? REL_FA[t.signal] : null))],
    ["جهت", groupR(trades, (t) => (t.dir === "long" ? "خرید" : "فروش"))],
  ];
  const tips = [];
  for (const [name, rows] of dims) {
    const ok = rows.filter((r) => r.n >= 2);
    if (ok.length >= 2) {
      const best = ok[0], worst = ok[ok.length - 1];
      if (best.avg > worst.avg) tips.push(`در «${name}»، بهترین نتیجه «${best.k}» (${best.avg >= 0 ? "+" : ""}${best.avg.toFixed(2)}R در ${best.n} معامله) و ضعیف‌ترین «${worst.k}» (${worst.avg.toFixed(2)}R) است.`);
    }
  }
  const rel = dims[3][1];
  const f = rel.find((r) => r.k === REL_FA.follow), a = rel.find((r) => r.k === REL_FA.against);
  if (f && a) tips.unshift(f.avg > a.avg ? `معاملات هم‌جهت با سیگنال‌ها بهتر بوده‌اند (${f.avg.toFixed(2)}R در برابر ${a.avg.toFixed(2)}R).` : `جالب است: معاملات خلاف سیگنال بهتر بوده‌اند (${a.avg.toFixed(2)}R در برابر ${f.avg.toFixed(2)}R) — نمونه کم است، با احتیاط.`);
  const table = (rows) => `<div class="table-wrap"><table class="t"><thead><tr><th></th><th class="n">تعداد</th><th class="n">برد</th><th class="n">میانگین R</th></tr></thead><tbody>${rows.map((r) => `<tr><td class="bold">${esc(r.k)}</td><td class="n num">${digits(r.n)}</td><td class="n num">${digits(r.wr.toFixed(0))}%</td><td class="n num ${cls(r.avg)}">${fmtR(r.avg)}</td></tr>`).join("")}</tbody></table></div>`;
  el.innerHTML = `${sec("خلاصه هوشمند", { sub: digits(trades.length) + " معامله بسته" })}
  <div class="card">${tips.length ? tips.map((t) => `<div class="lesson"><span class="b"></span><span>${isoNums(digits(esc(t)))}</span></div>`).join("") : `<div class="muted small">هنوز الگوی معناداری دیده نمی‌شود؛ معاملات بیشتری ثبت کنید.</div>`}</div>
  ${sec("جزئیات")}
  <div class="card exp-card">${dims.map(([n, rows], i) => exp(`<span>${n}</span>`, rows.length ? table(rows) : `<div class="muted small">داده‌ای ثبت نشده</div>`, i === 0)).join("")}</div>
  <div class="muted xs" style="margin-top:8px">بینش‌ها فقط از معاملات ثبت‌شده روی همین دستگاه ساخته می‌شوند و با نمونه کم قابل اتکا نیستند.</div>`;
}

// loss-limit tracker (daily / weekly) from the user's own trades
function lossLimitState() {
  const cfg = store.get(LL_KEY, { daily: 2, weekly: 5, unit: "R" });
  const trades = store.get(MY_KEY, []).filter((t) => t.exit != null && t.closed);
  const val = (t) => (cfg.unit === "R" ? tradeR(t) || 0 : t.risk ? (tradeR(t) || 0) * t.risk : 0);
  const today = tehDayKey(Date.now() / 1000);
  const p = parts(new Date(), TEH);
  const wd = { Sat: 0, Sun: 1, Mon: 2, Tue: 3, Wed: 4, Thu: 5, Fri: 6 }[p.wd];   // Iranian week starts Saturday
  const weekStart = Date.now() - (wd * 86400 + p.h * 3600 + p.mi * 60) * 1000;
  const day = trades.filter((t) => tehDayKey(t.closed / 1000) === today).reduce((a, t) => a + val(t), 0);
  const week = trades.filter((t) => t.closed >= weekStart).reduce((a, t) => a + val(t), 0);
  const breached = [];
  if (cfg.daily && day <= -Math.abs(cfg.daily)) breached.push("روزانه");
  if (cfg.weekly && week <= -Math.abs(cfg.weekly)) breached.push("هفتگی");
  return { cfg, day, week, breached, near: (cfg.daily && day <= -0.75 * Math.abs(cfg.daily)) || (cfg.weekly && week <= -0.75 * Math.abs(cfg.weekly)) };
}
function lossLimitBanner() {
  const s = lossLimitState();
  if (s.breached.length) return `<div class="note w" style="margin-top:12px">${icon("shield", "sm")}<span><b>حد زیان ${s.breached.join(" و ")} پر شده است.</b> برای حفظ سرمایه، تا دوره بعد معامله جدید باز نکنید.</span></div>`;
  if (s.near) return `<div class="note w" style="margin-top:12px">${icon("warn", "sm")}<span>به ۷۵٪ حد زیان خود نزدیک شده‌اید؛ حجم را کم کنید.</span></div>`;
  return "";
}

// ------------------------------------------------------------------ review
const DIM_FA = { type: "نوع ستاپ", market: "بازار", symbol: "نماد", style: "سبک", session: "سشن", bucket: "بازه امتیاز", source: "منتشر / نزدیک" };
const SESSION_FA = { asia: "آسیا", london: "لندن", ny: "نیویورک", off: "خارج از سشن" };
const SRC_FA = { published: "منتشرشده", near: "نزدیک به ستاپ" };
function catLabel(dim, k) {
  if (dim === "type") return ZONE_FA[k] || k;
  if (dim === "symbol") return symLabel(k);
  if (dim === "session") return SESSION_FA[k] || k;
  if (dim === "style") return STYLE_FA[k] || k;
  if (dim === "source") return SRC_FA[k] || k;
  if (dim === "market") return MARKET_FA[k] || k;
  return digits(k);
}
function renderReview(el) {
  const rv = D.review;
  if (!rv) { el.innerHTML = empty("compass", "بازبینی هنوز اجرا نشده است", "اولین بازبینی صبح بعد از اولین روز تحلیل ساخته می‌شود."); return; }
  const y = rv.yesterday, w = rv.windows[UI.rvWindow] || {};
  const cats = (w.categories || {})[UI.rvDim] || {};
  const rule = rv.adjustment_rule || {};
  const hist = (D.reviewHist?.days || []).slice(-10).reverse();
  const L = rv.lessons || [];
  el.innerHTML = `
  <div class="card hero">
    <div class="date">کارنامه دیروز</div>
    <div class="mood" style="font-size:19px">${y.date ? digits(new Intl.DateTimeFormat("fa-IR-u-ca-persian-nu-latn", { weekday: "long", day: "numeric", month: "long" }).format(new Date(y.date + "T12:00:00+03:30"))) : "—"}</div>
    <div class="glance">
      <div><div class="k">ستاپ‌ها</div><div class="v num">${digits(y.setups.n)}</div><div class="xs muted">${digits(y.published_n)} منتشر · ${digits(y.near_n)} نزدیک</div></div>
      <div><div class="k">فعال‌شده</div><div class="v num">${digits(y.triggered_n)}</div><div class="xs muted">TP1 ${digits(y.tp_n)} · SL ${digits(y.sl_n)}</div></div>
      <div><div class="k">سطوح نگه‌داشته</div><div class="v num">${y.levels.accuracy != null ? digits(y.levels.accuracy) + "%" : "—"}</div><div class="xs muted">${digits(y.levels.n)} تست</div></div>
    </div>
  </div>
  ${sec("درس‌های امروز", { count: L.length })}
  <div class="card exp-card"><div style="padding:8px 16px">${L.slice(0, 3).map((l) => `<div class="lesson"><span class="b"></span><span>${isoNums(digits(esc(l)))}</span></div>`).join("")}</div>
    ${L.length > 3 ? exp(`<span>${digits(L.length - 3)} درس دیگر</span>`, L.slice(3).map((l) => `<div class="lesson"><span class="b"></span><span>${isoNums(digits(esc(l)))}</span></div>`).join("")) : ""}</div>
  ${sec("دقت بایاس دیروز", { sub: "جهت حرکت ۲۴ ساعت بعد" })}
  <div class="card exp-card"><div style="padding:14px 16px 10px"><div class="bars">${Object.entries(y.bias_by_tf).map(([tf, v]) => bar(tf + (v.n ? ` (${digits(v.n)})` : ""), v.accuracy, 100, "%")).join("")}</div></div>
  ${(y.bias_items || []).length ? exp("<span>جزئیات بایاس‌ها</span>", `<div class="table-wrap"><table class="t"><thead><tr><th>نماد</th><th>TF</th><th>بایاس</th><th class="n">حرکت</th><th>نتیجه</th></tr></thead><tbody>
    ${y.bias_items.map((b) => `<tr><td class="bold">${symLabel(b.symbol)}</td><td>${b.tf}</td><td><span class="tfb ${b.bias}">${BIAS_FA[b.bias]}</span></td><td class="n num ${cls(b.move_pct)}">${b.move_pct != null ? fmtPct(b.move_pct) : "—"}</td><td>${{ correct: chip("درست", "up"), wrong: chip("غلط", "down"), flat: chip("بی‌حرکت"), pending: chip("در انتظار"), no_data: chip("بدون داده") }[b.result] || b.result}</td></tr>`).join("")}
  </tbody></table></div>`) : ""}</div>
  ${(y.items || []).length ? `${sec("نمره ستاپ‌های دیروز", { count: y.items.length })}<div class="card tight"><div class="table-wrap"><table class="t"><thead><tr><th>نماد</th><th>جهت</th><th>نوع</th><th class="n">امتیاز</th><th>وضعیت</th><th class="n">MFE</th><th class="n">MAE</th><th class="n">R</th></tr></thead><tbody>
    ${y.items.map((g) => `<tr><td class="bold">${symLabel(g.symbol)}</td><td>${g.direction === "long" ? '<span class="up">خرید</span>' : '<span class="down">فروش</span>'}</td><td>${g.published ? "منتشر" : "نزدیک"}</td><td class="n num">${digits(g.score)}</td><td>${statusChip(g.status)}</td><td class="n num">${g.mfe_r != null ? digits(g.mfe_r) + "R" : "—"}</td><td class="n num">${g.mae_r != null ? digits(g.mae_r) + "R" : "—"}</td><td class="n num ${cls(g.result_r)}">${fmtR(g.result_r)}</td></tr>`).join("")}
  </tbody></table></div></div>` : ""}
  ${sec("دقت بر اساس دسته")}
  <div class="seg" id="rvWin" style="margin-bottom:8px">${[["7d", "۷ روز اخیر"], ["30d", "۳۰ روز اخیر"]].map(([k, t]) => `<button data-k="${k}" class="${UI.rvWindow === k ? "on" : ""}">${t}</button>`).join("")}</div>
  <div class="card">
    <div class="seg" id="rvDim" style="margin-bottom:12px">${Object.entries(DIM_FA).map(([k, t]) => `<button data-k="${k}" class="${UI.rvDim === k ? "on" : ""}">${t}</button>`).join("")}</div>
    ${Object.keys(cats).length ? `<div class="table-wrap"><table class="t"><thead><tr><th></th><th class="n">بسته/کل</th><th class="n">برد</th><th class="n">میانگین R</th><th class="n">فعال‌شدن</th></tr></thead><tbody>${Object.entries(cats).sort((a, b) => (b[1].win_rate ?? -1) - (a[1].win_rate ?? -1)).map(([k, v]) =>
      `<tr><td class="bold">${catLabel(UI.rvDim, k)}</td><td class="n num">${digits(v.resolved)}/${digits(v.n)}</td><td class="n num">${v.win_rate != null ? digits(v.win_rate) + "%" : "—"}</td><td class="n num ${cls(v.avg_r)}">${fmtR(v.avg_r)}</td><td class="n num">${v.trigger_rate != null ? digits(v.trigger_rate) + "%" : "—"}</td></tr>`).join("")}</tbody></table></div>`
      : `<div class="empty" style="padding:14px">در این بازه داده‌ای نیست.</div>`}
    <div style="margin-top:8px">
    ${kv("کل ستاپ‌ها", `<span class="num">${digits(w.setups?.resolved ?? 0)} بسته · برد ${w.setups?.win_rate != null ? digits(w.setups.win_rate) + "%" : "—"} · ${fmtR(w.setups?.avg_r)}</span>`)}
    ${kv("بایاس", `<span class="num">${Object.entries(w.bias_by_tf || {}).map(([k, v]) => `${k}: ${v.accuracy != null ? digits(v.accuracy) + "%" : "—"}`).join(" · ") || "—"}</span>`)}
    ${kv("نگه‌داشتن سطوح", `<span class="num">${w.levels?.accuracy != null ? digits(w.levels.accuracy) + "% (" + digits(w.levels.n) + ")" : "—"}</span>`)}</div>
  </div>
  ${sec("یادگیری خودکار", { sub: "بیزی · محدود" })}
  ${learningCard()}
  ${hist.length ? `${sec("روزهای گذشته")}<div class="card tight"><div class="table-wrap"><table class="t"><thead><tr><th>تاریخ</th><th class="n">ستاپ</th><th class="n">فعال</th><th class="n">TP</th><th class="n">SL</th><th class="n">بایاس H4</th><th class="n">سطوح</th></tr></thead><tbody>
    ${hist.map((d) => `<tr><td class="num">${digits(d.date.slice(5))}</td><td class="n num">${digits(d.setups)}</td><td class="n num">${digits(d.triggered)}</td><td class="n num up">${digits(d.tp)}</td><td class="n num down">${digits(d.sl)}</td><td class="n num">${d.bias_accuracy?.H4 != null ? digits(d.bias_accuracy.H4) + "%" : "—"}</td><td class="n num">${d.level_hold != null ? digits(d.level_hold) + "%" : "—"}</td></tr>`).join("")}
  </tbody></table></div></div>` : ""}
  <div class="note" style="margin-top:14px">${icon("flask", "sm")}<span>نتایج اجرای قوانین روی داده‌های تاریخی در بخش <a class="link" href="#backtest" data-go="backtest">بک‌تست</a> است.</span></div>`;
}

// ------------------------------------------------------------------ backtest
const BT_DIM = { market: ["بازار", (k) => MARKET_FA[k] || k], style: ["سبک", (k) => STYLE_FA[k] || k], tag: ["نوع ستاپ", (k) => ZONE_FA[k] || k], symbol: ["نماد", symLabel], bucket: ["بازه امتیاز", (k) => digits(k)], direction: ["جهت", (k) => (k === "long" ? "خرید" : "فروش")] };
function renderBacktest(el) {
  const b = D.backtest;
  if (!b) { el.innerHTML = empty("flask", "بک‌تست هنوز اجرا نشده است", "بک‌تست هفته‌ای یک بار (جمعه صبح) روی GitHub Actions اجرا می‌شود."); return; }
  const o = b.overall || {};
  const dimData = b["by_" + UI.btDim] || {};
  const [dimName, labelFn] = BT_DIM[UI.btDim];
  el.innerHTML = `
  <div class="card hero">
    <div class="date">بک‌تست قوانین ${esc(b.rules_version || "فعلی")} · ${digits(b.days)} روز · خالص از هزینه · اجرا ${tehDateTime(b.generated)}</div>
    <div class="mood" style="font-size:19px">${o.n ? `${digits(o.n)} معامله پرشده از ${digits(o.signals)} سیگنال` : "نتیجه‌ای ثبت نشد"}</div>
    <div class="glance">
      <div><div class="k">نرخ برد (TP1)</div><div class="v num">${(o.tp1_rate ?? o.win_rate) != null ? digits(o.tp1_rate ?? o.win_rate) + "%" : "—"}</div>${o.tp2_rate != null ? `<div class="xs muted">هدف نهایی ${digits(o.tp2_rate)}%</div>` : ""}</div>
      <div><div class="k">میانگین R</div><div class="v num ${cls(o.avg_r)}">${o.avg_r != null ? digits((o.avg_r > 0 ? "+" : "") + o.avg_r.toFixed(2)) : "—"}</div></div>
      <div><div class="k">انتظار/سیگنال</div><div class="v num ${cls(o.expectancy_r)}">${o.expectancy_r != null ? digits((o.expectancy_r > 0 ? "+" : "") + o.expectancy_r.toFixed(2)) + "R" : "—"}</div></div>
    </div>
    <div class="glance" style="margin-top:8px">
      <div><div class="k">Profit Factor</div><div class="v num">${o.profit_factor != null ? digits(o.profit_factor) : "—"}</div></div>
      <div><div class="k">بیشترین افت</div><div class="v num down">${o.max_dd_r != null ? digits(o.max_dd_r) + "R" : "—"}</div></div>
      <div><div class="k">نرخ پر شدن</div><div class="v num">${o.trigger_rate != null ? digits(o.trigger_rate) + "%" : "—"}</div></div>
    </div>
  </div>
  ${b.win_rate_definition ? `<div class="note" style="margin-top:10px">${icon("info", "sm")}<span>${isoNums(digits(esc(b.win_rate_definition)))}</span></div>` : ""}
  ${b.compare ? btCompare(b) : ""}
  ${b.frontier ? btFrontier(b) : ""}
  ${(b.folds || []).length ? btFolds(b) : ""}
  ${btShadow(b)}
  ${sec("منحنی سرمایه (R)", { sub: `ستاپ‌های منتشرشده ${esc(b.rules_version || "")} · خالص` })}
  <div class="card">${(b.equity || []).length ? `<div id="btEq"></div>` : `<div class="empty">داده‌ای نیست.</div>`}</div>
  ${sec("تفکیک نتایج")}
  <div class="seg" id="btSeg" style="margin-bottom:8px">${Object.entries(BT_DIM).map(([k, [n]]) => `<button data-k="${k}" class="${UI.btDim === k ? "on" : ""}">${n}</button>`).join("")}</div>
  <div class="card tight"><div class="table-wrap"><table class="t"><thead><tr><th>${dimName}</th><th class="n">تعداد</th><th class="n">برد</th><th class="n">میانگین R</th><th class="n">انتظار</th><th class="n">PF</th></tr></thead><tbody>
    ${Object.entries(dimData).map(([k, v]) => `<tr><td class="bold">${labelFn(k)}</td><td class="n num">${digits(v.n)}<span class="dim">/${digits(v.signals)}</span></td><td class="n num">${v.win_rate != null ? digits(v.win_rate) + "%" : "—"}</td><td class="n num ${cls(v.avg_r)}">${fmtR(v.avg_r)}</td><td class="n num ${cls(v.expectancy_r)}">${fmtR(v.expectancy_r)}</td><td class="n num">${v.profit_factor != null ? digits(v.profit_factor) : "—"}</td></tr>`).join("") || `<tr><td colspan="6" class="muted">داده‌ای نیست</td></tr>`}
  </tbody></table></div><div class="muted xs" style="padding:6px 0 12px">تعداد = معاملات پرشده / کل سیگنال‌ها. «انتظار» میانگین R به ازای هر سیگنال (شامل لیمیت‌های پرنشده). بازه امتیاز شامل ستاپ‌های نزدیک (۵۵–۶۹) هم هست.</div></div>
  ${sec("فرض‌ها و پوشش داده")}
  <div class="card exp-card">${exp("<span>فرض‌های بک‌تست</span>", `<ul class="reasons">${(b.assumptions?.notes || []).map((n) => `<li>${isoNums(digits(esc(n)))}</li>`).join("")}</ul>`, true)}
  ${exp("<span>پوشش هر نماد</span>", Object.entries(b.coverage || {}).map(([k, v]) => kv(symLabel(k), `<span class="xs">${isoNums(digits(esc(v)))}</span>`)).join(""))}
  ${exp("<span>ستاپ‌های نزدیک (برای مقایسه)</span>", `${kv("تعداد پرشده", digits(b.overall_near?.n ?? 0))}${kv("نرخ برد", b.overall_near?.win_rate != null ? digits(b.overall_near.win_rate) + "%" : "—")}${kv("میانگین R", fmtR(b.overall_near?.avg_r))}`)}</div>
  ${sec("یادگیری و تاریخچه قوانین")}
  <div class="card exp-card">${exp("<span>یادگیری خودکار چطور کار می‌کند؟</span>", learningExplain())}
  ${exp(`<span>تاریخچه تغییر قوانین</span>${chip(digits((D.rulesLog?.entries || []).length), "ghost")}`, rulesLogList())}</div>
  <div class="note" style="margin-top:12px">${icon("info", "sm")}<span>بک‌تست هر جمعه و اول هر ماه دوباره اجرا می‌شود و پیش‌فرضِ یادگیری خودکار را به‌روز می‌کند. نتایج گذشته تضمین آینده نیست.</span></div>`;
  if ((b.equity || []).length) charts.push(lineChart($("#btEq"), b.equity.map(([t, v]) => ({ t, v })), { height: 200 }));
}

const BT_VAR = { v3_net: "v3 خالص", v4_net: "v4 خالص" };
const PLAN_FA = { half_struct: "½ در TP1 ساختاری (v3)", p07_33: "⅓ در ۰٫۷R، سپس سربه‌سر (v4)", p08_50: "½ در ۰٫۸R، سپس سربه‌سر", p10_50: "½ در ۱R، سپس سربه‌سر", be10: "سربه‌سر در ۱R، همه تا هدف نهایی", full_tp2: "همه تا هدف نهایی، بدون سربه‌سر" };
const BT_PER = { oos: "خارج از نمونه", is: "داخل نمونه", all: "کل دوره" };
function btCompare(b) {
  const per = UI.btPeriod in BT_PER ? UI.btPeriod : "oos";
  const c = b.compare;
  const oosFrom = b.split?.oos_from ? digits(new Intl.DateTimeFormat("fa-IR-u-ca-persian-nu-latn", { timeZone: "Asia/Tehran", year: "numeric", month: "long", day: "numeric" }).format(new Date(b.split.oos_from * 1000))) : "";
  const row = (name, v) => `<tr><td class="${name === "v4_net" ? "bold" : ""}">${BT_VAR[name]}</td><td class="n num">${digits(v?.n ?? 0)}</td><td class="n num">${v?.win_rate != null ? digits(Math.round(v.win_rate)) + "%" : "—"}</td><td class="n num ${cls(v?.avg_r)}">${v?.avg_r != null ? digits((v.avg_r > 0 ? "+" : "") + v.avg_r.toFixed(2)) : "—"}</td><td class="n num">${v?.profit_factor != null ? digits(v.profit_factor) : "—"}</td><td class="n num">${v?.max_dd_r != null ? digits(Math.round(v.max_dd_r)) : "—"}</td></tr>`;
  const block = (m, label) => `<div class="muted xs bold" style="padding:10px 2px 4px">${label}</div>
    <table class="t"><thead><tr><th></th><th class="n">معامله</th><th class="n">برد</th><th class="n">R</th><th class="n">PF</th><th class="n">افت R</th></tr></thead><tbody>
    ${Object.keys(BT_VAR).map((k) => row(k, c[k]?.[per]?.[m])).join("")}</tbody></table>`;
  const notes = b.rule_notes || {};
  return `${sec("قبل و بعد", { sub: "v3 → v4" })}
  <div class="seg" id="btPer" style="margin-bottom:8px">${Object.entries(BT_PER).map(([k, n]) => `<button data-k="${k}" class="${per === k ? "on" : ""}">${n}</button>`).join("")}</div>
  <div class="card tight"><div class="table-wrap">${block("all", "همه بازارها")}${block("crypto", MARKET_FA.crypto)}${block("forex", MARKET_FA.forex)}${block("iran", MARKET_FA.iran)}</div>
  <div class="muted xs" style="padding:8px 0 12px">خام = بدون هزینه، خالص = پس از کسر کارمزد/اسپرد/اسلیپیج. قوانین v4 فقط روی داده «داخل نمونه» (قبل از ${oosFrom}) انتخاب شدند؛ «خارج از نمونه» ${digits(b.split?.oos_days ?? 240)} روز اخیر است که در انتخاب دیده نشده. معامله = سیگنال‌های پرشده؛ R = میانگین R هر معامله؛ افت = بیشترین افت سرمایه.</div></div>
  ${notes.adopted ? `<div class="card exp-card" style="margin-top:10px">${exp("<span>قوانین پذیرفته‌شده</span>", `<ul class="reasons">${notes.adopted.map((n) => `<li>${isoNums(digits(esc(n)))}</li>`).join("")}</ul>`)}${exp("<span>آزمایش‌شده و ردشده</span>", `<ul class="reasons">${(notes.rejected || []).map((n) => `<li>${isoNums(digits(esc(n)))}</li>`).join("")}</ul>`)}</div>` : ""}`;
}

function btFrontier(b) {
  const per = UI.btPeriod in BT_PER ? UI.btPeriod : "oos";
  const f = b.frontier, adopted = b.frontier_adopted;
  const pc = (v) => (v != null ? digits(Math.round(v)) + "%" : "—");
  const block = (m, label) => `<div class="muted xs bold" style="padding:10px 2px 4px">${label} · ${BT_PER[per]}</div>
    <table class="t"><thead><tr><th>برنامه خروج</th><th class="n">معامله</th><th class="n">TP1</th><th class="n">هدف نهایی</th><th class="n">R</th><th class="n">PF</th></tr></thead><tbody>
    ${Object.keys(PLAN_FA).filter((k) => f[k]).map((k) => { const v = f[k]?.[per]?.[m] || {};
      return `<tr><td class="${k === adopted ? "bold" : ""}">${PLAN_FA[k]}${k === adopted ? " ✓" : ""}</td><td class="n num">${digits(v.n ?? 0)}</td><td class="n num">${pc(v.tp1_rate)}</td><td class="n num">${pc(v.tp2_rate)}</td><td class="n num ${cls(v.avg_r)}">${v.avg_r != null ? digits((v.avg_r > 0 ? "+" : "") + v.avg_r.toFixed(2)) : "—"}</td><td class="n num">${v.profit_factor != null ? digits(v.profit_factor) : "—"}</td></tr>`; }).join("")}</tbody></table>`;
  return `${sec("گزینه‌های مدیریت معامله", { sub: "نرخ برد در برابر بازده" })}
  <div class="card tight"><div class="table-wrap">${block("crypto", MARKET_FA.crypto)}${block("forex", MARKET_FA.forex)}</div>
  <div class="muted xs" style="padding:8px 0 12px">همان معاملات v4 با برنامه‌های خروج مختلف بازپخش شده‌اند. «TP1» = درصد معاملاتی که پیش از حد ضرر به اولین هدف رسیدند (در برنامه‌های بدون بستن بخشی، رسیدن به ۱R). بستن زودتر و کوچک‌تر نرخ برد را بالا می‌برد ولی میانگین R را پایین می‌آورد؛ برنامه انتخاب‌شده (✓) بالاترین نرخ برد با انتظار سود مثبت در هر دو دوره بود. دوره را از دکمه‌های بالای «قبل و بعد» عوض کنید.</div></div>`;
}
function btFolds(b) {
  const rows = b.folds.map((f) => { const a = f.all || {};
    return `<tr><td class="num">${faDate(f.from)} – ${faDate(f.to)}</td><td class="n num">${digits(a.n ?? 0)}</td><td class="n num">${(a.tp1_rate ?? a.win_rate) != null ? digits(Math.round(a.tp1_rate ?? a.win_rate)) + "%" : "—"}</td><td class="n num ${cls(a.avg_r)}">${a.avg_r != null ? digits((a.avg_r > 0 ? "+" : "") + a.avg_r.toFixed(2)) : "—"}</td><td class="n num">${a.profit_factor != null ? digits(a.profit_factor) : "—"}</td></tr>`; }).join("");
  return `<div class="card exp-card" style="margin-top:10px">${exp("<span>پایداری در زمان (۶ بازه)</span>", `<div class="table-wrap"><table class="t"><thead><tr><th>بازه</th><th class="n">معامله</th><th class="n">TP1</th><th class="n">R</th><th class="n">PF</th></tr></thead><tbody>${rows}</tbody></table></div><div class="muted xs" style="padding-top:6px">نتایج منتشرشده v4 در شش بازه زمانی مساوی. اگر چند بازه پشت سر هم منفی شوند، یادگیری خودکار وزن آن بخش را کم یا آن را خاموش می‌کند.</div>`)}</div>`;
}
function shadowSection(r, kindOk = () => true) {
  const sh = r.shadow;
  if (!sh) return "";
  const open = (sh.open || []).filter(kindOk), recent = (sh.recent || []).filter(kindOk);
  const st = sh.stats || {};
  const line = (k) => { const v = st[k] || {}; return v.trades ? `${MARKET_FA[k]}: ${digits(v.trades)} معامله · برد ${digits(v.win_rate)}% · ${fmtR(v.avg_r)}` : `${MARKET_FA[k]}: هنوز معامله‌ای بسته نشده`; };
  const promo = Object.values(sh.promotion || {});
  const li = (s, done) => `<div class="li tap" data-open-chart="${s.symbol}"><div class="grow"><div class="bold">${symLabel(s.symbol)} <span class="xs muted">H4</span></div>
    <div class="muted xs">ورود ${px(s.entry, s)} · حد ضرر ${px(s.trail_stop || s.sl, s)}${s.trail_stop ? " (متحرک)" : ""} · ${tehDateTime(s.created_ts)}</div></div>
    <div class="end">${dirChip(s.direction)}${done ? `<div class="xs bold ${cls(s.result_r)}" style="margin-top:4px">${fmtR(s.result_r)}</div>` : `<div class="muted xs" style="margin-top:4px">${statusChip(s.status || "pending")}</div>`}</div></div>`;
  return `${sec("آزمایشی (سایه)", { count: open.length, sub: "روند + پولبک H4 · منتشر نمی‌شود · معامله نکنید" })}
  <div class="card tight">
    <div class="note" style="margin:10px 12px">${icon("flask", "sm")}<span>این ستاپ (برگرفته از 2MAAOS، بدون گرید) فقط برای سنجش زنده پیگیری می‌شود. خروج با حد ضرر متحرک است و هدف ثابت ۱:۲ ندارد. ${promo.some((p) => p.ready) ? "<b>آماده ارتقا — نیاز به تأیید شما.</b>" : `ارتقا پس از حداقل ${digits(20)} معامله در ${digits(4)} هفته با انتظار مثبت.`}</span></div>
    ${open.map((s) => li(s, false)).join("") || `<div class="muted xs" style="padding:4px 14px 10px">در حال حاضر موقعیت آزمایشی باز نیست.</div>`}
    ${recent.length ? exp(`<span>نتایج اخیر آزمایشی</span>`, `<div class="muted xs" style="margin-bottom:6px">${line("crypto")}<br>${line("forex")}</div>${recent.map((s) => li(s, true)).join("")}`) : `<div class="muted xs" style="padding:0 14px 10px">${line("crypto")} · ${line("forex")}</div>`}
  </div>`;
}
function btShadow(b) {
  const t = b.shadow_trend; if (!t) return "";
  const per = UI.btPeriod in BT_PER ? UI.btPeriod : "oos";
  const row = (m) => { const v = t[per]?.[m] || {}; return `<tr><td class="bold">${MARKET_FA[m] || "همه"}</td><td class="n num">${digits(v.n ?? 0)}</td><td class="n num">${v.win_rate != null ? digits(Math.round(v.win_rate)) + "%" : "—"}</td><td class="n num ${cls(v.avg_r)}">${v.avg_r != null ? digits((v.avg_r > 0 ? "+" : "") + v.avg_r.toFixed(2)) : "—"}</td><td class="n num">${v.profit_factor != null ? digits(v.profit_factor) : "—"}</td><td class="n num">${v.max_dd_r != null ? digits(Math.round(v.max_dd_r)) : "—"}</td></tr>`; };
  return `${sec("ستاپ آزمایشی (سایه)", { sub: "روند + پولبک H4" })}
  <div class="card tight"><div class="table-wrap"><div class="muted xs bold" style="padding:10px 2px 4px">${BT_PER[per]}</div><table class="t"><thead><tr><th></th><th class="n">معامله</th><th class="n">برد</th><th class="n">R</th><th class="n">PF</th><th class="n">افت R</th></tr></thead><tbody>${row("crypto")}${row("forex")}</tbody></table></div>
  <div class="muted xs" style="padding:8px 0 12px">${isoNums(digits(esc(t.note || "")))} سود در چند نماد متمرکز است و لبه هر معامله کم است؛ به همین دلیل فقط در حالت سایه اجرا می‌شود.</div></div>`;
}
function learningExplain() {
  const p = D.learning?.params || {};
  return `<ul class="reasons">
    <li>برای هر نوع ستاپ (بازار · سبک)، هر نماد و هر نوع ناحیه، نرخ برد و میانگین R از معاملات زنده ${digits(p.window_days || 90)} روز اخیر با «پیش‌فرض» بک‌تست ترکیب می‌شود (وزن بک‌تست حداکثر معادل ${digits(p.prior_cap || 30)} معامله).</li>
    <li>تا ${digits(p.min_live || 10)} معامله زنده، فقط تنظیم کوچک از بک‌تست (نصف وزن) اعمال می‌شود؛ بعد از آن نتیجه زنده غالب می‌شود.</li>
    <li>تنظیم امتیاز: ${digits(p.points_per_r || 8)} امتیاز به ازای هر ۱R انتظار، حداکثر ±${digits(p.seg_cap || 6)} برای هر بخش و ±${digits(p.total_cap || 10)} برای هر ستاپ.</li>
    <li>خاموشی خودکار: اگر یک نوع ستاپ یا نماد حداقل ${digits(p.min_live_off || 15)} معامله زنده داشته باشد و انتظار تخمینی حتی با یک انحراف معیار خوش‌بینانه منفی بماند، منتشر نمی‌شود (به‌صورت «زیر نظر» با دلیل). با بهبود نتایج خودکار روشن می‌شود.</li>
    <li>هر خاموش/روشن شدن با تاریخ در «تاریخچه تغییر قوانین» ثبت می‌شود.</li></ul>`;
}
function rulesLogList() {
  const es = [...(D.rulesLog?.entries || [])].reverse();
  if (!es.length) return `<div class="muted xs">هنوز تغییری ثبت نشده است.</div>`;
  return `<div class="stack">${es.map((e) => `<div class="lesson"><span class="b"></span><span><b class="num">${digits(e.date || "")}</b>${e.version ? " · " + esc(e.version) : ""} — ${isoNums(digits(esc(e.text || "")))}</span></div>`).join("")}</div>`;
}
function learningCard() {
  const L = D.learning;
  if (!L || !L.segments) return `<div class="card"><div class="muted xs">داده یادگیری هنوز ساخته نشده است (پس از اجرای بعدی تحلیل).</div></div>`;
  const rows = Object.entries(L.segments).filter(([k]) => !k.startsWith("tag:")).sort((a, b) => (b[1].n_live - a[1].n_live) || a[0].localeCompare(b[0]));
  const off = rows.filter(([, v]) => v.off);
  return `<div class="card">
    <div class="muted xs" style="margin-bottom:8px">نرخ برد و انتظار سود هر بخش = ترکیب نتایج زنده با پیش‌فرض بک‌تست. ${off.length ? `<b class="down">${digits(off.length)} بخش خاموش است.</b>` : "هیچ بخشی خاموش نیست."}</div>
    <div class="table-wrap"><table class="t"><thead><tr><th>بخش</th><th class="n">زنده</th><th class="n">برد تخمینی</th><th class="n">انتظار</th><th class="n">تنظیم</th></tr></thead><tbody>
    ${rows.map(([k, v]) => `<tr><td class="bold">${segLabel(k)}</td><td class="n num">${digits(v.n_live)}</td><td class="n num">${v.wr != null ? digits(Math.round(v.wr)) + "%" : "—"}</td><td class="n num ${cls(v.exp)}">${fmtR(v.exp)}</td><td class="n">${v.off ? chip("خاموش", "down") : v.points ? `<b class="num ${cls(v.points)}">${digits((v.points > 0 ? "+" : "") + v.points)}</b> ${v.source === "backtest" ? chip("بک‌تست", "accent") : chip("زنده", "ghost")}` : `<span class="muted xs">—</span>`}</td></tr>`).join("")}
    </tbody></table></div>
    ${Object.values(L.promotion || {}).length ? `<div class="muted xs" style="margin-top:8px">${Object.values(L.promotion).map((p) => `${esc(p.label)}: ${digits(p.n_live)}/${digits(p.need_trades)} معامله آزمایشی · ${digits(Math.floor(p.days))}/${digits(p.need_days)} روز · ${p.ready ? "<b>آماده ارتقا (نیاز به تأیید)</b>" : "در حال سنجش"}`).join("<br>")}</div>` : ""}
    ${exp("<span>جزئیات روش</span>", learningExplain())}
  </div>`;
}

// ------------------------------------------------------------------ tools
const INSTR = {
  EURUSD: { pip: 0.0001, type: "fx", quoteUsd: true }, GBPUSD: { pip: 0.0001, type: "fx", quoteUsd: true }, AUDUSD: { pip: 0.0001, type: "fx", quoteUsd: true },
  USDJPY: { pip: 0.01, type: "fx", baseUsd: true }, USDCAD: { pip: 0.0001, type: "fx", baseUsd: true },
  XAUUSD: { pip: 0.1, type: "gold" }, CRYPTO: { type: "crypto" },
};
const IR_ASSETS = { IR_GERAM18: ["طلای ۱۸ عیار", "گرم"], IR_SEKEE: ["سکه امامی", "عدد"], IR_MESGHAL: ["مثقال طلا", "مثقال"], IR_USD: ["دلار آزاد", "دلار"] };
function pipValuePerLot(sym, price) {
  const i = INSTR[sym];
  if (i.type === "gold") return 100 * i.pip;
  if (i.quoteUsd) return 100000 * i.pip;
  return (100000 * i.pip) / price;
}
function renderTools(el) {
  const t = UI.toolsTab;
  el.innerHTML = `<div class="sticky-bar"><div class="seg" id="toolSeg">${[["size", "حجم معامله"], ["limit", "حد زیان"], ["rr", "ریسک/ریوارد"], ["telegram", "تلگرام"]].map(([k, n]) => `<button data-k="${k}" class="${t === k ? "on" : ""}">${n}</button>`).join("")}</div></div><div id="toolBody"></div>`;
  const body = $("#toolBody", el);
  ({ size: toolSize, limit: toolLimit, rr: toolRR, telegram: toolTelegram })[t](body);
}
function toolSize(el) {
  const pre = UI.calcPrefill || {};
  const saved = store.get("tr.calc", { balance: 1000, risk: 1, tbalance: 100000000, trisk: 1 });
  const instr = pre.symbol && !isIran(pre.symbol) ? (pre.symbol.endsWith("USDT") ? "CRYPTO" : pre.symbol) : saved.instr || "EURUSD";
  const irAsset = pre.symbol && isIran(pre.symbol) ? pre.symbol : saved.irAsset || "IR_GERAM18";
  const usd = usdToman();
  el.innerHTML = `
  ${sec("بازار ایران — سرمایه تومانی")}
  <form class="card" id="irForm">
    <div class="grid g2">
      <div class="field"><label>سرمایه (تومان)</label><input name="balance" type="number" step="any" value="${saved.tbalance}" inputmode="decimal"></div>
      <div class="field"><label>ریسک هر معامله (٪)</label><input name="risk" type="number" step="any" value="${saved.trisk}" inputmode="decimal"></div>
      <div class="field" style="grid-column:1/-1"><label>دارایی</label><select name="asset">${Object.entries(IR_ASSETS).map(([k, [n]]) => `<option value="${k}" ${k === irAsset ? "selected" : ""}>${n}</option>`).join("")}</select></div>
      <div class="field"><label>قیمت ورود (تومان)</label><input name="entry" type="number" step="any" value="${isIran(pre.symbol || "") ? pre.entry ?? "" : ""}" inputmode="decimal"></div>
      <div class="field"><label>حد ضرر (تومان)</label><input name="sl" type="number" step="any" value="${isIran(pre.symbol || "") ? pre.sl ?? "" : ""}" inputmode="decimal"></div>
    </div>
    <div class="result" id="irOut"><span class="muted small">ورود و حد ضرر را وارد کنید.</span></div>
  </form>
  ${sec("فارکس، طلا و کریپتو — حساب دلاری")}
  <form class="card" id="psForm">
    <div class="grid g2">
      <div class="field"><label>موجودی حساب ($)</label><input name="balance" type="number" step="any" value="${saved.balance}" inputmode="decimal"></div>
      <div class="field"><label>ریسک هر معامله (٪)</label><input name="risk" type="number" step="any" value="${saved.risk}" inputmode="decimal"></div>
      <div class="field" style="grid-column:1/-1"><label>نماد</label><select name="instr">${Object.keys(INSTR).map((k) => `<option value="${k}" ${k === instr ? "selected" : ""}>${k === "CRYPTO" ? "کریپتو (اسپات/فیوچرز)" : symLabel(k)}</option>`).join("")}</select></div>
      <div class="field"><label>قیمت ورود</label><input name="entry" type="number" step="any" value="${!isIran(pre.symbol || "") ? pre.entry ?? "" : ""}" inputmode="decimal"></div>
      <div class="field"><label>حد ضرر</label><input name="sl" type="number" step="any" value="${!isIran(pre.symbol || "") ? pre.sl ?? "" : ""}" inputmode="decimal"></div>
      <div class="field" style="grid-column:1/-1"><label>حد سود (اختیاری)</label><input name="tp" type="number" step="any" value="${!isIran(pre.symbol || "") ? pre.tp ?? "" : ""}" inputmode="decimal"></div>
    </div>
    <div class="result" id="psOut"><span class="muted small">ورود و حد ضرر را وارد کنید.</span></div>
  </form>
  <div class="muted xs" style="margin-top:10px">دلار آزاد برای تبدیل: ${usd ? fmtToman(usd) + " تومان (tgju)" : "در دسترس نیست"}. ارزش پیپ: جفت‌ارزهای XXX/USD هر لات ۱۰ دلار؛ USD/JPY و USD/CAD با قیمت ورود تبدیل می‌شوند؛ طلا هر لات ۱۰۰ اونس.</div>`;
  UI.calcPrefill = null;
  const ir = $("#irForm"), ps = $("#psForm");
  const save = (o) => store.set("tr.calc", { ...store.get("tr.calc", {}), ...o });
  const calcIR = () => {
    const f = Object.fromEntries(new FormData(ir));
    save({ tbalance: f.balance, trisk: f.risk, irAsset: f.asset });
    const bal = +f.balance, rp = +f.risk, e = +f.entry, s = +f.sl, out = $("#irOut");
    if (!bal || !rp || !e || !s || e === s) { out.innerHTML = `<span class="muted small">ورود و حد ضرر را وارد کنید.</span>`; return; }
    const risk = (bal * rp) / 100, qty = risk / Math.abs(e - s), [, unit] = IR_ASSETS[f.asset];
    const q = f.asset === "IR_SEKEE" ? Math.floor(qty) : qty;
    out.innerHTML = `<div class="muted xs">مقدار خرید/فروش</div><div class="big num">${digits(f.asset === "IR_SEKEE" ? q : q.toFixed(2))} <span class="unit">${unit}</span></div>
      ${kv("ارزش معامله", `<b class="num">${fmtToman(q * e)}</b> ${unitT}`)}${kv("مبلغ ریسک", `<b class="num down">${fmtToman(risk)}</b> ${unitT}`)}
      ${kv("فاصله حد ضرر", `<b class="num">${digits(((Math.abs(e - s) / e) * 100).toFixed(2))}%</b>`)}
      ${q * e > bal ? `<div class="flag" style="margin-top:8px">${icon("warn", "sm")}<span>ارزش معامله از سرمایه بیشتر است؛ حد ضرر نزدیک است یا ریسک زیاد.</span></div>` : ""}
      ${f.asset === "IR_SEKEE" && qty < 1 ? `<div class="flag" style="margin-top:8px">${icon("warn", "sm")}<span>با این ریسک حتی یک سکه کامل هم ممکن نیست؛ نیم/ربع سکه یا طلای گرمی را در نظر بگیرید.</span></div>` : ""}`;
  };
  const calcPS = () => {
    const f = Object.fromEntries(new FormData(ps));
    const bal = +f.balance, riskPct = +f.risk, entry = +f.entry, sl = +f.sl, tp = f.tp ? +f.tp : null;
    save({ balance: f.balance, risk: f.risk, instr: f.instr });
    const out = $("#psOut");
    if (!bal || !riskPct || !entry || !sl || entry === sl) { out.innerHTML = `<span class="muted small">ورود و حد ضرر را وارد کنید.</span>`; return; }
    const riskUsd = (bal * riskPct) / 100, dist = Math.abs(entry - sl);
    const tomanLine = usd ? kv("ریسک به تومان", `<b class="num">${fmtToman(riskUsd * usd)}</b> ${unitT}`) : "";
    const rrTxt = tp ? kv("ریسک به ریوارد", `<b class="num">${digits("1:" + (Math.abs(tp - entry) / dist).toFixed(2))}</b>`) + kv("سود بالقوه", `<b class="num up">$${fmt((Math.abs(tp - entry) / dist) * riskUsd, 2)}</b>`) : "";
    if (f.instr === "CRYPTO") {
      const qty = riskUsd / dist, notional = qty * entry;
      out.innerHTML = `<div class="muted xs">مقدار</div><div class="big num">${fmt(qty, qty < 1 ? 6 : 4)}</div>
        ${kv("ارزش پوزیشن", `<b class="num">$${fmt(notional, 2)}</b>`)}${kv("اهرم لازم", `<b class="num">${digits((notional / bal).toFixed(2))}x</b>`)}
        ${kv("مبلغ ریسک", `<b class="num down">$${fmt(riskUsd, 2)}</b>`)}${tomanLine}${kv("فاصله حد ضرر", `<b class="num">${digits(((dist / entry) * 100).toFixed(2))}%</b>`)}${rrTxt}`;
    } else {
      const i = INSTR[f.instr], pips = dist / i.pip, pv = pipValuePerLot(f.instr, entry);
      const lots = riskUsd / (pips * pv);
      out.innerHTML = `<div class="muted xs">حجم (لات استاندارد)</div><div class="big num">${fmt(lots, 2)} <span class="unit">lot</span></div>
        ${kv("واحد", `<b class="num">${fmt(lots * (i.type === "gold" ? 100 : 100000), 0)} ${i.type === "gold" ? "oz" : ""}</b>`)}
        ${kv("مینی / میکرو لات", `<b class="num">${fmt(lots * 10, 1)} / ${fmt(lots * 100, 0)}</b>`)}${kv("فاصله حد ضرر", `<b class="num">${fmt(pips, 1)} pip</b>`)}
        ${kv("ارزش هر پیپ (۱ لات)", `<b class="num">$${fmt(pv, 2)}</b>`)}${kv("مبلغ ریسک", `<b class="num down">$${fmt(riskUsd, 2)}</b>`)}${tomanLine}${rrTxt}`;
    }
  };
  ir.oninput = calcIR; ps.oninput = calcPS; ir.onsubmit = ps.onsubmit = (e) => e.preventDefault();
  calcIR(); calcPS();
}
function toolLimit(el) {
  const s = lossLimitState();
  const pctOf = (v, lim) => (lim ? Math.min(100, Math.max(0, (-v / Math.abs(lim)) * 100)) : 0);
  const u = s.cfg.unit === "R" ? "R" : "$";
  el.innerHTML = `
  ${sec("ردیاب حد زیان")}
  ${lossLimitBanner()}
  <div class="grid g2">
    <div class="kpi"><div class="k">امروز</div><div class="v num ${cls(s.day)}">${digits((s.day > 0 ? "+" : "") + s.day.toFixed(2))}${u}</div><div class="pbar"><i style="right:${pctOf(s.day, s.cfg.daily)}%"></i></div><div class="s">سقف ${digits(s.cfg.daily)}${u}</div></div>
    <div class="kpi"><div class="k">این هفته (از شنبه)</div><div class="v num ${cls(s.week)}">${digits((s.week > 0 ? "+" : "") + s.week.toFixed(2))}${u}</div><div class="pbar"><i style="right:${pctOf(s.week, s.cfg.weekly)}%"></i></div><div class="s">سقف ${digits(s.cfg.weekly)}${u}</div></div>
  </div>
  <form class="card" id="llForm" style="margin-top:12px">
    <div class="grid g3">
      <div class="field"><label>واحد</label><select name="unit"><option value="R" ${s.cfg.unit === "R" ? "selected" : ""}>R</option><option value="$" ${s.cfg.unit === "$" ? "selected" : ""}>دلار</option></select></div>
      <div class="field"><label>سقف روزانه</label><input name="daily" type="number" step="any" value="${s.cfg.daily}" inputmode="decimal"></div>
      <div class="field"><label>سقف هفتگی</label><input name="weekly" type="number" step="any" value="${s.cfg.weekly}" inputmode="decimal"></div>
    </div>
    <button class="btn primary full" style="margin-top:12px">ذخیره</button>
  </form>
  <div class="muted xs" style="margin-top:8px">محاسبه از معاملات بسته‌شده شما در «کارنامه ← معاملات من» (برای واحد دلار، «مبلغ ریسک» هر معامله لازم است). با رسیدن به ۷۵٪ سقف هشدار و با پر شدن آن هشدار قرمز در خانه نمایش داده می‌شود.</div>`;
  $("#llForm").onsubmit = (e) => { e.preventDefault(); const f = Object.fromEntries(new FormData(e.target)); store.set(LL_KEY, { unit: f.unit, daily: +f.daily || 0, weekly: +f.weekly || 0 }); toast("ذخیره شد"); render(); };
}
function toolRR(el) {
  el.innerHTML = `${sec("ماشین‌حساب ریسک به ریوارد")}
  <form class="card" id="rrForm">
    <div class="grid g2">
      <div class="field"><label>ورود</label><input name="entry" type="number" step="any" inputmode="decimal"></div>
      <div class="field"><label>حد ضرر</label><input name="sl" type="number" step="any" inputmode="decimal"></div>
      <div class="field"><label>TP1</label><input name="tp1" type="number" step="any" inputmode="decimal"></div>
      <div class="field"><label>TP2 (اختیاری)</label><input name="tp2" type="number" step="any" inputmode="decimal"></div>
    </div>
    <div class="result" id="rrOut"><span class="muted small">مقادیر را وارد کنید.</span></div>
  </form>`;
  const rr = $("#rrForm");
  rr.oninput = () => {
    const f = Object.fromEntries(new FormData(rr));
    const e = +f.entry, s = +f.sl, t1 = +f.tp1, t2 = f.tp2 ? +f.tp2 : null, out = $("#rrOut");
    if (!e || !s || !t1 || e === s) { out.innerHTML = `<span class="muted small">مقادیر را وارد کنید.</span>`; return; }
    const risk = Math.abs(e - s), r1 = Math.abs(t1 - e) / risk, r2 = t2 ? Math.abs(t2 - e) / risk : null;
    const valid = (t1 - e) * (e - s) > 0;
    const managed = r2 ? 0.5 * r1 + 0.5 * r2 : r1;
    out.innerHTML = `${valid ? "" : `<div class="flag">${icon("warn", "sm")}<span>جهت TP و SL با هم سازگار نیست.</span></div>`}
      ${kv("R:R تا TP1", `<b class="num">${digits("1:" + r1.toFixed(2))}</b>`)}
      ${r2 ? kv("R:R تا TP2", `<b class="num">${digits("1:" + r2.toFixed(2))}</b>`) + kv("نیمی در TP1، بقیه در TP2", `<b>${fmtR(managed)}</b>`) : ""}
      ${kv("نرخ برد لازم برای سربه‌سر", `<b class="num">${digits((100 / (1 + managed)).toFixed(1))}%</b>`)}`;
  };
  rr.onsubmit = (e) => e.preventDefault();
}
function toolTelegram(el) {
  el.innerHTML = `${sec("هشدار تلگرام", { sub: "اختیاری · رایگان" })}
  <div class="card">
    <div class="muted small" style="margin-bottom:8px">پس از راه‌اندازی، این پیام‌ها به تلگرام شما ارسال می‌شود:</div>
    <ul class="reasons"><li>ورود قیمت به ناحیه ورود یک ستاپ و فعال شدن لیمیت</li><li>رسیدن به TP1 / TP2 / حد ضرر / سربه‌سر</li><li>باطل شدن (TP1 قبل از ورود) یا انقضای ستاپ</li><li>خلاصه کوتاه پس از گزارش‌های ۰۸:۰۰ و ۱۶:۰۰ تهران</li></ul>
    <div class="muted xs" style="margin-top:8px">پیگیری هر ۳۰ دقیقه روی GitHub Actions انجام می‌شود (اجرای زمان‌بندی‌شده گیت‌هاب گاهی چند دقیقه تأخیر دارد). هر رویداد فقط یک بار ارسال می‌شود. تا وقتی دو Secret زیر تنظیم نشده‌اند، هیچ پیامی ارسال نمی‌شود.</div>
  </div>
  ${sec("راه‌اندازی در ۵ دقیقه")}
  <div class="card"><ol class="steps">
    <li>در تلگرام <b class="en">@BotFather</b> را باز کنید، دستور <code>/newbot</code> را بفرستید، یک نام و یک نام کاربری (باید به <code>bot</code> ختم شود) بدهید. توکنی شبیه <code>123456:ABC-xyz</code> می‌گیرید.</li>
    <li>ربات جدیدتان را باز کنید و دکمه <b>Start</b> را بزنید (یا یک پیام بفرستید).</li>
    <li>برای پیدا کردن Chat ID، به <b class="en">@userinfobot</b> پیام دهید؛ عدد <b>Id</b> را کپی کنید. (یا آدرس <code>https://api.telegram.org/bot&lt;TOKEN&gt;/getUpdates</code> را باز کنید و مقدار <code>chat.id</code> را بردارید.)</li>
    <li>در گیت‌هاب ریپو <code>amirjudaki531-blip/trade-radar</code> بروید: <b>Settings ← Secrets and variables ← Actions ← New repository secret</b>.</li>
    <li>دو Secret بسازید: <code>TELEGRAM_BOT_TOKEN</code> با مقدار توکن، و <code>TELEGRAM_CHAT_ID</code> با مقدار Chat ID.</li>
    <li>برای آزمایش: <b>Actions ← Analyze ← Run workflow</b>. چند دقیقه بعد خلاصه گزارش در تلگرام می‌رسد.</li>
  </ol></div>
  <div class="note" style="margin-top:12px">${icon("shield", "sm")}<span>توکن را هرگز در کد یا جای عمومی قرار ندهید؛ فقط در Secrets گیت‌هاب. برای قطع هشدارها کافی است یکی از دو Secret را حذف کنید.</span></div>`;
}

// ------------------------------------------------------------------ events
document.addEventListener("click", (e) => {
  const t = e.target.closest("[data-tab],[data-go],[data-open-chart],[data-mtf],[data-calc],.seg button,#calImp,#mtfBtn,#ovChips button");
  if (!t) return;
  if (t.dataset.tab) { if (t.dataset.tool) UI.toolsTab = t.dataset.tool; else if (t.dataset.tab === "tools") UI.toolsTab = "size"; return go(t.dataset.tab); }
  if (t.dataset.go) { e.preventDefault(); return go(t.dataset.go); }
  if (t.dataset.calc) { UI.calcPrefill = JSON.parse(t.dataset.calc); UI.toolsTab = "size"; return go("tools"); }
  if (t.dataset.mtf) return openChart(t.dataset.mtf, t.dataset.setup, true);
  if (t.dataset.openChart) { if (e.target.closest("details, summary")) return; return openChart(t.dataset.openChart, t.dataset.setup); }
  if (t.id === "mtfBtn") { UI.chart.mtf = !UI.chart.mtf; return render(); }
  if (t.id === "calImp") { UI.calImportant = !UI.calImportant; return render(); }
  const p = t.parentElement.id;
  const k = t.dataset.k;
  if (p === "setupSeg") UI.setupFilter = k;
  else if (p === "wlSeg") UI.wlFilter = k;
  else if (p === "calSeg") UI.calFilter = k;
  else if (p === "tfSeg") { UI.chart.tf = k; UI.chart.mtf = false; }
  else if (p === "ovChips") UI.chart.show[k] = !UI.chart.show[k];
  else if (p === "jSeg") UI.jTab = k;
  else if (p === "rvWin") UI.rvWindow = k;
  else if (p === "rvDim") UI.rvDim = k;
  else if (p === "irSeg") UI.irTab = k;
  else if (p === "btSeg") UI.btDim = k;
  else if (p === "btPer") UI.btPeriod = k;
  else if (p === "toolSeg") UI.toolsTab = k;
  else return;
  render();
});
document.addEventListener("change", (e) => {
  if (e.target.id === "chartSym") { UI.chart.symbol = e.target.value; UI.chart.setupId = null; render(); }
  if (e.target.id === "chartSetup") { UI.chart.setupId = e.target.value || null; render(); }
});
function paintIcons(root = document) { $$("[data-icon]", root).forEach((n) => { n.innerHTML = icon(n.dataset.icon); }); }
function paintTheme() { $("#themeBtn").innerHTML = icon(S.theme === "light" ? "moon" : "sun"); $("#setLight").checked = S.theme === "light"; }
$("#refreshBtn").innerHTML = icon("refresh");
$("#settingsBtn").innerHTML = icon("gear");
$("#ptr").innerHTML = icon("refresh");
paintIcons(); paintTheme();
$("#sheetBackdrop").onclick = closeSheets;
$("#settingsBtn").onclick = () => openSheet("#settingsSheet");
$("#closeSettings").onclick = closeSheets;
$("#showGuide").onclick = () => { store.set("tr.onboarded", false); closeSheets(); go("dashboard"); };
$("#setFaDigits").checked = S.faDigits;
$("#setLive").checked = S.live;
const toggleTheme = (light) => { applyTheme(light ? "light" : "dark"); paintTheme(); render(); };
$("#themeBtn").onclick = () => toggleTheme(S.theme !== "light");
$("#setLight").onchange = (e) => toggleTheme(e.target.checked);
$("#setFaDigits").onchange = (e) => { S.faDigits = e.target.checked; localStorage.setItem("tr.faDigits", S.faDigits ? "1" : "0"); loadAll().then(render); };
$("#setLive").onchange = (e) => { S.live = e.target.checked; localStorage.setItem("tr.live", S.live ? "1" : "0"); if (S.live) refreshLive(); render(); };
async function doRefresh() {
  const b = $("#refreshBtn"); b.classList.add("spin");
  await loadAll(); await refreshLive(); render(); b.classList.remove("spin"); toast("به‌روز شد");
}
$("#refreshBtn").onclick = doRefresh;
// pull-to-refresh
(() => {
  const ptr = $("#ptr"); let y0 = null, dy = 0, busy = false;
  window.addEventListener("touchstart", (e) => { if (window.scrollY <= 0 && !busy && !e.target.closest(".chart-box,.sheet")) { y0 = e.touches[0].clientY; dy = 0; } }, { passive: true });
  window.addEventListener("touchmove", (e) => {
    if (y0 === null) return;
    dy = e.touches[0].clientY - y0;
    if (dy > 10) { ptr.classList.add("show"); ptr.style.transform = `translate(-50%, ${Math.min(dy, 110) - 50}px) rotate(${dy * 2}deg)`; }
  }, { passive: true });
  window.addEventListener("touchend", async () => {
    if (y0 === null) return;
    y0 = null;
    if (dy > 80) { busy = true; ptr.classList.add("busy"); ptr.style.transform = "translate(-50%, 24px)"; await doRefresh(); busy = false; ptr.classList.remove("busy"); }
    ptr.classList.remove("show"); ptr.style.transform = "translate(-50%,-60px)";
  });
})();
window.addEventListener("online", () => $("#offlineBanner").classList.add("hidden"));
window.addEventListener("offline", () => $("#offlineBanner").classList.remove("hidden"));
window.addEventListener("hashchange", () => { const h = location.hash.slice(1); if (h && h !== UI.tab && VALID.includes(h)) go(h, false); });
document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshLive(); });

setInterval(() => { if (UI.tab === "dashboard") tickClock(); }, 1000);
setInterval(() => { if (UI.tab === "calendar") render(); }, 60000);
setInterval(refreshLive, 30000);

(async function init() {
  applyTheme(S.theme); paintTheme();
  const h = location.hash.slice(1);
  render();
  await loadAll();
  go(VALID.includes(h) ? h : "dashboard", false);
  refreshLive();
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
})();
