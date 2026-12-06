"""Entry point: `python -m engine.run analyze` or `python -m engine.run track`."""
from __future__ import annotations

import argparse
import json
import logging
import math
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from . import sources as src
from . import iran
from . import alerts
from .analysis import analyze_tf, closed_only, sr_levels, build_setup, price_decimals, TF_FA
from .config import (CRYPTO, FOREX, IRAN, MIN_SCORE, NEAR_MIN_SCORE, MIN_RR, NEAR_MIN_RR, STORE_H1, STORE_H4,
                     STORE_M15, STORE_D1, EXPIRY_HOURS, MAX_HOLD_HOURS, TEHRAN_TZ)
from .scoring import fundamental, news_lockouts
from .ta import zones as zn
from .ta.zones import asian_range
from .tracker import simulate, journal, OPEN
from . import review as rv
from . import rules as rl
from . import learning
from . import trend_pullback as tp
from .costs import cost_price as _cost_price

log = logging.getLogger("engine")
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
TEH = ZoneInfo(TEHRAN_TZ)
BIAS_FA = {"bull": "صعودی", "bear": "نزولی", "range": "رنج"}


def load_json(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return default


def save_json(p: Path, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=_default), encoding="utf-8")


def _default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return None if math.isnan(o) else float(o)
    if isinstance(o, np.bool_):
        return bool(o)
    raise TypeError(type(o))


def teh(ts: int) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).astimezone(TEH).strftime("%Y-%m-%d %H:%M")


def forex_closed(now: datetime) -> bool:
    wd, h = now.weekday(), now.hour  # UTC; FX week: Sun 22:00 -> Fri 22:00 UTC
    return wd == 5 or (wd == 6 and h < 22) or (wd == 4 and h >= 22)


def next_report_ts(now_ts: int) -> int:
    d = datetime.fromtimestamp(now_ts, timezone.utc).replace(minute=30, second=0, microsecond=0)
    for add_day in (0, 1):
        for hh in (4, 12):
            t = (d + timedelta(days=add_day)).replace(hour=hh)
            if t.timestamp() > now_ts:
                return int(t.timestamp())
    return now_ts + 43200


# ------------------------------------------------------------------ overlays
def _arr(df, n, dec):
    d = df.iloc[-n:]
    return [[int(t), round(o, dec), round(h, dec), round(l, dec), round(c, dec), round(v, 2)]
            for t, o, h, l, c, v in zip(d["time"], d["open"], d["high"], d["low"], d["close"], d["volume"])]


def _overlay(t: dict, n: int, dec: int) -> dict:
    df = t["df"]
    start_idx = max(0, len(df) - n)
    t0 = int(df["time"].iloc[start_idx])
    r = lambda x: round(float(x), dec)  # noqa: E731
    ema = {}
    for k in ("ema20", "ema50", "ema200"):
        s = t[k].iloc[start_idx:]
        ema[k] = [[int(tt), r(v)] for tt, v in zip(df["time"].iloc[start_idx:], s) if not math.isnan(v)]
    return {
        "candles": _arr(df, n, dec), "ema": ema,
        "swings": [{"t": s["time"], "p": r(s["price"]), "type": s["type"], "label": s.get("label")}
                   for s in t["swings"] if s["time"] >= t0][-40:],
        "events": [{"t": e["time"], "type": e["type"], "dir": e["dir"], "level": r(e["level"])}
                   for e in t["events"] if e["time"] >= t0][-12:],
        "fvg": [{"t": z["time"], "dir": z["dir"], "top": r(z["top"]), "bottom": r(z["bottom"])}
                for z in t["fvgs"] if not z["mitigated"] and z["time"] >= t0][-8:],
        "ob": [{"t": z["time"], "dir": z["dir"], "top": r(z["top"]), "bottom": r(z["bottom"])}
               for z in t["obs"] if not z["invalid"] and z["time"] >= t0][-6:],
        "sd": [{"t": z["time"], "dir": z["dir"], "top": r(z["top"]), "bottom": r(z["bottom"])}
               for z in t["sd"] if not z["invalid"] and z["time"] >= t0][-4:],
    }


def change_pct(df, now_ts, hours=24):
    if df is None or not len(df):
        return None
    past = df[df["time"] <= now_ts - hours * 3600]
    if not len(past):
        return None
    p0 = float(past["close"].iloc[-1])
    return round((float(df["close"].iloc[-1]) - p0) / p0 * 100, 2) if p0 else None


# ------------------------------------------------------------------ analyze
def fetch_frames(symbol: str, kind: str) -> tuple[dict | None, str | None]:
    if kind == "crypto":
        frames, srcs = {}, set()
        for tf, lim in (("15m", 500), ("1h", 1000), ("4h", 600), ("1d", 400)):
            df, name = src.crypto_candles(symbol, tf, lim)
            frames[tf] = df
            if name:
                srcs.add(name)
            time.sleep(0.15)
        if frames.get("1h") is None:
            return None, None
        return frames, "/".join(sorted(srcs))
    fr = src.forex_candles(symbol)
    return fr, ("yahoo" if fr else None)


