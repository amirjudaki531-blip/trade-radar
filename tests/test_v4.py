"""rules v4: momentum gate, forex volatility gate, TP1-at-0.7R trade plan, learning loop, backtest tables."""
import numpy as np
import pandas as pd

from engine import learning, rules
from engine import backtest as bt
from engine.analysis import analyze_tf
from engine.ta.momentum import momentum_checks, week_start, weekly_vwap
from engine.tracker import simulate, journal
from helpers import bars, frame_from_path

T0 = 1_700_000_000
PLAN = {"tp1_r": 0.7, "frac": 1 / 3, "be": True}


def _c(**kw):
    s = {"symbol": "BTCUSDT", "kind": "crypto", "direction": "long", "style": "swing", "score": 60, "rr": 2.4,
         "cost_r": 0.1, "atr_pct": 65, "entry_low": 99, "entry_high": 101, "entry": 100, "sl": 97, "tp1": 106,
         "tp2": 110, "momentum": {"count": 3}, "decimals": 2}
    s.update(kw)
    return s


# ------------------------------------------------------------------ gates
def test_v4_momentum_gate_crypto_only():
    assert rules.publishable(_c())
    b = rules.blockers(_c(momentum={"count": 2}))
    assert b and "مومنتوم" in b[0]
    assert not rules.publishable(_c(momentum=None))                       # unknown momentum = not aligned
    assert rules.publishable(_c(momentum={"count": 2}), version="v3")     # v3 had no such gate
    # forex: no momentum gate, but ATR percentile >= 60
    fx = dict(symbol="EURUSD", kind="forex", score=72, momentum={"count": 0})
    assert rules.publishable(_c(**fx))
    assert not rules.publishable(_c(atr_pct=55, **fx)) and rules.publishable(_c(atr_pct=55, **fx), version="v3")


def test_learning_switch_off_blocks_publication():
    s = _c(learning_blocked=["یادگیری خودکار: «کریپتو · سوئینگ» موقتاً خاموش است"])
    assert not rules.publishable(s) and rules.blockers(s)[-1].startswith("یادگیری")
    assert rules.publishable(s, version="v3")                             # learning only affects live rules


def test_prepare_v4_trade_plan():
    s = rules.prepare(_c())
    assert s["rules_version"] == "v4" and s["exit_plan"]["tp1_r"] == 0.7
    assert abs(s["tp_partial"] - (101 + 0.7 * 4)) < 1e-9                   # from the confirmation level
    f = rules.prepare(_c(symbol="EURUSD", kind="forex", decimals=5))
    assert f["entry_mode"] == "limit" and abs(f["tp_partial"] - 102.1) < 1e-9
    ir = rules.prepare(_c(symbol="IR_SEKEE", kind="iran", style="daily"))
    assert "exit_plan" not in ir and "tp_partial" not in ir
    assert rules.describe()["exit_plan"]["frac"] == round(1 / 3, 4)


# ------------------------------------------------------------------ tracker
def _sig(**kw):
    s = {"direction": "long", "entry": 100.0, "entry_low": 99.0, "entry_high": 101.0, "sl": 97.0, "tp1": 106.0,
         "tp2": 110.0, "created_ts": T0, "expires_ts": T0 + 86400, "entry_mode": "limit", "exit_plan": PLAN}
    s.update(kw)
    return s


def test_plan_tp1_then_breakeven():
    df = bars([(101, 101, 99.9, 100.5),          # limit fill at 100
               (100.5, 102.3, 100.4, 102.0),     # 0.7R = 102.1 reached -> 1/3 banked, stop to 100
               (102.0, 102.1, 99.8, 100.2)])     # back to entry -> breakeven on the rest
    r = simulate(_sig(), df, T0 + 9 * 3600, 48)
    assert r["status"] == "be" and r["tp1_at"] == T0 + 3600 and r["tp1_price"] == 102.1
    assert r["result_r"] == round(0.7 / 3, 2)


