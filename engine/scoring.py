"""Fundamental filter (25 pts) and final score assembly."""
from __future__ import annotations

from .config import FOREX, FUNDING_CROWDED, FNG_EXTREME_GREED, FNG_EXTREME_FEAR

NEWS_WINDOW = 2 * 3600


def affected_currencies(symbol: str, kind: str) -> list[str]:
    if kind == "forex":
        return FOREX[symbol]["ccy"]
    return ["USD"]


def fundamental(setup: dict, ctx: dict, now_ts: int, expires_ts: int) -> tuple[float, dict, list[str], list[str]]:
    """Returns (points 0-25, breakdown, warnings, notes)."""
    sym, kind, d = setup["symbol"], setup["kind"], setup["direction"]
    sgn = 1 if d == "long" else -1
    pts = 25.0
    br = {"news": 0.0, "dxy": 0.0, "funding": 0.0, "positioning": 0.0, "sentiment": 0.0}
    warn, notes = [], []

    # --- news
    cal = ctx.get("calendar")
    if cal is None:
        notes.append("تقویم اقتصادی در دسترس نبود؛ ریسک خبر بررسی نشد")
    else:
        ccys = affected_currencies(sym, kind)
        hi_pen = 6 if kind == "crypto" else 10
        worst = 0.0
        for e in cal:
            if e.get("country") not in ccys or e.get("impact") not in ("High", "Medium"):
                continue
            dt = e["ts"] - now_ts
            near = abs(dt) <= NEWS_WINDOW
            if e["impact"] == "High" and near:
                worst = min(worst, -hi_pen)
                warn.append(f"خبر پراهمیت {e['country']} «{e['title']}» ساعت {e['time_tehran'][11:]} تهران (±۲ ساعت)")
            elif e["impact"] == "High" and now_ts < e["ts"] <= expires_ts:
                worst = min(worst, -3)
                warn.append(f"خبر پراهمیت {e['country']} «{e['title']}» در {e['time_tehran']} (در طول اعتبار ستاپ)")
            elif e["impact"] == "Medium" and near and kind == "forex":
                worst = min(worst, -3)
                warn.append(f"خبر متوسط {e['country']} «{e['title']}» نزدیک است")
        br["news"] = worst

    # --- DXY
    dxy = ctx.get("dxy_total")
    if dxy is None:
        notes.append("داده شاخص دلار (DXY) در دسترس نبود")
    else:
        if kind == "forex":
            usd_base = FOREX[sym]["usd_side"] == "base"
            # long a USD-quote pair = short USD
            usd_dir = sgn if usd_base else -sgn
            if usd_dir * dxy <= -1:
                br["dxy"] = -6.0 if abs(dxy) >= 2 else -4.0
                warn.append("روند DXY خلاف جهت ستاپ است")
        else:
            if (sgn > 0 and dxy >= 2) or (sgn < 0 and dxy <= -2):
                br["dxy"] = -3.0
                warn.append("دلار (DXY) قوی خلاف جهت ستاپ کریپتو")

    # --- funding / OI (crypto)
    if kind == "crypto":
        der = (ctx.get("derivs") or {}).get(sym) or {}
        f = der.get("funding")
        if f is None:
            notes.append("نرخ فاندینگ در دسترس نبود")
        else:
            # v4: no score penalty — in the 2-year Binance funding history the crowded side of our setups
            # did better, not worse (rank-IC +0.10 in-sample / +0.12 out-of-sample); kept as information only.
            if sgn > 0 and f >= FUNDING_CROWDED:
                notes.append(f"فاندینگ مثبت بالا ({f*100:.3f}%) — سمت خرید شلوغ است (در قوانین v4 فقط اطلاع؛ کسر امتیاز ندارد)")
            elif sgn < 0 and f <= -FUNDING_CROWDED:
                notes.append(f"فاندینگ منفی شدید ({f*100:.3f}%) — سمت فروش شلوغ است (در قوانین v4 فقط اطلاع؛ کسر امتیاز ندارد)")
        sq = der.get("squeeze")
        if sq == "longsqueeze" and sgn > 0:
            br["positioning"] = -4.0
            warn.append(f"ریسک لانگ‌اسکوئیز: نسبت لانگ/شورت {der.get('ls_ratio')} و افزایش OI — سمت خرید شلوغ است")
        elif sq == "shortsqueeze" and sgn < 0:
            br["positioning"] = -4.0
            warn.append("ریسک شورت‌اسکوئیز: شورت‌های شلوغ با افزایش OI")
        fng = ctx.get("fng")
        if fng is None:
            notes.append("شاخص ترس و طمع در دسترس نبود")
        else:
            v = fng["value"]
            if sgn > 0 and v >= FNG_EXTREME_GREED:
                br["sentiment"] = -5.0
                warn.append(f"طمع شدید بازار ({v}) — ریسک اصلاح")
            elif sgn < 0 and v <= FNG_EXTREME_FEAR:
                br["sentiment"] = -5.0
                warn.append(f"ترس شدید بازار ({v}) — ریسک برگشت ناگهانی (short squeeze)")

    pts = max(0.0, min(25.0, pts + sum(br.values())))
    return round(pts, 1), br, warn, notes


def news_lockouts(setup: dict, calendar: list | None, now_ts: int, expires_ts: int, lock_min: int = 30) -> dict:
    """v2: forex/gold setups are locked from 30 min before to 30 min after each high-impact event of an
    affected currency that falls inside the setup's life. Returns {locked_now, windows:[...]}."""
    if setup["kind"] != "forex" or not calendar:
        return {"locked_now": False, "windows": []}
    ccys = affected_currencies(setup["symbol"], setup["kind"])
    lock = lock_min * 60
    wins = []
    for e in calendar:
        if e.get("impact") != "High" or e.get("country") not in ccys:
            continue
        a, b = e["ts"] - lock, e["ts"] + lock
        if b < now_ts or a > expires_ts:
            continue
        wins.append({"from_ts": a, "to_ts": b, "event_ts": e["ts"], "title": e.get("title"),
                     "country": e.get("country")})
    return {"locked_now": any(w["from_ts"] <= now_ts <= w["to_ts"] for w in wins), "windows": wins}


def in_lockout(setup: dict, ts: int) -> dict | None:
    for w in (setup.get("news_lock") or {}).get("windows", []):
        if w["from_ts"] <= ts <= w["to_ts"]:
            return w
    return None
