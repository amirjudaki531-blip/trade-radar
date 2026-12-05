from engine import review as rv
from helpers import bars

T0 = 1_800_000_000 - (1_800_000_000 % 3600)


def _df(rows):
    return bars(rows, start=T0)


def _snap_setup(**kw):
    s = {"id": "s1", "symbol": "BTCUSDT", "kind": "crypto", "direction": "long", "style": "intraday",
         "entry": 100.0, "entry_low": 99, "entry_high": 101, "sl": 98.0, "tp1": 104.0, "tp2": 106.0,
         "rr": 3, "score": 72, "tags": ["ob", "sweep"], "zone_type": "ob", "created_ts": T0,
         "expires_ts": T0 + 86400, "published": True}
    s.update(kw)
    return s


def test_grade_setup_outcome_and_excursions():
    df = _df([(101, 101.2, 99.8, 100.5), (100.5, 103, 99.0, 102.5), (102.5, 106.5, 102, 106)])
    g = rv.grade_setup(_snap_setup(), df, T0 + 5 * 3600)
    assert g["triggered"] and g["status"] == "win" and g["final"]
    assert g["mfe_r"] >= 3.0 and 0 < g["mae_r"] <= 0.5
    assert g["session"] in rv.SESSION_FA and g["bucket"] == "65-74"


def test_grade_bias_correct_wrong_range_pending():
    df = _df([(100, 101, 99, 100)] * 10 + [(100, 103, 99.5, 102.5)] * 20)
    b = {"symbol": "X", "tf": "H4", "bias": "bull", "price": 100.0, "atr_h1": 1.0, "atr_h4": 2.0}
    assert rv.grade_bias(b, df, T0, T0 + 3 * 86400)["result"] == "correct"
    assert rv.grade_bias({**b, "bias": "bear"}, df, T0, T0 + 3 * 86400)["result"] == "wrong"
    assert rv.grade_bias({**b, "bias": "range", "atr_h4": 1.5}, df, T0, T0 + 3 * 86400)["result"] == "wrong"
    assert rv.grade_bias({**b, "bias": "range", "atr_h4": 5}, df, T0, T0 + 3 * 86400)["result"] == "correct"
    assert rv.grade_bias(b, df, T0, T0 + 3600)["result"] == "pending"


def test_grade_level_held_and_broken():
    df = _df([(101, 101.5, 100.05, 100.8)] * 24)
    held = rv.grade_level({"symbol": "X", "price": 101, "support": 100.0, "resistance": None, "atr_h1": 1.0},
                          df, T0, T0 + 2 * 86400)
    assert held[0]["result"] == "held"
    df2 = _df([(101, 101.5, 98.0, 99.0)] * 24)
    br = rv.grade_level({"symbol": "X", "price": 101, "support": 100.0, "resistance": None, "atr_h1": 1.0},
                        df2, T0, T0 + 2 * 86400)
    assert br[0]["result"] == "broken"


def _g(tag, r, i):
    return {"id": f"g{i}", "symbol": "BTCUSDT", "style": "intraday", "published": True, "score": 72,
            "tags": [tag], "created_ts": T0, "session": "asia", "bucket": "65-74",
            "status": "win" if r > 0 else "loss", "triggered": True, "result_r": r, "final": True}


def test_adjustment_requires_min_samples_and_is_capped():
    few = [_g("fvg", 2.0, i) for i in range(5)]
    adj = rv.compute_adjustments(few)
    assert adj["fvg"]["active"] is False and adj["fvg"]["points"] == 0
    many_good = [_g("ob", 2.5, i) for i in range(12)]
    many_bad = [_g("fvg", -1.0, i) for i in range(12)]
    adj = rv.compute_adjustments(many_good + many_bad)
    assert adj["ob"]["active"] and adj["ob"]["points"] == rv.ADJ_CAP      # 8*2.5=20 -> capped at 10
    assert adj["fvg"]["points"] == -8.0
    s = rv.apply_adjustment({"score": 72, "tags": ["ob", "fvg"]}, adj)
    assert s["adjustment"]["total"] == 2.0 and s["score"] == 74 and s["score_raw"] == 72
    s2 = rv.apply_adjustment({"score": 72, "tags": ["ob", "sweep"]}, adj)
    assert s2["adjustment"]["total"] <= rv.ADJ_CAP


def test_run_review_end_to_end_yesterday_card_and_lessons():
    y0, y1, ydate = rv.yesterday_bounds(T0 + 2 * 86400)
    created = y0 + 3600 - (y0 + 3600) % 3600
    df = bars([(101, 101.2, 99.8, 100.5)] + [(100.5, 101, 97.0, 97.5)] + [(97.5, 98, 97, 97.5)] * 60, start=created)
    snap = {"ts": created, "setups": [_snap_setup(created_ts=created, expires_ts=created + 86400)],
            "biases": [{"symbol": "BTCUSDT", "tf": "H1", "bias": "bear", "price": 101.0, "atr_h1": 1.0, "atr_h4": 2}],
            "levels": [{"symbol": "BTCUSDT", "price": 101, "support": 99.0, "resistance": 103, "atr_h1": 1.0}]}
    out = rv.run_review({"snapshots": [snap]}, {"BTCUSDT": df}, T0 + 2 * 86400)
    card = out["yesterday"]
    assert card["date"] == ydate
    assert card["setups"]["n"] == 1 and card["sl_n"] == 1
    assert card["bias_by_tf"]["H1"]["accuracy"] == 100.0
    assert card["levels"]["n"] == 1 and card["levels"]["accuracy"] == 0.0     # support broken
    assert out["lessons"] and isinstance(out["lessons"][0], str)
    assert out["windows"]["30d"]["categories"]["type"]["ob"]["resolved"] == 1
    hist = rv.update_review_history({"days": []}, out)
    assert hist["days"][0]["date"] == ydate and hist["days"][0]["sl"] == 1
