"""Historical walk-forward backtest of the live setup rules (v2 → v4).

Walk-forward: at every simulated report time the engine sees only candles that had closed by then,
builds setups with the exact live code (analyze_tf / build_setup / select), and the outcome is replayed
with the live tracker (limit at zone mid, half at TP1, stop to breakeven, expiry, max hold).

Coverage (limited by free data):
* crypto (Binance mirror): intraday (H1/M15), swing (H4/H1) and scalp (M15) at 04:30 & 12:30 UTC daily.
* forex & gold (Yahoo): swing only (Yahoo keeps 730 days of H1 but only 60 days of M15).
* Iran (tgju daily): daily style, one simulated report per trading day at 08:00 Tehran.
Fundamentals (news, funding, DXY, sentiment, bubble) have no reliable free history, so every backtest
setup gets a fixed fundamental score of FUND_ASSUMED; this is clearly labelled in the output.

v3: realistic round-trip costs (engine/costs.py) are subtracted from every result, and the same candidate
pool is replayed under the legacy v2 rules (gross and net of costs) and the current rules v3, split into
in-sample (older) and out-of-sample (most recent OOS_DAYS) periods, so the before/after is honest.

v4: the comparison is rules v3 vs rules v4 (both net of costs). For the v4 setups the same trades are also
replayed under alternative trade plans (the win-rate vs return frontier), split into six time folds
(stability), and summarised per segment (market:style, symbol, tag) as the prior of the learning loop.
Win rate in v4 = share of filled trades that reached TP1 (0.7R) before the stop; reaching the final
target is reported separately. Runs weekly and on the 1st of every month (GitHub Actions)."""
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
from . import rules as rl
from . import costs
from .net import get_json
from .review import score_bucket
from .ta.zones import asian_range
from .tracker import simulate
from .learning import segments as learn_segments
from . import trend_pullback as tp
import math

log = logging.getLogger("backtest")
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "backtest.json"
FUND_ASSUMED = 20.0
WINDOW = {"15m": 500, "1h": 1000, "4h": 600, "1d": 400, "1w": 300}
FILLED = {"win", "loss", "be", "closed_time"}
OOS_DAYS = 240          # most recent window kept out of sample (rules v3 were chosen on the older data)
MARKETS = ("crypto", "forex", "iran")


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
def _pick(cands: list[dict], mode: str) -> list[tuple[dict, bool]]:
    """Live selection for one symbol at one report time under rules `mode` ("v3" or "v4").
    Near = best 55+ idea when nothing qualifies."""
    key = "score"
    cands = sorted(cands, key=lambda c: (-c[key], -c["rr"]))
    ok = [c for c in cands if rl.publishable(c, key, version=mode)]
    chosen = []
    if ok:
        d0, seen = ok[0]["direction"], set()
        for c in ok:
            if c["direction"] == d0 and c["style"] not in seen:
                chosen.append((c, True))
                seen.add(c["style"])
    else:
        nr = [c for c in cands if NEAR_MIN_SCORE <= c[key] and c["rr"] >= NEAR_MIN_RR]
        if nr:
            chosen.append((nr[0], False))
    return chosen


NO_PLAN = object()
# trade plans replayed on the same v4 trades (win-rate vs return frontier); "p07_33" is the adopted plan
FRONTIER = {
    "half_struct": None,                                   # v3 plan: half at structural TP1, BE, rest TP2
    "p07_33": dict(rl.EXIT_V4),                            # adopted: 1/3 at 0.7R, BE, 2/3 to final target
    "p08_50": {"tp1_r": 0.8, "frac": 0.5, "be": True},
    "p10_50": {"tp1_r": 1.0, "frac": 0.5, "be": True},
    "be10": {"tp1_r": 1.0, "frac": 0.0, "be": True},       # no partial, BE after 1R, all to final target
    "full_tp2": {"tp1_r": 1.0, "frac": 0.0, "be": False},  # no partial, no BE: all to final target
}


