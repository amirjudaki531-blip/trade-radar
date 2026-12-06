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

    plan = sig.get("exit_plan")
    if plan and plan.get("type") == "trail":
        return _simulate_trail(sig, bars, now_ts, max_hold_h, plan, out, cost)
    if plan:
        return _simulate_plan(sig, bars, now_ts, max_hold_h, plan, out, confirm, cost)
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


def _simulate_plan(sig, bars, now_ts, max_hold_h, plan, out, confirm, cost):
    """v4 trade plan: `frac` of the position closes at tp1_r x R (measured from the real entry), the stop
    then moves to breakeven (if plan["be"]) and the rest runs to the final target tp2. frac = 0 means
    no partial (all to tp2). Status "tp1" = first target reached; "win" = final target; "be" = stopped at
    entry after TP1 (net result still = the banked partial minus costs)."""
    long = sig["direction"] == "long"
    sg = 1 if long else -1
    sl, tp1, tp2 = sig["sl"], sig["tp1"], sig["tp2"]
    k1, frac, be = float(plan.get("tp1_r", 0.7)), float(plan.get("frac", 1 / 3)), bool(plan.get("be", True))
    entry = sig["entry"]
    filled = touched_zone = hit1 = False
    fill_ts = risk = rr2 = lvl1 = None
    stop, part, rem = sl, 0.0, 1.0

    def done(status, t, r=None):
        if r is not None:
            r = round(r - (cost / risk if risk else 0.0), 2)
        out.update(status=status, closed_at=t, result_r=r)
        return out

    def arm(e, t):
        nonlocal entry, filled, fill_ts, risk, rr2, lvl1
        entry, filled, fill_ts = float(e), True, t
        risk = abs(entry - sl)
        rr2 = abs(tp2 - entry) / risk
        lvl1 = entry + sg * k1 * risk
        out.update(status="active", filled_at=t, tp1_price=round(lvl1, sig.get("decimals", 8)))
        if confirm:
            out["fill_price"] = round(entry, sig.get("decimals", 8))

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
                    arm(c, t)
                continue
            reached_tp1 = h >= tp1 if long else l <= tp1
            touched = l <= entry if long else h >= entry
            if reached_tp1 and not touched:
                return done("missed", t)
            if touched:
                arm(entry, t)
                if (l <= sl) if long else (h >= sl):
                    return done("loss", t, -1.0)
            continue
        if t - fill_ts > max_hold_h * 3600:
            return done("closed_time", t, part + rem * sg * (c - entry) / risk)
        if (l <= stop) if long else (h >= stop):
            res = part + rem * sg * (stop - entry) / risk
            return done("be" if (hit1 and stop != sl) else "loss", t, res)
        if not hit1 and ((h >= lvl1) if long else (l <= lvl1)):
            hit1 = True
            part, rem = frac * k1, 1 - frac
            if be:
                stop = entry
            out.update(status="tp1", tp1_at=t)
        if (h >= tp2) if long else (l <= tp2):
            if not hit1:
                out["tp1_at"] = t
            return done("win", t, frac * k1 + (1 - frac) * rr2)
    if not filled and now_ts >= sig["expires_ts"]:
        out.update(status="expired", closed_at=sig["expires_ts"])
    return out


def _simulate_trail(sig, bars, now_ts, max_hold_h, plan, out, cost):
    """Shadow "trend pullback" (2MAAOS-style): market entry at sig["entry"] on the first bar, hard stop, no
    target; once the best excursion minus `level` x initial risk (plus costs) is beyond entry, the stop trails
    there. Per bar the stop is checked before the trail is raised (conservative)."""
    long = sig["direction"] == "long"
    sg = 1 if long else -1
    entry, sl = float(sig["entry"]), float(sig["sl"])
    risk = abs(entry - sl)
    level = float(plan.get("level", 0.5))
    stop, best, fill_ts = sl, entry, None
    for t, h, l, c in zip(bars["time"], bars["high"], bars["low"], bars["close"]):
        t = int(t)
        if fill_ts is None:
            fill_ts = t
            out.update(status="active", filled_at=t)
        if t - fill_ts > max_hold_h * 3600:
            g = sg * (c - entry) / risk
            out.update(status="closed_time", closed_at=t, result_r=round(g - cost / risk, 2))
            return out
        if (l <= stop) if long else (h >= stop):
            r = round(sg * (stop - entry) / risk - cost / risk, 2)
            out.update(status="win" if r > 0.05 else "loss" if r < -0.05 else "be", closed_at=t, result_r=r)
            return out
        best = max(best, h) if long else min(best, l)
        nsl = entry + sg * (cost + sg * (best - entry) - level * risk)
        if sg * (nsl - entry) >= 0 and sg * (nsl - stop) > 0:
            stop = nsl
            out["trail_stop"] = round(stop, sig.get("decimals", 8))
    return out


def _agg(items: list[dict]) -> dict:
    rs = [s["result_r"] for s in items]
    wins = [r for r in rs if r > 0]
    losses = [r for r in rs if r < 0]
    gp, gl = sum(wins), -sum(losses)
    hit1 = sum(1 for s in items if s.get("tp1_at") or s.get("status") == "win")
    return {"trades": len(rs), "wins": len(wins), "losses": len(losses),
            "tp1_rate": round(100 * hit1 / len(rs), 1) if rs else None,
            "tp2_rate": round(100 * sum(1 for s in items if s.get("status") == "win") / len(rs), 1) if rs else None,
            "win_rate": round(100 * len(wins) / len(rs), 1) if rs else None,
            "avg_r": round(sum(rs) / len(rs), 2) if rs else None,
            "total_r": round(sum(rs), 2),
            "profit_factor": round(gp / gl, 2) if gl > 0 else (None if not wins else "∞")}


def journal(history: list[dict]) -> dict:
    history = [s for s in history if not s.get("shadow")]      # shadow (paper) setups never count in the journal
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
