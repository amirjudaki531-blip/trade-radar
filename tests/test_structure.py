from engine.ta import structure as st
from engine.ta.indicators import atr
from helpers import frame_from_path, zigzag


def test_uptrend_labels_and_bos():
    df = frame_from_path(zigzag([100, 110, 105, 115, 110, 120, 114, 125]))
    sw = st.detect_swings(df, atr(df), 3, 3, 0.5)
    labels = [s["label"] for s in sw if s["label"]]
    assert "HH" in labels and "HL" in labels
    assert "LL" not in labels and "LH" not in labels
    events, trend = st.detect_bos(df, sw)
    assert trend == "bull"
    assert all(e["dir"] == "bull" for e in events)
    assert events[-1]["type"] == "BOS"
    assert st.structure_bias(sw, events)["bias"] == "bull"


def test_choch_on_reversal():
    df = frame_from_path(zigzag([100, 110, 105, 115, 110, 120, 112, 116, 104, 108, 98]))
    sw = st.detect_swings(df, atr(df), 3, 3, 0.5)
    events, trend = st.detect_bos(df, sw)
    kinds = [(e["type"], e["dir"]) for e in events]
    assert ("CHoCH", "bear") in kinds
    first_bear = next(i for i, k in enumerate(kinds) if k[1] == "bear")
    assert kinds[first_bear][0] == "CHoCH"   # first break against bull trend is a CHoCH
    assert trend == "bear"


def test_swings_alternate_and_atr_filter():
    df = frame_from_path(zigzag([90, 100, 95, 110, 109.8, 110.4, 100, 112], 8))
    sw = st.detect_swings(df, atr(df), 3, 3, 0.75)
    types = [s["type"] for s in sw]
    assert all(a != b for a, b in zip(types, types[1:]))   # strictly alternating
    # the tiny 0.5/0.9 wiggle near 110 must not create its own swing pair
    assert not any(abs(s["price"] - 109.6) < 0.05 for s in sw)


def test_pivot_requires_confirmation():
    df = frame_from_path(zigzag([100, 110, 105, 120]))
    sw = st.detect_swings(df, None, 3, 3)
    assert all(s["confirm_idx"] == s["idx"] + 3 for s in sw)
    # the last bar can never be a confirmed pivot
    assert all(s["idx"] <= len(df) - 4 for s in sw)