def _sim_variant(c: dict, mode: str, sim_df, t: int, plan=NO_PLAN) -> tuple[dict, float | None, float | None]:
    """Returns (sim result, net R, gross R) with the entry mode / trade plan of rules `mode`
    (or an explicit trade plan for the frontier)."""
    sig = dict(c)
    rule = rl.rule_for(c["kind"], mode)
    sig["entry_mode"] = rule["entry"]
    sig["exit_plan"] = rule["exit"] if plan is NO_PLAN else plan
    if not sig["exit_plan"]:
        sig.pop("exit_plan", None)
    cp = sig.pop("cost_price", 0.0) or 0.0
    r = simulate(sig, sim_df, 10 ** 10, MAX_HOLD_HOURS[c["style"]])
    gross = r["result_r"]
    if gross is None:
        return r, None, None
    entry = r.get("fill_price") or c["entry"]
    risk = abs(entry - c["sl"])
    net = round(gross - (cp / risk if risk else 0.0), 2)
    return r, net, gross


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
                    s["score_v2"] = round(s["technical_v2"] + FUND_ASSUMED)
                    s["created_ts"] = t
                    s["expires_ts"] = t + EXPIRY_HOURS[s["style"]] * 3600
                    if sim_from:
                        s["sim_from_ts"] = sim_from(t)
                    cands.append(s)
        if not cands:
            continue
        for mode in ("v3", "v4"):
            for c, pub in _pick(cands, mode):
                key = (mode, c["direction"], c["style"], pub)
                if open_until.get(key, 0) > t:      # an earlier identical idea is still live: skip duplicate
                    continue
                r, net, gross = _sim_variant(c, mode, sim_df, t)
                if r["status"] in ("pending", "active", "tp1"):
                    continue  # not resolved within the data: excluded (open at the end of history)
                open_until[key] = r["closed_at"] or 10 ** 10
                sc = c["score"]
                rec = {"mode": mode, "symbol": symbol, "kind": kind, "style": c["style"],
                       "direction": c["direction"], "score": sc, "bucket": score_bucket(sc), "tags": c["tags"],
                       "published": pub, "status": r["status"], "result_r": net, "gross_r": gross, "t": t,
                       "rr": c["rr"], "cost_r": c.get("cost_r"),
                       "tp1_hit": bool(r.get("tp1_at")) or r["status"] == "win", "momentum": (c.get("momentum") or {}).get("count")}
                if mode == "v4" and pub and r["status"] in FILLED and kind != "iran":
                    fr = {}
                    for name, plan in FRONTIER.items():
                        rr_, n_, _ = _sim_variant(c, mode, sim_df, t, plan)
                        if rr_["status"] in FILLED and n_ is not None:
                            fr[name] = [n_, bool(rr_.get("tp1_at")) or rr_["status"] == "win", rr_["status"] == "win"]
                    rec["fr"] = fr
                out.append(rec)
    return out


def agg(items: list[dict], field: str = "result_r") -> dict:
    filled = [x for x in items if x["status"] in FILLED and x.get(field) is not None]
    rs = [x[field] for x in filled]
    wins = [r for r in rs if r > 0]
    losses = [r for r in rs if r < 0]
    gl = -sum(losses)
    return {"signals": len(items), "n": len(filled),
            "trigger_rate": round(100 * len(filled) / len(items), 1) if items else None,
            "win_rate": round(100 * len(wins) / len(rs), 1) if rs else None,
            "tp1_rate": round(100 * sum(1 for x in filled if x.get("tp1_hit")) / len(rs), 1) if rs else None,
            "tp2_rate": round(100 * sum(1 for x in filled if x["status"] == "win") / len(rs), 1) if rs else None,
            "sd_r": round(math.sqrt(sum((r - sum(rs) / len(rs)) ** 2 for r in rs) / (len(rs) - 1)), 3) if len(rs) > 1 else None,
            "avg_r": round(sum(rs) / len(rs), 3) if rs else None,
            "expectancy_r": round(sum(rs) / len(items), 3) if items else None,   # per signal, incl. unfilled
            "total_r": round(sum(rs), 2), "profit_factor": round(sum(wins) / gl, 2) if gl > 0 else None,
            "max_dd_r": max_drawdown(sorted(filled, key=lambda x: x["t"]), field)}