def test_plan_final_target_loss_and_costs():
    win = simulate(_sig(), bars([(101, 101, 99.9, 100.5), (100.5, 103, 100.4, 102.8), (102.8, 110.5, 102.5, 110.2)]),
                   T0 + 9 * 3600, 48)
    assert win["status"] == "win" and win["result_r"] == round(0.7 / 3 + (2 / 3) * (10 / 3), 2)
    loss = simulate(_sig(cost_price=0.3), bars([(101, 101, 99.9, 100.5), (100.5, 101.5, 96.5, 96.8)]), T0 + 9 * 3600, 48)
    assert loss["status"] == "loss" and loss["result_r"] == -1.1
    # no partial, no breakeven (frontier "full_tp2"): a touch of 1R then the stop is a full loss
    full = simulate(_sig(exit_plan={"tp1_r": 1.0, "frac": 0.0, "be": False}),
                    bars([(101, 101, 99.9, 100.5), (100.5, 103.2, 100.4, 103), (103, 103, 96.5, 96.6)]), T0 + 9 * 3600, 48)
    assert full["status"] == "loss" and full["result_r"] == -1.0 and full["tp1_at"]


def test_plan_confirm_entry_measures_from_real_fill():
    df = bars([(103, 103.5, 100.5, 101.0),       # tags the zone
               (101.0, 102.5, 100.8, 102.0),     # confirmation close 102 -> risk 5, 0.7R = 105.5
               (102.0, 105.6, 101.9, 105.4)])
    r = simulate(_sig(entry_mode="confirm", tp1=108.0, tp2=115.0), df, T0 + 9 * 3600, 48)
    assert r["fill_price"] == 102.0 and r["tp1_price"] == 105.5 and r["status"] == "tp1"


def test_journal_reports_tp1_rate():
    hist = [{"id": "a", "status": "be", "result_r": 0.2, "tp1_at": 1, "closed_at": 5},
            {"id": "b", "status": "loss", "result_r": -1.0, "closed_at": 6},
            {"id": "c", "status": "win", "result_r": 2.4, "tp1_at": 2, "closed_at": 7}]
    o = journal(hist)["overall"]
    assert o["tp1_rate"] == 66.7 and o["tp2_rate"] == 33.3 and o["win_rate"] == 66.7


# ------------------------------------------------------------------ momentum
def test_week_start_and_weekly_vwap():
    mon = 1_764_547_200                                   # 2025-12-01 00:00 UTC, a Monday
    assert week_start(mon + 3 * 86400 + 5000) == mon and week_start(mon) == mon
    h1 = frame_from_path(np.linspace(100, 110, 30), start=mon, step=3600)
    vw = weekly_vwap(h1, mon + 20 * 3600)
    assert vw is not None and 100 < vw < 110
    assert weekly_vwap(h1, mon + 3 * 3600) is None        # fewer than 6 closed bars this week


def test_momentum_checks_direction():
    d = frame_from_path(np.linspace(100, 140, 80), spread=0.5, start=T0, step=86400)
    h = frame_from_path(np.linspace(130, 140, 200), spread=0.3, start=T0, step=3600)
    now = int(h["time"].iloc[-1]) + 3600
    tfs = {"1d": analyze_tf(d, "1d"), "1h": analyze_tf(h, "1h")}
    lg = momentum_checks(tfs, "long", 140.0, now, bos=True)
    sh = momentum_checks(tfs, "short", 140.0, now, bos=False)
    assert lg["mom3"] > 0 and lg["mom14"] > 0 and lg["count"] >= 3
    assert sh["mom3"] < 0 and sh["count"] == 0


# ------------------------------------------------------------------ learning loop
def _closed(n, r, kind="crypto", style="swing", sym="BTCUSDT", hit=False, t=T0):
    return [{"rules_version": "v4", "status": "loss" if r < 0 else "be", "result_r": r, "kind": kind, "style": style,
             "symbol": sym, "tags": ["ob"], "closed_at": t, "tp1_at": t if hit else None} for _ in range(n)]


