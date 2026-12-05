"""v2: optional Telegram alerts (off until TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID secrets exist).

Events: price entered a setup's entry zone, filled, TP1/TP2/stop/breakeven, invalidated before entry
(missed), expired, closed on time; plus a short summary after each scheduled analysis.
Deduplicated with data/alerts_state.json so the same event is never sent twice."""
from __future__ import annotations

import html
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

log = logging.getLogger("alerts")
ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "data" / "alerts_state.json"
TEH = ZoneInfo("Asia/Tehran")
APP_URL = "https://amirjudaki531-blip.github.io/trade-radar/"
FOOTER = "\n<i>توصیه مالی نیست · فقط تحلیل</i>"

EVENT_FA = {
    "zone": ("📍", "قیمت وارد ناحیه ورود شد"),
    "active": ("🟢", "سفارش لیمیت فعال شد (ورود)"),
    "tp1": ("🎯", "TP1 خورد — حد ضرر به نقطه ورود"),
    "win": ("🏆", "TP2 خورد — برد کامل"),
    "loss": ("🛑", "حد ضرر خورد"),
    "be": ("⚖️", "سربه‌سر پس از TP1"),
    "missed": ("⏭", "باطل شد: قیمت قبل از ورود به TP1 رسید"),
    "invalid": ("✖️", "باطل شد: حد ضرر قبل از تأیید ورود خورد"),
    "expired": ("⌛", "منقضی شد (بدون ورود)"),
    "closed_time": ("⏱", "بسته شد (پایان زمان نگه‌داری)"),
}
STYLE_FA = {"intraday": "روزانه", "swing": "سوئینگ", "scalp": "اسکالپ M15", "daily": "سوئینگ روزانه"}


