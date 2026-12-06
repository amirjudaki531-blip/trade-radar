"""Rules v4: trend/momentum alignment checks for a setup direction (no look-ahead: closed candles only).

Four sign checks, chosen in the v4 walk-forward study because each had a positive link to the net
outcome of crypto setups both in-sample and out-of-sample (time-series momentum: Moskowitz, Ooi &
Pedersen 2012; crypto daily/weekly momentum: Liu & Tsyvinski 2021):
  mom3   - 3-day return in the trade direction
  mom14  - 14-day return in the trade direction
  vwap   - current price on the trade side of the weekly anchored VWAP (Monday 00:00 UTC, H1 bars)
  bos    - a recent break of structure in the trade direction on the structure timeframe
"""
from __future__ import annotations

import numpy as np

WEEK = 7 * 86400


def week_start(ts: int) -> int:
    """Monday 00:00 UTC of the week containing ts (1970-01-01 was a Thursday)."""
    day = ts - ts % 86400
    return day - ((day // 86400 + 3) % 7) * 86400


def weekly_vwap(h1, now_ts: int, min_bars: int = 6) -> float | None:
    if h1 is None or not len(h1) or "volume" not in h1:
        return None
    ws = week_start(now_ts)
    d = h1[(h1["time"] >= ws) & (h1["time"] + 3600 <= now_ts)]
    if len(d) < min_bars:
        return None
    v = d["volume"].to_numpy(float)
    if v.sum() <= 0:
        return None
    tp = (d["high"].to_numpy(float) + d["low"].to_numpy(float) + d["close"].to_numpy(float)) / 3
    return float((tp * v).sum() / v.sum())


def momentum_checks(tfs: dict, direction: str, price: float, now_ts: int, bos: bool) -> dict:
    sg = 1 if direction == "long" else -1
    out = {"mom3": None, "mom14": None, "vwap_side": None, "bos": bool(bos)}
    d = tfs.get("1d")
    if d is not None:
        c = d["df"]["close"].to_numpy(float)
        if len(c) > 15:
            out["mom3"] = round(sg * (c[-1] / c[-4] - 1), 5)
            out["mom14"] = round(sg * (c[-1] / c[-15] - 1), 5)
    h = tfs.get("1h")
    if h is not None:
        vw = weekly_vwap(h["df"], now_ts)
        if vw is not None and h.get("atr_last"):
            out["vwap_side"] = round(sg * (price - vw) / h["atr_last"], 3)
            out["vwap"] = vw
    out["count"] = int(sum([(out["mom3"] or 0) > 0, (out["mom14"] or 0) > 0, (out["vwap_side"] or 0) > 0, out["bos"]]))
    return out