BT = {"generated": T0, "by_segment": {"type:crypto:swing": {"n": 60, "tp1_rate": 60.0, "avg_r": 0.05, "sd_r": 1.0},
                                      "sym:BTCUSDT": {"n": 40, "tp1_rate": 58.0, "avg_r": 0.10, "sd_r": 1.0}}}


def test_learning_prior_only_until_min_live():
    st, ch = learning.update(_closed(5, -1.0), BT, T0 + 3600)
    seg = st["segments"]["type:crypto:swing"]
    assert seg["n_live"] == 5 and seg["source"] == "backtest" and not seg["off"] and ch == []
    assert seg["points"] == round(8 * 0.5 * 0.05, 1)                       # half-weight backtest seed
    assert 0 < seg["wr"] < 60                                              # shrunk toward live (0 hits)


def test_learning_switches_off_and_back_on_with_log():
    st, ch = learning.update(_closed(25, -1.0), BT, T0 + 3600)
    seg = st["segments"]["type:crypto:swing"]
    assert seg["off"] and seg["source"] == "live" and seg["points"] == round(8 * seg["exp"], 1) < 0
    worse, _ = learning.update(_closed(200, -1.0), BT, T0 + 3600)
    assert worse["segments"]["type:crypto:swing"]["points"] == -6.0       # capped at ±6 per segment
    assert any(c["type"] == "auto_off" and c["segment"] == "type:crypto:swing" for c in ch)
    s = learning.apply(_c(), st)
    assert s["learning_blocked"] and s["learning"]["total"] >= -10 and s["score"] < 60
    assert not st["segments"]["tag:ob"]["off"]                             # tags never switch off
    good = _closed(25, 2.0, hit=True, t=T0 + 7200)
    st2, ch2 = learning.update(good, BT, T0 + 8000, prev=st)
    assert not st2["segments"]["type:crypto:swing"]["off"]
    assert any(c["type"] == "auto_on" for c in ch2)
    log = learning.append_log({"entries": [{"date": "2026-12-06", "text": "v4"}]}, ch2)
    assert len(log["entries"]) == 1 + len(ch2)


def test_learning_ignores_old_and_other_version_trades():
    old = _closed(30, -1.0, t=T0 - 200 * 86400)
    v3 = [{**x, "rules_version": "v3"} for x in _closed(30, -1.0)]
    st, _ = learning.update(old + v3, BT, T0)
    assert st["segments"]["type:crypto:swing"]["n_live"] == 0


# ------------------------------------------------------------------ backtest tables
def _rec(t, kind, r, hit, win, fr=True):
    x = {"mode": "v4", "published": True, "t": t, "kind": kind, "style": "swing", "symbol": "BTCUSDT", "tags": ["ob"],
         "status": "win" if win else ("be" if hit else "loss"), "result_r": r, "tp1_hit": hit}
    if fr:
        x["fr"] = {k: [r, hit, win] for k in bt.FRONTIER}
    return x


def test_backtest_frontier_folds_segments():
    recs = [_rec(T0 + i * 86400, "crypto" if i % 2 else "forex", 0.2 if i % 3 else -1.0, i % 3 != 0, i % 5 == 0)
            for i in range(60)]
    fr = bt.frontier_table(recs, T0 + 40 * 86400)
    a = fr["p07_33"]["all"]["all"]
    assert a["n"] == 60 and a["tp1_rate"] == round(100 * 40 / 60, 1)
    assert fr["p07_33"]["is"]["crypto"]["n"] + fr["p07_33"]["oos"]["crypto"]["n"] == 30
    folds = bt.fold_table(recs, T0, T0 + 60 * 86400)
    assert len(folds) == 6 and sum(f["all"]["n"] for f in folds) == 60
    seg = bt.segment_table(recs)
    assert seg["type:crypto:swing"]["n"] == 30 and "tp1_rate" in seg["sym:BTCUSDT"] and "sd_r" in seg["tag:ob"]
    assert bt.agg(recs)["tp1_rate"] == round(100 * 40 / 60, 1)


