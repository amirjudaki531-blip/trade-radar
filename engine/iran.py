"""v2: Iranian domestic gold & currency market (source: tgju.org).

* Live quotes: call1.tgju.org/ajax.json (fallback call2/call3) -> current[key] {p, h, l, d, dp, dt, ts}
  p/h/l are rial strings with commas; dp is an UNSIGNED percent, dt ("high"/"low") gives the sign;
  ts is Tehran local time.
* Daily history: api.tgju.org/v1/market/indicator/summary-table-data/<key> (DataTables JSON). Row layout
  verified 2026-12-05 on ~3,500 rows: [open, low, high, close, change-html, pct-html, 'YYYY/MM/DD'
  (gregorian), jalali]. (col1 <= min(open, close) and col2 >= max(open, close) on all but 2 rows.)
* Everything is converted to TOMAN (rial / 10), except the world ounce (USD).
* Only daily candles exist publicly, so analysis is daily/weekly; there is no intraday history.
Numbers are never invented: missing quotes are reported as missing.
"""
from __future__ import annotations

import logging
import math
import re
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from .config import IRAN, IRAN_EXTRA, TROY_OZ_G, COIN_GOLD_G, BROWSER_UA, TEHRAN_TZ
from .net import get_json

log = logging.getLogger("iran")
TEH = ZoneInfo(TEHRAN_TZ)
HDR = {"User-Agent": BROWSER_UA, "Accept": "application/json, text/javascript, */*; q=0.01",
       "Referer": "https://www.tgju.org/", "X-Requested-With": "XMLHttpRequest"}
LIVE_URLS = ("https://call1.tgju.org/ajax.json", "https://call2.tgju.org/ajax.json",
             "https://call3.tgju.org/ajax.json")
HIST_URL = "https://api.tgju.org/v1/market/indicator/summary-table-data/{key}"
COLS = ["time", "open", "high", "low", "close", "volume"]
TOMAN_KEYS = set(k["key"] for k in IRAN.values()) | {"geram24", "sekeb", "nim", "rob", "gerami"}
STALE_OPEN_SEC = 4 * 3600   # a quote older than 4h during market hours is flagged stale


def _num(s) -> float | None:
    if s is None:
        return None
    s = re.sub(r"<[^>]+>", "", str(s)).replace(",", "").replace("%", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def _scale(key: str) -> float:
    return 0.1 if key in TOMAN_KEYS else 1.0


def tehran_ts(s: str) -> int | None:
    try:
        return int(datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=TEH).timestamp())
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------ market hours
def market_state(now_ts: int) -> dict:
    """Approximate Iranian gold/currency market hours (Tehran): Sat-Wed ~10:00-20:00, Thu ~10:00-14:00,
    Fri closed. Official holidays are not modelled."""
    t = datetime.fromtimestamp(now_ts, timezone.utc).astimezone(TEH)
    wd = t.weekday()  # Mon=0 .. Fri=4, Sat=5, Sun=6
    h = t.hour + t.minute / 60
    if wd == 4:
        return {"open": False, "label": "جمعه — بازار تعطیل است", "day": "fri"}
    close = 14 if wd == 3 else 20
    if 10 <= h < close:
        return {"open": True, "label": "بازار باز است" + (" (پنجشنبه نیمه‌وقت)" if wd == 3 else ""), "day": "open"}
    if h < 10:
        return {"open": False, "label": "قبل از بازگشایی (حدود ۱۰:۰۰)", "day": "pre"}
    return {"open": False, "label": "پس از پایان معاملات امروز", "day": "post"}


