"""v2: historical backtest of the live setup rules.

Walk-forward: at every simulated report time the engine sees only candles that had closed by then,
builds setups with the exact live code (analyze_tf / build_setup / select), and the outcome is replayed
with the live tracker (limit at zone mid, half at TP1, stop to breakeven, expiry, max hold).

Coverage (limited by free data):
* crypto (Binance mirror): intraday (H1/M15), swing (H4/H1) and scalp (M15) at 04:30 & 12:30 UTC daily.
* forex & gold (Yahoo): swing only (Yahoo keeps 730 days of H1 but only 60 days of M15).
* Iran (tgju daily): daily style, one simulated report per trading day at 08:00 Tehran.
Fundamentals (news, funding, DXY, sentiment, bubble) have no reliable free history, so every backtest
setup gets a fixed fundamental score of FUND_ASSUMED; this is clearly labelled in the output."""
from __future__ import annotations

import json
import logging
import time
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

import pandas as pd

from . import iran
from . import sources as src
from .analysis import analyze_tf, sr_levels, build_setup, TF_SEC
from .config import CRYPTO, FOREX, IRAN, EXPIRY_HOURS, MAX_HOLD_HOURS, MIN_SCORE, MIN_RR, NEAR_MIN_SCORE, NEAR_MIN_RR
from .net import get_json
from .review import score_bucket
from .ta.zones import asian_range
from .tracker import simulate

log = logging.getLogger("backtest")
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "backtest.json"
FUND_ASSUMED = 20.0
WINDOW = {"15m": 500, "1h": 1000, "4h": 600, "1d": 400, "1w": 300}
FILLED = {"win", "loss", "be", "closed_time"}


