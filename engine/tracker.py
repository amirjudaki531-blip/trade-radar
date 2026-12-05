"""Signal outcome tracking (limit at zone mid, half off at TP1, then SL to BE)
and journal statistics."""
from __future__ import annotations

from collections import defaultdict

import pandas as pd

OPEN = {"pending", "active", "tp1"}
CLOSED_FILLED = {"win", "loss", "be", "closed_time"}


CONFIRM_LATE_R = 0.8


def simulate(sig: dict, df: pd.DataFrame, now_ts: int, max_hold_h: int) -> dict:
    """Replays candles (time >= created_at) and returns updated outcome fields.

    entry_mode "limit" (default, v2): limit at the zone mid.
    entry_mode "confirm" (v3 crypto): price must tag the zone, then a candle must close back beyond the zone
    edge in the setup direction; entry at that close (risk measured from the real entry). A stop hit before
    confirmation -> "invalid"; TP1 reached before the zone was tagged, or a confirmation already within
    0.8R of TP1 -> "missed". If sig has cost_price (v3) the round-trip cost is subtracted from filled results."""
    long = sig["direction"] == "long"
    sl, tp1, tp2 = sig["sl"], sig["tp1"], sig["tp2"]
    confirm = sig.get("entry_mode") == "confirm"
    entry = sig["entry"]
    out = {"status": "pending", "filled_at": None, "tp1_at": None, "closed_at": None, "result_r": None}
    if confirm:
        out["fill_price"] = None
    bars = df[df["time"] >= (sig.get("sim_from_ts") or sig["created_ts"])]
    filled = tp1_hit = touched_zone = False
    fill_ts = None
    risk = rr1 = rr2 = None
    cost = sig.get("cost_price") or 0.0

    def done(status, t, r=None):
        if r is not None:
            r = round(r - (cost / risk if risk else 0.0), 2)
        out.update(status=status, closed_at=t, result_r=r)
        return out

    for t, h, l, c in zip(bars["time"], bars["high"], bars["low"], bars["close"]):
        t = int(t)
        if not filled:
            if t >= sig["expires_ts"]:
                return done("expired", sig["expires_ts"])
            if confirm:
                zl, zh = sig["entry_low"], sig["entry_high"]
                if (l <= zh) if long else (h >= zl):
                    touched_zone = True
                if not touched_zone:
                    if (h >= tp1) if long else (l <= tp1):
                        return done("missed", t)
                    continue
                if (l <= sl) if long else (h >= sl):
                    return done("invalid", t)
                if (c > zh) if long else (c < zl):
                    if (tp1 - c if long else c - tp1) <= CONFIRM_LATE_R * abs(c - sl):
                        return done("missed", t)
                    entry = float(c)
                    filled, fill_ts = True, t
                    risk = abs(entry - sl)
                    rr1, rr2 = abs(tp1 - entry) / risk, abs(tp2 - entry) / risk
                    out.update(status="active", filled_at=t, fill_price=round(entry, sig.get("decimals", 8)))
                continue
            risk = abs(entry - sl)
            rr1, rr2 = abs(tp1 - entry) / risk, abs(tp2 - entry) / risk
            reached_tp1 = h >= tp1 if long else l <= tp1
            touched = l <= entry if long else h >= entry
            if reached_tp1 and not touched:
                return done("missed", t)
            if touched:
                filled, fill_ts = True, t
                out.update(status="active", filled_at=t)
                if (l <= sl) if long else (h >= sl):
                    return done("loss", t, -1.0)
            continue
        if t - fill_ts > max_hold_h * 3600:
            move = ((c - entry) if long else (entry - c)) / risk
            res = 0.5 * rr1 + 0.5 * move if tp1_hit else move
            return done("closed_time", t, res)
        if not tp1_hit:
            if (l <= sl) if long else (h >= sl):
                return done("loss", t, -1.0)
            if (h >= tp1) if long else (l <= tp1):
                tp1_hit = True
                out.update(status="tp1", tp1_at=t)
                if (h >= tp2) if long else (l <= tp2):
                    return done("win", t, 0.5 * rr1 + 0.5 * rr2)
            continue
        if (l <= entry) if long else (h >= entry):
            return done("be", t, 0.5 * rr1)
        if (h >= tp2) if long else (l <= tp2):
            return done("win", t, 0.5 * rr1 + 0.5 * rr2)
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
                      for k in ("pending", "active", "tp1", "win", "loss", "be", "closed_time", "expired", "missed", "invalid")}}
    for name, key in groups.items():
        g = defaultdict(list)
        for s in done:
            g[s.get(key)].append(s)
        out[name] = {k: _agg(v) for k, v in g.items()}
    return out
