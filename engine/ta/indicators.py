"""Confirmation indicators: EMA, RSI (Wilder), ATR (Wilder), relative volume,
RSI divergence. These never generate setups on their own."""
from __future__ import annotations

import numpy as np
import pandas as pd


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = up / dn.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.where(dn != 0, 100.0)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def rel_volume(df: pd.DataFrame, n: int = 20) -> float | None:
    v = df["volume"]
    if v.iloc[-n:].sum() <= 0 or len(v) < n + 2:
        return None
    base = v.iloc[-n - 1:-1].mean()
    return float(v.iloc[-1] / base) if base > 0 else None


def rsi_divergence(df: pd.DataFrame, swings: list[dict], rsi_s: pd.Series) -> str | None:
    """Regular divergence on the last two swing lows (bull) / highs (bear)."""
    lows = [s for s in swings if s["type"] == "L"][-2:]
    highs = [s for s in swings if s["type"] == "H"][-2:]
    res = None
    if len(lows) == 2:
        a, b = lows
        ra, rb = rsi_s.iloc[a["idx"]], rsi_s.iloc[b["idx"]]
        if b["price"] < a["price"] and rb > ra and not np.isnan(ra):
            res = ("bull", b["idx"])
    if len(highs) == 2:
        a, b = highs
        ra, rb = rsi_s.iloc[a["idx"]], rsi_s.iloc[b["idx"]]
        if b["price"] > a["price"] and rb < ra and not np.isnan(ra):
            if res is None or b["idx"] > res[1]:
                res = ("bear", b["idx"])
    return res[0] if res else None