def max_drawdown(items: list[dict], field: str = "result_r") -> float | None:
    if not items:
        return None
    eq = peak = dd = 0.0
    for x in items:
        eq += x[field]
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    return round(dd, 2)


def group(items: list[dict], keyfn) -> dict:
    g = defaultdict(list)
    for x in items:
        for k in keyfn(x):
            g[k].append(x)
    return {k: agg(v) for k, v in sorted(g.items())}


def run_shadow_trend(symbol: str, kind: str, frames: dict, start: int) -> list[dict]:
    """v4 shadow setup (H4 trend pullback, 2MAAOS-style): every signal since `start`, one position per symbol
    at a time, replayed on H1 with the live tracker's trailing-stop model, net of costs."""
    h4, h1 = frames.get("4h"), frames.get("1h")
    if h4 is None or h1 is None:
        return []
    out, busy_until = [], 0
    for sg in tp.signals(h4, symbol, kind):
        if sg["entry_ts"] < start or sg["entry_ts"] < busy_until:
            continue
        s = tp.make_setup(sg, symbol, kind, symbol, 8, costs.cost_price(symbol, kind, sg["entry"]), sg["entry_ts"])
        cp = s.pop("cost_price")
        r = simulate({**s, "cost_price": cp}, h1, 10 ** 10, MAX_HOLD_HOURS["trend"])
        if r["status"] not in FILLED:
            break                      # still open at the end of the data
        busy_until = r["closed_at"] + tp.COOL_BARS * tp.H4
        out.append({"mode": "shadow", "symbol": symbol, "kind": kind, "style": "trend", "direction": s["direction"],
                    "t": sg["entry_ts"], "status": r["status"], "result_r": r["result_r"], "published": False,
                    "tags": ["trend"], "shadow": True, "tp1_hit": (r["result_r"] or 0) > 0})
    return out


def compare_table(allres: list[dict], oos_from: int) -> dict:
    """{variant: {period: {market: agg}}} for rules v3 and v4 (net of costs), published setups only."""
    out = {}
    for name, mode, field in (("v3_net", "v3", "result_r"), ("v4_net", "v4", "result_r")):
        pub = [x for x in allres if x["mode"] == mode and x["published"]]
        out[name] = {}
        for period, sel in (("all", lambda x: True), ("is", lambda x: x["t"] < oos_from),
                            ("oos", lambda x: x["t"] >= oos_from)):
            items = [x for x in pub if sel(x)]
            out[name][period] = {"all": agg(items, field),
                                 **{m: agg([x for x in items if x["kind"] == m], field) for m in MARKETS}}
    return out


def frontier_table(allres: list[dict], oos_from: int) -> dict:
    """{plan: {period: {market: stats}}} — the same v4 trades replayed under each trade plan."""
    pub = [x for x in allres if x["mode"] == "v4" and x["published"] and x.get("fr")]
    out = {}
    for name in FRONTIER:
        out[name] = {}
        for period, sel in (("all", lambda x: True), ("is", lambda x: x["t"] < oos_from),
                            ("oos", lambda x: x["t"] >= oos_from)):
            out[name][period] = {}
            for m in ("all", "crypto", "forex"):
                its = [x for x in pub if sel(x) and (m == "all" or x["kind"] == m) and name in x["fr"]]
                rs = [x["fr"][name][0] for x in its]
                w = [r for r in rs if r > 0]
                gl = -sum(r for r in rs if r < 0)
                eq = pk = dd = 0.0
                for r in rs:
                    eq += r
                    pk = max(pk, eq)
                    dd = max(dd, pk - eq)
                out[name][period][m] = {
                    "n": len(rs), "tp1_rate": round(100 * sum(x["fr"][name][1] for x in its) / len(rs), 1) if rs else None,
                    "win_rate": round(100 * len(w) / len(rs), 1) if rs else None,
                    "tp2_rate": round(100 * sum(x["fr"][name][2] for x in its) / len(rs), 1) if rs else None,
                    "avg_r": round(sum(rs) / len(rs), 3) if rs else None,
                    "profit_factor": round(sum(w) / gl, 2) if gl > 0 else None, "max_dd_r": round(dd, 2)}
    return out


