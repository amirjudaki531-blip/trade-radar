// Shared helpers: formatting, time zones, storage.
export const S = {
  faDigits: localStorage.getItem("tr.faDigits") === "1",
  live: localStorage.getItem("tr.live") !== "0",
};
const FA = "۰۱۲۳۴۵۶۷۸۹";
export const toFa = (s) => String(s).replace(/\d/g, (d) => FA[d]);
export const digits = (s) => (S.faDigits ? toFa(s) : String(s));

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

export function scoreRing(score, size = 58) {
  const r = size / 2 - 5, c = 2 * Math.PI * r, v = Math.max(0, Math.min(100, score));
  const col = v >= 80 ? "var(--green)" : v >= 70 ? "var(--blue)" : v >= 60 ? "var(--amber)" : "var(--red)";
  return `<div class="ring" style="width:${size}px;height:${size}px;flex-basis:${size}px">
  <svg width="${size}" height="${size}"><circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="var(--line)" stroke-width="5"/>
  <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${col}" stroke-width="5" stroke-linecap="round"
   stroke-dasharray="${(c * v) / 100} ${c}"/></svg><b>${digits(Math.round(v))}</b></div>`;
}

export const BIAS_FA = { bull: "صعودی", bear: "نزولی", range: "رنج" };
export const STATUS_FA = {
  pending: ["در انتظار ورود", "blue"], active: ["فعال", "amber"], tp1: ["TP1 ✓ (ریسک‌فری)", "good"],
  win: ["TP2 ✓ برد", "good"], loss: ["حد ضرر", "bad"], be: ["سربه‌سر پس از TP1", "good"],
  closed_time: ["بسته (زمان)", "neutral"], expired: ["منقضی", "neutral"], missed: ["از دست رفت", "neutral"],
  no_data: ["بدون داده", "neutral"],
};
export const ZONE_FA = { ob: "اوردربلاک", fvg: "FVG", sd: "عرضه/تقاضا", sr: "حمایت/مقاومت", sweep: "جمع‌آوری نقدینگی", bos: "پولبک BOS" };
export const STYLE_FA = { intraday: "روزانه", swing: "سوئینگ" };
export const symLabel = (s) => (s.endsWith("USDT") ? s.replace("USDT", "/USDT") : s.length === 6 ? s.slice(0, 3) + "/" + s.slice(3) : s);