def configured() -> bool:
    return bool(os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"))


def _load() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {"sent": {}}


def _save(st: dict, now_ts: int):
    st["sent"] = {k: v for k, v in st.get("sent", {}).items() if v >= now_ts - 14 * 86400}
    STATE.write_text(json.dumps(st, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def send(text: str) -> bool:
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (tok and chat):
        return False
    try:
        r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage",
                          json={"chat_id": chat, "text": text, "parse_mode": "HTML",
                                "disable_web_page_preview": True}, timeout=15)
        if r.status_code != 200:
            log.warning("telegram HTTP %s %s", r.status_code, r.text[:200])
        return r.status_code == 200
    except Exception as e:  # noqa: BLE001
        log.warning("telegram failed %r", e)
        return False


def _p(v, dec):
    if v is None:
        return "—"
    return f"{v:,.{dec}f}"


def _sym(s: dict) -> str:
    return html.escape(s.get("name") or s["symbol"]) + f" ({s['symbol'].replace('IR_', '')})"


def format_event(ev: dict) -> str:
    s = ev["signal"]
    ico, txt = EVENT_FA.get(ev["type"], ("ℹ️", ev["type"]))
    if s.get("entry_mode") == "confirm":
        if ev["type"] == "active":
            txt = f"ورود تأیید شد (کندل M15 بیرون از ناحیه بسته شد) در {_p(s.get('fill_price'), s.get('decimals', 2))}"
        elif ev["type"] == "zone":
            txt = "قیمت ناحیه را لمس کرد — منتظر بسته شدن کندل M15 بیرون از لبه ناحیه بمانید (هنوز وارد نشوید)"
    dec = s.get("decimals", 2)
    unit = " تومان" if s.get("kind") == "iran" else ""
    lines = [f"{ico} <b>{_sym(s)}</b> — {txt}",
             f"{'خرید' if s['direction'] == 'long' else 'فروش'} · {STYLE_FA.get(s['style'], s['style'])} · امتیاز {s.get('score')}",
             f"ورود {_p(s['entry_low'], dec)} تا {_p(s['entry_high'], dec)}{unit} | SL {_p(s['sl'], dec)} | "
             f"TP1 {_p(s['tp1'], dec)} | TP2 {_p(s['tp2'], dec)}"]
    if s.get("last_price") is not None:
        lines.append(f"قیمت فعلی: {_p(s['last_price'], dec)}{unit}")
    if s.get("result_r") is not None and ev["type"] in ("win", "loss", "be", "closed_time"):
        lines.append(f"نتیجه: {s['result_r']:+.2f}R")
    lock = None
    for w in (s.get("news_lock") or {}).get("windows", []):
        now = datetime.now(timezone.utc).timestamp()
        if w["from_ts"] <= now <= w["to_ts"]:
            lock = w
    if lock and ev["type"] in ("zone", "active"):
        lines.append(f"🔒 قفل خبری فعال: {html.escape(lock.get('title') or '')} ({lock.get('country')})")
    return "\n".join(lines) + FOOTER


def process(events: list[dict], now_ts: int) -> int:
    """Send each new event once. Without secrets nothing is sent and no state is written."""
    if not events or not configured():
        return 0
    st = _load()
    sent = 0
    for ev in events:
        s = ev["signal"]
        key = f"{s.get('id')}:{ev['type']}"
        if key in st["sent"]:
            continue
        if send(format_event(ev)):
            st["sent"][key] = now_ts
            sent += 1
    _save(st, now_ts)
    return sent


def format_summary(rep: dict) -> str:
    t = datetime.fromtimestamp(rep["generated"], timezone.utc).astimezone(TEH).strftime("%H:%M")
    mood = (rep.get("mood") or {}).get("label", "—")
    lines = [f"📡 <b>رادار معامله — گزارش {t} تهران</b>", f"حال بازار: {html.escape(mood)}"]
    sets = rep.get("setups") or []
    if sets:
        lines.append(f"\n<b>{len(sets)} ستاپ معتبر</b>")
        for s in sets[:6]:
            dec = s.get("decimals", 2)
            lines.append(f"• {_sym(s)} {'خرید' if s['direction'] == 'long' else 'فروش'} "
                         f"({STYLE_FA.get(s['style'], s['style'])}) امتیاز {s['score']} · "
                         f"ورود {_p(s['entry_low'], dec)}–{_p(s['entry_high'], dec)} · R:R {s['rr']:.1f}")
    else:
        lines.append("\nستاپ معتبری در این گزارش نیست.")
    ir = rep.get("iran") or {}
    q = {x["key"]: x for x in ir.get("quotes", [])}
    if q:
        parts = []
        for k, n in (("geram18", "طلای ۱۸"), ("sekee", "سکه امامی"), ("price_dollar_rl", "دلار")):
            if k in q:
                parts.append(f"{n} {q[k]['price']:,.0f}")
        lines.append("\n🇮🇷 " + " | ".join(parts) + " تومان")
        b = next((i for i in (ir.get("valuation") or {}).get("items", []) if i["key"] == "sekee"), None)
        if b:
            lines.append(f"حباب سکه امامی: {b['pct']:+.1f}%")
    for c in rep.get("correlation") or []:
        lines.append("⚠️ " + html.escape(c["message"]))
    hi = rep.get("high_impact_upcoming") or []
    if hi:
        e = hi[0]
        lines.append(f"📅 خبر مهم بعدی: {html.escape(e.get('country') or '')} {html.escape(e.get('title') or '')} "
                     f"— {e.get('time_tehran', '')[11:]} تهران")
    lines.append(f"\n<a href=\"{APP_URL}\">باز کردن اپ</a>")
    return "\n".join(lines) + FOOTER


def send_summary(rep: dict, now_ts: int) -> bool:
    if not configured():
        return False
    st = _load()
    key = f"summary:{rep['generated'] // 3600}"
    if key in st["sent"]:
        return False
    ok = send(format_summary(rep))
    if ok:
        st["sent"][key] = now_ts
        _save(st, now_ts)
    return ok
