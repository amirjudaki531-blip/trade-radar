from engine.scoring import fundamental
from engine.tracker import simulate, journal
from engine.run import select
from helpers import bars

NOW = 1_800_000_000


def _setup(**kw):
    s = {"symbol": "EURUSD", "kind": "forex", "direction": "long"}
    s.update(kw)
    return s


def test_news_penalty_within_two_hours():
    cal = [{"country": "USD", "impact": "High", "ts": NOW + 3600, "title": "CPI", "time_tehran": "2027-01-15 17:00"}]
    pts, br, warn, _ = fundamental(_setup(), {"calendar": cal, "dxy_total": 0}, NOW, NOW + 86400)
    assert br["news"] == -10 and pts == 15 and warn


def test_news_far_away_small_penalty_and_irrelevant_ccy_ignored():
    cal = [{"country": "USD", "impact": "High", "ts": NOW + 10 * 3600, "title": "NFP", "time_tehran": "x"},
           {"country": "NZD", "impact": "High", "ts": NOW + 600, "title": "RBNZ", "time_tehran": "x"}]
    pts, br, _, _ = fundamental(_setup(), {"calendar": cal, "dxy_total": 0}, NOW, NOW + 86400)
    assert br["news"] == -3 and pts == 22


def test_dxy_against_eurusd_long():
    pts, br, _, _ = fundamental(_setup(), {"calendar": [], "dxy_total": 3}, NOW, NOW + 86400)
    assert br["dxy"] == -6
    pts2, br2, _, _ = fundamental(_setup(symbol="USDJPY"), {"calendar": [], "dxy_total": 3}, NOW, NOW + 86400)
    assert br2["dxy"] == 0 and pts2 == 25


def test_crowded_funding_and_extreme_greed():
    ctx = {"calendar": [], "dxy_total": 0, "fng": {"value": 88},
           "derivs": {"BTCUSDT": {"funding": 0.0006, "oi_change_24h": 0.2}}}
    pts, br, _, notes = fundamental(_setup(symbol="BTCUSDT", kind="crypto"), ctx, NOW, NOW + 86400)
    # v4: crowded funding is information only (no penalty); extreme greed still costs 5 points
    assert br["funding"] == 0 and br["sentiment"] == -5 and pts == 20
    assert any("فاندینگ" in n for n in notes)


def test_missing_data_is_noted_not_penalized():
    pts, _, _, notes = fundamental(_setup(symbol="BTCUSDT", kind="crypto"), {}, NOW, NOW + 86400)
    assert pts == 25 and len(notes) >= 3


def test_select_thresholds_and_single_direction():
    c = lambda sym, d, st, sc, rr: {"symbol": sym, "direction": d, "style": st, "score": sc, "rr": rr}  # noqa
    pub, near = select([c("A", "long", "intraday", 80, 2.5), c("A", "short", "swing", 75, 3),
                        c("A", "long", "swing", 72, 2.1), c("B", "long", "intraday", 90, 1.5),
                        c("B", "short", "intraday", 60, 2.0), c("C", "long", "intraday", 50, 3)])
    assert [(p["symbol"], p["direction"], p["style"]) for p in pub] == [("A", "long", "intraday"), ("A", "long", "swing")]
    assert [n["symbol"] for n in near] == ["B"]


def _sig(**kw):
    s = {"direction": "long", "entry": 100.0, "sl": 98.0, "tp1": 104.0, "tp2": 106.0,
         "created_ts": 1_700_000_000, "expires_ts": 1_700_000_000 + 86400}
    s.update(kw)
    return s


def test_tracker_tp1_then_breakeven():
    df = bars([(101, 101.5, 99.8, 100.2), (100.2, 104.5, 100.1, 104.2), (104.2, 104.3, 99.5, 99.8)])
    r = simulate(_sig(), df, 1_700_100_000, 48)
    assert r["status"] == "be" and r["result_r"] == 1.0   # half at 2R, rest at BE


def test_tracker_win_loss_missed_expired():
    win = simulate(_sig(), bars([(101, 101, 99.9, 100.5), (100.5, 106.2, 100.4, 106)]), 1_700_100_000, 48)
    assert win["status"] == "win" and win["result_r"] == 2.5
    loss = simulate(_sig(), bars([(101, 101, 99.9, 100.5), (100.5, 100.6, 97.5, 97.8)]), 1_700_100_000, 48)
    assert loss["status"] == "loss" and loss["result_r"] == -1.0
    missed = simulate(_sig(), bars([(101, 104.5, 100.5, 104)]), 1_700_100_000, 48)
    assert missed["status"] == "missed"
    exp = simulate(_sig(), bars([(101, 102, 100.5, 101.5)]), 1_700_000_000 + 2 * 86400, 48)
    assert exp["status"] == "expired"


def test_journal_stats():
    h = [{"id": "a", "status": "win", "result_r": 2.0, "closed_at": 1, "symbol": "X", "style": "intraday",
          "zone_type": "ob", "direction": "long"},
         {"id": "b", "status": "loss", "result_r": -1.0, "closed_at": 2, "symbol": "X", "style": "intraday",
          "zone_type": "fvg", "direction": "long"},
         {"id": "c", "status": "expired", "result_r": None, "closed_at": 3, "symbol": "X"}]
    j = journal(h)
    assert j["overall"]["trades"] == 2 and j["overall"]["win_rate"] == 50.0
    assert j["overall"]["profit_factor"] == 2.0 and j["equity"][-1]["r"] == 1.0
