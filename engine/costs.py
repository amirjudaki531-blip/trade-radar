"""v3: realistic round-trip trading costs, expressed in price units and in R.

* crypto: ~0.10% taker fees round trip + ~0.04% slippage = 0.14% of price
* forex/gold: typical retail spread + a little slippage, per pair, in price units
* Iran (tgju quotes): dealer buy/sell spread + commission ≈ 1.5% for gold/coin/mesghal, 0.8% for the free-market dollar
These are deliberately conservative averages; they are subtracted from every simulated or tracked result."""
from __future__ import annotations

CRYPTO_RT = 0.0014
FX_SPREAD = {"EURUSD": 0.00012, "GBPUSD": 0.00018, "USDJPY": 0.015, "AUDUSD": 0.00015, "USDCAD": 0.0002,
             "XAUUSD": 0.45}
IRAN_RT = {"IR_USD": 0.008}
IRAN_RT_DEFAULT = 0.015


def cost_price(symbol: str, kind: str, price: float) -> float:
    if kind == "crypto":
        return CRYPTO_RT * price
    if kind == "forex":
        return FX_SPREAD.get(symbol, 0.0002 * price)
    if kind == "iran":
        return IRAN_RT.get(symbol, IRAN_RT_DEFAULT) * price
    return 0.0


def cost_r(symbol: str, kind: str, entry: float, sl: float) -> float:
    risk = abs(entry - sl)
    return cost_price(symbol, kind, entry) / risk if risk > 0 else 9.99


def cost_points(cr: float) -> float:
    """Score component (0-7) that replaced the v2 R:R points: cost efficiency was the one feature whose link
    to net outcome held in-sample and out-of-sample in every market; a larger target R:R did not."""
    return 7 if cr <= 0.05 else 5 if cr <= 0.10 else 3 if cr <= 0.15 else 1 if cr <= 0.25 else 0


def describe() -> list[str]:
    return [f"کریپتو: {CRYPTO_RT*100:.2f}٪ رفت‌وبرگشت (کارمزد تیکر + اسلیپیج)",
            "فارکس/طلا: اسپرد هر جفت (EURUSD ۱٫۲، GBPUSD ۱٫۸، USDJPY ۱٫۵، AUDUSD ۱٫۵، USDCAD ۲ پیپ؛ طلا ۰٫۴۵ دلار)",
            f"ایران: طلا/سکه/مثقال {IRAN_RT_DEFAULT*100:.1f}٪ و دلار آزاد {IRAN_RT['IR_USD']*100:.1f}٪ (اختلاف خرید/فروش + کارمزد)"]