def analyze_symbol(symbol, kind, ctx, now_ts, fx_closed):
    meta = CRYPTO.get(symbol) or FOREX.get(symbol)
    frames, source = fetch_frames(symbol, kind)
    if frames is None:
        return {"symbol": symbol, "kind": kind, "name": meta["name"], "error": "داده در دسترس نیست"}, [], None
    tfs = {}
    for tf in ("15m", "1h", "4h", "1d"):
        df = frames.get(tf)
        if df is None or len(df) < 60:
            continue
        df = closed_only(df, tf, now_ts)
        try:
            tfs[tf] = analyze_tf(df, tf)
        except Exception as e:  # noqa: BLE001
            log.exception("analyze %s %s failed: %r", symbol, tf, e)
    if "1h" not in tfs:
        return {"symbol": symbol, "kind": kind, "name": meta["name"], "error": "داده H1 کافی نیست"}, [], None
    ctx.setdefault("h1", {})[symbol] = frames["1h"]
    ctx.setdefault("atr", {})[symbol] = {"h1": tfs["1h"]["atr_last"],
                                         "h4": tfs["4h"]["atr_last"] if "4h" in tfs else None}
    live_df = frames["15m"] if frames.get("15m") is not None else frames["1h"]
    price = float(live_df["close"].iloc[-1])
    last_bar_ts = int(live_df["time"].iloc[-1])
    dec = price_decimals(symbol, price)
    atr4 = tfs["4h"]["atr_last"] if "4h" in tfs and tfs["4h"]["atr_last"] else tfs["1h"]["atr_last"] * 2
    levels = sr_levels(tfs, 0.3 * atr4)
    sup = sorted([l for l in levels if l["price"] < price], key=lambda l: price - l["price"])
    res = sorted([l for l in levels if l["price"] > price], key=lambda l: l["price"] - price)
    stale = kind == "forex" and (fx_closed or now_ts - last_bar_ts > 3 * 3600)
    asian = asian_range(frames.get("15m"), now_ts) if frames.get("15m") is not None else None
    summary = {
        "symbol": symbol, "kind": kind, "name": meta["name"], "price": round(price, dec), "decimals": dec,
        "last_bar": last_bar_ts, "source": source,
        "change_24h": change_pct(frames["1h"], now_ts),
        "bias": {TF_FA[k]: tfs[k]["bias"] for k in ("1d", "4h", "1h", "15m") if k in tfs},
        "bias_detail": {TF_FA[k]: {"structure": tfs[k]["struct_score"], "ema": tfs[k]["ema_score"],
                                   "last_event": (tfs[k]["events"][-1]["type"] + "-" + tfs[k]["events"][-1]["dir"])
                                   if tfs[k]["events"] else None} for k in tfs},
        "rsi_h1": round(tfs["1h"]["rsi_last"], 1) if tfs["1h"]["rsi_last"] is not None else None,
        "atr_h1": round(tfs["1h"]["atr_last"], dec) if tfs["1h"]["atr_last"] else None,
        "support": round(sup[0]["price"], dec) if sup else None,
        "resistance": round(res[0]["price"], dec) if res else None,
        "support_dist_pct": round((price - sup[0]["price"]) / price * 100, 2) if sup else None,
        "resistance_dist_pct": round((res[0]["price"] - price) / price * 100, 2) if res else None,
        "market_open": not stale,
        "asian_range": {k: (round(v, dec) if isinstance(v, float) else v) for k, v in asian.items()} if asian else None,
    }
    if kind == "crypto":
        summary["derivatives"] = (ctx.get("derivs") or {}).get(symbol)
    # overall bias text
    htf = (tfs["1d"]["total"] if "1d" in tfs else 0) + (tfs["4h"]["total"] if "4h" in tfs else 0)
    summary["htf_bias"] = "bull" if htf >= 2 else "bear" if htf <= -2 else "range"

    chart = {"symbol": symbol, "decimals": dec, "generated": now_ts,
             "levels": [{"p": round(l["price"], dec), "s": l["strength"]} for l in
                        sorted(levels, key=lambda l: abs(l["price"] - price))[:10]],
             "tf": {}}
    for tf, n in (("1h", STORE_H1), ("4h", STORE_H4), ("15m", STORE_M15), ("1d", STORE_D1)):
        if tf in tfs:
            chart["tf"][TF_FA[tf]] = _overlay(tfs[tf], n, dec)

    # ---- v4 shadow setup: H4 trend pullback (2MAAOS-style), tracked but never published
    if frames.get("4h") is not None and not stale:
        try:
            since = ctx.get("prev_run_ts") or now_ts - 16 * 3600
            for sh in tp.recent_setups(frames["4h"], symbol, kind, meta["name"], dec,
                                       _cost_price(symbol, kind, price), now_ts, since):
                ctx.setdefault("shadow", []).append(sh)
        except Exception as e:  # noqa: BLE001
            log.exception("trend shadow %s failed: %r", symbol, e)
    cands = []
    if stale:
        summary["note"] = "بازار فارکس/طلا بسته است (تعطیلی آخر هفته) — ستاپی صادر نشد"
        return summary, cands, chart
    styles = ("intraday", "swing", "scalp") if "15m" in tfs else ("intraday", "swing")
    for style in styles:
        for direction in ("long", "short"):
            try:
                s = build_setup(symbol, kind, tfs, direction, style, levels, price, now_ts, asian)
            except Exception as e:  # noqa: BLE001
                log.exception("setup %s %s %s failed: %r", symbol, style, direction, e)
                s = None
            if not s:
                continue
            exp = now_ts + EXPIRY_HOURS[style] * 3600
            fpts, fbr, warn, notes = fundamental(s, ctx, now_ts, exp)
            s["fundamental"] = fpts
            s["fund_breakdown"] = fbr
            s["news_warning"] = warn
            s["data_notes"] = notes
            s["score"] = round(s["technical"] + fpts)
            s["created_ts"], s["expires_ts"] = now_ts, exp
            s["created_at"], s["expires_at"] = teh(now_ts), teh(exp)
            s["name"] = meta["name"]
            s["news_lock"] = news_lockouts(s, ctx.get("calendar"), now_ts, exp)
            if s["news_lock"]["locked_now"]:
                s["news_warning"].insert(0, "🔒 قفل خبری: کمتر از ۳۰ دقیقه تا/از خبر پراهمیت — ورود ممنوع تا پایان پنجره")
            cands.append(s)
    return summary, cands, chart


