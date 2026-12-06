// Shared helpers: formatting, time zones, storage.
export const S = {
  faDigits: localStorage.getItem("tr.faDigits") !== "0",   // v2: Persian digits by default
  live: localStorage.getItem("tr.live") !== "0",
  theme: localStorage.getItem("tr.theme") || "dark",
};
const FA = "۰۱۲۳۴۵۶۷۸۹";
// Persian digits plus Persian thousands (٬) and decimal (٫) separators between digits
export const toFa = (s) => String(s).replace(/(\d),(?=\d)/g, "$1٬").replace(/(\d)\.(?=\d)/g, "$1٫").replace(/\d/g, (d) => FA[d]);
export const digits = (s) => (S.faDigits ? toFa(s) : String(s));
export function applyTheme(t = S.theme) {
  S.theme = t; document.documentElement.dataset.theme = t; localStorage.setItem("tr.theme", t);
  const m = document.querySelector('meta[name="theme-color"]'); if (m) m.content = t === "light" ? "#f3f5f9" : "#0a0d14";
}
// compact toman → [number, unit] e.g. ["۲۶٫۱۵", "میلیون"]
export function tomanParts(v, unit = null) {
  const a = Math.abs(v);
  const u = unit || (a >= 1e9 ? "میلیارد" : a >= 1e6 ? "میلیون" : a >= 1e4 ? "هزار" : "");
  const div = { "میلیارد": 1e9, "میلیون": 1e6, "هزار": 1e3, "": 1 }[u];
  const x = v / div;
  const dec = u === "" ? 0 : Math.abs(x) >= 100 ? 1 : 2;
  return [digits(x.toFixed(dec).replace(/\.0+$/, "").replace(/(\.\d*?)0+$/, "$1")), u];
}
export function tomanRange(lo, hi) {
  const [, u] = tomanParts(Math.max(Math.abs(lo), Math.abs(hi)));
  return `<span class="num">${tomanParts(lo, u)[0]}–${tomanParts(hi, u)[0]}</span> ${u}`;
}
// Toman: full (۲۶٬۱۴۹٬۹۰۰) or compact (۲۶٫۱ میلیون)
export function fmtToman(v, compact = false) {
  if (v === null || v === undefined || Number.isNaN(v)) return "—";
  if (compact) {
    const [n, u] = tomanParts(v);
    return u ? `<span class="num">${n}</span> ${u}` : `<span class="num">${n}</span>`;
  }
  return digits(Math.round(v).toLocaleString("en-US"));
}

export function fmt(n, dec = 2, opts = {}) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  const s = Number(n).toLocaleString("en-US", { minimumFractionDigits: opts.min ?? dec, maximumFractionDigits: dec });
  return digits(s);
}
export const fmtPct = (n, dec = 2) => (n === null || n === undefined ? "—" : `<span class="num">${digits((n > 0 ? "+" : "") + Number(n).toFixed(dec) + "%")}</span>`);
export const fmtR = (n) => (n === null || n === undefined ? "—" : `<span class="num">${digits((n > 0 ? "+" : "") + Number(n).toFixed(2) + "R")}</span>`);
// wrap signed numbers / percents inside Persian text so bidi keeps "-10.2%" intact
export const isoNums = (html) => html.replace(/([+\-−]?\d[\d,.]*\s?[%R]?)/g, '<span class="num">$1</span>');
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&apos;" }[c]));
export const cls = (n) => (n > 0 ? "up" : n < 0 ? "down" : "");

