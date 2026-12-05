"""v3 publishing rules ("rules v3"), chosen by a walk-forward study (train = older ~16 months,
test = most recent 240 days, realistic costs). Only changes that improved out-of-sample expectancy were kept.

Adopted
* crypto: confirmation entry (price tags the zone, then an M15 candle closes back beyond the zone edge;
  entry at that close) instead of a blind limit at the zone mid; intraday + swing only (scalp dropped:
  costs ≈ 0.4–1R per trade); cost ≤ 0.2R; entry-timeframe ATR in its upper 60% (ATR percentile ≥ 40);
  score ≥ 55 (score re-weighted: R:R points replaced by cost-efficiency points).
* forex & gold: swing only (the only style with enough history to test; intraday/scalp shown as watch),
  limit at zone mid as before; re-weighted score ≥ 70; ATR percentile ≥ 40; cost ≤ 0.2R.
* Iran: long only (no practical short in physical gold/coin; shorts lost heavily in the backtest) and cost
  ≤ 0.25R. With a ~1.5% dealer spread almost no daily setup passes, so Iranian ideas mostly appear as
  "watch" (near) items with the reason shown.
Rejected (no out-of-sample improvement or worse in-sample): session filter, trend-alignment filter,
partial at 1R / breakeven at 1R / trailing exits, first-touch-only zones, max entry distance, ADX/EMA-slope
regime filter, higher thresholds for crypto."""
from __future__ import annotations

from .config import MIN_RR, NEAR_MIN_SCORE, NEAR_MIN_RR
from .costs import cost_price

RULES_VERSION = "v3"
RULES = {
    "crypto": {"styles": ("intraday", "swing"), "entry": "confirm", "min_score": 55, "max_cost_r": 0.20,
               "min_atr_pct": 40, "long_only": False},
    "forex": {"styles": ("swing",), "entry": "limit", "min_score": 70, "max_cost_r": 0.20,
              "min_atr_pct": 40, "long_only": False},
    "iran": {"styles": ("daily",), "entry": "limit", "min_score": 70, "max_cost_r": 0.25,
             "min_atr_pct": 0, "long_only": True},
}
CONFIRM_LATE_R = 0.8     # confirmation close already within 0.8R of TP1 -> too late, idea skipped
STYLE_FA = {"intraday": "روزانه", "swing": "سوئینگ", "scalp": "اسکالپ", "daily": "روزانه ایران"}


# setups without a market (legacy callers) keep the v2 behaviour: score >= 70, R:R >= 2, no extra gates
LEGACY = {"styles": ("intraday", "swing", "scalp", "daily"), "entry": "limit", "min_score": 70,
          "max_cost_r": 99.0, "min_atr_pct": 0, "long_only": False}


def rule_for(kind: str | None) -> dict:
    return RULES.get(kind, LEGACY)


def prepare(setup: dict) -> dict:
    """Stamps the v3 execution fields on a fresh setup (entry mode and confirmation level)."""
    r = rule_for(setup.get("kind"))
    setup["entry_mode"] = r["entry"]
    setup["rules_version"] = RULES_VERSION
    setup["cost_price"] = cost_price(setup["symbol"], setup["kind"], setup["entry"])
    if r["entry"] == "confirm":
        setup["confirm_level"] = setup["entry_high"] if setup["direction"] == "long" else setup["entry_low"]
        risk = abs(setup["confirm_level"] - setup["sl"])
        setup["rr_confirm"] = round(abs(setup["tp1"] - setup["confirm_level"]) / risk, 2) if risk else None
    return setup


def blockers(setup: dict) -> list[str]:
    """Persian reasons why a setup may not be published under rules v3 (empty list = passes the gates).
    Score and R:R thresholds are checked separately by the selector."""
    r = rule_for(setup.get("kind"))
    out = []
    if setup["style"] not in r["styles"]:
        out.append(f"سبک «{STYLE_FA.get(setup['style'], setup['style'])}» در قوانین v3 منتشر نمی‌شود (پس از هزینه‌ها در بک‌تست زیان‌ده بود)")
    if r["long_only"] and setup["direction"] != "long":
        out.append("فروش (شورت) در بازار فیزیکی طلا و سکه ایران عملاً ممکن نیست و در بک‌تست زیان‌ده بود")
    cr = setup.get("cost_r")
    if cr is not None and cr > r["max_cost_r"]:
        out.append(f"هزینه معامله حدود {cr:.2f}R از ریسک است (سقف {r['max_cost_r']:g}R) — حد ضرر نسبت به اسپرد/کارمزد خیلی کوچک است")
    ap = setup.get("atr_pct")
    if r["min_atr_pct"] and ap is not None and ap < r["min_atr_pct"]:
        out.append(f"نوسان پایین: ATR در صدک {ap:.0f} از ۲۰۰ کندل اخیر (حداقل {r['min_atr_pct']})")
    return out


def publishable(setup: dict, score_key: str = "score") -> bool:
    r = rule_for(setup.get("kind"))
    return (not blockers(setup)) and setup[score_key] >= r["min_score"] and setup["rr"] >= MIN_RR


def near_ok(setup: dict, score_key: str = "score") -> bool:
    return setup[score_key] >= NEAR_MIN_SCORE and setup["rr"] >= NEAR_MIN_RR


def select(cands: list[dict], score_key: str = "score") -> tuple[list[dict], list[dict]]:
    """Per symbol: publish the best qualifying setup per style in a single direction; otherwise the best
    near/watch idea (below threshold or blocked by a v3 gate, with its reasons)."""
    pub, near = [], []
    by_sym: dict[str, list[dict]] = {}
    for c in cands:
        by_sym.setdefault(c["symbol"], []).append(c)
    for sym, lst in by_sym.items():
        lst.sort(key=lambda c: (-c[score_key], -c["rr"]))
        ok = [c for c in lst if publishable(c, score_key)]
        if ok:
            d, styles = ok[0]["direction"], set()
            for c in ok:
                if c["direction"] == d and c["style"] not in styles:
                    pub.append(c)
                    styles.add(c["style"])
        else:
            nr = [c for c in lst if near_ok(c, score_key)]
            if nr:
                b = nr[0]
                b["blocked"] = blockers(b)
                if not b["blocked"] and b[score_key] < rule_for(b.get("kind"))["min_score"]:
                    b["blocked"] = [f"امتیاز {b[score_key]:g} کمتر از حد انتشار {rule_for(b.get('kind'))['min_score']}"]
                near.append(b)
    pub.sort(key=lambda c: -c[score_key])
    near.sort(key=lambda c: -c[score_key])
    return pub, near


def describe() -> dict:
    return {"version": RULES_VERSION, "markets": {k: {**v, "styles": list(v["styles"])} for k, v in RULES.items()},
            "min_rr": MIN_RR}