def fold_table(items: list[dict], start: int, end: int, k: int = 6) -> list[dict]:
    """Walk-forward stability: the published v4 results split into k equal time folds."""
    out = []
    step = (end - start) / k
    for i in range(k):
        a, b = start + i * step, start + (i + 1) * step
        its = [x for x in items if a <= x["t"] < b]
        out.append({"from": int(a), "to": int(b), "all": agg(its),
                    **{m: agg([x for x in its if x["kind"] == m]) for m in ("crypto", "forex")}})
    return out


def segment_table(items: list[dict]) -> dict:
    """Prior for the learning loop: stats per type:<market>:<style>, sym:<symbol>, tag:<tag>."""
    g = defaultdict(list)
    for x in items:
        for k in learn_segments(x):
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


RULE_NOTES = {
    "adopted": [
        "v4 · کریپتو: فیلتر هم‌جهتی مومنتوم — حداقل ۳ از ۴ نشانه با جهت ستاپ هم‌سو باشد: بازده ۳ روزه، بازده ۱۴ روزه، قیمت نسبت به VWAP هفتگی و شکست ساختار (BOS). هر چهار نشانه هم در داده آموزش و هم در آزمون رابطه مثبت با نتیجه داشتند (مومنتوم سری زمانی: Moskowitz و همکاران ۲۰۱۲؛ Liu و Tsyvinski ۲۰۲۱).",
        "v4 · فارکس/طلا: فیلتر نوسان از صدک ۴۰ به صدک ۶۰ ATR (در هر دو دوره بهتر).",
        "v4 · برنامه معامله کریپتو و فارکس/طلا: TP1 در ۰٫۷R (بستن یک‌سوم)، انتقال حد ضرر به نقطه ورود، دوسوم باقی‌مانده تا هدف نهایی (R:R نهایی همچنان ≥ ۲). بالاترین نرخ برد که انتظار سود آن در هر دو دوره مثبت ماند.",
        "v4 · فاندینگ شلوغ دیگر امتیاز کم نمی‌کند (در داده ۲ ساله، سمت شلوغ نتیجه بهتری داشت) و فقط به‌عنوان اطلاع نمایش داده می‌شود.",
        "v4 · یادگیری خودکار: تخمین بیزی نرخ برد و انتظار سود هر نوع ستاپ و هر نماد از نتایج زنده با پیش‌فرض بک‌تست؛ تنظیم امتیاز محدود (±۶ هر بخش، ±۱۰ کل) و خاموشی خودکار بخشی که لبه آن منفی شود.",
        "از v3 حفظ شد: ورود تأییدی M15 برای کریپتو، حذف اسکالپ، سقف هزینه ۰٫۲R، ATR ≥ صدک ۴۰ کریپتو، آستانه ۵۵ کریپتو و ۷۰ فارکس، ایران فقط خرید.",
    ],
    "rejected": [
        "فاندینگ معکوس (خرید در فاندینگ منفی/فروش در فاندینگ شلوغ): خلاف داده بود؛ سمت شلوغ بهتر عمل کرد.",
        "هم‌پوشانی با سقف/کف روز و هفته قبل: در آموزش عالی، در آزمون منفی (ناپایدار).",
        "اعداد رُند داخل ناحیه (Osler): نمونه خیلی کم و نتیجه متناقض بین دو دوره.",
        "قیمت پایین‌تر از VWAP («خرید ارزان»): رابطه منفی در هر دو دوره (مومنتوم بهتر از بازگشت به میانگین بود).",
        "افزودن ۶ کوین دیگر (DOGE، ADA، LINK، AVAX، LTC، DOT) به واچ‌لیست: در آزمون منفی بودند؛ فقط برای سنجش پایداری قوانین استفاده شدند.",
        "TP1 در ۱R با بستن نصف (۵۰٪ در ۱R): نرخ برد ~۵۰٪ ولی انتظار منفی در آزمون کریپتو.",
        "TP1 در ۰٫۸R با بستن نصف: نرخ برد ~۵۷٪ ولی انتظار داخل نمونه منفی.",
        "خروج کامل در هدف نهایی (بدون بستن بخشی): بیشترین انتظار سود ولی نرخ برد ~۳۷٪ — به‌عنوان گزینه در جدول «گزینه‌های مدیریت معامله» نمایش داده می‌شود.",
        "فارکس: فیلتر مومنتوم در آموزش منفی و در آزمون مثبت بود (وابسته به دوره) — اعمال نشد.",
        "ایران: حتی با فیلتر مومنتوم ۳۰ روزه و بدون سقف هزینه، در هر دو دوره زیان‌ده؛ همچنان فقط «زیر نظر».",
        "از v3: فیلتر سشن، هم‌جهتی D/H4/H1، فیلتر ADX/شیب EMA، RSI اشباع، فقط ناحیه دست‌نخورده، آستانه بالاتر کریپتو.",
    ],
}


