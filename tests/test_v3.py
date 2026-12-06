"""rules v3: costs, publishing gates, confirmation entry, re-weighted score."""
from engine import costs, rules
from engine.analysis import analyze_tf, build_setup
from engine.run import iran_levels
from engine.tracker import simulate
from helpers import bars, zigzag, frame_from_path

T0 = 1_700_000_000


def test_cost_model_and_points():
    assert abs(costs.cost_price("BTCUSDT", "crypto", 100_000) - 140.0) < 1e-9
    assert costs.cost_price("EURUSD", "forex", 1.1) == 0.00012
    assert abs(costs.cost_price("IR_GERAM18", "iran", 10_000_000) - 150_000) < 1e-6
    assert abs(costs.cost_price("IR_USD", "iran", 100_000) - 800) < 1e-6
    assert abs(costs.cost_r("BTCUSDT", "crypto", 100_000, 99_000) - 0.14) < 1e-9
    assert [costs.cost_points(x) for x in (0.03, 0.08, 0.12, 0.2, 0.5)] == [7, 5, 3, 1, 0]


def _c(**kw):
    s = {"symbol": "BTCUSDT", "kind": "crypto", "direction": "long", "style": "swing", "score": 60, "rr": 2.4,
         "cost_r": 0.1, "atr_pct": 55, "entry_low": 99, "entry_high": 101, "entry": 100, "sl": 97, "tp1": 106,
         "tp2": 110, "momentum": {"count": 4}}
    s.update(kw)
    return s


def test_v3_gates():
    assert rules.blockers(_c(), version="v3") == []
    assert rules.blockers(_c(style="scalp"), version="v3")                      # scalp no longer published
    assert rules.blockers(_c(cost_r=0.35), version="v3")                        # cost too large vs stop
    assert rules.blockers(_c(atr_pct=20), version="v3")                         # low volatility
    assert rules.blockers(_c(symbol="IR_SEKEE", kind="iran", style="daily", direction="short", score=80, atr_pct=None), version="v3")
    assert not rules.blockers(_c(symbol="IR_SEKEE", kind="iran", style="daily", score=80, cost_r=0.2, atr_pct=None), version="v3")
    assert rules.publishable(_c(), version="v3") and not rules.publishable(_c(score=54), version="v3")      # crypto threshold 55
    assert not rules.publishable(_c(symbol="EURUSD", kind="forex", score=65), version="v3")   # forex threshold 70
    assert rules.publishable(_c(symbol="EURUSD", kind="forex", score=72), version="v3")


def test_v3_select_publishes_and_explains_watch_items():
    pub, near = rules.select([_c(score=62), _c(direction="short", score=58),
                              _c(symbol="ETHUSDT", style="scalp", score=80),
                              _c(symbol="SOLUSDT", cost_r=0.4, score=66)])
    assert [(p["symbol"], p["direction"]) for p in pub] == [("BTCUSDT", "long")]
    assert {n["symbol"] for n in near} == {"ETHUSDT", "SOLUSDT"}
    assert all(n["blocked"] for n in near)


def test_prepare_sets_entry_mode_by_market():
    s = rules.prepare(_c())
    assert s["entry_mode"] == "confirm" and s["confirm_level"] == 101 and s["rules_version"] == "v4"
    assert abs(s["cost_price"] - 0.14) < 1e-9
    f = rules.prepare(_c(symbol="EURUSD", kind="forex"))
    assert f["entry_mode"] == "limit" and "confirm_level" not in f


def _sig(**kw):
    s = {"direction": "long", "entry": 100.0, "entry_low": 99.0, "entry_high": 101.0, "sl": 97.0, "tp1": 106.0,
         "tp2": 110.0, "created_ts": T0, "expires_ts": T0 + 86400, "entry_mode": "confirm"}
    s.update(kw)
    return s


def test_confirm_entry_fills_at_close_beyond_zone():
    df = bars([(103, 103.5, 100.5, 101.0),     # tags the zone, closes inside (no confirmation)
               (101.0, 102.5, 100.8, 102.0),   # closes above zone high -> entry 102
               (102.0, 107.5, 101.9, 107.2)])  # TP1 hit -> half off, stop to BE
    r = simulate(_sig(tp1=107.0), df, T0 + 10 * 3600, 48)
    assert r["filled_at"] == T0 + 3600 and r["fill_price"] == 102.0
    assert r["status"] == "tp1"
    r2 = simulate(_sig(tp1=107.0), bars([(103, 103.5, 100.5, 101.0), (101.0, 102.5, 100.8, 102.0),
                                (102.0, 102.1, 96.5, 97.0)]), T0 + 10 * 3600, 48)
    assert r2["status"] == "loss" and r2["result_r"] == -1.0      # risk measured from the real entry


def test_confirm_entry_invalid_missed_and_late():
    inval = simulate(_sig(), bars([(103, 103, 100.5, 100.8), (100.8, 100.9, 96.8, 97.2)]), T0 + 9 * 3600, 48)
    assert inval["status"] == "invalid" and inval["result_r"] is None
    missed = simulate(_sig(), bars([(103, 106.5, 102.5, 106)]), T0 + 9 * 3600, 48)
    assert missed["status"] == "missed"
    late = simulate(_sig(tp1=104.0), bars([(103, 103, 100.5, 100.8), (100.8, 103.6, 100.7, 103.5)]), T0 + 9 * 3600, 48)
    assert late["status"] == "missed"                              # confirmation within 0.8R of TP1


def test_costs_are_subtracted_from_tracked_results():
    s = _sig(entry_mode="limit", cost_price=0.3)                   # 0.3 / 3 = 0.1R
    loss = simulate(s, bars([(101, 101, 99.9, 100.5), (100.5, 100.6, 96.5, 96.8)]), T0 + 9 * 3600, 48)
    assert loss["result_r"] == -1.1
    win = simulate(s, bars([(101, 101, 99.9, 100.5), (100.5, 110.2, 100.4, 110)]), T0 + 9 * 3600, 48)
    assert win["result_r"] == round(0.5 * 2 + 0.5 * (10 / 3) - 0.1, 2)


def test_build_setup_v3_fields():
    path = zigzag([100, 120, 110, 135, 122, 150, 138, 160, 147], 12)
    d = frame_from_path(path, spread=1.0, step=86400)
    tfs = {"1d": analyze_tf(d, "1d")}
    lv = iran_levels(tfs, 0.3 * tfs["1d"]["atr_last"])
    s = build_setup("IR_GERAM18", "iran", tfs, "long", "daily", lv, float(d["close"].iloc[-1]), T0, None)
    if s is not None:
        assert "cost" in s["breakdown"] and "rr" not in s["breakdown"]
        assert s["entry_mode"] == "limit" and s["cost_r"] > 0 and s["technical_v2"] is not None
        assert abs(s["technical"] - sum(s["breakdown"].values())) < 0.6