# ------------------------------------------------------------------ shadow trend pullback (2MAAOS-style)
from engine import trend_pullback as tp


def _trend_h4(n=600, seed=3):
    rng = np.random.default_rng(seed)
    steps = 0.15 + rng.normal(0, 1.2, n)            # up-drift with noise -> pullbacks and Andean crosses
    c = 100 + np.cumsum(steps)
    return frame_from_path(c, spread=0.6, start=T0, step=14400)


def test_trend_signals_no_lookahead_and_valid_stops():
    h4 = _trend_h4()
    sigs = tp.signals(h4, "BTCUSDT", "crypto")
    assert sigs, "expected some signals on a noisy up-trend"
    assert all(s["entry_ts"] == s["signal_ts"] + 14400 for s in sigs)
    for s in sigs:
        assert (s["sl"] < s["entry"]) if s["direction"] == "long" else (s["sl"] > s["entry"])
    # truncating the future must not change earlier signals (no repaint / look-ahead)
    cut = tp.signals(h4.iloc[:450].reset_index(drop=True), "BTCUSDT", "crypto")
    early = [s for s in sigs if s["entry_ts"] <= int(h4["time"].iloc[449])]
    assert [(s["signal_ts"], s["direction"], round(s["sl"], 6)) for s in cut] == \
           [(s["signal_ts"], s["direction"], round(s["sl"], 6)) for s in early]


def test_trend_setup_is_shadow_and_trails():
    s = tp.make_setup({"direction": "long", "signal_ts": T0, "entry_ts": T0 + 14400, "entry": 100.0, "sl": 98.0},
                      "BTCUSDT", "crypto", "BTC", 2, 0.0, T0 + 20000)
    assert s["shadow"] and s["style"] == "trend" and s["exit_plan"]["type"] == "trail" and s["rr"] is None
    sig = {**s, "created_ts": T0}
    df = bars([(100, 100.5, 99.5, 100.2), (100.2, 104.0, 100.1, 103.8), (103.8, 103.9, 102.9, 103.0)])
    r = simulate(sig, df, T0 + 9 * 3600, 720)
    # best 104, trail = 104 - 0.5 x 2 = 103 -> stopped at 103 on the third bar: +1.5R
    assert r["status"] == "win" and r["result_r"] == 1.5
    loss = simulate(sig, bars([(100, 100.5, 97.5, 98.0)]), T0 + 9 * 3600, 720)
    assert loss["status"] == "loss" and loss["result_r"] == -1.0


def test_shadow_isolated_from_real_segments_journal_and_promotion():
    sh = [{"rules_version": "v4", "status": "win", "result_r": 0.4, "kind": "crypto", "style": "trend", "shadow": True,
           "symbol": "BTCUSDT", "tags": ["trend"], "created_ts": T0 + i * 86400, "closed_at": T0 + i * 86400 + 3600}
          for i in range(30)]
    now = T0 + 40 * 86400
    st, ch = learning.update(sh, BT, now)
    assert "sym:BTCUSDT" not in st["segments"] or st["segments"]["sym:BTCUSDT"]["n_live"] == 0
    p = st["promotion"]["type:crypto:trend"]
    assert p["ready"] and any(c["type"] == "promotion_ready" for c in ch)
    st2, ch2 = learning.update(sh, BT, now + 3600, prev=st)
    assert not any(c["type"] == "promotion_ready" for c in ch2)              # logged once
    early, _ = learning.update(sh[:10], BT, T0 + 12 * 86400)
    assert not early["promotion"]["type:crypto:trend"]["ready"]              # too few trades / days
    assert journal(sh)["overall"]["trades"] == 0                              # never in the journal
