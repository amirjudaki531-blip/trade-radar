import numpy as np
import pandas as pd


def frame_from_path(closes, spread=0.2, start=1_700_000_000, step=3600):
    """Candles whose open = previous close, high/low a bit beyond."""
    closes = np.asarray(closes, dtype=float)
    opens = np.r_[closes[0], closes[:-1]]
    highs = np.maximum(opens, closes) + spread
    lows = np.minimum(opens, closes) - spread
    return pd.DataFrame({"time": start + step * np.arange(len(closes)), "open": opens, "high": highs,
                         "low": lows, "close": closes, "volume": np.full(len(closes), 100.0)})


def zigzag(points, n_per_leg=8):
    out = []
    for a, b in zip(points[:-1], points[1:]):
        out += list(np.linspace(a, b, n_per_leg, endpoint=False))
    out.append(points[-1])
    return out


def bars(rows, start=1_700_000_000, step=3600):
    """rows: list of (o,h,l,c)."""
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close"])
    df.insert(0, "time", start + step * np.arange(len(df)))
    df["volume"] = 100.0
    return df
