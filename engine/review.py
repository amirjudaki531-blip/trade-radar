"""Daily self-review ("بازبینی تحلیل‌های دیروز").

Every analysis run stores a snapshot of what it predicted (published setups,
near setups, per-symbol/timeframe bias calls and key levels). The review
re-grades every snapshot of the last 30 days against H1 candles (stateless,
so late outcomes are picked up), builds rolling 7/30-day accuracy per
category, writes Persian lessons, and derives a bounded score adjustment per
setup category that is fed back into scoring."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd

from .config import MAX_HOLD_HOURS
from .tracker import simulate

TEH = ZoneInfo("Asia/Tehran")
DAY = 86400
WINDOW_DAYS = 30
KEEP_DAYS = 35
MIN_SAMPLES = 10
ADJ_CAP = 10.0
ADJ_PER_R = 8.0          # points per 1R of average expectancy
FINAL = {"win", "loss", "be", "closed_time", "expired", "missed", "invalid"}
FILLED_FINAL = {"win", "loss", "be", "closed_time"}
TAG_FA = {"ob": "اوردربلاک", "fvg": "FVG", "sd": "عرضه/تقاضا", "sr": "حمایت/مقاومت",
          "sweep": "جمع‌آوری نقدینگی", "bos": "پولبک به شکست ساختار (BOS)"}
SESSION_FA = {"asia": "آسیا", "london": "لندن", "ny": "نیویورک", "off": "خارج از سشن"}
STYLE_FA = {"intraday": "روزانه", "swing": "سوئینگ", "scalp": "اسکالپ M15", "daily": "سوئینگ روزانه (ایران)"}
MARKET_FA = {"crypto": "کریپتو", "forex": "فارکس و طلا", "iran": "بازار ایران"}
BT_WEIGHT = 0.5          # backtest-seeded adjustments count half as much as live results


def market_of(symbol: str) -> str:
    return "iran" if symbol.startswith("IR_") else "crypto" if symbol.endswith("USDT") else "forex"
TF_LIST = ("D1", "H4", "H1")


# ------------------------------------------------------------------ helpers
def session_of(ts: int) -> str:
    h = datetime.fromtimestamp(ts, timezone.utc).hour
    if 0 <= h < 8:
        return "asia"
    if 8 <= h < 13:
        return "london"
    if 13 <= h < 22:
        return "ny"
    return "off"


def score_bucket(score: float) -> str:
    if score >= 85:
        return "85+"
    if score >= 75:
        return "75-84"
    if score >= 65:
        return "65-74"
    return "55-64"


def tehran_date(ts: int) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).astimezone(TEH).strftime("%Y-%m-%d")


def yesterday_bounds(now_ts: int) -> tuple[int, int, str]:
    today = datetime.fromtimestamp(now_ts, timezone.utc).astimezone(TEH).replace(hour=0, minute=0, second=0,
                                                                                  microsecond=0)
    y = today - timedelta(days=1)
    return int(y.timestamp()), int(today.timestamp()), y.strftime("%Y-%m-%d")


# ------------------------------------------------------------------ snapshot
def make_snapshot(now_ts: int, published: list[dict], near: list[dict], summaries: list[dict],
                  bias_atr: dict) -> dict:
    keys = ("symbol", "kind", "direction", "style", "entry", "entry_low", "entry_high", "sl", "tp1", "tp2",
            "rr", "score", "technical", "fundamental", "tags", "zone_type", "created_ts", "expires_ts", "decimals",
            "sim_from_ts", "entry_mode", "cost_price", "confirm_level")
    setups = [{**{k: s.get(k) for k in keys}, "id": s.get("id"), "published": True} for s in published]
    setups += [{**{k: s.get(k) for k in keys}, "published": False,
                "id": f"near-{s['symbol']}-{now_ts}-{s['style'][0]}{s['direction'][0]}"} for s in near]
    biases, levels = [], []
    for s in summaries:
        if "error" in s or not s.get("market_open") or s.get("kind") == "iran":  # Iran: daily bars only
            continue
        a = bias_atr.get(s["symbol"], {})
        for tf in TF_LIST:
            if tf in s.get("bias", {}):
                biases.append({"symbol": s["symbol"], "tf": tf, "bias": s["bias"][tf], "price": s["price"],
                               "atr_h1": a.get("h1"), "atr_h4": a.get("h4")})
        levels.append({"symbol": s["symbol"], "price": s["price"], "support": s.get("support"),
                       "resistance": s.get("resistance"), "atr_h1": a.get("h1")})
    return {"ts": now_ts, "setups": setups, "biases": biases, "levels": levels}


def add_snapshot(pred: dict, snap: dict, now_ts: int) -> dict:
    snaps = [s for s in pred.get("snapshots", []) if s["ts"] >= now_ts - KEEP_DAYS * DAY and s["ts"] != snap["ts"]]
    snaps.append(snap)
    return {"snapshots": sorted(snaps, key=lambda s: s["ts"])}


# ------------------------------------------------------------------ grading
def grade_setup(s: dict, df: pd.DataFrame | None, now_ts: int) -> dict:
    g = {"id": s["id"], "symbol": s["symbol"], "kind": s.get("kind") or market_of(s["symbol"]),
         "direction": s["direction"], "style": s["style"],
         "published": s["published"], "score": s["score"], "tags": s.get("tags") or [s.get("zone_type")],
         "created_ts": s["created_ts"], "session": session_of(s["created_ts"]),
         "bucket": score_bucket(s["score"]), "status": "no_data", "triggered": None,
         "result_r": None, "mfe_r": None, "mae_r": None, "final": False}
    if df is None or not len(df):
        return g
    sim = simulate(s, df, now_ts, MAX_HOLD_HOURS.get(s["style"], 48))
    g.update(status=sim["status"], result_r=sim["result_r"], final=sim["status"] in FINAL,
             triggered=sim["filled_at"] is not None, filled_at=sim["filled_at"], closed_at=sim["closed_at"])
    if sim["filled_at"]:
        end = sim["closed_at"] or now_ts
        seg = df[(df["time"] >= sim["filled_at"]) & (df["time"] <= end)]
        risk = abs(s["entry"] - s["sl"])
        if len(seg) and risk > 0:
            if s["direction"] == "long":
                mfe, mae = seg["high"].max() - s["entry"], s["entry"] - seg["low"].min()
            else:
                mfe, mae = s["entry"] - seg["low"].min(), seg["high"].max() - s["entry"]
            g["mfe_r"] = round(max(0.0, float(mfe)) / risk, 2)
            g["mae_r"] = round(min(1.0, max(0.0, float(mae)) / risk), 2) if sim["status"] != "loss" else 1.0
    return g


def _price_at(df: pd.DataFrame, ts: int) -> float | None:
    done = df[df["time"] + 3600 <= ts]
    return float(done["close"].iloc[-1]) if len(done) else None


def grade_bias(b: dict, df: pd.DataFrame | None, snap_ts: int, now_ts: int, horizon: int = DAY) -> dict:
    g = {**b, "ts": snap_ts, "result": "pending", "move": None}
    if df is None or now_ts < snap_ts + horizon:
        return g
    p1 = _price_at(df, snap_ts + horizon)
    if p1 is None or b["price"] is None:
        g["result"] = "no_data"
        return g
    move = p1 - b["price"]
    g["move"] = move
    g["move_pct"] = round(move / b["price"] * 100, 3) if b["price"] else None
    atr1 = b.get("atr_h1") or abs(b["price"]) * 0.002
    atr4 = b.get("atr_h4") or 2 * atr1
    if b["bias"] == "range":
        g["result"] = "correct" if abs(move) <= atr4 else "wrong"
    elif abs(move) < 0.1 * atr1:
        g["result"] = "flat"
    else:
        up = move > 0
        g["result"] = "correct" if (up == (b["bias"] == "bull")) else "wrong"
    return g


def grade_level(l: dict, df: pd.DataFrame | None, snap_ts: int, now_ts: int, horizon: int = DAY) -> list[dict]:
    out = []
    if df is None or now_ts < snap_ts + horizon:
        return out
    seg = df[(df["time"] >= snap_ts) & (df["time"] + 3600 <= snap_ts + horizon)]
    if not len(seg):
        return out
    atr = l.get("atr_h1") or abs(l["price"]) * 0.002
    for kind in ("support", "resistance"):
        lv = l.get(kind)
        if lv is None:
            continue
        if kind == "support":
            touched = bool((seg["low"] <= lv + 0.15 * atr).any())
            broken = bool((seg["close"] < lv - 0.25 * atr).any())
        else:
            touched = bool((seg["high"] >= lv - 0.15 * atr).any())
            broken = bool((seg["close"] > lv + 0.25 * atr).any())
        res = "broken" if broken else "held" if touched else "untested"
        out.append({"symbol": l["symbol"], "kind": kind, "level": lv, "ts": snap_ts, "result": res})
    return out


# ------------------------------------------------------------------ aggregation
def agg_setups(items: list[dict]) -> dict:
    res = [g for g in items if g["final"] and g["status"] in FILLED_FINAL and g["result_r"] is not None]
    trig_known = [g for g in items if g["final"] or g["triggered"]]
    wins = [g for g in res if g["result_r"] > 0]
    rs = [g["result_r"] for g in res]
    return {"n": len(items), "resolved": len(res), "wins": len(wins),
            "win_rate": round(100 * len(wins) / len(res), 1) if res else None,
            "avg_r": round(sum(rs) / len(rs), 2) if rs else None,
            "trigger_rate": round(100 * sum(1 for g in trig_known if g["triggered"]) / len(trig_known), 1)
            if trig_known else None}


def agg_binary(items: list[dict], good: str, bad: tuple[str, ...]) -> dict:
    c = sum(1 for x in items if x["result"] == good)
    w = sum(1 for x in items if x["result"] in bad)
    return {"n": c + w, "correct": c, "accuracy": round(100 * c / (c + w), 1) if c + w else None}


def categorize(setups: list[dict]) -> dict:
    cats: dict[str, dict[str, list]] = {d: defaultdict(list) for d in
                                        ("type", "symbol", "session", "style", "bucket", "source", "market")}
    for g in setups:
        for t in g["tags"]:
            cats["type"][t].append(g)
        cats["symbol"][g["symbol"]].append(g)
        cats["session"][g["session"]].append(g)
        cats["style"][g["style"]].append(g)
        cats["bucket"][g["bucket"]].append(g)
        cats["source"]["published" if g["published"] else "near"].append(g)
        cats["market"][g.get("kind") or market_of(g["symbol"])].append(g)
    return cats


def compute_adjustments(setups_30: list[dict], backtest: dict | None = None) -> dict:
    """Bounded per-category (setup type tag) score adjustment. Live results win once a tag has
    MIN_SAMPLES closed setups; before that, a tag is seeded from the historical backtest (labelled
    source="backtest", half weight, same ±cap)."""
    by_tag = categorize(setups_30)["type"]
    bt = (backtest or {}).get("by_tag") or {}
    out = {}
    for tag in TAG_FA:
        a = agg_setups(by_tag.get(tag, []))
        if a["resolved"] >= MIN_SAMPLES and a["avg_r"] is not None:
            pts = max(-ADJ_CAP, min(ADJ_CAP, round(ADJ_PER_R * a["avg_r"], 1)))
            out[tag] = {"points": pts, "active": True, "source": "live", **a}
        elif tag in bt and (bt[tag].get("n") or 0) >= 3 * MIN_SAMPLES and bt[tag].get("avg_r") is not None:
            pts = max(-ADJ_CAP, min(ADJ_CAP, round(ADJ_PER_R * BT_WEIGHT * bt[tag]["avg_r"], 1)))
            out[tag] = {"points": pts, "active": True, "source": "backtest", **a,
                        "bt_n": bt[tag]["n"], "bt_avg_r": bt[tag]["avg_r"], "bt_win_rate": bt[tag].get("win_rate")}
        else:
            out[tag] = {"points": 0.0, "active": False, "source": None, **a}
    return out


def apply_adjustment(setup: dict, adjustments: dict) -> dict:
    parts = {t: adjustments[t]["points"] for t in (setup.get("tags") or [])
             if t in adjustments and adjustments[t]["active"] and adjustments[t]["points"]}
    total = max(-ADJ_CAP, min(ADJ_CAP, sum(parts.values())))
    setup["adjustment"] = {"total": round(total, 1), "parts": parts}
    setup["score_raw"] = setup["score"]
    setup["score"] = int(round(max(0, min(100, setup["score"] + total))))
    return setup


# ------------------------------------------------------------------ lessons
def lessons(card: dict, cats30: dict, bias30: dict, levels30: dict, adjustments: dict) -> list[str]:
    L = []
    ys = card["setups"]
    if ys["n"]:
        L.append(f"دیروز {ys['n']} ستاپ ({card['published_n']} منتشرشده، {card['near_n']} نزدیک) ثبت شد؛ "
                 f"{card['triggered_n']} مورد فعال شد، {card['tp_n']} مورد به TP1 رسید و {card['sl_n']} مورد حد ضرر خورد.")
    else:
        L.append("دیروز ستاپی برای بازبینی ثبت نشده بود.")
    bt = card["bias_by_tf"]
    parts = [f"{tf}: {v['accuracy']}٪ ({v['n']})" for tf, v in bt.items() if v["n"]]
    if parts:
        L.append("دقت پیش‌بینی جهت روز بعد — " + " | ".join(parts) + ".")
    if card["levels"]["n"]:
        L.append(f"از سطوح کلیدی تست‌شده دیروز، {card['levels']['accuracy']}٪ نگه داشتند.")
    ranked = [(t, a) for t, a in ((t, agg_setups(v)) for t, v in cats30["type"].items()) if a["resolved"] >= 5]
    if ranked:
        ranked.sort(key=lambda x: x[1]["avg_r"])
        worst, best = ranked[0], ranked[-1]
        if best[1]["avg_r"] > 0:
            L.append(f"بهترین نوع ستاپ در ۳۰ روز: {TAG_FA.get(best[0], best[0])} با میانگین {best[1]['avg_r']:+.2f}R "
                     f"و نرخ برد {best[1]['win_rate']}٪ ({best[1]['resolved']} نمونه).")
        if worst[0] != best[0] and worst[1]["avg_r"] < 0.1:
            L.append(f"ضعیف‌ترین نوع ستاپ: {TAG_FA.get(worst[0], worst[0])} با میانگین {worst[1]['avg_r']:+.2f}R "
                     f"({worst[1]['resolved']} نمونه) — با احتیاط بیشتری به آن نگاه کنید.")
    else:
        L.append(f"هنوز نمونه کافی برای مقایسه انواع ستاپ وجود ندارد (حداقل ۵ ستاپ بسته‌شده در هر دسته؛ "
                 f"تنظیم امتیاز از {MIN_SAMPLES} نمونه فعال می‌شود).")
    act = {t: a for t, a in adjustments.items() if a["active"] and a["points"]}
    if act:
        L.append("تنظیم خودکار امتیاز فعال: " + "، ".join(
            f"{TAG_FA[t]} {a['points']:+g}" + (" (از بک‌تست)" if a.get("source") == "backtest" else "")
            for t, a in act.items()) + ".")
    trig = agg_setups([g for v in cats30["source"].values() for g in v])["trigger_rate"]
    if trig is not None and trig < 35:
        L.append(f"فقط {trig}٪ ستاپ‌ها در ۳۰ روز فعال شدند؛ نواحی ورود اغلب از قیمت دور بوده‌اند.")
    bks = {k: agg_setups(v) for k, v in cats30["bucket"].items()}
    hi = [bks[k] for k in ("75-84", "85+") if k in bks and bks[k]["resolved"] >= 5]
    lo = [bks[k] for k in ("55-64", "65-74") if k in bks and bks[k]["resolved"] >= 5]
    if hi and lo:
        hi_r = sum(x["avg_r"] * x["resolved"] for x in hi) / sum(x["resolved"] for x in hi)
        lo_r = sum(x["avg_r"] * x["resolved"] for x in lo) / sum(x["resolved"] for x in lo)
        if hi_r < lo_r:
            L.append("هشدار: ستاپ‌های با امتیاز بالاتر بهتر از امتیاز پایین‌تر عمل نکرده‌اند؛ وزن‌دهی امتیاز نیاز به بازنگری دارد.")
        else:
            L.append(f"امتیاز بالاتر با نتیجه بهتر همراه بوده است ({hi_r:+.2f}R در برابر {lo_r:+.2f}R).")
    tfb = {tf: v for tf, v in bias30.items() if v["n"] >= 10}
    if tfb:
        best_tf = max(tfb.items(), key=lambda x: x[1]["accuracy"])
        L.append(f"قابل‌اتکاترین بایاس ۳۰ روزه: {best_tf[0]} با دقت {best_tf[1]['accuracy']}٪.")
    if levels30["n"] >= 10:
        L.append(f"نرخ نگه‌داشتن سطوح کلیدی در ۳۰ روز: {levels30['accuracy']}٪ ({levels30['n']} تست).")
    return L


# ------------------------------------------------------------------ main entry
def run_review(pred: dict, candles_h1: dict[str, pd.DataFrame], now_ts: int, backtest: dict | None = None) -> dict:
    snaps = [s for s in pred.get("snapshots", []) if s["ts"] >= now_ts - WINDOW_DAYS * DAY]
    setups, biases, levels = [], [], []
    for sn in snaps:
        for s in sn["setups"]:
            setups.append(grade_setup(s, candles_h1.get(s["symbol"]), now_ts))
        for b in sn["biases"]:
            biases.append(grade_bias(b, candles_h1.get(b["symbol"]), sn["ts"], now_ts))
        for l in sn["levels"]:
            levels += grade_level(l, candles_h1.get(l["symbol"]), sn["ts"], now_ts)

    y0, y1, ydate = yesterday_bounds(now_ts)
    in_y = lambda ts: y0 <= ts < y1  # noqa: E731
    in_7 = lambda ts: ts >= now_ts - 7 * DAY  # noqa: E731
    ys = [g for g in setups if in_y(g["created_ts"])]
    yb = [b for b in biases if in_y(b["ts"])]
    yl = [l for l in levels if in_y(l["ts"])]

    def bias_by(items, key):
        d = defaultdict(list)
        for b in items:
            d[b[key]].append(b)
        return {k: agg_binary(v, "correct", ("wrong",)) for k, v in d.items()}

    card = {
        "date": ydate, "setups": agg_setups(ys),
        "published_n": sum(1 for g in ys if g["published"]), "near_n": sum(1 for g in ys if not g["published"]),
        "triggered_n": sum(1 for g in ys if g["triggered"]),
        "tp_n": sum(1 for g in ys if g["status"] in ("tp1", "win", "be")),
        "sl_n": sum(1 for g in ys if g["status"] == "loss"),
        "items": sorted(ys, key=lambda g: (-g["published"], -g["score"])),
        "bias_by_tf": {tf: agg_binary([b for b in yb if b["tf"] == tf], "correct", ("wrong",)) for tf in TF_LIST},
        "bias_items": [{k: b.get(k) for k in ("symbol", "tf", "bias", "result", "move_pct")} for b in yb],
        "levels": agg_binary(yl, "held", ("broken",)),
        "level_items": yl,
    }
    windows = {}
    cats30 = categorize(setups)
    for name, pred_ts in (("7d", in_7), ("30d", lambda ts: True)):
        ss = [g for g in setups if pred_ts(g["created_ts"])]
        bb = [b for b in biases if pred_ts(b["ts"])]
        ll = [l for l in levels if pred_ts(l["ts"])]
        cats = categorize(ss)
        windows[name] = {
            "setups": agg_setups(ss),
            "categories": {dim: {k: agg_setups(v) for k, v in d.items()} for dim, d in cats.items()},
            "bias_by_tf": bias_by(bb, "tf"), "bias_by_symbol": bias_by(bb, "symbol"),
            "levels": agg_binary(ll, "held", ("broken",)),
        }
    adjustments = compute_adjustments(setups, backtest)
    review = {
        "generated": now_ts, "yesterday": card, "windows": windows, "adjustments": adjustments,
        "adjustment_rule": {"min_samples": MIN_SAMPLES, "cap": ADJ_CAP, "points_per_r": ADJ_PER_R,
                            "window_days": WINDOW_DAYS, "backtest_weight": BT_WEIGHT,
                            "backtest_min": 3 * MIN_SAMPLES},
        "backtest_generated": (backtest or {}).get("generated"),
        "lessons": lessons(card, cats30, windows["30d"]["bias_by_tf"], windows["30d"]["levels"], adjustments),
        "labels": {"type": TAG_FA, "session": SESSION_FA, "style": STYLE_FA, "market": MARKET_FA},
    }
    return review


def update_review_history(hist: dict, review: dict) -> dict:
    card = review["yesterday"]
    row = {"date": card["date"], "setups": card["setups"]["n"], "triggered": card["triggered_n"],
           "tp": card["tp_n"], "sl": card["sl_n"], "win_rate": card["setups"]["win_rate"],
           "avg_r": card["setups"]["avg_r"],
           "bias_accuracy": {tf: v["accuracy"] for tf, v in card["bias_by_tf"].items()},
           "level_hold": card["levels"]["accuracy"], "lessons": review["lessons"][:4]}
    days = [d for d in hist.get("days", []) if d["date"] != row["date"]]
    days.append(row)
    return {"days": sorted(days, key=lambda d: d["date"])[-120:]}
