"""Publishing rules ("rules v4"), chosen by a walk-forward study (train = older ~16 months,
test = most recent 240 days, realistic costs, 11 crypto symbols for robustness). Every rule change is
logged with its date in data/rules_log.json.

v4 changes (2026-12-06)
* crypto: momentum alignment gate — at least 3 of 4 checks agree with the trade direction (3-day return,
  14-day return, price vs weekly anchored VWAP, recent break of structure). Each check had a positive link
  to the net result in-sample AND out-of-sample (time-series momentum literature).
* forex & gold: volatility gate raised from ATR percentile 40 to 60 (better in both periods).
* trade plan for crypto + forex/gold: TP1 at 0.7R closes 1/3 of the position, stop moves to breakeven,
  the remaining 2/3 runs to the final structural target (R:R >= 2 to the final target still required).
  This was the highest win rate whose expectancy stayed positive in-sample and out-of-sample.
* crowded funding is no longer a score penalty (crowded side did better in the 2-year data); shown as info.
* a learning loop (engine/learning.py) adjusts scores per setup type / symbol from live results with a
  backtest prior, and can switch off a type or symbol whose combined edge turns negative.

Kept from v3: crypto confirmation entry, intraday + swing only, cost <= 0.2R, ATR percentile >= 40, crypto
score >= 55; forex/gold swing only, score >= 70; Iran long only, cost <= 0.25R (watch-only in practice)."""
from __future__ import annotations

from .config import MIN_RR, NEAR_MIN_SCORE, NEAR_MIN_RR
from .costs import cost_price

RULES_VERSION = "v4"
EXIT_V4 = {"tp1_r": 0.7, "frac": round(1 / 3, 4), "be": True}
RULESETS = {
    "v4": {
        "crypto": {"styles": ("intraday", "swing"), "entry": "confirm", "min_score": 55, "max_cost_r": 0.20,
                   "min_atr_pct": 40, "min_momentum": 3, "long_only": False, "exit": EXIT_V4},
        "forex": {"styles": ("swing",), "entry": "limit", "min_score": 70, "max_cost_r": 0.20,
                  "min_atr_pct": 60, "min_momentum": 0, "long_only": False, "exit": EXIT_V4},
        "iran": {"styles": ("daily",), "entry": "limit", "min_score": 70, "max_cost_r": 0.25,
                 "min_atr_pct": 0, "min_momentum": 0, "long_only": True, "exit": None},
    },
    "v3": {
        "crypto": {"styles": ("intraday", "swing"), "entry": "confirm", "min_score": 55, "max_cost_r": 0.20,
                   "min_atr_pct": 40, "min_momentum": 0, "long_only": False, "exit": None},
        "forex": {"styles": ("swing",), "entry": "limit", "min_score": 70, "max_cost_r": 0.20,
                  "min_atr_pct": 40, "min_momentum": 0, "long_only": False, "exit": None},
        "iran": {"styles": ("daily",), "entry": "limit", "min_score": 70, "max_cost_r": 0.25,
                 "min_atr_pct": 0, "min_momentum": 0, "long_only": True, "exit": None},
    },
}
RULES = RULESETS[RULES_VERSION]
CONFIRM_LATE_R = 0.8     # confirmation close already within 0.8R of TP1 -> too late, idea skipped
STYLE_FA = {"intraday": "روزانه", "swing": "سوئینگ", "scalp": "اسکالپ", "daily": "روزانه ایران"}

# setups without a market (legacy callers) keep the v2 behaviour: score >= 70, R:R >= 2, no extra gates
LEGACY = {"styles": ("intraday", "swing", "scalp", "daily"), "entry": "limit", "min_score": 70,
          "max_cost_r": 99.0, "min_atr_pct": 0, "min_momentum": 0, "long_only": False, "exit": None}


def rule_for(kind: str | None, version: str | None = None) -> dict:
    return RULESETS.get(version or RULES_VERSION, RULES).get(kind, LEGACY)


def partial_target(entry: float, sl: float, direction: str, plan: dict | None) -> float | None:
    if not plan:
        return None
    sg = 1 if direction == "long" else -1
    return entry + sg * plan["tp1_r"] * abs(entry - sl)


