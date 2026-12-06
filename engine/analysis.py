"""Top-down multi-timeframe price-action analysis and setup generation.

Daily/H4 -> bias, H1 -> structure & zones (intraday), M15 -> trigger.
Swing style uses H4 zones with D/H4 bias and an H1 trigger."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .ta import indicators as ind
from .ta import structure as st
from .ta import zones as zn
from .ta import candles as cd
from .costs import cost_r as _cost_r, cost_points
from . import rules as _rules
from .ta.momentum import momentum_checks

TF_SEC = {"15m": 900, "1h": 3600, "4h": 14400, "1d": 86400, "1w": 604800}
SWING_PARAMS = {"15m": (2, 2, 0.6), "1h": (3, 3, 0.75), "4h": (3, 3, 0.75), "1d": (2, 2, 0.75), "1w": (2, 2, 0.75)}
TF_FA = {"15m": "M15", "1h": "H1", "4h": "H4", "1d": "D1", "1w": "W1"}
# Which timeframe plays which role for each setup style. intraday/swing keep the v1 behaviour exactly.
STYLE_ROLES = {
    "intraday": dict(entry="1h", trig="15m", htf="4h", top="1d", mid="4h", struct="1h", liq="1h", div="1h",
                     targets=("1h", "4h"), dist_tf="4h", dist_mult=1.5, liq2=None),
    "swing": dict(entry="4h", trig="1h", htf="1d", top="1d", mid="4h", struct="4h", liq="1h", div="1h",
                  targets=("4h", "1d"), dist_tf="4h", dist_mult=2.5, liq2="4h"),
    # v2: near-price M15 scalp, zone must lie within 1x H1 ATR of the current price
    "scalp": dict(entry="15m", trig="15m", htf="1h", top="4h", mid="1h", struct="15m", liq="15m", div="15m",
                  targets=("15m", "1h"), dist_tf="1h", dist_mult=1.0, liq2=None),
    # v2: Iranian market (daily candles only): D1 zones, W1 bias
    "daily": dict(entry="1d", trig="1d", htf="1w", top="1w", mid="1d", struct="1d", liq="1d", div="1d",
                  targets=("1d", "1w"), dist_tf="1d", dist_mult=2.5, liq2="1w"),
}
DIR_FA = {"long": "خرید", "short": "فروش"}
ZONE_FA = {"ob": "اوردربلاک", "fvg": "FVG (شکاف ارزش منصفانه)", "sd": "ناحیه عرضه/تقاضا", "sr": "سطح حمایت/مقاومت"}


def price_decimals(symbol: str, price: float) -> int:
    if symbol.startswith("IR_"):
        return 0          # toman
    if symbol.endswith("JPY"):
        return 3
    if symbol == "XAUUSD":
        return 2
    if symbol.endswith("USDT"):
        return 2 if price >= 1000 else 3 if price >= 10 else 4 if price >= 1 else 5
    return 5


def closed_only(df: pd.DataFrame, tf: str, now_ts: int) -> pd.DataFrame:
    if df is None or not len(df):
        return df
    if int(df["time"].iloc[-1]) + TF_SEC[tf] > now_ts:
        return df.iloc[:-1].reset_index(drop=True)
    return df


def analyze_tf(df: pd.DataFrame, tf: str) -> dict:
    left, right, mult = SWING_PARAMS[tf]
    a = ind.atr(df)
    e20, e50, e200 = ind.ema(df["close"], 20), ind.ema(df["close"], 50), ind.ema(df["close"], 200)
    r = ind.rsi(df["close"])
    swings = st.detect_swings(df, a, left, right, mult)
    events, trend = st.detect_bos(df, swings)
    sb = st.structure_bias(swings, events)
    last = float(df["close"].iloc[-1])
    ema_score = 0
    if not math.isnan(e50.iloc[-1]):
        e200v = e200.iloc[-1]
        if last > e50.iloc[-1] and (math.isnan(e200v) or e50.iloc[-1] > e200v):
            ema_score = 1
        elif last < e50.iloc[-1] and (math.isnan(e200v) or e50.iloc[-1] < e200v):
            ema_score = -1
    total = sb["score"] + ema_score
    return {
        "tf": tf, "df": df, "atr": a, "ema20": e20, "ema50": e50, "ema200": e200, "rsi": r,
        "swings": swings, "events": events, "trend": trend,
        "struct_score": sb["score"], "ema_score": ema_score, "total": total,
        "bias": "bull" if total >= 1 else "bear" if total <= -1 else "range",
        "fvgs": zn.find_fvgs(df, a), "obs": zn.find_order_blocks(df, events, a),
        "sd": zn.find_supply_demand(df, a), "sweeps": zn.liquidity_sweeps(df, swings),
        "divergence": ind.rsi_divergence(df, swings, r),
        "atr_last": float(a.iloc[-1]) if not math.isnan(a.iloc[-1]) else None,
        "rsi_last": float(r.iloc[-1]) if not math.isnan(r.iloc[-1]) else None,
        "last": last,
    }


def sr_levels(tfs: dict, tol: float) -> list[dict]:
    pts = []
    for tf, w, n in (("1h", 1.0, 40), ("4h", 2.0, 40), ("1d", 3.0, 30)):
        t = tfs.get(tf)
        if not t:
            continue
        for s in t["swings"][-n:]:
            pts.append((s["price"], w))
    cl = zn.cluster_levels(pts, tol)
    return [c for c in cl if c["strength"] >= 2.0]


def _zones_for(t: dict, direction: str, kind_prefix: str) -> list[dict]:
    d = "bull" if direction == "long" else "bear"
    out = []
    for z in t["obs"]:
        if z["dir"] == d and not z["invalid"]:
            out.append({"type": "ob", "tf": t["tf"], "low": z["bottom"], "high": z["top"],
                        "fresh": z["touches"] == 0, "idx": z["idx"]})
    for z in t["fvgs"]:
        if z["dir"] == d and not z["mitigated"]:
            out.append({"type": "fvg", "tf": t["tf"], "low": z["bottom"], "high": z["top"],
                        "fresh": z["filled"] == 0, "idx": z["idx"]})
    for z in t["sd"]:
        if z["dir"] == d and not z["invalid"]:
            out.append({"type": "sd", "tf": t["tf"], "low": z["bottom"], "high": z["top"],
                        "fresh": z["fresh"], "idx": z["idx"]})
    return out


def _overlap(a_lo, a_hi, b_lo, b_hi) -> bool:
    return a_lo <= b_hi and b_lo <= a_hi


def _trigger(t_trig: dict, direction: str, lo: float, hi: float, now_price: float) -> dict:
    """Entry trigger on the lower timeframe after price reached the zone."""
    df = t_trig["df"]
    d = "bull" if direction == "long" else "bear"
    recent = df.iloc[-16:]
    touched_idx = None
    for i in range(len(df) - len(recent), len(df)):
        if df["low"].iloc[i] <= hi and df["high"].iloc[i] >= lo:
            touched_idx = i if touched_idx is None else touched_idx
    in_zone = lo <= now_price <= hi
    res = {"touched": touched_idx is not None, "in_zone": in_zone, "choch": False, "pattern": None}
    if touched_idx is None:
        return res
    for ev in t_trig["events"]:
        if ev["idx"] >= touched_idx and ev["dir"] == d:
            res["choch"] = True
            res["choch_type"] = ev["type"]
    pats = cd.patterns_at(df, lo, hi, lookback=6)
    p = next((p for p in reversed(pats) if p["dir"] == d), None)
    if p:
        res["pattern"] = p["pattern"]
    return res


def build_setup(symbol: str, kind: str, tfs: dict, direction: str, style: str, levels: list[dict],
                now_price: float, now_ts: int, asian: dict | None) -> dict | None:
    sgn = 1 if direction == "long" else -1
    R = STYLE_ROLES[style]
    entry_tf, trig_tf, htf_tf = R["entry"], R["trig"], R["htf"]
    te, tt, th = tfs.get(entry_tf), tfs.get(trig_tf), tfs.get(htf_tf)
    t4, td = tfs.get(R["mid"]), tfs.get(R["top"])
    if te is None or te["atr_last"] is None or tt is None:
        return None
    atr_e = te["atr_last"]
    tdist = tfs.get(R["dist_tf"])
    max_dist = R["dist_mult"] * (tdist["atr_last"] if tdist and tdist["atr_last"] else 3 * atr_e)

    # ---- point of interest: primary zones on entry TF, confluence from HTF / S/R
    prim = _zones_for(te, direction, "")
    htf_z = _zones_for(th, direction, "") if th else []
    sr_z = [{"type": "sr", "tf": "multi", "low": l["price"] - 0.25 * atr_e, "high": l["price"] + 0.25 * atr_e,
             "fresh": True, "strength": l["strength"]} for l in levels]
    cands = []
    for z in prim:
        if direction == "long":
            if z["low"] > now_price or now_price - z["high"] > max_dist:
                continue
        else:
            if z["high"] < now_price or z["low"] - now_price > max_dist:
                continue
        lo, hi = z["low"], z["high"]
        if hi - lo > 1.2 * atr_e:  # keep the proximal part of a wide zone
            if direction == "long":
                lo = hi - 1.2 * atr_e
            else:
                hi = lo + 1.2 * atr_e
        if hi - lo < 0.1 * atr_e:
            pad = (0.1 * atr_e - (hi - lo)) / 2
            lo, hi = lo - pad, hi + pad
        conf = []
        for o in prim + htf_z + sr_z:
            if o is z:
                continue
            if _overlap(lo, hi, o["low"], o["high"]) and (o["type"], o["tf"]) not in [(c["type"], c["tf"]) for c in conf]:
                conf.append(o)
        dist = abs(now_price - (lo + hi) / 2)
        cands.append({"zone": z, "lo": lo, "hi": hi, "conf": conf, "dist": dist})
    if not cands:
        return None
    cands.sort(key=lambda c: (-len(c["conf"]), c["dist"]))
    poi = cands[0]
    lo, hi, z = poi["lo"], poi["hi"], poi["zone"]

    # ---- stop loss: beyond zone (and any swing just beyond it) + ATR buffer
    buf = 0.3 * atr_e
    if direction == "long":
        sl = lo - buf
        near = [s["price"] for s in te["swings"] if s["type"] == "L" and lo - 0.6 * atr_e <= s["price"] < lo]
        if near:
            sl = min(near) - buf
    else:
        sl = hi + buf
        near = [s["price"] for s in te["swings"] if s["type"] == "H" and hi < s["price"] <= hi + 0.6 * atr_e]
        if near:
            sl = max(near) + buf
    entry = (lo + hi) / 2
    risk = abs(entry - sl)
    if risk < 0.5 * atr_e:
        sl = entry - sgn * 0.5 * atr_e
        risk = 0.5 * atr_e
    if (direction == "long" and now_price <= sl) or (direction == "short" and now_price >= sl):
        return None

    # ---- targets: opposing liquidity (swing highs/lows), S/R, opposing zones
    tg = []
    for tfk in R["targets"]:
        t = tfs.get(tfk)
        if not t:
            continue
        for s in t["swings"][-60:]:
            if (direction == "long" and s["type"] == "H") or (direction == "short" and s["type"] == "L"):
                tg.append((s["price"], f"سقف/کف قبلی {TF_FA[tfk]} (نقدینگی)"))
    for l in levels:
        tg.append((l["price"], "سطح کلیدی چند تایم‌فریمی"))
    opp = _zones_for(te, "short" if direction == "long" else "long", "")
    for o in opp:
        tg.append((o["low"] if direction == "long" else o["high"], f"ناحیه مخالف {ZONE_FA[o['type']]}"))
    tg = [(p, why) for p, why in tg if sgn * (p - entry) > 0]
    tg.sort(key=lambda x: sgn * (x[0] - entry))
    obstacle = next((p for p, _ in tg if sgn * (p - entry) < 1.0 * risk and sgn * (p - now_price) > 0), None)
    t1 = next(((p, w) for p, w in tg if sgn * (p - entry) >= 1.0 * risk), None)
    if t1 is None:
        return None
    t2 = next(((p, w) for p, w in tg if sgn * (p - entry) >= max(sgn * (t1[0] - entry) + 0.5 * risk, 2.0 * risk)), None)
    r_based = False
    if t2 is None:
        mult = max(3.0, round(abs(t1[0] - entry) / risk + 1.0, 1))
        t2 = (entry + sgn * mult * risk, f"هدف {mult:g}R (سطح ساختاری بالاتری یافت نشد)")
        r_based = True
    tp1, tp2 = t1[0], t2[0]
    rr1 = abs(tp1 - entry) / risk
    rr2 = abs(tp2 - entry) / risk
    # price already ran past TP1 → setup is stale
    if sgn * (now_price - tp1) >= 0:
        return None

    # ---- technical score (75)
    d_tot = td["total"] * sgn if td else 0
    h4_tot = t4["total"] * sgn if t4 else 0
    htf_pts = max(0.0, min(15.0, (d_tot + 3) / 6 * 6 + (h4_tot + 3) / 6 * 9))
    ts = tfs.get(R["struct"]) or te
    s_tot = ts["total"] * sgn
    last_ev = ts["events"][-1] if ts["events"] else None
    ev_recent = last_ev is not None and last_ev["idx"] >= len(ts["df"]) - 40
    ev_aligned = ev_recent and last_ev["dir"] == ("bull" if sgn > 0 else "bear")
    struct_pts = max(0.0, min(12.0, (s_tot + 3) / 6 * 8 + (4 if ev_aligned else 0)))
    zone_pts = {"ob": 5, "sd": 5, "fvg": 4}[z["type"]] + min(9, 3 * len(poi["conf"])) + (1 if z["fresh"] else 0)
    zone_pts = min(15, zone_pts)
    want = "bull" if sgn > 0 else "bear"
    tl = tfs.get(R["liq"]) or te
    sweep_recent = [s for s in tl["sweeps"] if s["dir"] == want and s["idx"] >= len(tl["df"]) - 30]
    liq_pts = 5 if sweep_recent else 0
    asian_note = None
    if style == "intraday" and asian:
        if sgn > 0 and asian.get("reclaimed_low"):
            liq_pts += 3
            asian_note = "جمع‌آوری نقدینگی زیر کف رنج آسیا و برگشت قیمت"
        elif sgn < 0 and asian.get("reclaimed_high"):
            liq_pts += 3
            asian_note = "جمع‌آوری نقدینگی بالای سقف رنج آسیا و برگشت قیمت"
    elif R["liq2"] and tfs.get(R["liq2"]):
        t2l = tfs[R["liq2"]]
        if any(s["dir"] == want and s["idx"] >= len(t2l["df"]) - 20 for s in t2l["sweeps"]):
            liq_pts += 3
    liq_pts = min(8, liq_pts)
    trig = _trigger(tt, direction, lo, hi, now_price)
    if trig["choch"] and trig["pattern"]:
        trig_pts = 8
    elif trig["choch"] or trig["pattern"]:
        trig_pts = 5
    elif trig["touched"] or trig["in_zone"]:
        trig_pts = 2
    else:
        trig_pts = 3  # limit order waiting at an untested zone
    conf_pts = 0
    e20, e50, e200 = te["ema20"].iloc[-1], te["ema50"].iloc[-1], te["ema200"].iloc[-1]
    ema_ok = False
    if not any(math.isnan(x) for x in (e20, e50, e200)):
        ema_ok = (e20 > e50 and now_price > e200) if sgn > 0 else (e20 < e50 and now_price < e200)
        conf_pts += 4 if ema_ok else 0
    tdv = tfs.get(R["div"]) or te
    div = tdv["divergence"]
    rsi_v = tdv["rsi_last"]
    rsi_note = None
    if div == want:
        conf_pts += 3
        rsi_note = f"واگرایی RSI در جهت ستاپ ({TF_FA[tdv['tf']]})"
    elif rsi_v is not None and ((sgn > 0 and rsi_v < 70) or (sgn < 0 and rsi_v > 30)):
        conf_pts += 1.5
    rv = ind.rel_volume(te["df"])
    if rv is not None and rv >= 1.2:
        conf_pts += 3
    elif rv is None:
        conf_pts += 1.5  # no volume data (forex): neutral
    conf_pts = min(10, conf_pts)
    best_rr = max(rr1, rr2)
    rr_pts = 7 if best_rr >= 3 else 5 if best_rr >= 2.5 else 4 if best_rr >= 2 else 2 if best_rr >= 1.5 else 0
    if obstacle is not None:
        rr_pts = max(0, rr_pts - 2)
    # v3: the R:R points (anti-correlated with net outcome in the walk-forward study) are replaced by
    # cost-efficiency points (round-trip cost as a fraction of the stop distance)
    c_r = _cost_r(symbol, kind, entry, sl)
    cost_pts = cost_points(c_r)
    breakdown = {"htf_bias": round(htf_pts, 1), "structure": round(struct_pts, 1), "zone": round(zone_pts, 1),
                 "liquidity": round(liq_pts, 1), "trigger": round(trig_pts, 1),
                 "confirmation": round(conf_pts, 1), "cost": round(cost_pts, 1)}
    technical = round(sum(breakdown.values()), 1)
    technical_v2 = round(technical - cost_pts + rr_pts, 1)
    a_hist = te["atr"].iloc[-200:]
    atr_pct = float((a_hist < a_hist.iloc[-1]).mean() * 100) if len(a_hist) else None

    # ---- reasons (Persian)
    reasons = []
    bias_fa = {"bull": "صعودی", "bear": "نزولی", "range": "رنج"}
    if td:
        reasons.append(f"روند {TF_FA[td['tf']]}: {bias_fa[td['bias']]} | {TF_FA[R['mid']]}: {bias_fa[t4['bias']] if t4 else '—'}")
    if ev_aligned:
        reasons.append(f"{'شکست ساختار (BOS)' if last_ev['type']=='BOS' else 'تغییر کاراکتر (CHoCH)'} "
                       f"{'صعودی' if sgn>0 else 'نزولی'} در {TF_FA[ts['tf']]}")
    reasons.append(f"ورود در {ZONE_FA[z['type']]} {TF_FA[z['tf']]}" + (" (دست‌نخورده)" if z["fresh"] else ""))
    for c in poi["conf"][:3]:
        reasons.append(f"هم‌پوشانی با {ZONE_FA[c['type']]} {TF_FA.get(c['tf'], 'چند تایم‌فریمی')}")
    if sweep_recent:
        reasons.append("جمع‌آوری نقدینگی " + ("کف قبلی (sell-side)" if sgn > 0 else "سقف قبلی (buy-side)") + f" در {TF_FA[tl['tf']]}")
    if asian_note:
        reasons.append(asian_note)
    if trig["choch"]:
        reasons.append(f"تأیید ورود: {trig.get('choch_type','CHoCH')} در {TF_FA[trig_tf]} پس از رسیدن به ناحیه")
    if trig["pattern"]:
        reasons.append({"pin": "پین‌بار", "engulfing": "الگوی پوشا (Engulfing)", "inside": "اینساید بار"}[trig["pattern"]]
                       + f" در ناحیه ({TF_FA[trig_tf]})")
    if ema_ok:
        reasons.append("هم‌جهتی EMA 20/50 و قیمت نسبت به EMA200")
    if rsi_note:
        reasons.append(rsi_note)
    if rv is not None and rv >= 1.2:
        reasons.append(f"حجم نسبی بالا ({rv:.1f}x)")
    reasons.append(f"هدف اول: {t1[1]} | هدف دوم: {t2[1]}")
    if obstacle is not None:
        reasons.append("⚠️ مانع نزدیک قبل از ۱R در مسیر قیمت")

    tags = [z["type"]]
    if sweep_recent or asian_note:
        tags.append("sweep")
    if ev_aligned:
        tags.append("bos")
    if any(c["type"] == "sr" for c in poi["conf"]) and "sr" not in tags:
        tags.append("sr")
    mom = momentum_checks(tfs, direction, now_price, now_ts, "bos" in tags) if kind != "iran" else None
    if mom and mom.get("vwap") is not None:
        mom["vwap"] = round(mom["vwap"], price_decimals(symbol, now_price))
    if mom:
        ok = [n for k, n in (("mom3", "بازده ۳ روزه"), ("mom14", "بازده ۱۴ روزه"), ("vwap_side", "سمت VWAP هفتگی"))
              if (mom.get(k) or 0) > 0] + (["شکست ساختار"] if mom["bos"] else [])
        reasons.insert(len(reasons) - 1, f"هم‌جهتی مومنتوم {mom['count']}/4" + (f" ({'، '.join(ok)})" if ok else ""))
    dec = price_decimals(symbol, now_price)
    rd = lambda x: round(float(x), dec)  # noqa: E731
    inval = (f"بسته شدن کندل {TF_FA[entry_tf]} {'زیر' if sgn>0 else 'بالای'} {rd(sl)} یا "
             f"عدم فعال شدن تا زمان انقضا")
    return _rules.prepare({
        "symbol": symbol, "kind": kind, "direction": direction, "direction_fa": DIR_FA[direction],
        "style": style, "timeframe": TF_FA[entry_tf], "trigger_tf": TF_FA[trig_tf],
        "entry_low": rd(lo), "entry_high": rd(hi), "entry": rd(entry), "sl": rd(sl),
        "tp1": rd(tp1), "tp2": rd(tp2), "rr_tp1": round(rr1, 2), "rr_tp2": round(rr2, 2), "rr": round(best_rr, 2),
        "tp2_r_based": r_based, "zone_type": z["type"], "zone_tf": TF_FA[z["tf"]],
        "confluence": len(poi["conf"]), "tags": tags, "trigger_state": "confirmed" if (trig["choch"] or trig["pattern"]) else
        ("in_zone" if trig["in_zone"] else "waiting"),
        "price_at_creation": rd(now_price), "invalidation": inval, "reasons": reasons,
        "technical": technical, "breakdown": breakdown, "decimals": dec,
        "technical_v2": technical_v2, "rr_points_v2": round(rr_pts, 1), "cost_r": round(c_r, 3),
        "atr_pct": round(atr_pct, 1) if atr_pct is not None else None,
        "momentum": mom,
    })
