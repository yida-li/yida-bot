from datetime import datetime, timezone

from yida_bot.dashboard.data import (
    TIMEFRAMES, demo_candles, fmt_price, load_trades, mode_signals, price_decimals, sma,
)
from yida_bot.modes import MODES


def test_demo_candles_shape():
    rows = demo_candles("PEPE", "ONE_HOUR", 50)
    assert len(rows) == 50
    assert all(r["low"] <= min(r["open"], r["close"]) and r["high"] >= max(r["open"], r["close"]) for r in rows)
    assert rows[0]["start"] < rows[-1]["start"]


def test_every_timeframe_fits_coinbase_limit():
    assert all(count <= 350 for _, count in TIMEFRAMES.values())


def test_sma():
    assert sma([1, 2, 3, 4], 2) == [None, 1.5, 2.5, 3.5]


def test_pepe_price_is_readable():
    assert price_decimals(0.00000344) == 9
    assert fmt_price(0.00000344) == "0.000003440"
    assert fmt_price(59651.19) == "59,651.19"


def test_mode_signals_cover_every_mode():
    closes = [c["close"] for c in demo_candles("PEPE", "ONE_HOUR", 60)]
    sigs = mode_signals(closes, now=datetime(2026, 12, 2, tzinfo=timezone.utc))
    assert {s["mode"] for s in sigs} == set(MODES)
    assert all(s["action"] in ("buy", "sell", "hold") for s in sigs)


def test_load_trades(tmp_path):
    assert load_trades(tmp_path / "missing.jsonl") == []
    f = tmp_path / "t.jsonl"
    f.write_text('{"side": "buy", "usd": 10}\n\n{"side": "sell", "usd": 9.9}\n')
    assert [t["side"] for t in load_trades(f)] == ["buy", "sell"]
