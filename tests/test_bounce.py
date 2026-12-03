from datetime import datetime, timezone

import pytest

from yida_bot.modes import Action, MODES
from yida_bot.modes.bounce import BounceMode, BounceParams, load_params
from yida_bot.risk import RiskConfig, RiskGuard
from yida_bot.signals import Context

NOW = datetime(2026, 12, 3, tzinfo=timezone.utc)
P = BounceParams(high_lookback=10, low_lookback=3, dip_pct=0.05, bounce_pct=0.01, take_profit_pct=0.03)


def ctx(prices, position=0.0, entry=None, symbol="ETH"):
    return Context(symbol, NOW, prices, position=position, entry_price=entry)


@pytest.fixture
def mode():
    return BounceMode(base=P)


def test_registered():
    assert "bounce" in MODES


def test_waits_for_history(mode):
    assert mode.decide(ctx([100] * 5)).action is Action.HOLD


def test_no_dip_no_buy(mode):
    s = mode.decide(ctx([100] * 9 + [98]))           # only -2%
    assert s.action is Action.HOLD and "waiting for a 5% dip" in s.reason


def test_dip_still_falling_no_buy(mode):
    s = mode.decide(ctx([100] * 7 + [96, 94, 92]))   # -8% but still dropping
    assert s.action is Action.HOLD and "waiting for a bounce" in s.reason


def test_dip_then_bounce_buys(mode):
    s = mode.decide(ctx([100] * 7 + [94, 92, 93.5]))  # -6.5% from high, +1.6% off low, ticking up
    assert s.action is Action.BUY and 0.5 <= s.confidence <= 1


def test_bigger_dip_more_confidence(mode):
    small = mode.decide(ctx([100] * 7 + [94, 92, 93.5])).confidence
    big = mode.decide(ctx([100] * 7 + [88, 86, 87.5])).confidence
    assert big > small


def test_takes_profit(mode):
    s = mode.decide(ctx([100] * 9 + [96.5], position=1, entry=93.5))  # +3.2%
    assert s.action is Action.SELL and s.confidence == 1


def test_holds_below_target(mode):
    s = mode.decide(ctx([100] * 9 + [95], position=1, entry=93.5))    # +1.6%
    assert s.action is Action.HOLD and "target" in s.reason


def test_never_buys_more_while_holding(mode):
    s = mode.decide(ctx([100] * 7 + [94, 92, 93.5], position=1, entry=93))
    assert s.action is not Action.BUY


def test_config_file_per_coin_settings():
    base, per_coin = load_params()
    assert per_coin["PEPE"].dip_pct > per_coin["BTC"].dip_pct
    assert per_coin["PEPE"].high_lookback == base.high_lookback   # inherits unset values
    m = BounceMode()
    assert m.params("PEPE-USDC").take_profit_pct == 0.04
    assert m.params("PEPE-USDC").dip_pct == 0.05
    assert m.params("DOGE").dip_pct == base.dip_pct               # unknown coin uses defaults


def test_config_is_two_dollars_pepe_only():
    cfg = RiskConfig.load()
    assert cfg.daily_loss_limit_usd == 2.00
    assert cfg.allowed_coins == ("PEPE",)


def test_two_dollar_limit_allows_two_positions_not_three(tmp_path):
    from dataclasses import replace
    cfg = replace(RiskConfig.load(), allowed_coins=("BTC", "ETH", "PEPE"))
    g = RiskGuard(cfg, data_dir=tmp_path)
    g.record_buy("BTC", 25 / 90000, 25)
    assert g.check_buy("ETH").allowed           # 0.87 + 0.87 = 1.74 <= 2
    g.record_buy("ETH", 25 / 3000, 25)
    d = g.check_buy("PEPE")
    assert not d.allowed and "daily limit" in d.reason   # + 0.85 = 2.59 > 2


def test_two_dollar_limit_stops_the_day(tmp_path):
    from dataclasses import replace
    g = RiskGuard(replace(RiskConfig.load(), allowed_coins=("BTC", "ETH", "PEPE")), data_dir=tmp_path)
    g.record_buy("BTC", 1, 25)
    g.record_sell("BTC", 23.0)                   # lost $2
    for c in ("BTC", "ETH", "PEPE"):
        assert not g.check_buy(c).allowed
