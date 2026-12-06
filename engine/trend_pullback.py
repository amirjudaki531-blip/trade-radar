"""Rules v4 · SHADOW setup "روند + پولبک H4" (trend pullback), adapted from the 2MAAOS expert advisor of
geraked/metatrader5 (MIT License, (c) 2023-2024 Geraked, https://github.com/geraked/metatrader5).
Used WITHOUT the grid/martingale of the original (the grid is what produced the author's published profits).

Signal on a closed H4 bar (no look-ahead):
  long : Andean Oscillator bull line crosses above its signal line, bull > bear, SMA50 > SMA200 and the next
         bar's open is above SMA50 - 0.5 x |SMA50 - SMA200|            (short = mirror)
  entry: next H4 bar's open (market)
  stop : lowest low of the last 9 closed bars and the entry bar's open, minus a small buffer (EA: 10 bars, 100 pts)
  exit : no fixed target; trailing stop that keeps the trade's best excursion minus 0.5 x initial risk once that
         is beyond entry (EA "50% trailing stop"); cool-down 6 bars after a signal.
An independent 2-year test net of costs (2026-12-06) was positive in-sample and out-of-sample for crypto and
forex/gold (WR ~65-74%, about +0.08 to +0.12R per trade), but the edge is thin and concentrated in a few
symbols, and the trailing exit has no fixed R:R >= 2 target. So it runs in SHADOW mode: tracked like a real
setup and shown under "watch", never published. The learning loop flags it "ready for promotion" after
enough live evidence; publishing it still needs the user's approval (it breaks the 1:2 rule)."""
from __future__ import annotations

import numpy as np
import pandas as pd

STYLE = "trend"
SHADOW = True            # never published while True
TRAIL = 0.5
COOL_BARS = 6
SL_LOOKBACK = 10
H4 = 14400


def _sma(x, n):
    return pd.Series(x).rolling(n).mean().to_numpy()


def andean(o, c, length=50, sig=9):
    n = len(c)
    a = 2.0 / (length + 1)
    up1 = np.zeros(n); up2 = np.zeros(n); dn1 = np.zeros(n); dn2 = np.zeros(n)
    up1[0] = dn1[0] = c[0]
    up2[0] = dn2[0] = c[0] ** 2
    for i in range(1, n):
        up1[i] = max(c[i], o[i], up1[i - 1] - (up1[i - 1] - c[i]) * a)
        up2[i] = max(c[i] ** 2, o[i] ** 2, up2[i - 1] - (up2[i - 1] - c[i] ** 2) * a)
        dn1[i] = min(c[i], o[i], dn1[i - 1] + (c[i] - dn1[i - 1]) * a)
        dn2[i] = min(c[i] ** 2, o[i] ** 2, dn2[i - 1] + (c[i] ** 2 - dn2[i - 1]) * a)
    bull = np.sqrt(np.maximum(dn2 - dn1 ** 2, 0))
    bear = np.sqrt(np.maximum(up2 - up1 ** 2, 0))
    sigl = pd.Series(np.maximum(bull, bear)).ewm(span=sig, adjust=False).mean().to_numpy()
    return bull, bear, sigl


def sl_buffer(symbol: str, kind: str, price: float) -> float:
    """EA SLDev = 100 points: 1e-5 x price for crypto, real points for forex/gold."""
    if kind == "crypto":
        return 100 * 1e-5 * price
    pt = {"USDJPY": 1e-3, "XAUUSD": 1e-2}.get(symbol, 1e-5)
    return 100 * pt


def signals(h4: pd.DataFrame, symbol: str, kind: str) -> list[dict]:
    """All signals on fully closed H4 bars whose next bar has opened. h4 must contain closed bars plus,
    optionally, the forming bar (only its open is used). Returns dicts with entry time/price and stop."""
    if h4 is None or len(h4) < 260:
        return []
    o, h, l, c, t = (h4[k].to_numpy(float) for k in ("open", "high", "low", "close", "time"))
    bu, be, sg = andean(o, c)
    f, s = _sma(c, 50), _sma(c, 200)
    diff = np.abs(f - s)
    out, last = [], -10 ** 9
    for i in range(201, len(c) - 1):
        no = o[i + 1]
        L = bu[i - 1] <= sg[i - 1] and bu[i] > sg[i] and bu[i] > be[i] and f[i] > s[i] and no > f[i] - 0.5 * diff[i]
        S = be[i - 1] <= sg[i - 1] and be[i] > sg[i] and bu[i] < be[i] and f[i] < s[i] and no < f[i] + 0.5 * diff[i]
        if not (L or S) or i - last < COOL_BARS:
            continue
        lo = min(l[i - SL_LOOKBACK + 2:i + 1].min(), no)
        hi = max(h[i - SL_LOOKBACK + 2:i + 1].max(), no)
        buf = sl_buffer(symbol, kind, no)
        sl = lo - buf if L else hi + buf
        if (L and sl >= no) or (S and sl <= no):
            continue
        last = i
        out.append({"direction": "long" if L else "short", "signal_ts": int(t[i]), "entry_ts": int(t[i + 1]),
                    "entry": float(no), "sl": float(sl)})
    return out


def make_setup(sig: dict, symbol: str, kind: str, name: str, decimals: int, cost_price: float, now_ts: int) -> dict:
    sg = 1 if sig["direction"] == "long" else -1
    risk = abs(sig["entry"] - sig["sl"])
    rd = lambda x: round(float(x), decimals)  # noqa: E731
    return {
        "symbol": symbol, "kind": kind, "name": name, "direction": sig["direction"],
        "direction_fa": "خرید" if sg > 0 else "فروش", "style": STYLE, "timeframe": "H4", "shadow": True,
        "rules_version": "v4", "entry_mode": "market", "exit_plan": {"type": "trail", "level": TRAIL},
        "entry": rd(sig["entry"]), "entry_low": rd(sig["entry"]), "entry_high": rd(sig["entry"]), "sl": rd(sig["sl"]),
        "tp1": None, "tp2": None, "rr": None, "decimals": decimals, "cost_price": cost_price,
        "cost_r": round(cost_price / risk, 3) if risk else None, "tags": ["trend"], "zone_type": "trend",
        "created_ts": sig["entry_ts"], "expires_ts": sig["entry_ts"] + H4, "signal_ts": sig["signal_ts"],
        "detected_ts": now_ts, "score": None,
        "reasons": ["روند H4: SMA50 " + ("بالای" if sg > 0 else "زیر") + " SMA200",
                    "تقاطع خط " + ("صعودی" if sg > 0 else "نزولی") + " اسیلاتور Andean با خط سیگنال",
                    "حد ضرر زیر/بالای سوئینگ ۱۰ کندل اخیر؛ خروج با حد ضرر متحرک (۵۰٪ ریسک اولیه)",
                    "حالت سایه (آزمایشی): ثبت و پیگیری می‌شود ولی منتشر نمی‌شود — هدف ثابت ۱:۲ ندارد"],
        "invalidation": f"خوردن حد ضرر {rd(sig['sl'])}",
    }


def recent_setups(h4: pd.DataFrame, symbol: str, kind: str, name: str, decimals: int, cost_price: float,
                  now_ts: int, since_ts: int) -> list[dict]:
    """Shadow setups whose entry bar opened after since_ts (e.g. the previous analysis run)."""
    return [make_setup(s, symbol, kind, name, decimals, cost_price, now_ts)
            for s in signals(h4, symbol, kind) if since_ts < s["entry_ts"] <= now_ts]
