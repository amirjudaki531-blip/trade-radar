"""Candlestick confirmation patterns (used only at key zones)."""
from __future__ import annotations

import pandas as pd


def pin_bar(row) -> str | None:
    rng = row["high"] - row["low"]
    if rng <= 0:
        return None
    body = abs(row["close"] - row["open"])
    upper = row["high"] - max(row["open"], row["close"])
    lower = min(row["open"], row["close"]) - row["low"]
    if lower >= 2 * body and lower >= 0.6 * rng and upper <= 0.25 * rng:
        return "bull"
    if upper >= 2 * body and upper >= 0.6 * rng and lower <= 0.25 * rng:
        return "bear"
    return None


def engulfing(prev, row) -> str | None:
    pb, rb = prev["close"] - prev["open"], row["close"] - row["open"]
    if pb < 0 < rb and row["close"] >= prev["open"] and row["open"] <= prev["close"] and abs(rb) > abs(pb):
        return "bull"
    if pb > 0 > rb and row["close"] <= prev["open"] and row["open"] >= prev["close"] and abs(rb) > abs(pb):
        return "bear"
    return None


def inside_bar(prev, row) -> bool:
    return row["high"] < prev["high"] and row["low"] > prev["low"]


def patterns_at(df: pd.DataFrame, zone_low: float, zone_high: float, lookback: int = 4) -> list[dict]:
    """Patterns in the last `lookback` closed bars whose range touched the zone."""
    out = []
    n = len(df)
    for i in range(max(1, n - lookback), n):
        row, prev = df.iloc[i], df.iloc[i - 1]
        if row["low"] > zone_high or row["high"] < zone_low:
            continue
        p = pin_bar(row)
        if p:
            out.append({"idx": i, "pattern": "pin", "dir": p})
        e = engulfing(prev, row)
        if e:
            out.append({"idx": i, "pattern": "engulfing", "dir": e})
        if inside_bar(prev, row):
            out.append({"idx": i, "pattern": "inside", "dir": None})
    return out