# ------------------------------------------------------------------ sources
def live_quotes() -> tuple[dict | None, str | None]:
    for url in LIVE_URLS:
        j = get_json(url, retries=2, timeout=20, headers=HDR)
        cur = (j or {}).get("current") if isinstance(j, dict) else None
        if not cur:
            continue
        out = {}
        for key in TOMAN_KEYS | {"ons"}:
            q = cur.get(key)
            if not q:
                continue
            p = _num(q.get("p"))
            if p is None:
                continue
            sc = _scale(key)
            dp = _num(q.get("dp"))
            if dp is not None and q.get("dt") == "low":
                dp = -dp
            d = _num(q.get("d"))
            out[key] = {"price": round(p * sc, 2), "high": round((_num(q.get("h")) or p) * sc, 2),
                        "low": round((_num(q.get("l")) or p) * sc, 2), "change_pct": dp,
                        "change": None if d is None else round((-d if q.get("dt") == "low" else d) * sc, 2),
                        "ts": tehran_ts(q.get("ts", "")), "ts_text": q.get("ts")}
        if out:
            return out, url.split("//")[1].split("/")[0]
    return None, None


def history(key: str) -> pd.DataFrame | None:
    j = get_json(HIST_URL.format(key=key), retries=3, timeout=30, headers=HDR)
    rows = (j or {}).get("data") if isinstance(j, dict) else None
    if not rows:
        return None
    sc = _scale(key)
    out = []
    for r in rows:
        try:
            o, lo, hi, c = (_num(r[0]), _num(r[1]), _num(r[2]), _num(r[3]))
            d = datetime.strptime(r[6], "%Y/%m/%d").replace(tzinfo=TEH)
        except Exception:  # noqa: BLE001
            continue
        if None in (o, lo, hi, c) or c <= 0:
            continue
        hi, lo = max(hi, o, c), min(lo, o, c)   # repair the rare inconsistent row
        out.append([int(d.timestamp()), o * sc, hi * sc, lo * sc, c * sc, 0.0])
    if not out:
        return None
    df = pd.DataFrame(out, columns=COLS).drop_duplicates("time").sort_values("time").reset_index(drop=True)
    return df


