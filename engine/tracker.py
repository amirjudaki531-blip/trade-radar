"""Signal outcome tracking (limit at zone mid, half off at TP1, then SL to BE)
and journal statistics."""
from __future__ import annotations

from collections import defaultdict

import pandas as pd

OPEN = {"pending", "active", "tp1"}
CLOSED_FILLED = {"win", "loss", "be", "closed_time"}


def simulate(sig: dict, df: pd.DataFrame, now_ts: int, max_hold_h: int) -> dict:
    """Replays candles (time >= created_at) and returns updated outcome fields."""
    long = sig["direction"] == "long"
    entry, sl, tp1, tp2 = sig["entry"], sig["sl"], sig["tp1"], sig["tp2"]
    risk = abs(entry - sl)
    rr1, rr2 = abs(tp1 - entry) / risk, abs(tp2 - entry) / risk
    out = {"status": "pending", "filled_at": None, "tp1_at": None, "closed_at": None, "result_r": None}
    bars = df[df["time"] >= (sig.get("sim_from_ts") or sig["created_ts"])]
    filled = tp1_hit = False
    fill_ts = None
    for t, h, l, c in zip(bars["time"], bars["high"], bars["low"], bars["close"]):
        t = int(t)
        if not filled:
            if t >= sig["expires_ts"]:
                out.update(status="expired", closed_at=sig["expires_ts"])
                return out
            reached_tp1 = h >= tp1 if long else l <= tp1
            touched = l <= entry if long else h >= entry
            if reached_tp1 and not touched:
                out.update(status="missed", closed_at=t)
                return out
            if touched:
                filled, fill_ts = True, t
                out.update(status="active", filled_at=t)
                if (l <= sl) if long else (h >= sl):
                    out.update(status="loss", closed_at=t, result_r=-1.0)
                    return out
            continue
        if t - fill_ts > max_hold_h * 3600:
            move = ((c - entry) if long else (entry - c)) / risk
            res = 0.5 * rr1 + 0.5 * move if tp1_hit else move
            out.update(status="closed_time", closed_at=t, result_r=round(res, 2))
            return out
        if not tp1_hit:
            if (l <= sl) if long else (h >= sl):
                out.update(status="loss", closed_at=t, result_r=-1.0)
                return out
            if (h >= tp1) if long else (l <= tp1):
                tp1_hit = True
                out.update(status="tp1", tp1_at=t)
                if (h >= tp2) if long else (l <= tp2):
                    out.update(status="win", closed_at=t, result_r=round(0.5 * rr1 + 0.5 * rr2, 2))
                    return out
            continue
        if (l <= entry) if long else (h >= entry):
            out.update(status="be", closed_at=t, result_r=round(0.5 * rr1, 2))
            return out
        if (h >= tp2) if long else (l <= tp2):
            out.update(status="win", closed_at=t, result_r=round(0.5 * rr1 + 0.5 * rr2, 2))
            return out
    if not filled and now_ts >= sig["expires_ts"]:
        out.update(status="expired", closed_at=sig["expires_ts"])
    return out


def _agg(items: list[dict]) -> dict:
    rs = [s["result_r"] for s in items]
    wins = [r for r in rs if r > 0]
    losses = [r for r in rs if r < 0]
    gp, gl = sum(wins), -sum(losses)
    return {"trades": len(rs), "wins": len(wins), "losses": len(losses),
            "win_rate": round(100 * len(wins) / len(rs), 1) if rs else None,
            "avg_r": round(sum(rs) / len(rs), 2) if rs else None,
            "total_r": round(sum(rs), 2),
            "profit_factor": round(gp / gl, 2) if gl > 0 else (None if not wins else "∞")}


def journal(history: list[dict]) -> dict:
    done = sorted([s for s in history if s.get("status") in CLOSED_FILLED and s.get("result_r") is not None],
                  key=lambda s: s["closed_at"])
    eq, cum = [], 0.0
    for s in done:
        cum += s["result_r"]
        eq.append({"t": s["closed_at"], "r": round(cum, 2), "id": s["id"]})
    groups = {"by_symbol": "symbol", "by_style": "style", "by_zone": "zone_type", "by_direction": "direction"}
    out = {"overall": _agg(done), "equity": eq,
           "counts": {k: sum(1 for s in history if s.get("status") == k)
                      for k in ("pending", "active", "tp1", "win", "loss", "be", "closed_time", "expired", "missed")}}
    for name, key in groups.items():
        g = defaultdict(list)
        for s in done:
            g[s.get(key)].append(s)
        out[name] = {k: _agg(v) for k, v in g.items()}
    return out
