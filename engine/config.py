"""Static configuration for the Trade Radar engine."""
from __future__ import annotations

TEHRAN_TZ = "Asia/Tehran"

CRYPTO = {
    "BTCUSDT": {"name": "بیت‌کوین", "base": "BTC", "okx": "BTC-USDT", "kraken": "XBTUSDT"},
    "ETHUSDT": {"name": "اتریوم", "base": "ETH", "okx": "ETH-USDT", "kraken": "ETHUSDT"},
    "SOLUSDT": {"name": "سولانا", "base": "SOL", "okx": "SOL-USDT", "kraken": "SOLUSDT"},
    "BNBUSDT": {"name": "بی‌ان‌بی", "base": "BNB", "okx": "BNB-USDT", "kraken": "BNBUSD"},
    "XRPUSDT": {"name": "ریپل", "base": "XRP", "okx": "XRP-USDT", "kraken": "XRPUSDT"},
}

FOREX = {
    "EURUSD": {"name": "یورو / دلار", "yf": "EURUSD=X", "ccy": ["EUR", "USD"], "usd_side": "quote", "pip": 0.0001},
    "GBPUSD": {"name": "پوند / دلار", "yf": "GBPUSD=X", "ccy": ["GBP", "USD"], "usd_side": "quote", "pip": 0.0001},
    "USDJPY": {"name": "دلار / ین", "yf": "USDJPY=X", "ccy": ["USD", "JPY"], "usd_side": "base", "pip": 0.01},
    "AUDUSD": {"name": "دلار استرالیا / دلار", "yf": "AUDUSD=X", "ccy": ["AUD", "USD"], "usd_side": "quote", "pip": 0.0001},
    "USDCAD": {"name": "دلار / دلار کانادا", "yf": "USDCAD=X", "ccy": ["USD", "CAD"], "usd_side": "base", "pip": 0.0001},
    "XAUUSD": {"name": "طلا (انس)", "yf": "GC=F", "ccy": ["USD"], "usd_side": "quote", "pip": 0.1},
}

DXY_TICKER = "DX-Y.NYB"

# Publishing thresholds
MIN_SCORE = 70
NEAR_MIN_SCORE = 55
MIN_RR = 2.0
NEAR_MIN_RR = 1.5

# Candle storage for the web chart
STORE_H1 = 300
STORE_H4 = 300
STORE_M15 = 150
STORE_D1 = 200

# Setup lifetime (hours) for the pending limit order and max holding after fill
EXPIRY_HOURS = {"intraday": 24, "swing": 72}
MAX_HOLD_HOURS = {"intraday": 48, "swing": 168}

FUNDING_CROWDED = 0.0003   # 0.03% per 8h
FNG_EXTREME_GREED = 80
FNG_EXTREME_FEAR = 20

USER_AGENT = "TradeRadar/1.0 (+https://github.com/amirjudaki531-blip/trade-radar)"
