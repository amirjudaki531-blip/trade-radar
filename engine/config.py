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
# v2: unfilled limits auto-expire (intraday 24h, swing 72h); scalp 4h; Iranian daily 120h
# (5 calendar days, because the Iranian market is shut on Friday and half-day Thursday)
EXPIRY_HOURS = {"intraday": 24, "swing": 72, "scalp": 4, "daily": 120, "trend": 4}
MAX_HOLD_HOURS = {"intraday": 48, "swing": 168, "scalp": 8, "daily": 480, "trend": 720}

FUNDING_CROWDED = 0.0003   # 0.03% per 8h
FNG_EXTREME_GREED = 80
FNG_EXTREME_FEAR = 20

USER_AGENT = "TradeRadar/1.0 (+https://github.com/amirjudaki531-blip/trade-radar)"

# ------------------------------------------------------------------ v2: Iranian market (tgju.org)
# Prices are stored in TOMAN (rial / 10). Daily OHLC only (tgju has no public intraday history).
IRAN = {
    "IR_GERAM18": {"name": "طلای ۱۸ عیار (گرم)", "key": "geram18", "analyze": True},
    "IR_SEKEE": {"name": "سکه امامی", "key": "sekee", "analyze": True},
    "IR_MESGHAL": {"name": "مثقال طلا", "key": "mesghal", "analyze": True},
    "IR_USD": {"name": "دلار آزاد", "key": "price_dollar_rl", "analyze": True},
}
IRAN_EXTRA = {  # quotes used for valuation only
    "geram24": "طلای ۲۴ عیار", "sekeb": "سکه بهار آزادی", "nim": "نیم سکه", "rob": "ربع سکه", "gerami": "سکه گرمی",
    "ons": "انس جهانی (دلار)",
}
TROY_OZ_G = 31.1035
COIN_GOLD_G = {"sekee": 8.133 * 0.9, "sekeb": 8.133 * 0.9, "nim": 4.0665 * 0.9, "rob": 2.03225 * 0.9,
               "gerami": 1.0 * 0.9}
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/124.0 Safari/537.36")
# News lockout for forex/gold setups around high-impact events (minutes)
NEWS_LOCK_MIN = 30