# ------------------------------------------------------------------ data
def binance_range(symbol: str, tf: str, start: int, end: int) -> pd.DataFrame | None:
    rows, cur = [], start * 1000
    while cur < end * 1000:
        data = get_json("https://data-api.binance.vision/api/v3/klines",
                        {"symbol": symbol, "interval": tf, "startTime": cur, "limit": 1000})
        if not isinstance(data, list) or not data:
            break
        rows += [[int(k[0]) // 1000, k[1], k[2], k[3], k[4], k[5]] for k in data]
        cur = int(data[-1][0]) + TF_SEC[tf] * 1000
        if len(data) < 1000:
            break
        time.sleep(0.08)
    return src._frame(rows)


def closed_slice(df: pd.DataFrame, tf: str, t: int, n: int) -> pd.DataFrame:
    sec = TF_SEC[tf]
    d = df[df["time"] + sec <= t]
    return d.iloc[-n:].reset_index(drop=True)


# ------------------------------------------------------------------ core
def run_symbol(symbol: str, kind: str, frames: dict, steps: list[int], styles: tuple, sim_tf: str,
               sim_from=None) -> list[dict]:
    out = []
    open_until: dict[tuple, int] = {}
    sim_df = frames[sim_tf]
    for t in steps:
        tfs = {}
        for tf, df in frames.items():
            if df is None:
                continue
            sl = closed_slice(df, tf, t, WINDOW[tf])
            if len(sl) >= 60:
                try:
                    tfs[tf] = analyze_tf(sl, tf)
                except Exception:  # noqa: BLE001
                    pass
        base = "1d" if kind == "iran" else ("15m" if "15m" in tfs else "1h")
        if base not in tfs:
            continue
        price = float(tfs[base]["df"]["close"].iloc[-1])
        if kind == "iran":
            from .run import iran_levels
            levels = iran_levels(tfs, 0.3 * (tfs["1d"]["atr_last"] or price * 0.01))
        else:
            if "1h" not in tfs:
                continue
            atr4 = tfs["4h"]["atr_last"] if "4h" in tfs and tfs["4h"]["atr_last"] else tfs["1h"]["atr_last"] * 2
            levels = sr_levels(tfs, 0.3 * atr4)
        asian = asian_range(tfs["15m"]["df"], t) if "15m" in tfs else None
        cands = []
        for style in styles:
            for d in ("long", "short"):
                try:
                    s = build_setup(symbol, kind, tfs, d, style, levels, price, t, asian)
                except Exception:  # noqa: BLE001
                    s = None
                if s:
                    s["score"] = round(s["technical"] + FUND_ASSUMED)
                    cands.append(s)
        if not cands:
            continue
        # same selection as live: best direction per symbol, one per style; near = best 55-69
        cands.sort(key=lambda c: (-c["score"], -c["rr"]))
        ok = [c for c in cands if c["score"] >= MIN_SCORE and c["rr"] >= MIN_RR]
        chosen = []
        if ok:
            d0, seen = ok[0]["direction"], set()
            for c in ok:
                if c["direction"] == d0 and c["style"] not in seen:
                    chosen.append((c, True))
                    seen.add(c["style"])
        else:
            nr = [c for c in cands if NEAR_MIN_SCORE <= c["score"] < MIN_SCORE and c["rr"] >= NEAR_MIN_RR]
            if nr:
                chosen.append((nr[0], False))
        for c, pub in chosen:
            key = (c["direction"], c["style"], pub)
            if open_until.get(key, 0) > t:      # an earlier identical idea is still live: skip duplicate
                continue
            c["created_ts"] = t
            c["expires_ts"] = t + EXPIRY_HOURS[c["style"]] * 3600
            if sim_from:
                c["sim_from_ts"] = sim_from(t)
            r = simulate(c, sim_df, 10 ** 10, MAX_HOLD_HOURS[c["style"]])
            end = r["closed_at"] or 10 ** 10
            if r["status"] in ("pending", "active", "tp1"):
                continue  # not resolved within the data: excluded (open at the end of history)
            open_until[key] = end
            out.append({"symbol": symbol, "kind": kind, "style": c["style"], "direction": c["direction"],
                        "score": c["score"], "bucket": score_bucket(c["score"]), "tags": c["tags"],
                        "published": pub, "status": r["status"], "result_r": r["result_r"], "t": t,
                        "rr": c["rr"]})
    return out


def agg(items: list[dict]) -> dict:
    filled = [x for x in items if x["status"] in FILLED and x["result_r"] is not None]
    rs = [x["result_r"] for x in filled]
    wins = [r for r in rs if r > 0]
    losses = [r for r in rs if r < 0]
    gl = -sum(losses)
    return {"signals": len(items), "n": len(filled),
            "trigger_rate": round(100 * len(filled) / len(items), 1) if items else None,
            "win_rate": round(100 * len(wins) / len(rs), 1) if rs else None,
            "avg_r": round(sum(rs) / len(rs), 3) if rs else None,
            "expectancy_r": round(sum(rs) / len(items), 3) if items else None,   # per signal, incl. unfilled
            "total_r": round(sum(rs), 2), "profit_factor": round(sum(wins) / gl, 2) if gl > 0 else None,
            "max_dd_r": max_drawdown(sorted(filled, key=lambda x: x["t"]))}


def max_drawdown(items: list[dict]) -> float | None:
    if not items:
        return None
    eq = peak = dd = 0.0
    for x in items:
        eq += x["result_r"]
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    return round(dd, 2)


def group(items: list[dict], keyfn) -> dict:
    g = defaultdict(list)
    for x in items:
        for k in keyfn(x):
            g[k].append(x)
    return {k: agg(v) for k, v in sorted(g.items())}


def report_steps(start: int, end: int, hours_utc=(4, 12), minute=30, weekdays_only=False) -> list[int]:
    d = datetime.fromtimestamp(start, timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    out = []
    while d.timestamp() < end:
        if not weekdays_only or d.weekday() < 5:
            for h in hours_utc:
                t = int(d.replace(hour=h, minute=minute).timestamp())
                if start <= t < end:
                    out.append(t)
        d += timedelta(days=1)
    return out


def main(days: int = 365, markets=("crypto", "forex", "iran")):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    t0 = time.time()
    now = int(time.time())
    start = now - days * 86400
    allres, coverage = [], {}
    if "crypto" in markets:
        for sym in CRYPTO:
            fr = {"15m": binance_range(sym, "15m", start - 10 * 86400, now),
                  "1h": binance_range(sym, "1h", start - 50 * 86400, now),
                  "4h": binance_range(sym, "4h", start - 110 * 86400, now),
                  "1d": binance_range(sym, "1d", start - 420 * 86400, now)}
            if fr["15m"] is None or fr["1h"] is None:
                coverage[sym] = "داده در دسترس نبود"
                continue
            res = run_symbol(sym, "crypto", fr, report_steps(start, now), ("intraday", "swing", "scalp"), "15m")
            allres += res
            coverage[sym] = f"{len(res)} سیگنال · intraday/swing/scalp · از {datetime.fromtimestamp(start, timezone.utc):%Y-%m-%d}"
            log.info("%s: %d signals (%.0fs)", sym, len(res), time.time() - t0)
    if "forex" in markets:
        for sym, meta in FOREX.items():
            h1 = src._yf_history(meta["yf"], "730d", "1h")
            d1 = src._yf_history(meta["yf"], "5y", "1d")
            if h1 is None or len(h1) < 500:
                coverage[sym] = "داده در دسترس نبود"
                continue
            fr = {"1h": h1, "4h": src.resample(h1, 14400), "1d": d1}
            st = max(start, int(h1["time"].iloc[0]) + 60 * 86400)
            res = run_symbol(sym, "forex", fr, report_steps(st, now, weekdays_only=True), ("swing",), "1h")
            allres += res
            coverage[sym] = f"{len(res)} سیگنال · فقط swing (M15 تاریخی کافی نیست) · از {datetime.fromtimestamp(st, timezone.utc):%Y-%m-%d}"
            log.info("%s: %d signals (%.0fs)", sym, len(res), time.time() - t0)
    if "iran" in markets:
        from .run import iran_sim_from
        for sym, meta in IRAN.items():
            df = iran.history(meta["key"])
            if df is None or len(df) < 400:
                coverage[sym] = "داده در دسترس نبود"
                continue
            fr = {"1d": df, "1w": iran.weekly(df)}
            steps = [int(t) + 8 * 3600 for t in df["time"] if int(t) >= now - max(days, 730) * 86400]
            # weekly bars are stamped with the first trading day of the week; only use closed weeks
            res = run_symbol(sym, "iran", fr, steps, ("daily",), "1d", sim_from=iran_sim_from)
            allres += res
            coverage[sym] = f"{len(res)} سیگنال · daily · {max(days, 730)} روز اخیر"
            log.info("%s: %d signals", sym, len(res))
            time.sleep(0.3)
    pub = [x for x in allres if x["published"]]
    out = {
        "generated": now, "days": days, "runtime_s": round(time.time() - t0, 1),
        "assumptions": {"fundamental_fixed": FUND_ASSUMED, "min_score": MIN_SCORE, "min_rr": MIN_RR,
                        "notes": [f"امتیاز فاندامنتال در بک‌تست ثابت {FUND_ASSUMED:g} از ۲۵ فرض شده (تاریخچه خبر/فاندینگ/DXY در دسترس نیست).",
                                  "ورود لیمیت در وسط ناحیه، نیمی در TP1 و انتقال حد ضرر به ورود؛ کارمزد و اسلیپیج لحاظ نشده.",
                                  "فارکس و طلا فقط سبک سوئینگ (داده M15 تاریخی یاهو فقط ۶۰ روز است).",
                                  "بازار ایران فقط کندل روزانه؛ ۲ سال اخیر.",
                                  "نتایج گذشته تضمین آینده نیست."]},
        "coverage": coverage,
        "overall": agg(pub), "overall_near": agg([x for x in allres if not x["published"]]),
        "by_tag": group(pub, lambda x: x["tags"]),
        "by_symbol": group(pub, lambda x: [x["symbol"]]),
        "by_style": group(pub, lambda x: [x["style"]]),
        "by_market": group(pub, lambda x: [x["kind"]]),
        "by_bucket": group(allres, lambda x: [x["bucket"]]),
        "by_direction": group(pub, lambda x: [x["direction"]]),
        "equity": [], "signals": len(allres),
    }
    eq = 0.0
    for x in sorted([p for p in pub if p["status"] in FILLED], key=lambda x: x["t"]):
        eq += x["result_r"]
        out["equity"].append([x["t"], round(eq, 2)])
    if len(out["equity"]) > 400:  # thin for the web chart
        k = len(out["equity"]) // 400 + 1
        out["equity"] = out["equity"][::k] + [out["equity"][-1]]
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    log.info("backtest written: %d signals, %d published, %.0fs", len(allres), len(pub), time.time() - t0)
    return out
