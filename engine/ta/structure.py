"""Swing detection and market structure (HH/HL/LH/LL, BOS, CHoCH)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def find_pivots(df: pd.DataFrame, left: int = 3, right: int = 3) -> list[dict]:
    """Fractal pivots: a high strictly above `left` bars before and >= `right` bars after."""
    h, l = df["high"].to_numpy(), df["low"].to_numpy()
    out = []
    for i in range(left, len(df) - right):
        if h[i] > h[i - left:i].max() and h[i] >= h[i + 1:i + right + 1].max():
            out.append({"idx": i, "type": "H", "price": float(h[i])})
        if l[i] < l[i - left:i].min() and l[i] <= l[i + 1:i + right + 1].min():
            out.append({"idx": i, "type": "L", "price": float(l[i])})
    out.sort(key=lambda s: (s["idx"], 0 if s["type"] == "H" else 1))
    return out


def filter_swings(pivots: list[dict], atr_s: pd.Series | None, atr_mult: float = 0.75) -> list[dict]:
    """Alternate highs/lows (keep the extreme of consecutive same-type pivots)
    and drop legs smaller than atr_mult * ATR (zig-zag style)."""
    atr_v = atr_s.to_numpy() if atr_s is not None else None
    sw: list[dict] = []
    for p in pivots:
        if not sw:
            sw.append(dict(p))
            continue
        last = sw[-1]
        if p["type"] == last["type"]:
            if (p["type"] == "H" and p["price"] >= last["price"]) or (p["type"] == "L" and p["price"] <= last["price"]):
                sw[-1] = dict(p)
            continue
        thr = 0.0
        if atr_v is not None:
            a = atr_v[p["idx"]]
            thr = 0.0 if np.isnan(a) else atr_mult * a
        if abs(p["price"] - last["price"]) < thr:
            continue
        sw.append(dict(p))
    return sw


def label_structure(swings: list[dict]) -> list[dict]:
    last_h = last_l = None
    for s in swings:
        if s["type"] == "H":
            s["label"] = None if last_h is None else ("HH" if s["price"] > last_h else "LH")
            last_h = s["price"]
        else:
            s["label"] = None if last_l is None else ("HL" if s["price"] > last_l else "LL")
            last_l = s["price"]
    return swings


def detect_swings(df: pd.DataFrame, atr_s: pd.Series | None, left: int = 3, right: int = 3,
                  atr_mult: float = 0.75) -> list[dict]:
    sw = filter_swings(find_pivots(df, left, right), atr_s, atr_mult)
    for s in sw:
        s["confirm_idx"] = s["idx"] + right
        s["time"] = int(df["time"].iloc[s["idx"]])
    return label_structure(sw)


def detect_bos(df: pd.DataFrame, swings: list[dict]) -> tuple[list[dict], str | None]:
    """Walk bars in order; a close beyond the latest confirmed, unbroken swing
    is a break. Break in trend direction = BOS, against it = CHoCH."""
    c = df["close"].to_numpy()
    by_confirm: dict[int, list[dict]] = {}
    for s in swings:
        by_confirm.setdefault(s["confirm_idx"], []).append(s)
    act_h = act_l = None
    trend = None
    events = []
    for i in range(len(df)):
        if act_h is not None and c[i] > act_h["price"]:
            kind = "BOS" if trend == "bull" else ("CHoCH" if trend == "bear" else "BOS")
            events.append({"idx": i, "time": int(df["time"].iloc[i]), "type": kind, "dir": "bull",
                           "level": act_h["price"], "swing_idx": act_h["idx"]})
            trend, act_h = "bull", None
        elif act_l is not None and c[i] < act_l["price"]:
            kind = "BOS" if trend == "bear" else ("CHoCH" if trend == "bull" else "BOS")
            events.append({"idx": i, "time": int(df["time"].iloc[i]), "type": kind, "dir": "bear",
                           "level": act_l["price"], "swing_idx": act_l["idx"]})
            trend, act_l = "bear", None
        for s in by_confirm.get(i, []):  # available for breaks from the next bar
            if s["type"] == "H":
                act_h = s
            else:
                act_l = s
    return events, trend


def structure_bias(swings: list[dict], events: list[dict]) -> dict:
    """Combine last break direction with last swing labels into -2..+2."""
    score = 0
    trend = events[-1]["dir"] if events else None
    if trend == "bull":
        score += 1
    elif trend == "bear":
        score -= 1
    hs = [s for s in swings if s["type"] == "H" and s.get("label")]
    ls = [s for s in swings if s["type"] == "L" and s.get("label")]
    if hs and ls:
        lh, ll = hs[-1]["label"], ls[-1]["label"]
        if lh == "HH" and ll == "HL":
            score += 1
        elif lh == "LH" and ll == "LL":
            score -= 1
    label = "bull" if score > 0 else "bear" if score < 0 else "range"
    return {"score": score, "trend": trend, "bias": label,
            "last_event": events[-1] if events else None}
