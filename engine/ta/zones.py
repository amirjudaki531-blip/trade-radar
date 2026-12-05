"""Zones: fair value gaps, order blocks, supply/demand bases, S/R clusters,
liquidity sweeps and the Asian session range."""
from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
import pandas as pd


def _atr_at(atr_v, i, fallback):
    a = atr_v[i] if atr_v is not None and i < len(atr_v) else np.nan
    return fallback if np.isnan(a) else a


def find_fvgs(df: pd.DataFrame, atr_s: pd.Series | None = None, min_atr_frac: float = 0.1) -> list[dict]:
    """3-candle imbalance. Bullish: low[i] > high[i-2]. Tracks fill state."""
    h, l, c = df["high"].to_numpy(), df["low"].to_numpy(), df["close"].to_numpy()
    atr_v = atr_s.to_numpy() if atr_s is not None else None
    out = []
    for i in range(2, len(df)):
        a = _atr_at(atr_v, i, 0.0)
        if l[i] > h[i - 2] and (l[i] - h[i - 2]) >= min_atr_frac * a:
            out.append({"idx": i - 1, "dir": "bull", "top": float(l[i]), "bottom": float(h[i - 2])})
        elif h[i] < l[i - 2] and (l[i - 2] - h[i]) >= min_atr_frac * a:
            out.append({"idx": i - 1, "dir": "bear", "top": float(l[i - 2]), "bottom": float(h[i])})
    for z in out:
        later = slice(z["idx"] + 2, len(df))
        size = z["top"] - z["bottom"]
        if z["dir"] == "bull":
            deepest = l[later].min() if len(l[later]) else np.inf
            filled = 0.0 if deepest >= z["top"] else min(1.0, (z["top"] - deepest) / size)
        else:
            deepest = h[later].max() if len(h[later]) else -np.inf
            filled = 0.0 if deepest <= z["bottom"] else min(1.0, (deepest - z["bottom"]) / size)
        z["filled"] = round(float(filled), 3)
        z["mitigated"] = filled >= 1.0
        z["time"] = int(df["time"].iloc[z["idx"]])
    return out


def find_order_blocks(df: pd.DataFrame, events: list[dict], atr_s: pd.Series | None = None,
                      min_disp_atr: float = 1.0) -> list[dict]:
    """For every BOS/CHoCH, the last opposite-colour candle at the origin of the
    breaking leg. Bullish OB invalid once a later close is below its low."""
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    atr_v = atr_s.to_numpy() if atr_s is not None else None
    obs, seen = [], set()
    for ev in events:
        j, s = ev["idx"], ev["swing_idx"]
        if j - s < 1:
            continue
        seg = slice(s, j + 1)
        if ev["dir"] == "bull":
            ext = s + int(np.argmin(l[seg]))
            cand = next((k for k in range(ext, max(s - 6, -1), -1) if c[k] < o[k]), None)
        else:
            ext = s + int(np.argmax(h[seg]))
            cand = next((k for k in range(ext, max(s - 6, -1), -1) if c[k] > o[k]), None)
        if cand is None or cand in seen:
            continue
        a = _atr_at(atr_v, j, (h[seg].max() - l[seg].min()) / 3)
        disp = (h[cand:j + 1].max() - l[cand]) if ev["dir"] == "bull" else (h[cand] - l[cand:j + 1].min())
        if disp < min_disp_atr * a:
            continue
        seen.add(cand)
        ob = {"idx": int(cand), "dir": ev["dir"], "top": float(h[cand]), "bottom": float(l[cand]),
              "event": ev["type"], "time": int(df["time"].iloc[cand])}
        after = slice(j + 1, len(df))
        if ev["dir"] == "bull":
            ob["invalid"] = bool((c[after] < ob["bottom"]).any())
            ob["touches"] = int((l[after] <= ob["top"]).sum())
        else:
            ob["invalid"] = bool((c[after] > ob["top"]).any())
            ob["touches"] = int((h[after] >= ob["bottom"]).sum())
        obs.append(ob)
    return obs