# ------------------------------------------------------------------ v2: Iranian market
IRAN_HIST_KEYS = ("geram18", "sekee", "mesghal", "price_dollar_rl", "ons")


def iran_sim_from(now_ts: int) -> int:
    """Daily bars: a setup created before the ~10:00 Tehran open is tracked from today's bar,
    otherwise from tomorrow's bar (the part of today's range before creation is never counted)."""
    t = datetime.fromtimestamp(now_ts, timezone.utc).astimezone(TEH)
    day0 = t.replace(hour=0, minute=0, second=0, microsecond=0)
    return int((day0 if t.hour < 10 else day0 + timedelta(days=1)).timestamp())


def iran_levels(tfs: dict, tol: float) -> list[dict]:
    pts = []
    for tf, w, n in (("1d", 2.0, 40), ("1w", 3.0, 30)):
        t = tfs.get(tf)
        if t:
            pts += [(s["price"], w) for s in t["swings"][-n:]]
    return [c for c in zn.cluster_levels(pts, tol) if c["strength"] >= 2.0]


def analyze_iran(ctx: dict, now_ts: int, summaries: list[dict]) -> tuple[dict, list[dict], list[dict], dict]:
    """Returns (report_section, summaries, candidates, charts)."""
    ms = iran.market_state(now_ts)
    q, qsrc = iran.live_quotes()
    hist = {}
    for key in IRAN_HIST_KEYS:
        try:
            hist[key] = iran.history(key)
        except Exception as e:  # noqa: BLE001
            log.warning("iran history %s failed %r", key, e)
            hist[key] = None
        time.sleep(0.3)
    q = q or {}
    notes = ["تحلیل بازار ایران فقط بر پایه کندل روزانه و هفتگی است؛ داده درون‌روزی عمومی در دسترس نیست.",
             "ساعات تقریبی بازار: شنبه تا چهارشنبه ۱۰:۰۰ تا ۲۰:۰۰، پنجشنبه تا حدود ۱۴:۰۰، جمعه تعطیل (تعطیلات رسمی لحاظ نشده)."]
    if not q:
        notes.insert(0, "قیمت لحظه‌ای tgju در دسترس نبود؛ آخرین قیمت پایانی روزانه استفاده شد.")

    def last_close(key):
        df = hist.get(key)
        return float(df["close"].iloc[-1]) if df is not None and len(df) else None

    usd = (q.get("price_dollar_rl") or {}).get("price") or last_close("price_dollar_rl")
    ons = (q.get("ons") or {}).get("price") or last_close("ons")

    quotes, qmeta = [], {}
    names = {**{m["key"]: m["name"] for m in IRAN.values()}, **iran.IRAN_EXTRA}
    for key, name in names.items():
        lv = q.get(key)
        if not lv:
            continue
        age = now_ts - lv["ts"] if lv.get("ts") else None
        stale = age is not None and ((ms["open"] and age > iran.STALE_OPEN_SEC) or age > 4 * 86400)
        quotes.append({"key": key, "name": name, "price": lv["price"], "change_pct": lv["change_pct"],
                       "change": lv.get("change"), "high": lv["high"], "low": lv["low"], "ts": lv.get("ts"),
                       "time_tehran": lv.get("ts_text"), "age_s": age, "stale": bool(stale),
                       "unit": "USD" if key == "ons" else "تومان"})
        sym = next((s for s, m in IRAN.items() if m["key"] == key), None)
        if sym:
            qmeta[sym] = {"stale": bool(stale), "ts": lv.get("ts"), "age_s": age}

    val = iran.valuation(q, ons, usd) if q else {"available": False, "note": "قیمت لحظه‌ای در دسترس نبود"}
    try:
        bh = iran.bubble_history(hist.get("sekee"), hist.get("ons"), hist.get("price_dollar_rl"), hist.get("geram18"))
    except Exception as e:  # noqa: BLE001
        log.exception("bubble history failed %r", e)
        bh = None

    ir_sum, raw, charts, tfs_by = [], [], {}, {}
    for sym, meta in IRAN.items():
        key = meta["key"]
        df = hist.get(key)
        if df is None or len(df) < 120:
            ir_sum.append({"symbol": sym, "kind": "iran", "name": meta["name"], "error": "داده تاریخی tgju در دسترس نیست"})
            continue
        try:
            d1 = closed_only(df.iloc[-1500:].reset_index(drop=True), "1d", now_ts)
            w1 = closed_only(iran.weekly(df), "1w", now_ts)
            tfs = {"1d": analyze_tf(d1, "1d")}
            if len(w1) >= 60:
                tfs["1w"] = analyze_tf(w1, "1w")
        except Exception as e:  # noqa: BLE001
            log.exception("iran analyze %s failed %r", sym, e)
            ir_sum.append({"symbol": sym, "kind": "iran", "name": meta["name"], "error": "خطا در تحلیل"})
            continue
        tfs_by[sym] = tfs
        lv = q.get(key)
        price = lv["price"] if lv else float(d1["close"].iloc[-1])
        td = tfs["1d"]
        atr = td["atr_last"] or price * 0.01
        levels = iran_levels(tfs, 0.3 * atr)
        sup = sorted([l for l in levels if l["price"] < price], key=lambda l: price - l["price"])
        res = sorted([l for l in levels if l["price"] > price], key=lambda l: l["price"] - price)
        tot = td["total"] + (tfs["1w"]["total"] if "1w" in tfs else 0)
        ctx.setdefault("h1", {})[sym] = iran.with_live_bar(df, lv, now_ts)
        ctx.setdefault("atr", {})[sym] = {"h1": atr, "h4": atr}
        summ = {
            "symbol": sym, "kind": "iran", "name": meta["name"], "price": round(price), "decimals": 0,
            "unit": "تومان", "last_bar": int(d1["time"].iloc[-1]), "source": "tgju",
            "quote_ts": lv.get("ts") if lv else None, "quote_time": lv.get("ts_text") if lv else None,
            "stale": (qmeta.get(sym) or {}).get("stale", not bool(lv)),
            "change_24h": lv["change_pct"] if lv else change_pct(d1, int(d1["time"].iloc[-1]), 24),
            "day_high": lv["high"] if lv else None, "day_low": lv["low"] if lv else None,
            "bias": {TF_FA[k]: tfs[k]["bias"] for k in ("1w", "1d") if k in tfs},
            "bias_detail": {TF_FA[k]: {"structure": tfs[k]["struct_score"], "ema": tfs[k]["ema_score"],
                                       "last_event": (tfs[k]["events"][-1]["type"] + "-" + tfs[k]["events"][-1]["dir"])
                                       if tfs[k]["events"] else None} for k in tfs},
            "rsi_d1": round(td["rsi_last"], 1) if td["rsi_last"] is not None else None,
            "atr_d1": round(atr), "rsi_h1": None, "atr_h1": None,
            "ema": {k: (None if math.isnan(td[k].iloc[-1]) else round(float(td[k].iloc[-1])))
                    for k in ("ema20", "ema50", "ema200")},
            "last_event": ({"type": td["events"][-1]["type"], "dir": td["events"][-1]["dir"],
                            "level": round(td["events"][-1]["level"])} if td["events"] else None),
            "support": round(sup[0]["price"]) if sup else None,
            "resistance": round(res[0]["price"]) if res else None,
            "support_dist_pct": round((price - sup[0]["price"]) / price * 100, 2) if sup else None,
            "resistance_dist_pct": round((res[0]["price"] - price) / price * 100, 2) if res else None,
            "market_open": ms["open"],
            "htf_bias": "bull" if tot >= 2 else "bear" if tot <= -2 else "range",
        }
        ir_sum.append(summ)
        chart = {"symbol": sym, "decimals": 0, "generated": now_ts, "unit": "تومان",
                 "levels": [{"p": round(l["price"]), "s": l["strength"]} for l in
                            sorted(levels, key=lambda l: abs(l["price"] - price))[:10]], "tf": {}}
        chart["tf"]["D1"] = _overlay(td, 260, 0)
        if "1w" in tfs:
            chart["tf"]["W1"] = _overlay(tfs["1w"], 200, 0)
        charts[sym] = chart
        if ms["day"] == "fri":
            summ["note"] = "جمعه بازار ایران تعطیل است — ستاپ جدید صادر نشد"
            continue
        for direction in ("long", "short"):
            try:
                st = build_setup(sym, "iran", tfs, direction, "daily", levels, price, now_ts, None)
            except Exception as e:  # noqa: BLE001
                log.exception("iran setup %s %s failed %r", sym, direction, e)
                st = None
            if st:
                st["name"] = meta["name"]
                raw.append(st)

    xau = next((s for s in summaries if s.get("symbol") == "XAUUSD" and "error" not in s), None)
    ons_trend, ons_src = (xau["htf_bias"], "XAUUSD") if xau else (None, None)
    if ons_trend is None and hist.get("ons") is not None:
        try:
            od = closed_only(hist["ons"].iloc[-800:].reset_index(drop=True), "1d", now_ts)
            ot = analyze_tf(od, "1d")
            ons_trend, ons_src = ot["bias"], "tgju ons D1"
        except Exception:  # noqa: BLE001
            pass
    usd_s = next((s for s in ir_sum if s["symbol"] == "IR_USD" and "error" not in s), None)
    g_s = next((s for s in ir_sum if s["symbol"] == "IR_GERAM18" and "error" not in s), None)
    ctx["iran"] = {"ons_trend": ons_trend, "usd_trend": usd_s["htf_bias"] if usd_s else None,
                   "gram_trend": g_s["htf_bias"] if g_s else None, "valuation": val, "quotes_meta": qmeta}
    cands = []
    exp_h = EXPIRY_HOURS["daily"]
    for st in raw:
        fpts, fbr, warn, nts = iran.fundamental_iran(st, ctx)
        st.update(fundamental=fpts, fund_breakdown=fbr, news_warning=warn, data_notes=nts,
                  score=round(st["technical"] + fpts), created_ts=now_ts, expires_ts=now_ts + exp_h * 3600,
                  created_at=teh(now_ts), expires_at=teh(now_ts + exp_h * 3600), sim_from_ts=iran_sim_from(now_ts),
                  unit="تومان", news_lock={"locked_now": False, "windows": []})
        st["invalidation"] = st["invalidation"].replace("عدم فعال شدن تا زمان انقضا",
                                                        "عدم فعال شدن تا ۵ روز (انقضا)")
        cands.append(st)
    section = {
        "market": ms, "source": qsrc or ("tgju history" if any(v is not None for v in hist.values()) else None),
        "available": bool(q) or any(v is not None for v in hist.values()),
        "quotes": quotes, "valuation": val, "bubble_history": bh, "notes": notes,
        "drivers": {"ons_trend": ons_trend, "ons_source": ons_src, "ons": ons,
                    "usd_trend": ctx["iran"]["usd_trend"], "usd": usd,
                    "gram_trend": ctx["iran"]["gram_trend"]},
        "history_ok": {k: v is not None for k, v in hist.items()},
    }
    return section, ir_sum, cands, charts


