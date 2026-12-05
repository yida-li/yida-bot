from datetime import date

import pytest

from yida_bot.risk import RiskConfig, RiskGuard

CFG = RiskConfig()  # defaults match config/risk.toml


class Clock:
    def __init__(self, d):
        self.d = d

    def __call__(self):
        return self.d


@pytest.fixture
def clock():
    return Clock(date(2026, 12, 2))


@pytest.fixture
def guard(tmp_path, clock):
    return RiskGuard(CFG, data_dir=tmp_path, today=clock)


def test_config_file_loads_and_every_allowed_coin_fits_daily_limit():
    cfg = RiskConfig.load()
    assert cfg.allowed_coins
    for c in cfg.allowed_coins:
        assert cfg.worst_case_loss(cfg.trade_size(c), c) < cfg.daily_loss_limit_usd


def test_worst_case_for_one_trade_is_under_a_dollar():
    assert 0.8 < CFG.worst_case_loss(25) < 1.0


def test_first_buy_allowed(guard):
    d = guard.check_buy("BTC-USDC")
    assert d.allowed and d.amount_usd == 25


def test_coin_not_allowed(guard):
    assert not guard.check_buy("DOGE").allowed


def test_second_position_blocked_by_daily_worst_case(guard):
    guard.record_buy("BTC", 25 / 60000, 25)
    d = guard.check_buy("ETH")
    assert not d.allowed and "daily limit" in d.reason


def test_no_double_position(guard):
    guard.record_buy("BTC", 25 / 60000, 25)
    assert "already holding" in guard.check_buy("BTC").reason


def test_loss_today_blocks_new_buys(guard):
    guard.record_buy("BTC", 25 / 60000, 25)
    guard.record_sell("BTC", 24.5)          # lost $0.50
    assert guard.state.realized_pnl_usd == pytest.approx(-0.5)
    assert not guard.check_buy("BTC").allowed   # 0.50 + 0.87 > 1.00


def test_new_day_resets_realised_loss_but_keeps_positions(guard, clock, tmp_path):
    guard.record_buy("BTC", 25 / 60000, 25)
    guard.record_sell("BTC", 24.5)
    guard.record_buy("ETH", 0.01, 25)
    clock.d = date(2026, 12, 3)
    g2 = RiskGuard(CFG, data_dir=tmp_path, today=clock)   # simulates a restart the next day
    assert g2.state.realized_pnl_usd == 0
    assert "ETH" in g2.state.positions


def test_state_survives_restart_same_day(guard, clock, tmp_path):
    guard.record_buy("BTC", 25 / 60000, 25)
    guard.record_sell("BTC", 24.0)
    g2 = RiskGuard(CFG, data_dir=tmp_path, today=clock)
    assert g2.state.realized_pnl_usd == pytest.approx(-1.0)
    assert not g2.check_buy("BTC").allowed


def test_profit_allows_trading_to_continue(guard):
    guard.record_buy("BTC", 25 / 60000, 25)
    guard.record_sell("BTC", 26.0)
    assert guard.check_buy("ETH").allowed


def test_max_total_usd(tmp_path, clock):
    cfg = RiskConfig(daily_loss_limit_usd=100, max_total_usd=50)
    g = RiskGuard(cfg, data_dir=tmp_path, today=clock)
    g.record_buy("BTC", 1, 25)
    g.record_buy("ETH", 1, 25)
    d = g.check_buy("SOL")
    assert not d.allowed and "max_total_usd" in d.reason


def test_kill_switch_blocks_buys_but_not_sells(guard):
    guard.record_buy("BTC", 1, 25)
    guard.halt()
    assert not guard.check_buy("ETH").allowed
    assert guard.check_sell("BTC").allowed
    guard.resume()
    assert not guard.halted


def test_stop_loss_triggers_at_3_percent(guard):
    guard.record_buy("BTC", 25 / 60000, 25)   # entry 60,000
    assert guard.stops_hit({"BTC": 58_300}) == []
    assert guard.stops_hit({"BTC": 58_150}) == ["BTC"]


@pytest.mark.parametrize("c", ["HYPE", "PEPE"])
def test_meme_coins_use_their_own_rules(guard, c):
    assert CFG.trade_size(c) == 10 and CFG.stop_pct(c) == 0.08
    d = guard.check_buy(f"{c}-USDC")
    assert d.allowed and d.amount_usd == 10


def test_every_coin_worst_case_under_daily_limit():
    for c in CFG.allowed_coins:
        assert CFG.worst_case_loss(CFG.trade_size(c), c) < CFG.daily_loss_limit_usd


def test_pepe_stop_is_8_percent(guard):
    guard.record_buy("PEPE", 10 / 0.00000344, 10)
    assert guard.stops_hit({"PEPE": 0.00000330}) == []      # -4%: still fine
    assert guard.stops_hit({"PEPE": 0.00000315}) == ["PEPE"]  # -8.4%: stop


def test_watch_coins_are_shown_but_never_traded(tmp_path, clock):
    cfg = RiskConfig.load()
    assert cfg.allowed_coins == ("PEPE",)
    assert cfg.dashboard_coins == ("PEPE", "BTC", "ETH")
    g = RiskGuard(cfg, data_dir=tmp_path, today=clock)
    for c in ("BTC", "ETH"):
        d = g.check_buy(c)
        assert not d.allowed and "allowed_coins" in d.reason