def main(days: int = 730, markets=("crypto", "forex", "iran")):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    t0 = time.time()
    now = int(time.time())
    start = now - days * 86400
    oos_from = now - OOS_DAYS * 86400
    allres, coverage, shadow = [], {}, []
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
            try:
                shadow += run_shadow_trend(sym, "crypto", fr, start)
            except Exception as e:  # noqa: BLE001
                log.exception("shadow trend %s failed: %r", sym, e)
            coverage[sym] = f"{sum(1 for x in res if x['mode'] == rl.RULES_VERSION)} سیگنال {rl.RULES_VERSION} · intraday/swing/scalp · از {datetime.fromtimestamp(start, timezone.utc):%Y-%m-%d}"
            log.info("%s: %d records (%.0fs)", sym, len(res), time.time() - t0)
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
            try:
                shadow += run_shadow_trend(sym, "forex", fr, st)
            except Exception as e:  # noqa: BLE001
                log.exception("shadow trend %s failed: %r", sym, e)
            coverage[sym] = f"{sum(1 for x in res if x['mode'] == rl.RULES_VERSION)} سیگنال {rl.RULES_VERSION} · فقط swing (M15 تاریخی کافی نیست) · از {datetime.fromtimestamp(st, timezone.utc):%Y-%m-%d}"
            log.info("%s: %d records (%.0fs)", sym, len(res), time.time() - t0)
    if "iran" in markets:
        from .run import iran_sim_from
        for sym, meta in IRAN.items():
            df = iran.history(meta["key"])
            if df is None or len(df) < 400:
                coverage[sym] = "داده در دسترس نبود"
                continue
            fr = {"1d": df, "1w": iran.weekly(df)}
            steps = [int(t) + 8 * 3600 for t in df["time"] if int(t) >= now - max(days, 730) * 86400]
            res = run_symbol(sym, "iran", fr, steps, ("daily",), "1d", sim_from=iran_sim_from)
            allres += res
            coverage[sym] = f"{sum(1 for x in res if x['mode'] == rl.RULES_VERSION)} سیگنال {rl.RULES_VERSION} · daily · {max(days, 730)} روز اخیر"
            log.info("%s: %d records", sym, len(res))
            time.sleep(0.3)
    cur = [x for x in allres if x["mode"] == rl.RULES_VERSION]
    pub = [x for x in cur if x["published"]]
    oos = [x for x in pub if x["t"] >= oos_from]
    out = {
        "generated": now, "days": days, "runtime_s": round(time.time() - t0, 1),
        "rules_version": rl.RULES_VERSION, "rules": rl.describe(), "rule_notes": RULE_NOTES,
        "split": {"oos_from": oos_from, "oos_days": OOS_DAYS},
        "win_rate_definition": "نرخ برد (v4) = درصد معاملات پرشده‌ای که پیش از خوردن حد ضرر به TP1 (۰٫۷R) رسیدند. پس از TP1 یک‌سوم حجم بسته و حد ضرر به نقطه ورود منتقل می‌شود، پس این معاملات با سود (کوچک یا بزرگ) بسته می‌شوند. «رسیدن به هدف نهایی» جداگانه گزارش می‌شود.",
        "assumptions": {"fundamental_fixed": FUND_ASSUMED, "min_score": MIN_SCORE, "min_rr": MIN_RR,
                        "costs": costs.describe(),
                        "notes": [f"امتیاز فاندامنتال در بک‌تست ثابت {FUND_ASSUMED:g} از ۲۵ فرض شده (تاریخچه خبر/DXY در دسترس نیست).",
                                  "هزینه‌های واقعی (کارمزد، اسپرد، اسلیپیج) از همه نتایج کم شده است: " + " · ".join(costs.describe()),
                                  f"قوانین روی داده قدیمی‌تر انتخاب شدند؛ {OOS_DAYS} روز اخیر «خارج از نمونه» است و جداگانه گزارش می‌شود.",
                                  "کریپتو: ورود پس از تأیید M15؛ فارکس/طلا و ایران: لیمیت در وسط ناحیه.",
                                  "برنامه معامله v4: یک‌سوم در ۰٫۷R، حد ضرر به ورود، بقیه تا هدف نهایی. v3: نیمی در TP1 ساختاری.",
                                  "جدول گزینه‌های مدیریت معامله همان معاملات v4 را با برنامه‌های خروج دیگر بازپخش می‌کند (حذف تکراری‌ها بر اساس نتیجه برنامه اصلی).",
                                  "فارکس و طلا فقط سبک سوئینگ (داده M15 تاریخی یاهو فقط ۶۰ روز است).",
                                  "بازار ایران فقط کندل روزانه؛ ۲ سال اخیر.",
                                  "نمونه‌ها کوچک‌اند و نتایج گذشته تضمین آینده نیست."]},
        "coverage": coverage,
        "overall": agg(pub), "overall_near": agg([x for x in cur if not x["published"]]),
        "overall_is": agg([x for x in pub if x["t"] < oos_from]), "overall_oos": agg(oos),
        "compare": compare_table(allres, oos_from),
        "frontier": frontier_table(allres, oos_from), "frontier_adopted": "p07_33",
        "folds": fold_table(pub, start, now),
        "by_segment": {**segment_table(pub), **segment_table(shadow)},
        "shadow_trend": {
            "note": "ستاپ آزمایشی «روند + پولبک H4» (برگرفته از 2MAAOS در geraked/metatrader5، MIT، بدون گرید): در حالت سایه پیگیری می‌شود و منتشر نمی‌شود. برد = معامله با سود خالص > ۰ (خروج با حد ضرر متحرک، بدون هدف ثابت).",
            **{period: {"all": agg(its), "crypto": agg([x for x in its if x["kind"] == "crypto"]),
                        "forex": agg([x for x in its if x["kind"] == "forex"])}
               for period, its in (("is", [x for x in shadow if x["t"] < oos_from]),
                                   ("oos", [x for x in shadow if x["t"] >= oos_from]), ("all", shadow))},
            "by_symbol": group(shadow, lambda x: [x["symbol"]])},
        "by_tag": group(pub, lambda x: x["tags"]),
        "by_symbol": group(pub, lambda x: [x["symbol"]]),
        "by_style": group(pub, lambda x: [x["style"]]),
        "by_market": group(pub, lambda x: [x["kind"]]),
        "by_bucket": group(cur, lambda x: [x["bucket"]]),
        "by_direction": group(pub, lambda x: [x["direction"]]),
        "equity": [], "equity_prev": [], "signals": len(cur),
    }
    for key, items in (("equity", pub), ("equity_prev", [x for x in allres if x["mode"] == "v3" and x["published"]])):
        eq = 0.0
        for x in sorted([p for p in items if p["status"] in FILLED and p["result_r"] is not None], key=lambda x: x["t"]):
            eq += x["result_r"]
            out[key].append([x["t"], round(eq, 2)])
        if len(out[key]) > 400:  # thin for the web chart
            k = len(out[key]) // 400 + 1
            out[key] = out[key][::k] + [out[key][-1]]
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    log.info("backtest written: %d %s signals, %d published, %.0fs", len(cur), rl.RULES_VERSION, len(pub), time.time() - t0)
    return out
