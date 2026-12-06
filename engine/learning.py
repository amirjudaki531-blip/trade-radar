"""Rules v4 learning loop ("یادگیری خودکار").

Every analysis run re-estimates, for each segment, how the published setups are really doing:
  type:<market>:<style>   e.g. type:crypto:swing     (can be switched off)
  sym:<symbol>            e.g. sym:BTCUSDT           (can be switched off)
  tag:<setup tag>         e.g. tag:ob                (score only)

Estimates combine the live track record (closed v4 setups of the last WINDOW_DAYS) with a prior from the
latest walk-forward backtest (data/backtest.json "by_segment"):
  win rate   Beta-Binomial:  (n0 * p_bt + hits) / (n0 + n_live)        hits = trades that reached TP1
  expectancy shrinkage:      (n0 * E_bt + sum R_live) / (n0 + n_live)
with prior strength n0 = min(backtest trades, PRIOR_CAP).

Bounded actions
* score: per segment ADJ_PER_R points per 1R of estimated expectancy, capped ±SEG_CAP; the setup's total
  is capped ±TOTAL_CAP. Live-driven only once a segment has MIN_LIVE closed trades; before that a
  backtest-only seed at half weight is used when the backtest has >= PRIOR_MIN trades.
* switch-off: a type/symbol segment with >= MIN_LIVE_OFF live trades whose estimated expectancy plus one
  standard error is still below 0 stops publishing (its ideas show as watch items with the reason). It
  switches back on automatically when that no longer holds.
Every switch-off / switch-on is appended to data/rules_log.json with its date."""
from __future__ import annotations

import math
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

WINDOW_DAYS = 90
PRIOR_CAP = 30
PRIOR_MIN = 30
MIN_LIVE = 10
MIN_LIVE_OFF = 15
ADJ_PER_R = 8.0
SEG_CAP = 6.0
TOTAL_CAP = 10.0
DEFAULT_SD = 1.0
FILLED = {"win", "loss", "be", "closed_time"}
TEH = ZoneInfo("Asia/Tehran")
MARKET_FA = {"crypto": "کریپتو", "forex": "فارکس/طلا", "iran": "ایران"}
STYLE_FA = {"intraday": "روزانه", "swing": "سوئینگ", "scalp": "اسکالپ", "daily": "روزانه ایران",
            "trend": "روند + پولبک H4 (سایه)"}
PROMO_MIN_LIVE = 20       # shadow setup: at least 20 closed live (paper) trades ...
PROMO_MIN_DAYS = 28       # ... collected over at least 4 weeks ...
# ... and estimated expectancy minus one standard error above 0 -> "ready for promotion" (user approval needed)
TAG_FA = {"ob": "اوردربلاک", "fvg": "FVG", "sd": "عرضه/تقاضا", "sr": "حمایت/مقاومت", "sweep": "جمع‌آوری نقدینگی",
          "bos": "شکست ساختار"}


def segments(s: dict) -> list[str]:
    if s.get("shadow") or s.get("style") == "trend":
        return [f"type:{s.get('kind')}:{s.get('style')}"]     # shadow setups never touch real-setup segments
    out = [f"type:{s.get('kind')}:{s.get('style')}", f"sym:{s.get('symbol')}"]
    out += [f"tag:{t}" for t in (s.get("tags") or [])]
    return out


def seg_label(key: str) -> str:
    kind, _, rest = key.partition(":")
    if kind == "type":
        m, _, st = rest.partition(":")
        return f"{MARKET_FA.get(m, m)} · {STYLE_FA.get(st, st)}"
    if kind == "tag":
        return TAG_FA.get(rest, rest)
    return rest


def hit1_of(s: dict) -> bool:
    if s.get("style") == "trend":          # trailing exit, no TP1: a "hit" is a trade closed in profit
        return (s.get("result_r") or 0) > 0
    return bool(s.get("tp1_at")) or s.get("status") == "win"


def live_stats(signals: list[dict], now_ts: int, version: str = "v4") -> dict:
    since = now_ts - WINDOW_DAYS * 86400
    st: dict[str, dict] = {}
    for s in signals:
        if s.get("rules_version") != version or s.get("status") not in FILLED or s.get("result_r") is None:
            continue
        if (s.get("closed_at") or 0) < since:
            continue
        r = float(s["result_r"])
        for k in segments(s):
            a = st.setdefault(k, {"n": 0, "hits": 0, "sum_r": 0.0, "sum_r2": 0.0, "first_ts": s.get("created_ts") or s["closed_at"]})
            a["first_ts"] = min(a["first_ts"], s.get("created_ts") or s["closed_at"])
            a["n"] += 1
            a["hits"] += int(hit1_of(s))
            a["sum_r"] += r
            a["sum_r2"] += r * r
    return st


def _clip(x: float, cap: float) -> float:
    return max(-cap, min(cap, x))


def estimate(live: dict | None, prior: dict | None) -> dict:
    """Posterior summary of one segment (see module doc)."""
    live = live or {"n": 0, "hits": 0, "sum_r": 0.0, "sum_r2": 0.0}
    prior = prior or {}
    n_bt = int(prior.get("n") or 0)
    p_bt = (prior.get("tp1_rate") or 0) / 100 if prior.get("tp1_rate") is not None else None
    e_bt = prior.get("avg_r")
    sd = prior.get("sd_r") or DEFAULT_SD
    n0 = min(n_bt, PRIOR_CAP) if (p_bt is not None and e_bt is not None) else 0
    n = live["n"]
    tot = n0 + n
    if tot == 0:
        return {"n_live": 0, "n_prior": 0, "wr": None, "exp": None, "se": None}
    wr = ((n0 * p_bt if n0 else 0.0) + live["hits"]) / tot
    exp = ((n0 * e_bt if n0 else 0.0) + live["sum_r"]) / tot
    if n >= 2:
        var_l = max(0.0, (live["sum_r2"] - live["sum_r"] ** 2 / n) / (n - 1))
        sd = math.sqrt((n0 * sd * sd + n * var_l) / tot) if tot else sd
    return {"n_live": n, "n_prior": n0, "wr": round(100 * wr, 1), "exp": round(exp, 3),
            "se": round(sd / math.sqrt(tot), 3),
            "live_wr": round(100 * live["hits"] / n, 1) if n else None,
            "live_avg_r": round(live["sum_r"] / n, 3) if n else None,
            "bt_n": n_bt, "bt_wr": prior.get("tp1_rate"), "bt_avg_r": e_bt}