# ------------------------------------------------------------------ v2: correlation warnings
def usd_exposure(s: dict) -> int | None:
    if s["kind"] != "forex":
        return None
    sgn = 1 if s["direction"] == "long" else -1
    return sgn if FOREX[s["symbol"]]["usd_side"] == "base" else -sgn


def correlation_warnings(pub: list[dict], mutate: bool = True) -> list[dict]:
    """Warn when several same-direction setups are effectively one bet (counts distinct symbols)."""
    groups = []
    nsym = lambda xs: len({x["symbol"] for x in xs})  # noqa: E731
    for d in ("long", "short"):
        cr = [s for s in pub if s["kind"] == "crypto" and s["direction"] == d]
        if nsym(cr) >= 3:
            groups.append(("crypto", d, cr, f"{nsym(cr)} رمزارز با ستاپ {'خرید' if d == 'long' else 'فروش'} هم‌زمان — "
                                            "این‌ها به‌شدت هم‌بسته‌اند؛ در عمل یک معامله بزرگ هستند. ریسک کل را تقسیم کنید."))
        ir = [s for s in pub if s["kind"] == "iran" and s["symbol"] != "IR_USD" and s["direction"] == d]
        if nsym(ir) >= 2:
            groups.append(("iran_gold", d, ir, f"{nsym(ir)} ستاپ هم‌جهت روی طلا/سکه داخلی — دارایی‌های تقریباً یکسان؛ هم‌زمان وارد نشوید."))
    for e in (1, -1):
        fx = [s for s in pub if usd_exposure(s) == e]
        if nsym(fx) >= 3:
            groups.append(("usd", e, fx, f"{nsym(fx)} ستاپ فارکس/طلا همگی {'خرید' if e > 0 else 'فروش'} دلار آمریکا هستند — "
                                         "در عمل یک موقعیت روی دلار؛ ریسک کل را محدود کنید."))
    out = []
    for g, d, items, msg in groups:
        if mutate:
            for s in items:
                if msg not in s.setdefault("correlation", []):
                    s["correlation"].append(msg)
        out.append({"group": g, "direction": d, "symbols": sorted({s["symbol"] for s in items}), "message": msg})
    return out