export const TEH = "Asia/Tehran";
const fmtCache = {};
function dtf(tz, opts) {
  const k = tz + JSON.stringify(opts);
  return (fmtCache[k] ||= new Intl.DateTimeFormat("en-GB", { timeZone: tz, hourCycle: "h23", ...opts }));
}
export function parts(date, tz) {
  const o = {};
  for (const p of dtf(tz, { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", weekday: "short" }).formatToParts(date)) o[p.type] = p.value;
  return { y: +o.year, mo: +o.month, d: +o.day, h: +o.hour % 24, mi: +o.minute, s: +o.second, wd: o.weekday };
}
export function tzOffsetMin(date, tz) {
  const p = parts(date, tz);
  const asUTC = Date.UTC(p.y, p.mo - 1, p.d, p.h, p.mi, p.s);
  return Math.round((asUTC - date.getTime()) / 60000);
}
// local wall time in tz -> Date
export function zoned(y, mo, d, h, mi, tz) {
  const guess = new Date(Date.UTC(y, mo - 1, d, h, mi));
  const off = tzOffsetMin(guess, tz);
  const t = new Date(guess.getTime() - off * 60000);
  const off2 = tzOffsetMin(t, tz);
  return off2 === off ? t : new Date(guess.getTime() - off2 * 60000);
}
export const tehTime = (ts, withSec = false) =>
  digits(dtf(TEH, { hour: "2-digit", minute: "2-digit", ...(withSec ? { second: "2-digit" } : {}) }).format(new Date(ts * 1000)));
export function tehDateTime(ts) {
  const d = new Date(ts * 1000);
  const date = new Intl.DateTimeFormat("fa-IR-u-ca-persian-nu-latn", { timeZone: TEH, month: "long", day: "numeric", weekday: "long" }).format(d);
  return digits(date) + " · " + tehTime(ts);
}
export function persianToday() {
  return digits(new Intl.DateTimeFormat("fa-IR-u-ca-persian-nu-latn", { timeZone: TEH, year: "numeric", month: "long", day: "numeric", weekday: "long" }).format(new Date()));
}
export const tehDayKey = (ts) => {
  const p = parts(new Date(ts * 1000), TEH);
  return `${p.y}-${String(p.mo).padStart(2, "0")}-${String(p.d).padStart(2, "0")}`;
};
export function dayLabel(ts) {
  return digits(new Intl.DateTimeFormat("fa-IR-u-ca-persian-nu-latn", { timeZone: TEH, weekday: "long", day: "numeric", month: "long" }).format(new Date(ts * 1000)));
}
export function countdown(sec) {
  if (sec <= 0) return "اکنون";
  const d = Math.floor(sec / 86400), h = Math.floor((sec % 86400) / 3600), m = Math.floor((sec % 3600) / 60);
  if (d > 0) return digits(`${d} روز و ${h} ساعت`);
  if (h > 0) return digits(`${h} ساعت و ${m} دقیقه`);
  return digits(`${m} دقیقه`);
}
export function ago(ts) {
  const s = Math.floor(Date.now() / 1000) - ts;
  if (s < 90) return "لحظاتی پیش";
  if (s < 3600) return digits(Math.floor(s / 60)) + " دقیقه پیش";
  if (s < 86400) return digits(Math.floor(s / 3600)) + " ساعت پیش";
  return digits(Math.floor(s / 86400)) + " روز پیش";
}

// Market sessions (DST-aware via Intl). Tehran has no DST.
export const SESSIONS = [
  { key: "asia", name: "آسیا (توکیو)", tz: "Asia/Tokyo", open: 9, close: 18 },
  { key: "london", name: "لندن", tz: "Europe/London", open: 8, close: 17 },
  { key: "ny", name: "نیویورک", tz: "America/New_York", open: 8, close: 17 },
];
export function sessionState(sess, now = new Date()) {
  const p = parts(now, sess.tz);
  const wdIdx = { Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6, Sun: 0 }[p.wd];
  const weekday = wdIdx >= 1 && wdIdx <= 5;
  const mins = p.h * 60 + p.mi;
  const open = weekday && mins >= sess.open * 60 && mins < sess.close * 60;
  // next open
  let next = null;
  for (let i = 0; i < 8 && !next; i++) {
    const base = new Date(Date.UTC(p.y, p.mo - 1, p.d + i));
    const wd = base.getUTCDay();
    if (wd === 0 || wd === 6) continue;
    const t = zoned(base.getUTCFullYear(), base.getUTCMonth() + 1, base.getUTCDate(), sess.open, 0, sess.tz);
    if (t > now) next = t;
  }
  const todayOpen = zoned(p.y, p.mo, p.d, sess.open, 0, sess.tz);
  const todayClose = zoned(p.y, p.mo, p.d, sess.close, 0, sess.tz);
  return { open, next, closeAt: open ? todayClose : null, openTeh: tehTime(todayOpen / 1000), closeTeh: tehTime(todayClose / 1000) };
}

export const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch { return d; } },
  set(k, v) { localStorage.setItem(k, JSON.stringify(v)); },
};

export function toast(msg) {
  const t = document.getElementById("toast");
  t.textContent = msg; t.classList.remove("hidden");
  clearTimeout(t._h); t._h = setTimeout(() => t.classList.add("hidden"), 2400);
}

export function scoreRing(score, size = 44) {
  const v = Math.round(Math.max(0, Math.min(100, score)));
  return `<span class="score ${v >= 80 ? "hi" : ""} ${size < 44 ? "sm" : ""}" title="امتیاز">${digits(v)}</span>`;
}

export const BIAS_FA = { bull: "صعودی", bear: "نزولی", range: "رنج" };
export const STATUS_FA = {
  pending: ["در انتظار ورود", "blue"], active: ["فعال", "amber"], tp1: ["TP1 ✓ (ریسک‌فری)", "good"],
  win: ["TP2 ✓ برد", "good"], loss: ["حد ضرر", "bad"], be: ["سربه‌سر پس از TP1", "good"],
  closed_time: ["بسته (زمان)", "neutral"], expired: ["منقضی", "neutral"], missed: ["باطل (TP1 قبل از ورود)", "neutral"],
  invalid: ["باطل (حد ضرر قبل از تأیید)", "neutral"],
  no_data: ["بدون داده", "neutral"],
};
export const ZONE_FA = { ob: "اوردربلاک", fvg: "FVG", sd: "عرضه/تقاضا", sr: "حمایت/مقاومت", sweep: "جمع‌آوری نقدینگی", bos: "پولبک BOS", trend: "روند + پولبک" };
export const STYLE_FA = { trend: "روند + پولبک H4 (سایه)", intraday: "روزانه", swing: "سوئینگ", scalp: "اسکالپ", daily: "سوئینگ روزانه" };
export const IR_FA = { IR_GERAM18: "طلای ۱۸", IR_SEKEE: "سکه امامی", IR_MESGHAL: "مثقال", IR_USD: "دلار آزاد" };
export const isIran = (s) => String(s).startsWith("IR_");
export const symLabel = (s) => (isIran(s) ? IR_FA[s] || s : s.endsWith("USDT") ? s.replace("USDT", "/USDT") : s.length === 6 ? s.slice(0, 3) + "/" + s.slice(3) : s);
export const kindOf = (s) => (isIran(s) ? "iran" : s.endsWith("USDT") ? "crypto" : "forex");

// Line icons (stroke = currentColor)
const P = {
  home: '<path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
  target: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.2"/>',
  coin: '<ellipse cx="12" cy="7" rx="7" ry="3"/><path d="M5 7v5c0 1.7 3.1 3 7 3s7-1.3 7-3V7"/><path d="M5 12v5c0 1.7 3.1 3 7 3s7-1.3 7-3v-5"/>',
  chart: '<path d="M4 20V4"/><path d="M4 20h16"/><path d="M8 16v-5M12 16V8M16 16v-3M20 16V6"/>',
  list: '<path d="M8 6h13M8 12h13M8 18h13"/><circle cx="4" cy="6" r="1"/><circle cx="4" cy="12" r="1"/><circle cx="4" cy="18" r="1"/>',
  more: '<circle cx="5" cy="12" r="1.5"/><circle cx="12" cy="12" r="1.5"/><circle cx="19" cy="12" r="1.5"/>',
  cal: '<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M3 10h18M8 3v4M16 3v4"/>',
  book: '<path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z"/><path d="M4 19V5"/><path d="M8 7h7"/>',
  compass: '<circle cx="12" cy="12" r="9"/><path d="m15.5 8.5-2 5-5 2 2-5z"/>',
  flask: '<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 1.7 3h10.6a2 2 0 0 0 1.7-3l-5-9V3"/><path d="M7.5 15h9"/>',
  calc: '<rect x="5" y="3" width="14" height="18" rx="3"/><path d="M8 7h8M8 12h.01M12 12h.01M16 12h.01M8 16h.01M12 16h.01M16 16h.01"/>',
  bell: '<path d="M6 16V11a6 6 0 1 1 12 0v5l2 2H4z"/><path d="M10 21h4"/>',
  refresh: '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  warn: '<path d="M12 3 2 20h20z"/><path d="M12 10v4M12 17h.01"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',
  lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
  star: '<path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1 6.2L12 17.3 6.5 20.2l1-6.2L3 9.6l6.2-.9z"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  layers: '<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/>',
  shield: '<path d="M12 3 4 6v6c0 5 3.5 8 8 9 4.5-1 8-4 8-9V6z"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.7M12 17h.01"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  arrow: '<path d="M15 6l-6 6 6 6"/>',
  send: '<path d="M21 3 3 10l7 3 3 7z"/><path d="m10 13 4-4"/>',
};
export const icon = (n, cls = "") => `<svg class="i ${cls}" viewBox="0 0 24 24" aria-hidden="true">${P[n] || ""}</svg>`;