def prepare(setup: dict) -> dict:
    """Stamps the execution fields on a fresh setup (entry mode, confirmation level, v4 trade plan)."""
    r = rule_for(setup.get("kind"))
    setup["entry_mode"] = r["entry"]
    setup["rules_version"] = RULES_VERSION
    setup["cost_price"] = cost_price(setup["symbol"], setup["kind"], setup["entry"])
    ref = setup["entry"]
    if r["entry"] == "confirm":
        setup["confirm_level"] = setup["entry_high"] if setup["direction"] == "long" else setup["entry_low"]
        risk = abs(setup["confirm_level"] - setup["sl"])
        setup["rr_confirm"] = round(abs(setup["tp1"] - setup["confirm_level"]) / risk, 2) if risk else None
        ref = setup["confirm_level"]
    if r["exit"]:
        setup["exit_plan"] = dict(r["exit"])
        tp = partial_target(ref, setup["sl"], setup["direction"], r["exit"])
        setup["tp_partial"] = round(tp, setup.get("decimals", 8)) if tp is not None else None
    return setup


def blockers(setup: dict, version: str | None = None) -> list[str]:
    """Persian reasons why a setup may not be published (empty list = passes the gates).
    Score and R:R thresholds are checked separately by the selector."""
    v = version or RULES_VERSION
    r = rule_for(setup.get("kind"), v)
    out = []
    if setup["style"] not in r["styles"]:
        out.append(f"سبک «{STYLE_FA.get(setup['style'], setup['style'])}» در قوانین {v} منتشر نمی‌شود (پس از هزینه‌ها در بک‌تست زیان‌ده بود)")
    if r["long_only"] and setup["direction"] != "long":
        out.append("فروش (شورت) در بازار فیزیکی طلا و سکه ایران عملاً ممکن نیست و در بک‌تست زیان‌ده بود")
    cr = setup.get("cost_r")
    if cr is not None and cr > r["max_cost_r"]:
        out.append(f"هزینه معامله حدود {cr:.2f}R از ریسک است (سقف {r['max_cost_r']:g}R) — حد ضرر نسبت به اسپرد/کارمزد خیلی کوچک است")
    ap = setup.get("atr_pct")
    if r["min_atr_pct"] and ap is not None and ap < r["min_atr_pct"]:
        out.append(f"نوسان پایین: ATR در صدک {ap:.0f} از ۲۰۰ کندل اخیر (حداقل {r['min_atr_pct']})")
    if r["min_momentum"]:
        m = setup.get("momentum") or {}
        cnt = m.get("count", 0)
        if cnt < r["min_momentum"]:
            out.append(f"هم‌جهتی مومنتوم {cnt} از ۴ (حداقل {r['min_momentum']}): بازده ۳ و ۱۴ روزه، VWAP هفتگی و شکست ساختار باید با جهت ستاپ هم‌سو باشند")
    if v == RULES_VERSION:
        out += list(setup.get("learning_blocked") or [])
    return out


def publishable(setup: dict, score_key: str = "score", version: str | None = None) -> bool:
    r = rule_for(setup.get("kind"), version)
    return (not blockers(setup, version)) and setup[score_key] >= r["min_score"] and setup["rr"] >= MIN_RR


def near_ok(setup: dict, score_key: str = "score") -> bool:
    return setup[score_key] >= NEAR_MIN_SCORE and setup["rr"] >= NEAR_MIN_RR


def select(cands: list[dict], score_key: str = "score") -> tuple[list[dict], list[dict]]:
    """Per symbol: publish the best qualifying setup per style in a single direction; otherwise the best
    near/watch idea (below threshold or blocked by a gate, with its reasons)."""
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


def describe(version: str | None = None) -> dict:
    v = version or RULES_VERSION
    return {"version": v, "markets": {k: {**x, "styles": list(x["styles"])} for k, x in RULESETS[v].items()},
            "min_rr": MIN_RR, "exit_plan": EXIT_V4 if v == "v4" else None}