def select(cands: list[dict]) -> tuple[list[dict], list[dict]]:
    """Per symbol: publish best qualifying setup per style in a single direction (rules v3 gates)."""
    return rl.select(cands)


def market_mood(fng, dom, summaries, dxy_total):
    pts, parts = 0, []
    if fng:
        pts += (fng["value"] - 50) / 25
    crypto = [s for s in summaries if s.get("kind") == "crypto" and "error" not in s]
    if crypto:
        ch = [s["change_24h"] for s in crypto if s.get("change_24h") is not None]
        if ch:
            avg = sum(ch) / len(ch)
            pts += max(-2, min(2, avg / 2.5))
            parts.append(f"میانگین تغییر ۲۴ساعته کریپتو {avg:+.2f}%")
        bulls = sum(1 for s in crypto if s["htf_bias"] == "bull")
        bears = sum(1 for s in crypto if s["htf_bias"] == "bear")
        parts.append(f"{bulls} صعودی / {bears} نزولی از {len(crypto)} رمزارز (تایم بالا)")
        pts += (bulls - bears) / max(1, len(crypto))
    if dxy_total is not None:
        pts -= dxy_total * 0.3
    label = "ریسک‌پذیر (Risk-On)" if pts >= 1 else "ریسک‌گریز (Risk-Off)" if pts <= -1 else "خنثی / محتاط"
    tone = "bull" if pts >= 1 else "bear" if pts <= -1 else "neutral"
    return {"label": label, "tone": tone, "score": round(pts, 2), "details": parts}


