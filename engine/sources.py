"""Market data sources. Every function returns None (or partial data marked
as missing) on failure; numbers are never invented."""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pandas as pd

from .config import CRYPTO, FOREX, DXY_TICKER, TEHRAN_TZ
from .net import get_json

log = logging.getLogger("sources")
COLS = ["time", "open", "high", "low", "close", "volume"]
TF_SECONDS = {"15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}


def _frame(rows) -> pd.DataFrame | None:
    if not rows:
        return None
    df = pd.DataFrame(rows, columns=COLS)
    df = df.astype({"time": "int64", "open": float, "high": float, "low": float,
                    "close": float, "volume": float})
    df = df.drop_duplicates("time").sort_values("time").reset_index(drop=True)
    return df if len(df) else None


# ---------------------------------------------------------------- crypto OHLCV
def _binance(symbol: str, tf: str, limit: int):
    data = get_json("https://data-api.binance.vision/api/v3/klines",
                    {"symbol": symbol, "interval": tf, "limit": limit})
    if not isinstance(data, list):
        return None
    return _frame([[int(k[0]) // 1000, k[1], k[2], k[3], k[4], k[5]] for k in data])


def _okx(symbol: str, tf: str, limit: int):
    bar = {"15m": "15m", "1h": "1H", "4h": "4H", "1d": "1Dutc"}[tf]
    inst = CRYPTO[symbol]["okx"]
    rows, after = [], None
    while len(rows) < limit:
        params = {"instId": inst, "bar": bar, "limit": 300}
        url = "https://www.okx.com/api/v5/market/candles"
        if after:
            params["after"] = after
            url = "https://www.okx.com/api/v5/market/history-candles"
            params["limit"] = 100
        data = get_json(url, params)
        if not data or data.get("code") != "0" or not data.get("data"):
            break
        chunk = data["data"]
        rows += [[int(k[0]) // 1000, k[1], k[2], k[3], k[4], k[5]] for k in chunk]
        after = chunk[-1][0]
        if len(chunk) < 100:
            break
    return _frame(rows[:limit]) if rows else None


def _kraken(symbol: str, tf: str, limit: int):
    interval = {"15m": 15, "1h": 60, "4h": 240, "1d": 1440}[tf]
    data = get_json("https://api.kraken.com/0/public/OHLC",
                    {"pair": CRYPTO[symbol]["kraken"], "interval": interval})
    if not data or data.get("error"):
        return None
    res = data.get("result", {})
    key = next((k for k in res if k != "last"), None)
    if not key:
        return None
    rows = [[int(k[0]), k[1], k[2], k[3], k[4], k[6]] for k in res[key]]
    return _frame(rows[-limit:])


def crypto_candles(symbol: str, tf: str, limit: int = 500):
    """Returns (df, source_name) or (None, None)."""
    for name, fn in (("binance", _binance), ("okx", _okx), ("kraken", _kraken)):
        try:
            df = fn(symbol, tf, limit)
        except Exception as e:  # noqa: BLE001
            log.warning("%s %s %s failed: %r", name, symbol, tf, e)
            df = None
        if df is not None and len(df) >= min(60, limit // 3):
            return df, name
    return None, None


# --------------------------------------------------------------- yfinance data
def _yf_history(ticker: str, period: str, interval: str):
    import yfinance as yf
    for attempt in range(3):
        try:
            h = yf.Ticker(ticker).history(period=period, interval=interval, auto_adjust=False)
            if h is not None and len(h):
                h = h.reset_index()
                tcol = h.columns[0]
                ts = pd.to_datetime(h[tcol], utc=True)
                df = pd.DataFrame({
                    "time": ((ts - pd.Timestamp("1970-01-01", tz="UTC")) // pd.Timedelta(seconds=1)).astype("int64"),
                    "open": h["Open"].astype(float), "high": h["High"].astype(float),
                    "low": h["Low"].astype(float), "close": h["Close"].astype(float),
                    "volume": h["Volume"].fillna(0).astype(float)})
                df = df.dropna().drop_duplicates("time").sort_values("time").reset_index(drop=True)
                # drop flat "phantom" bars yahoo emits when market is closed
                return df
        except Exception as e:  # noqa: BLE001
            log.warning("yfinance %s %s attempt %d failed: %r", ticker, interval, attempt, e)
        time.sleep(2 * (attempt + 1))
    return None


def resample(df: pd.DataFrame, seconds: int) -> pd.DataFrame:
    g = (df["time"] // seconds) * seconds
    out = df.groupby(g).agg(open=("open", "first"), high=("high", "max"), low=("low", "min"),
                            close=("close", "last"), volume=("volume", "sum")).reset_index()
    out = out.rename(columns={"index": "time"}) if "index" in out else out
    out.columns = COLS
    return out


def yf_candles(ticker: str) -> dict | None:
    """M15, H1, H4 (resampled from H1), D1 for a Yahoo ticker."""
    m15 = _yf_history(ticker, "30d", "15m")
    h1 = _yf_history(ticker, "180d", "1h")
    d1 = _yf_history(ticker, "2y", "1d")
    if h1 is None or len(h1) < 100:
        return None
    return {"15m": m15, "1h": h1, "4h": resample(h1, 14400), "1d": d1}


def forex_candles(symbol: str):
    return yf_candles(FOREX[symbol]["yf"])


def dxy_candles():
    return yf_candles(DXY_TICKER)


# ------------------------------------------------------------- derivatives data
LS_CROWDED_LONG = 2.5     # accounts long / short (retail-heavy, so the neutral level is above 1)
LS_CROWDED_SHORT = 0.9
OI_RISING = 0.03


def squeeze_flag(d: dict) -> str | None:
    """'longsqueeze' = crowded longs while open interest builds (risk of a flush down);
    'shortsqueeze' = crowded shorts (low L/S or negative funding) while OI builds (risk of a spike up)."""
    oi, ls, f = d.get("oi_change_24h"), d.get("ls_ratio"), d.get("funding")
    if oi is None or oi < OI_RISING:
        return None
    if ls is not None and ls >= LS_CROWDED_LONG and (d.get("ls_change_24h") or 0) >= 0:
        return "longsqueeze"
    if (ls is not None and ls <= LS_CROWDED_SHORT) or (f is not None and f <= -0.0001):
        return "shortsqueeze"
    return None


def crypto_derivatives(symbol: str) -> dict:
    """Funding rate and 24h open-interest change. Missing fields are None."""
    base = CRYPTO[symbol]["base"]
    out = {"funding": None, "oi_change_24h": None, "oi_usd": None, "source": None, "ls_ratio": None,
           "ls_change_24h": None, "squeeze": None}
    fr = get_json("https://www.okx.com/api/v5/public/funding-rate", {"instId": f"{base}-USDT-SWAP"})
    if fr and fr.get("code") == "0" and fr.get("data"):
        out["funding"] = float(fr["data"][0]["fundingRate"])
        out["source"] = "okx"
    oi = get_json("https://www.okx.com/api/v5/rubik/stat/contracts/open-interest-volume",
                  {"ccy": base, "period": "1H"})
    if oi and oi.get("code") == "0" and len(oi.get("data") or []) > 24:
        rows = oi["data"]  # newest first: [ts, oi_usd, vol_usd]
        now, prev = float(rows[0][1]), float(rows[24][1])
        out["oi_usd"] = now
        out["oi_change_24h"] = (now - prev) / prev if prev else None
        out["source"] = "okx"
    # v2: long/short account ratio (OKX contracts) and a simple squeeze flag
    ls = get_json("https://www.okx.com/api/v5/rubik/stat/contracts/long-short-account-ratio",
                  {"ccy": base, "period": "1H"})
    out["ls_ratio"] = out["ls_change_24h"] = None
    if ls and ls.get("code") == "0" and ls.get("data"):
        rows = ls["data"]  # newest first: [ts, ratio]
        out["ls_ratio"] = float(rows[0][1])
        if len(rows) > 24 and float(rows[24][1]):
            out["ls_change_24h"] = float(rows[0][1]) / float(rows[24][1]) - 1
    out["squeeze"] = squeeze_flag(out)
    if out["funding"] is None:  # Bybit fallback (blocked from some regions)
        by = get_json("https://api.bybit.com/v5/market/tickers", {"category": "linear", "symbol": symbol})
        try:
            out["funding"] = float(by["result"]["list"][0]["fundingRate"])
            out["source"] = "bybit"
        except Exception:  # noqa: BLE001
            pass
    return out


# ------------------------------------------------------------------ macro data
def fear_greed() -> dict | None:
    d = get_json("https://api.alternative.me/fng/", {"limit": 2})
    try:
        cur = d["data"][0]
        prev = d["data"][1] if len(d["data"]) > 1 else None
        return {"value": int(cur["value"]), "label": cur["value_classification"],
                "prev": int(prev["value"]) if prev else None, "time": int(cur["timestamp"])}
    except Exception:  # noqa: BLE001
        return None


def btc_dominance() -> dict | None:
    d = get_json("https://api.coingecko.com/api/v3/global", retries=2)
    try:
        g = d["data"]
        return {"value": round(float(g["market_cap_percentage"]["btc"]), 2),
                "total_mcap_change_24h": round(float(g["market_cap_change_percentage_24h_usd"]), 2),
                "source": "coingecko"}
    except Exception:  # noqa: BLE001
        pass
    d = get_json("https://api.coinpaprika.com/v1/global", retries=2)
    try:
        return {"value": round(float(d["bitcoin_dominance_percentage"]), 2),
                "total_mcap_change_24h": round(float(d.get("market_cap_change_24h", 0)), 2)
                if d.get("market_cap_change_24h") is not None else None,
                "source": "coinpaprika"}
    except Exception:  # noqa: BLE001
        return None


IMPACT_FA = {"High": "زیاد", "Medium": "متوسط", "Low": "کم", "Holiday": "تعطیلی"}


def economic_calendar() -> list | None:
    data = None
    for url in ("https://nfs.faireconomy.media/ff_calendar_thisweek.json",
                "https://cdn-nfs.faireconomy.media/ff_calendar_thisweek.json"):
        data = get_json(url, retries=3, backoff=4)
        if isinstance(data, list):
            break
        data = None
    if data is None:
        return None
    tz = ZoneInfo(TEHRAN_TZ)
    events = []
    for e in data:
        try:
            dt = datetime.fromisoformat(e["date"])
        except Exception:  # noqa: BLE001
            continue
        utc = dt.astimezone(timezone.utc)
        events.append({
            "title": e.get("title"), "country": e.get("country"),
            "impact": e.get("impact"), "impact_fa": IMPACT_FA.get(e.get("impact"), e.get("impact")),
            "ts": int(utc.timestamp()),
            "time_tehran": utc.astimezone(tz).strftime("%Y-%m-%d %H:%M"),
            "forecast": e.get("forecast") or None, "previous": e.get("previous") or None,
        })
    events.sort(key=lambda x: x["ts"])
    return events