def find_supply_demand(df: pd.DataFrame, atr_s: pd.Series | None = None, disp_atr: float = 1.5,
                       max_base: int = 3) -> list[dict]:
    """Base (1-3 small candles) before a displacement candle."""
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    atr_v = atr_s.to_numpy() if atr_s is not None else None
    out = []
    for i in range(max_base + 1, len(df)):
        a = _atr_at(atr_v, i, np.nan)
        if np.isnan(a):
            continue
        rng, body = h[i] - l[i], abs(c[i] - o[i])
        if rng < disp_atr * a or body < 0.6 * rng:
            continue
        base = []
        for k in range(i - 1, i - 1 - max_base, -1):
            if (h[k] - l[k]) <= 0.8 * a and abs(c[k] - o[k]) <= 0.5 * max(h[k] - l[k], 1e-12):
                base.append(k)
            else:
                break
        if not base:
            continue
        d = "bull" if c[i] > o[i] else "bear"
        z = {"idx": int(min(base)), "dir": d, "top": float(h[base].max()), "bottom": float(l[base].min()),
             "time": int(df["time"].iloc[min(base)])}
        after = slice(i + 1, len(df))
        if d == "bull":
            z["fresh"] = not bool((l[after] <= z["top"]).any())
            z["invalid"] = bool((c[after] < z["bottom"]).any())
        else:
            z["fresh"] = not bool((h[after] >= z["bottom"]).any())
            z["invalid"] = bool((c[after] > z["top"]).any())
        out.append(z)
    return out


def cluster_levels(points: list[tuple[float, float]], tol: float) -> list[dict]:
    """points: (price, weight). Greedy 1-D clustering within `tol`."""
    pts = sorted(points)
    clusters: list[list[tuple[float, float]]] = []
    for p in pts:
        if clusters and p[0] - clusters[-1][-1][0] <= tol:
            clusters[-1].append(p)
        else:
            clusters.append([p])
    out = []
    for cl in clusters:
        w = sum(x[1] for x in cl)
        price = sum(x[0] * x[1] for x in cl) / w
        out.append({"price": float(price), "strength": round(float(w), 2), "touches": len(cl)})
    return out


def liquidity_sweeps(df: pd.DataFrame, swings: list[dict], lookback: int = 30) -> list[dict]:
    """Wick through a confirmed prior swing with a close back inside."""
    h, l, c = df["high"].to_numpy(), df["low"].to_numpy(), df["close"].to_numpy()
    n = len(df)
    out = []
    for i in range(max(0, n - lookback), n):
        prior = [s for s in swings if s["confirm_idx"] < i]
        highs = [s for s in prior if s["type"] == "H"][-4:]
        lows = [s for s in prior if s["type"] == "L"][-4:]
        for s in highs:
            if h[i] > s["price"] and c[i] < s["price"] and h[s["idx"] + 1:i].max(initial=-np.inf) <= s["price"]:
                out.append({"idx": i, "time": int(df["time"].iloc[i]), "dir": "bear", "level": s["price"],
                            "kind": "buy-side"})
        for s in lows:
            if l[i] < s["price"] and c[i] > s["price"] and l[s["idx"] + 1:i].min(initial=np.inf) >= s["price"]:
                out.append({"idx": i, "time": int(df["time"].iloc[i]), "dir": "bull", "level": s["price"],
                            "kind": "sell-side"})
    return out


def asian_range(df: pd.DataFrame, now_ts: int, start_h: int = 0, end_h: int = 7) -> dict | None:
    """Most recent completed Asian session (00:00-07:00 UTC) range and whether
    price swept it afterwards."""
    if df is None or not len(df):
        return None
    day = datetime.fromtimestamp(now_ts, timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    start = int(day.timestamp()) + start_h * 3600
    end = int(day.timestamp()) + end_h * 3600
    if now_ts < end:
        start, end = start - 86400, end - 86400
    sess = df[(df["time"] >= start) & (df["time"] < end)]
    if len(sess) < 4:
        return None
    hi, lo = float(sess["high"].max()), float(sess["low"].min())
    post = df[df["time"] >= end]
    res = {"start": start, "end": end, "high": hi, "low": lo, "swept_high": False, "swept_low": False}
    if len(post):
        res["swept_high"] = bool(post["high"].max() > hi)
        res["swept_low"] = bool(post["low"].min() < lo)
        last = float(post["close"].iloc[-1])
        res["reclaimed_low"] = res["swept_low"] and last > lo
        res["reclaimed_high"] = res["swept_high"] and last < hi
    return res