def analyze(skip_track=False):
    t_start = time.time()
    now = datetime.now(timezone.utc)
    now_ts = int(now.timestamp())
    fx_closed = forex_closed(now)
    status = {}

    fng = src.fear_greed(); status["fear_greed"] = bool(fng)
    dom = src.btc_dominance(); status["btc_dominance"] = bool(dom)
    cal = src.economic_calendar()
    cal_stale = False
    if cal is None:
        old = load_json(DATA / "calendar.json", None)
        if old and old.get("events"):
            cal, cal_stale = old["events"], True
    status["calendar"] = "ok" if cal is not None and not cal_stale else ("stale" if cal_stale else False)
    save_json(DATA / "calendar.json", {"generated": now_ts, "stale": cal_stale, "events": cal or [],
                                       "available": cal is not None})

    dxy = None
    dxy_fr = src.dxy_candles()
    if dxy_fr:
        try:
            dt = {tf: analyze_tf(closed_only(dxy_fr[tf], tf, now_ts), tf) for tf in ("4h", "1d")
                  if dxy_fr.get(tf) is not None and len(dxy_fr[tf]) > 60}
            tot = sum(t["total"] for t in dt.values())
            dxy = {"price": round(float(dxy_fr["1h"]["close"].iloc[-1]), 3),
                   "change_24h": change_pct(dxy_fr["1h"], now_ts),
                   "bias": {TF_FA[k]: v["bias"] for k, v in dt.items()},
                   "total": tot, "trend": "bull" if tot >= 2 else "bear" if tot <= -2 else "range",
                   "last_bar": int(dxy_fr["1h"]["time"].iloc[-1])}
        except Exception as e:  # noqa: BLE001
            log.exception("dxy failed %r", e)
    status["dxy"] = bool(dxy)

    derivs = {}
    for sym in CRYPTO:
        derivs[sym] = src.crypto_derivatives(sym)
    status["derivatives"] = any(d.get("funding") is not None for d in derivs.values())

    ctx = {"calendar": cal, "fng": fng, "derivs": derivs, "dxy_total": dxy["total"] if dxy else None,
           "prev_run_ts": (load_json(DATA / "report.json", {}) or {}).get("generated")}
    summaries, cands = [], []
    for sym in list(CRYPTO) + list(FOREX):
        kind = "crypto" if sym in CRYPTO else "forex"
        try:
            summ, cs, chart = analyze_symbol(sym, kind, ctx, now_ts, fx_closed)
        except Exception as e:  # noqa: BLE001
            log.exception("symbol %s failed: %r", sym, e)
            summ, cs, chart = {"symbol": sym, "kind": kind, "error": "خطا در تحلیل"}, [], None
        summaries.append(summ)
        cands += cs
        if chart:
            save_json(DATA / "candles" / f"{sym}.json", chart)
        log.info("%s done: %d candidates", sym, len(cs))

    # ---- v2: Iranian domestic gold & currency
    ir_section = None
    try:
        ir_section, ir_sum, ir_cands, ir_charts = analyze_iran(ctx, now_ts, summaries)
        summaries += ir_sum
        cands += ir_cands
        for sym, ch in ir_charts.items():
            save_json(DATA / "candles" / f"{sym}.json", ch)
        status["iran"] = bool(ir_section.get("quotes")) or ("stale" if ir_section.get("available") else False)
        log.info("iran done: %d candidates", len(ir_cands))
    except Exception as e:  # noqa: BLE001
        log.exception("iran failed: %r", e)
        status["iran"] = False

    # ---- self-review of past analyses + bounded score feedback
    pred = load_json(DATA / "predictions.json", {"snapshots": []})
    review = None
    try:
        review = rv.run_review(pred, ctx.get("h1", {}), now_ts, load_json(DATA / "backtest.json", None))
        save_json(DATA / "review.json", review)
        save_json(DATA / "review_history.json",
                  rv.update_review_history(load_json(DATA / "review_history.json", {"days": []}), review))
    except Exception as e:  # noqa: BLE001
        log.exception("review failed: %r", e)
        status["review"] = False
    hist = load_json(DATA / "history.json", {"signals": []})
    sigs = hist["signals"]
    # ---- v4 learning loop: Bayesian per-type / per-symbol estimates (live + backtest prior), bounded
    # score adjustment and automatic switch-off; every switch is logged in rules_log.json
    learn = None
    try:
        learn, changes = learning.update(sigs, load_json(DATA / "backtest.json", None), now_ts,
                                         load_json(DATA / "learning.json", None))
        save_json(DATA / "learning.json", learn)
        if changes:
            save_json(DATA / "rules_log.json", learning.append_log(load_json(DATA / "rules_log.json", None), changes))
        for c in cands:
            learning.apply(c, learn)
    except Exception as e:  # noqa: BLE001
        log.exception("learning failed: %r", e)
        status["learning"] = False
    pub, near = select(cands)
    correlation_warnings(pub)
    final = []
    for s in pub:
        dup = next((h for h in sigs if h["symbol"] == s["symbol"] and h["direction"] == s["direction"]
                    and h["style"] == s["style"] and h["status"] in OPEN
                    and h["entry_low"] <= s["entry_high"] and s["entry_low"] <= h["entry_high"]), None)
        if dup and dup["status"] == "pending":
            # same idea re-confirmed before any fill: refresh the order with today's levels
            keep_id = dup["id"]
            dup.clear()
            dup.update({**s, "id": keep_id, "status": "pending", "refreshed": True})
            final.append(dup)
            continue
        if dup:
            dup["still_valid_at"] = now_ts
            final.append({**dup, "carried": True})
            continue
        s["id"] = f"{s['symbol']}-{datetime.fromtimestamp(now_ts, timezone.utc):%Y%m%d%H%M}-{s['style'][0]}{s['direction'][0]}"
        s["status"] = "pending"
        sigs.append(s)
        final.append(s)
    # v4 shadow trend-pullback setups: added to the history (tracked like real setups, flagged shadow)
    for sh in ctx.get("shadow", []):
        if any(h.get("shadow") and h["symbol"] == sh["symbol"] and (h["status"] in OPEN or h.get("signal_ts") == sh["signal_ts"])
               for h in sigs):
            continue          # one shadow position per symbol at a time (as the EA), no duplicates
        sh["id"] = f"{sh['symbol']}-{datetime.fromtimestamp(sh['created_ts'], timezone.utc):%Y%m%d%H%M}-tr{sh['direction'][0]}"
        sh["status"] = "pending"
        sigs.append(sh)
    hist["signals"] = sigs
    new_pub = [f for f in final if not f.get("carried")]
    save_json(DATA / "predictions.json",
              rv.add_snapshot(pred, rv.make_snapshot(now_ts, new_pub, near, summaries, ctx.get("atr", {})), now_ts))
    events = []
    if not skip_track:
        _, events = track_signals(hist, now_ts)
    save_json(DATA / "history.json", hist)
    j = journal(sigs)
    j["generated"] = now_ts
    save_json(DATA / "journal.json", j)
    # reflect tracked status on report entries
    by_id = {h["id"]: h for h in sigs}
    final = [{**f, **{k: by_id[f["id"]].get(k) for k in ("status", "filled_at", "tp1_at", "closed_at", "result_r")}}
             for f in final]
    # v2: setups that expired unfilled or reached TP1 before entry leave the active list
    final = [f for f in final if f.get("status") in OPEN]
    open_sigs = [h for h in sigs if h["status"] in OPEN and h["id"] not in {f["id"] for f in final} and not h.get("shadow")]
    shadow_open = [h for h in sigs if h.get("shadow") and h["status"] in OPEN]
    shadow_done = [h for h in sigs if h.get("shadow") and h.get("status") in ("win", "loss", "be", "closed_time")
                   and h.get("result_r") is not None]
    recent_closed = sorted([h for h in sigs if h["status"] not in OPEN and not h.get("shadow")
                            and (h.get("closed_at") or 0) >= now_ts - 2 * 86400],
                           key=lambda h: -(h.get("closed_at") or 0))[:12]
    corr = correlation_warnings(final + open_sigs, mutate=False)

    upcoming = [e for e in (cal or []) if e.get("impact") == "High" and e["ts"] >= now_ts - 3600][:6]
    report = {
        "generated": now_ts, "generated_tehran": teh(now_ts), "next_run": next_report_ts(now_ts),
        "next_run_tehran": teh(next_report_ts(now_ts)), "forex_closed": fx_closed,
        "notes": (["بازار فارکس و طلا در تعطیلی آخر هفته است؛ فقط کریپتو تحلیل شد."] if fx_closed else []),
        "macro": {"fear_greed": fng, "btc_dominance": dom, "dxy": dxy},
        "mood": market_mood(fng, dom, summaries, dxy["total"] if dxy else None),
        "setups": final, "open_signals": open_sigs, "near": near, "symbols": summaries,
        "high_impact_upcoming": upcoming, "iran": ir_section, "correlation": corr, "recent_closed": recent_closed,
        "version": 4, "rules_version": rl.RULES_VERSION, "rules": rl.describe(),
        "shadow": {"open": shadow_open, "recent": sorted(shadow_done, key=lambda h: -(h.get("closed_at") or 0))[:8],
                   "stats": {m: journal([{**h, "shadow": False} for h in shadow_done if h["kind"] == m])["overall"]
                             for m in ("crypto", "forex")},
                   "promotion": ((learn or {}).get("promotion") or {})},
        "learning_off": [v["label"] for v in ((learn or {}).get("segments") or {}).values() if v.get("off")],
        "review_summary": {"date": review["yesterday"]["date"], "lessons": review["lessons"][:3]} if review else None, "sources": status,
        "stats": {"candidates": len(cands), "published": len(final), "runtime_s": round(time.time() - t_start, 1)},
        "thresholds": {"min_score": MIN_SCORE, "min_rr": MIN_RR, "by_market": {k: v["min_score"] for k, v in rl.RULES.items()}},
    }
    save_json(DATA / "report.json", report)
    try:
        alerts.process(events, now_ts)
        alerts.send_summary(report, now_ts)
    except Exception as e:  # noqa: BLE001
        log.exception("alerts failed %r", e)
    log.info("report written: %d setups, %d near, %d candidates", len(final), len(near), len(cands))
    return report