def update(signals: list[dict], backtest: dict | None, now_ts: int, prev: dict | None = None) -> tuple[dict, list[dict]]:
    """Returns (state, changes). state["segments"][key] = estimate + points + off flag."""
    priors = (backtest or {}).get("by_segment") or {}
    live = live_stats(signals, now_ts)
    prev_off = {k for k, v in ((prev or {}).get("segments") or {}).items() if v.get("off")}
    segs = {}
    for key in sorted(set(priors) | set(live)):
        e = estimate(live.get(key), priors.get(key))
        if e["exp"] is None:
            continue
        if e["n_live"] >= MIN_LIVE:
            pts, src = _clip(round(ADJ_PER_R * e["exp"], 1), SEG_CAP), "live"
        elif (e.get("bt_n") or 0) >= PRIOR_MIN and e.get("bt_avg_r") is not None:
            pts, src = _clip(round(ADJ_PER_R * 0.5 * e["bt_avg_r"], 1), SEG_CAP), "backtest"
        else:
            pts, src = 0.0, None
        off = (not key.startswith("tag:")) and (not key.endswith(":trend")) and e["n_live"] >= MIN_LIVE_OFF and (e["exp"] + e["se"]) < 0
        segs[key] = {**e, "points": pts, "source": src, "off": off, "label": seg_label(key)}
    changes = []
    date = datetime.fromtimestamp(now_ts, TEH).strftime("%Y-%m-%d")
    for key, v in segs.items():
        if v["off"] and key not in prev_off:
            changes.append({"date": date, "ts": now_ts, "type": "auto_off", "segment": key,
                            "text": f"خاموش خودکار «{v['label']}»: انتظار تخمینی {v['exp']:+.2f}R (±{v['se']:.2f}) با {v['n_live']} معامله زنده و پیش‌فرض بک‌تست"})
        elif key in prev_off and not v["off"]:
            changes.append({"date": date, "ts": now_ts, "type": "auto_on", "segment": key,
                            "text": f"روشن شدن دوباره «{v['label']}»: انتظار تخمینی به {v['exp']:+.2f}R رسید"})
    promotion, prev_ready = {}, set(((prev or {}).get("promotion") or {}).keys()) and {
        k for k, v in ((prev or {}).get("promotion") or {}).items() if v.get("ready")}
    for key in [k for k in segs if k.endswith(":trend")]:
        v = segs[key]
        first = (live.get(key) or {}).get("first_ts")
        days = (now_ts - first) / 86400 if first else 0
        ready = v["n_live"] >= PROMO_MIN_LIVE and days >= PROMO_MIN_DAYS and (v["exp"] - v["se"]) > 0
        promotion[key] = {"ready": ready, "n_live": v["n_live"], "days": round(days, 1), "exp": v["exp"], "se": v["se"],
                          "need_trades": PROMO_MIN_LIVE, "need_days": PROMO_MIN_DAYS, "label": v["label"]}
        if ready and key not in (prev_ready or set()):
            changes.append({"date": date, "ts": now_ts, "type": "promotion_ready", "segment": key,
                            "text": f"«{v['label']}» آماده ارتقا از حالت سایه: {v['n_live']} معامله آزمایشی در {days:.0f} روز، انتظار {v['exp']:+.2f}R (±{v['se']:.2f}). انتشار نیاز به تأیید کاربر دارد (هدف ثابت ۱:۲ ندارد)."})
    state = {"generated": now_ts, "segments": segs, "promotion": promotion,
             "params": {"window_days": WINDOW_DAYS, "prior_cap": PRIOR_CAP, "prior_min": PRIOR_MIN,
                        "min_live": MIN_LIVE, "min_live_off": MIN_LIVE_OFF, "points_per_r": ADJ_PER_R,
                        "seg_cap": SEG_CAP, "total_cap": TOTAL_CAP},
             "backtest_generated": (backtest or {}).get("generated")}
    return state, changes


def apply(setup: dict, state: dict | None) -> dict:
    """Adds the bounded learning adjustment to setup["score"] and marks switched-off segments."""
    segs = (state or {}).get("segments") or {}
    parts, blocked = {}, []
    for k in segments(setup):
        v = segs.get(k)
        if not v:
            continue
        if v.get("points"):
            parts[k] = v["points"]
        if v.get("off"):
            blocked.append(f"یادگیری خودکار: «{v['label']}» موقتاً خاموش است (انتظار تخمینی {v['exp']:+.2f}R با {v['n_live']} معامله زنده)")
    total = _clip(sum(parts.values()), TOTAL_CAP)
    setup["learning"] = {"total": round(total, 1), "parts": parts}
    setup["score_raw"] = setup["score"]
    setup["score"] = int(round(max(0, min(100, setup["score"] + total))))
    if blocked:
        setup["learning_blocked"] = blocked
    return setup


def append_log(log: dict | None, entries: list[dict]) -> dict:
    log = log or {"entries": []}
    log.setdefault("entries", [])
    log["entries"] += entries
    return log
