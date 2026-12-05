import os

import numpy as np
import pandas as pd

from engine import iran, alerts
from engine.analysis import analyze_tf, build_setup, STYLE_ROLES
from engine.run import correlation_warnings, iran_sim_from, iran_levels
from engine.scoring import news_lockouts, fundamental
from engine.sources import squeeze_flag
from engine.review import compute_adjustments
from engine.tracker import simulate
from helpers import bars, zigzag, frame_from_path

NOW = 1_800_000_000


def test_tgju_number_parsing_and_toman_scale():
    assert iran._num("261,499,000") == 261499000
    assert iran._num('<span class="high" dir="ltr">1.85%</span>') == 1.85
    assert iran._scale("geram18") == 0.1 and iran._scale("ons") == 1.0


def test_valuation_formulas():
    q = {"geram18": {"price": 26_000_000}, "sekee": {"price": 270_000_000, "ts": NOW}}
    v = iran.valuation(q, ons=3800.0, usd=290_000.0)
    g = next(i for i in v["items"] if i["key"] == "geram18")
    theory = 3800 * 290_000 / 31.1035 * 0.75
    assert abs(g["intrinsic"] - theory) < 1
    c = next(i for i in v["items"] if i["key"] == "sekee")
    intr = 3800 * 290_000 * (8.133 * 0.9) / 31.1035
    assert abs(c["pct"] - round((270_000_000 / intr - 1) * 100, 2)) < 1e-9
    assert iran.valuation(q, None, 290_000.0)["available"] is False


def test_weekly_resample_starts_saturday():
    # 14 consecutive Tehran days starting Saturday 2026-11-28
    t0 = int(pd.Timestamp("2026-11-28", tz="Asia/Tehran").timestamp())
    df = bars([(i, i + 1, i - 1, i + 0.5) for i in range(1, 15)], start=t0, step=86400)
    w = iran.weekly(df)
    assert len(w) == 2 and w["open"].iloc[0] == 1 and w["close"].iloc[0] == 7.5 and w["high"].iloc[1] == 15


def test_market_state():
    sat_noon = int(pd.Timestamp("2026-12-05 12:00", tz="Asia/Tehran").timestamp())
    fri = int(pd.Timestamp("2026-12-04 12:00", tz="Asia/Tehran").timestamp())
    thu_pm = int(pd.Timestamp("2026-12-03 15:00", tz="Asia/Tehran").timestamp())
    assert iran.market_state(sat_noon)["open"] and not iran.market_state(fri)["open"]
    assert not iran.market_state(thu_pm)["open"]


def test_iran_sim_from_before_and_after_open():
    morning = int(pd.Timestamp("2026-12-05 08:00", tz="Asia/Tehran").timestamp())
    afternoon = int(pd.Timestamp("2026-12-05 16:00", tz="Asia/Tehran").timestamp())
    day = int(pd.Timestamp("2026-12-05", tz="Asia/Tehran").timestamp())
    assert iran_sim_from(morning) == day and iran_sim_from(afternoon) == day + 86400


def test_sim_from_excludes_earlier_bars():
    df = bars([(101, 101, 99.5, 100.2), (101, 106.5, 100.5, 106)], start=NOW, step=86400)
    sig = {"direction": "long", "entry": 100.0, "sl": 98.0, "tp1": 104.0, "tp2": 106.0,
           "created_ts": NOW, "expires_ts": NOW + 5 * 86400, "sim_from_ts": NOW + 86400}
    assert simulate(sig, df, NOW + 3 * 86400, 480)["status"] == "missed"


def test_daily_and_scalp_roles_build_setups():
    path = zigzag([100, 120, 110, 135, 122, 150, 138, 160, 147], 12)
    d = frame_from_path(path, spread=1.0, step=86400)
    tfs = {"1d": analyze_tf(d, "1d")}
    lv = iran_levels(tfs, 0.3 * tfs["1d"]["atr_last"])
    s = build_setup("IR_GERAM18", "iran", tfs, "long", "daily", lv, float(d["close"].iloc[-1]), NOW, None)
    assert s is None or (s["timeframe"] == "D1" and s["decimals"] == 0)
    assert set(STYLE_ROLES) >= {"intraday", "swing", "scalp", "daily"}


def test_squeeze_flag():
    assert squeeze_flag({"oi_change_24h": 0.05, "ls_ratio": 3.0, "ls_change_24h": 0.02}) == "longsqueeze"
    assert squeeze_flag({"oi_change_24h": 0.05, "ls_ratio": 0.8}) == "shortsqueeze"
    assert squeeze_flag({"oi_change_24h": 0.01, "ls_ratio": 3.0}) is None
    ctx = {"calendar": [], "dxy_total": 0, "derivs": {"BTCUSDT": {"funding": 0.0001, "squeeze": "longsqueeze",
                                                                   "ls_ratio": 3.0}}}
    pts, br, warn, _ = fundamental({"symbol": "BTCUSDT", "kind": "crypto", "direction": "long"}, ctx, NOW, NOW + 3600)
    assert br["positioning"] == -4 and pts == 21


def test_news_lockout_windows():
    cal = [{"country": "USD", "impact": "High", "ts": NOW + 1200, "title": "CPI"},
           {"country": "USD", "impact": "High", "ts": NOW + 10 * 3600, "title": "FOMC"},
           {"country": "JPY", "impact": "High", "ts": NOW + 600, "title": "BoJ"}]
    lk = news_lockouts({"symbol": "EURUSD", "kind": "forex"}, cal, NOW, NOW + 86400)
    assert lk["locked_now"] and len(lk["windows"]) == 2
    assert news_lockouts({"symbol": "BTCUSDT", "kind": "crypto"}, cal, NOW, NOW + 86400)["windows"] == []


def test_correlation_warning_counts_distinct_symbols():
    mk = lambda sym, kind="crypto", d="short", st="intraday": {"symbol": sym, "kind": kind, "direction": d, "style": st}  # noqa
    pub = [mk("BTCUSDT"), mk("BTCUSDT", st="swing"), mk("ETHUSDT")]
    assert correlation_warnings(pub) == []
    pub.append(mk("SOLUSDT"))
    w = correlation_warnings(pub)
    assert len(w) == 1 and w[0]["symbols"] == ["BTCUSDT", "ETHUSDT", "SOLUSDT"] and pub[0]["correlation"]
    fx = [mk("EURUSD", "forex", "long"), mk("GBPUSD", "forex", "long"), mk("USDJPY", "forex", "short")]
    assert correlation_warnings(fx)[0]["group"] == "usd"


def test_backtest_seeds_adjustment_but_live_wins():
    bt = {"by_tag": {"ob": {"n": 40, "avg_r": 0.5, "win_rate": 50}, "fvg": {"n": 5, "avg_r": 2.0}}}
    adj = compute_adjustments([], bt)
    assert adj["ob"]["source"] == "backtest" and adj["ob"]["points"] == 2.0
    assert adj["fvg"]["active"] is False


def test_alerts_skip_silently_without_secrets(monkeypatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    sig = {"id": "x", "symbol": "BTCUSDT", "direction": "long", "style": "intraday", "entry_low": 1, "entry_high": 2,
           "sl": 0.5, "tp1": 3, "tp2": 4, "score": 75, "decimals": 2}
    assert alerts.process([{"type": "active", "signal": sig}], NOW) == 0
    assert "TP1" in alerts.format_event({"type": "tp1", "signal": sig})