# ------------------------------------------------------------------ tracking
def _track_frame(sym: str, cache: dict, tf: str = "15m"):
    ckey = sym if tf == "15m" else f"{sym}@{tf}"
    if ckey in cache:
        return cache[ckey]
    df = None
    if sym in CRYPTO:
        df, _ = src.crypto_candles(sym, tf, 1000)
    elif sym in FOREX:
        if f"_fx_{sym}" not in cache:
            cache[f"_fx_{sym}"] = src.forex_candles(sym)
        fr = cache[f"_fx_{sym}"]
        df = fr.get(tf) if fr else None
    elif sym in IRAN:
        if "_iran_q" not in cache:
            cache["_iran_q"] = iran.live_quotes()[0] or {}
        key = IRAN[sym]["key"]
        h = iran.history(key)
        df = iran.with_live_bar(h, cache["_iran_q"].get(key), int(time.time()))
    cache[ckey] = df
    return df


def track_signals(hist: dict, now_ts: int):
    """Updates outcomes; returns (changed_count, alert_events)."""
    cache = {}
    changed = 0
    events = []
    for s in hist["signals"]:
        if s.get("status") not in OPEN:
            continue
        # long-lived shadow trend trades are replayed on H1 (enough history for up to 30 days)
        df = _track_frame(s["symbol"], cache, "1h" if s.get("style") == "trend" else "15m")
        if df is None:
            continue
        prev = s.get("status")
        upd = simulate(s, df, now_ts, MAX_HOLD_HOURS.get(s["style"], 48))
        if any(s.get(k) != v for k, v in upd.items()):
            changed += 1
        # zone-entry alert: price traded inside the entry zone since the last check while still pending
        since = s.get("last_checked") or s.get("sim_from_ts") or s["created_ts"]
        if upd["status"] == "pending" and not s.get("shadow"):
            seg = df[df["time"] >= since - 900]
            if len(seg) and bool(((seg["low"] <= s["entry_high"]) & (seg["high"] >= s["entry_low"])).any()):
                events.append({"type": "zone", "signal": s})
        s.update(upd)
        s["last_checked"] = now_ts
        s["last_price"] = round(float(df["close"].iloc[-1]), s.get("decimals", 5))
        if upd["status"] != prev and not s.get("shadow"):
            events.append({"type": upd["status"], "prev": prev, "signal": s})
    return changed, events


