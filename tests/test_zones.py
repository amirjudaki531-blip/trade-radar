from engine.ta import zones as zn
from engine.ta import structure as st
from engine.ta import candles as cd
from engine.ta.indicators import atr
from helpers import bars, frame_from_path, zigzag


def test_bullish_fvg_detected_and_fill_tracking():
    rows = [(100, 101, 99, 100.5), (100.5, 102, 100.2, 101.8), (101.8, 106, 101.7, 105.8),
            (105.8, 107, 104, 106.5), (106.5, 107.5, 105.5, 107)]
    df = bars(rows)
    f = [z for z in zn.find_fvgs(df) if z["dir"] == "bull" and z["bottom"] == 102]
    assert f and f[0]["top"] == 104
    assert f[0]["filled"] == 0 and not f[0]["mitigated"]
    df2 = bars(rows + [(107, 107.2, 101.5, 102)])
    f2 = [z for z in zn.find_fvgs(df2) if z["dir"] == "bull" and z["bottom"] == 102][0]
    assert f2["mitigated"]


def test_bearish_fvg():
    rows = [(110, 111, 109, 109.5), (109.5, 109.8, 104, 104.2), (104.2, 106, 103, 103.5)]
    f = zn.find_fvgs(bars(rows))
    assert f[0]["dir"] == "bear" and f[0]["top"] == 109 and f[0]["bottom"] == 106


def test_order_block_is_last_down_candle_before_bos():
    pts = zigzag([100, 110, 104, 118], 8)
    df = frame_from_path(pts)
    sw = st.detect_swings(df, atr(df), 3, 3, 0.5)
    events, _ = st.detect_bos(df, sw)
    obs = zn.find_order_blocks(df, events, atr(df), min_disp_atr=0.5)
    bull = [o for o in obs if o["dir"] == "bull"]
    assert bull, "expected a bullish order block"
    ob = bull[-1]
    row = df.iloc[ob["idx"]]
    assert row["close"] < row["open"]               # bearish candle
    assert abs(ob["bottom"] - (104 - 0.2)) < 1.0    # at the origin of the leg (swing low ~104)
    assert not ob["invalid"]


def test_cluster_levels():
    cl = zn.cluster_levels([(100, 1), (100.3, 2), (105, 1), (110, 3), (110.2, 1)], tol=0.5)
    assert len(cl) == 3
    assert cl[0]["touches"] == 2 and abs(cl[0]["price"] - 100.2) < 1e-9


def test_liquidity_sweep_of_prior_low():
    pts = zigzag([110, 100, 108, 103, 107], 8)
    df = frame_from_path(pts)
    sw = st.detect_swings(df, None, 3, 3)
    low = [s for s in sw if s["type"] == "L"][0]["price"]
    df.loc[len(df)] = [df["time"].iloc[-1] + 3600, 107, 107.5, low - 1.0, 104.0, 100.0]
    sweeps = zn.liquidity_sweeps(df, sw)
    assert any(s["dir"] == "bull" and s["kind"] == "sell-side" for s in sweeps)


def test_candle_patterns():
    assert cd.pin_bar({"open": 100, "close": 100.5, "high": 100.7, "low": 96}) == "bull"
    assert cd.pin_bar({"open": 100, "close": 99.6, "high": 104, "low": 99.4}) == "bear"
    assert cd.engulfing({"open": 101, "close": 100, "high": 101.2, "low": 99.8},
                        {"open": 99.9, "close": 101.5, "high": 101.6, "low": 99.8}) == "bull"
    assert cd.inside_bar({"high": 105, "low": 100}, {"high": 104, "low": 101})