def with_live_bar(df: pd.DataFrame | None, q: dict | None, now_ts: int) -> pd.DataFrame | None:
    """Append today's provisional bar from the live quote (open = previous close, high/low/close from
    tgju's intraday range). Used for display and outcome tracking only, never for structure analysis."""
    if df is None or not q or not q.get("ts"):
        return df
    day = int(datetime.fromtimestamp(q["ts"], timezone.utc).astimezone(TEH)
              .replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    if day <= int(df["time"].iloc[-1]):
        return df
    prev = float(df["close"].iloc[-1])
    p = q["price"]
    row = {"time": day, "open": prev, "high": max(q["high"], p, prev) if q.get("high") else max(p, prev),
           "low": min(q["low"], p, prev) if q.get("low") else min(p, prev), "close": p, "volume": 0.0}
    return pd.concat([df, pd.DataFrame([row])], ignore_index=True)


def weekly(df: pd.DataFrame) -> pd.DataFrame:
    """Iranian week = Saturday..Friday."""
    day = (df["time"] + 12600) // 86400          # days since epoch in Tehran
    wk = (day - 2) // 7                          # 1970-01-03 was a Saturday
    g = df.groupby(wk)
    out = pd.DataFrame({"time": g["time"].first(), "open": g["open"].first(), "high": g["high"].max(),
                        "low": g["low"].min(), "close": g["close"].last(), "volume": g["volume"].sum()})
    return out.reset_index(drop=True)


# ------------------------------------------------------------------ valuation
def intrinsic(ons: float, usd: float) -> dict:
    gram24 = ons * usd / TROY_OZ_G
    return {"gram18": gram24 * 0.75, "gram24": gram24, "mesghal": gram24 * 4.6083 * 0.705,   # tgju mesghal = 4.6083 g of 705-fineness gold
            **{k: gram24 * g for k, g in COIN_GOLD_G.items()}}


def valuation(q: dict, ons: float | None, usd: float | None) -> dict:
    """Bubble % of coins vs intrinsic gold value (ounce × free-market dollar) and premium/discount of
    18k gold vs its theoretical price. Also coin bubble vs the domestic 18k gram price (dollar-free)."""
    if not q:
        return {"available": False, "note": "قیمت‌های بازار ایران در دسترس نبود"}
    out = {"available": bool(ons and usd), "ons": ons, "usd": usd, "items": []}
    if not (ons and usd):
        out["note"] = "انس یا دلار در دسترس نبود؛ حباب محاسبه نشد"
        return out
    iv = intrinsic(ons, usd)
    g18 = q.get("geram18", {}).get("price")
    labels = {"sekee": "سکه امامی", "sekeb": "سکه بهار آزادی", "nim": "نیم سکه", "rob": "ربع سکه",
              "gerami": "سکه گرمی"}
    gram = {"key": "geram18", "name": "طلای ۱۸ عیار", "market": g18, "intrinsic": round(iv["gram18"]),
            "pct": round((g18 / iv["gram18"] - 1) * 100, 2) if g18 else None, "kind": "premium"}
    out["gram18_theory"] = round(iv["gram18"])
    out["gram18_premium_pct"] = gram["pct"]
    out["items"].append(gram)
    if q.get("mesghal", {}).get("price"):
        m = q["mesghal"]["price"]
        out["items"].append({"key": "mesghal", "name": "مثقال طلا", "market": m, "intrinsic": round(iv["mesghal"]),
                             "pct": round((m / iv["mesghal"] - 1) * 100, 2), "kind": "premium"})
    for k, name in labels.items():
        mk = q.get(k, {}).get("price")
        if not mk:
            continue
        it = {"key": k, "name": name, "market": mk, "intrinsic": round(iv[k]),
              "pct": round((mk / iv[k] - 1) * 100, 2), "kind": "bubble",
              "ts": q[k].get("ts")}
        if g18:
            gold_val = g18 / 0.75 * COIN_GOLD_G[k]
            it["vs_gram_pct"] = round((mk / gold_val - 1) * 100, 2)
        out["items"].append(it)
    out["implied_usd"] = round(g18 / (ons * 0.75 / TROY_OZ_G)) if g18 else None
    out["formula"] = {"gram18": "انس × دلار ÷ ۳۱٫۱۰۳۵ × ۰٫۷۵",
                      "coin": "انس × دلار × (۸٫۱۳۳ × ۰٫۹) ÷ ۳۱٫۱۰۳۵"}
    return out


def bubble_history(coin: pd.DataFrame | None, ons: pd.DataFrame | None, usd: pd.DataFrame | None,
                   gram: pd.DataFrame | None, days: int = 365) -> dict | None:
    """Daily coin bubble % and 18k premium % (closes; ounce matched as-of the same/previous day)."""
    if coin is None or ons is None or usd is None:
        return None
    a = coin[["time", "close"]].rename(columns={"close": "coin"})
    o = ons[["time", "close"]].rename(columns={"close": "ons"})
    u = usd[["time", "close"]].rename(columns={"close": "usd"})
    m = pd.merge_asof(a.sort_values("time"), o.sort_values("time"), on="time", direction="backward",
                      tolerance=5 * 86400)
    m = pd.merge_asof(m, u.sort_values("time"), on="time", direction="backward", tolerance=5 * 86400)
    if gram is not None:
        g = gram[["time", "close"]].rename(columns={"close": "gram"})
        m = pd.merge_asof(m, g.sort_values("time"), on="time", direction="backward", tolerance=3 * 86400)
    m = m.dropna(subset=["ons", "usd"])
    m = m[m["time"] >= int(m["time"].iloc[-1]) - days * 86400] if len(m) else m
    if len(m) < 20:
        return None
    gram24 = m["ons"] * m["usd"] / TROY_OZ_G
    m["bubble"] = (m["coin"] / (gram24 * COIN_GOLD_G["sekee"]) - 1) * 100
    if "gram" in m:
        m["premium"] = (m["gram"] / (gram24 * 0.75) - 1) * 100
    b = m["bubble"]
    out = {"series": [[int(t), round(float(v), 2)] for t, v in zip(m["time"], b)],
           "avg": round(float(b.mean()), 2), "min": round(float(b.min()), 2), "max": round(float(b.max()), 2),
           "last": round(float(b.iloc[-1]), 2),
           "pctile": round(float((b < b.iloc[-1]).mean() * 100), 1), "days": days}
    if "premium" in m and m["premium"].notna().sum() > 20:
        p = m["premium"].dropna()
        out["premium_series"] = [[int(t), round(float(v), 2)] for t, v in zip(m.loc[p.index, "time"], p)]
        out["premium_avg"] = round(float(p.mean()), 2)
    return out


# ------------------------------------------------------------------ fundamentals for Iranian setups
def fundamental_iran(setup: dict, ctx: dict) -> tuple[float, dict, list[str], list[str]]:
    sym, d = setup["symbol"], setup["direction"]
    sgn = 1 if d == "long" else -1
    br = {"ons": 0.0, "dollar": 0.0, "valuation": 0.0, "quote": 0.0}
    warn, notes = [], []
    ir = ctx.get("iran") or {}
    gold_asset = sym in ("IR_GERAM18", "IR_SEKEE", "IR_MESGHAL")
    ons_trend = ir.get("ons_trend")
    usd_trend = ir.get("usd_trend")
    if gold_asset:
        if ons_trend is None:
            notes.append("روند انس جهانی در دسترس نبود")
        elif (sgn > 0 and ons_trend == "bear") or (sgn < 0 and ons_trend == "bull"):
            br["ons"] = -6.0
            warn.append("روند انس جهانی خلاف جهت ستاپ است")
        if usd_trend is None:
            notes.append("روند دلار آزاد در دسترس نبود")
        elif (sgn > 0 and usd_trend == "bear") or (sgn < 0 and usd_trend == "bull"):
            br["dollar"] = -6.0
            warn.append("روند دلار آزاد خلاف جهت ستاپ است")
        val = {i["key"]: i for i in (ir.get("valuation") or {}).get("items", [])}
        if sym == "IR_SEKEE" and "sekee" in val:
            b = val["sekee"]["pct"]
            if sgn > 0 and b >= 15:
                br["valuation"] = -5.0
                warn.append(f"حباب سکه بالاست ({b:.1f}%) — خرید سکه ریسک تخلیه حباب دارد")
            elif sgn < 0 and b <= 3:
                br["valuation"] = -4.0
                warn.append(f"حباب سکه کم است ({b:.1f}%) — فروش سکه کم‌جذاب")
        elif sym in ("IR_GERAM18", "IR_MESGHAL") and "geram18" in val and val["geram18"]["pct"] is not None:
            p = val["geram18"]["pct"]
            if sgn > 0 and p >= 4:
                br["valuation"] = -4.0
                warn.append(f"طلای ۱۸ عیار {p:.1f}% گران‌تر از قیمت نظری است")
            elif sgn < 0 and p <= -4:
                br["valuation"] = -4.0
                warn.append(f"طلای ۱۸ عیار {abs(p):.1f}% ارزان‌تر از قیمت نظری است")
    else:
        notes.append("عوامل سیاسی و خبری بازار ارز ایران قابل‌سنجش خودکار نیست")
        g_trend = ir.get("gram_trend")
        if g_trend and ((sgn > 0 and g_trend == "bear") or (sgn < 0 and g_trend == "bull")):
            br["dollar"] = -3.0
            warn.append("روند طلای داخلی خلاف جهت ستاپ دلار است")
    q = (ir.get("quotes_meta") or {}).get(sym) or {}
    if q.get("stale"):
        br["quote"] = -3.0
        warn.append("قیمت لحظه‌ای قدیمی است؛ سطوح را پیش از اقدام بررسی کنید")
    pts = max(0.0, min(25.0, 25.0 + sum(br.values())))
    return round(pts, 1), br, warn, notes


def frame_trend(t: dict | None) -> str | None:
    if not t:
        return None
    return t["bias"]