def track():
    now_ts = int(time.time())
    hist = load_json(DATA / "history.json", {"signals": []})
    changed, events = track_signals(hist, now_ts)
    save_json(DATA / "history.json", hist)
    j = journal(hist["signals"])
    j["generated"] = now_ts
    save_json(DATA / "journal.json", j)
    # keep report statuses in sync
    rep = load_json(DATA / "report.json", None)
    if rep:
        by_id = {h["id"]: h for h in hist["signals"]}
        for key in ("setups", "open_signals"):
            rep[key] = [{**x, **{k: by_id.get(x.get("id"), {}).get(k, x.get(k))
                                 for k in ("status", "filled_at", "tp1_at", "closed_at", "result_r", "last_price")}}
                        for x in rep.get(key, [])]
        moved = [x for x in rep.get("setups", []) + rep.get("open_signals", []) if x.get("status") not in OPEN]
        rep["setups"] = [x for x in rep.get("setups", []) if x.get("status") in OPEN]
        rep["open_signals"] = [x for x in rep.get("open_signals", []) if x.get("status") in OPEN]
        rc = {x["id"]: x for x in rep.get("recent_closed", []) + moved}
        rep["recent_closed"] = sorted(rc.values(), key=lambda h: -(h.get("closed_at") or 0))[:12]
        if rep.get("shadow"):
            sh = [h for h in hist["signals"] if h.get("shadow")]
            rep["shadow"]["open"] = [h for h in sh if h["status"] in OPEN]
            rep["shadow"]["recent"] = sorted([h for h in sh if h["status"] in ("win", "loss", "be", "closed_time")],
                                             key=lambda h: -(h.get("closed_at") or 0))[:8]
        rep["tracked_at"] = now_ts
        save_json(DATA / "report.json", rep)
    try:
        alerts.process(events, now_ts)
    except Exception as e:  # noqa: BLE001
        log.exception("alerts failed %r", e)
    log.info("tracked: %d changed, %d alert events", changed, len(events))


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["analyze", "track", "backtest"])
    ap.add_argument("--days", type=int, default=730)
    a = ap.parse_args()
    if a.cmd == "analyze":
        analyze()
    elif a.cmd == "track":
        track()
    else:
        from . import backtest
        backtest.main(a.days)


if __name__ == "__main__":
    main()
