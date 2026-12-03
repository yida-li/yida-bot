"""Trading loop tests. LiveOrders runs through the real CoinbaseExchange adapter,
talking to a fake Coinbase client that records every order it receives."""
import json

import pytest

from yida_bot.exchanges.coinbase import CoinbaseExchange, OrdersDisabled
from yida_bot.modes.bounce import BounceMode, BounceParams
from yida_bot.risk import RiskConfig, RiskGuard
from yida_bot.trader import DryRunOrders, LiveOrders, Trader

CFG = RiskConfig(daily_loss_limit_usd=2.0, allowed_coins=("PEPE",))   # PEPE: $10, 8% stop
PEPE = BounceParams(high_lookback=10, low_lookback=3, dip_pct=0.12, bounce_pct=0.03, take_profit_pct=0.06)
BOUNCE_SHAPE = [1.0] * 7 + [0.86, 0.84, 0.87]     # -13% from high, +3.6% off the low, ticking up (x 1e-6)
# real PEPE is ~3.4e-6 with 1e-8 price steps; the fake uses 1e-10 steps so tests check the maths, not coarse rounding
FLAT = [1.0] * 10


class R(dict):
    def to_dict(self):
        return dict(self)


class FakeCoinbase:
    def __init__(self, closes):
        self.closes = [c * 1e-6 for c in closes]
        self.orders, self.placed, self.cancelled = {}, [], []
        self.fill_buys = True

    # market data
    def get_candles(self, pid, start, end, gran):
        return R(candles=[{"start": str(i), "open": str(c), "high": str(c), "low": str(c), "close": str(c),
                           "volume": "1"} for i, c in enumerate(self.closes)])

    def get_product(self, pid):
        return {"price": str(self.closes[-1]), "base_increment": "1", "quote_increment": "0.0000000001",
                "base_min_size": "1", "quote_min_size": "1"}

    def get_best_bid_ask(self, product_ids):
        return R(pricebooks=[{"asks": [{"price": str(self.closes[-1])}], "bids": []}])

    # orders
    def _new(self, kind, **kw):
        oid = f"{kind}-{len(self.placed) + 1}"
        self.placed.append((kind, kw))
        return oid

    def limit_order_gtc_buy(self, **kw):
        oid = self._new("buy", **kw)
        size, price = float(kw["base_size"]), float(kw["limit_price"])
        if self.fill_buys:
            self.orders[oid] = dict(status="FILLED", filled_size=size, filled_value=size * price,
                                    average_filled_price=price, total_fees=size * price * 0.005)
        else:
            self.orders[oid] = dict(status="OPEN", filled_size=0, filled_value=0, average_filled_price=0, total_fees=0)
        return R(success=True, success_response={"order_id": oid})

    def trigger_bracket_order_gtc_sell(self, **kw):
        oid = self._new("bracket", **kw)
        self.orders[oid] = dict(status="OPEN", filled_size=0, filled_value=0, average_filled_price=0, total_fees=0)
        return R(success=True, success_response={"order_id": oid})

    def get_order(self, oid):
        return R(order=self.orders[oid])

    def cancel_orders(self, order_ids):
        for oid in order_ids:
            self.cancelled.append(oid)
            self.orders[oid]["status"] = "CANCELLED"

    def fill_bracket(self, oid, exit_price_x1e6):
        o = self.orders[oid]
        size = float(dict(self.placed[int(oid.split("-")[1]) - 1][1])["base_size"])
        value = size * exit_price_x1e6 * 1e-6
        o.update(status="FILLED", filled_size=size, filled_value=value, total_fees=value * 0.005)


def make(tmp_path, closes, live=True):
    fake = FakeCoinbase(closes)
    cb = CoinbaseExchange(client=fake, allow_orders=live)
    guard = RiskGuard(CFG, data_dir=tmp_path)
    orders = LiveOrders(cb, fill_timeout_s=0, sleep=lambda s: None) if live else DryRunOrders(cb.price)
    out = []
    t = Trader(BounceMode(base=PEPE, per_coin={"PEPE": PEPE}), cb, guard, orders, ["PEPE"],
               tmp_path / "trades.jsonl", out=out.append)
    return t, fake, guard, out


def test_orders_locked_without_allow_orders():
    cb = CoinbaseExchange(client=FakeCoinbase(FLAT))
    with pytest.raises(OrdersDisabled):
        cb.place_limit_buy("PEPE", 1, 1)
    with pytest.raises(OrdersDisabled):
        cb.place_bracket_sell("PEPE", 1, 2, 1)
    with pytest.raises(RuntimeError):
        LiveOrders(cb)


def test_no_signal_no_orders(tmp_path):
    t, fake, guard, out = make(tmp_path, FLAT)
    t.tick()
    assert fake.placed == [] and not guard.state.positions


def test_buy_places_limit_then_bracket(tmp_path):
    t, fake, guard, out = make(tmp_path, BOUNCE_SHAPE)
    t.tick()
    kinds = [k for k, _ in fake.placed]
    assert kinds == ["buy", "bracket"]
    buy, bracket = fake.placed[0][1], fake.placed[1][1]
    assert buy["product_id"] == "PEPE-USDC"
    price = 0.87e-6
    assert float(buy["base_size"]) * price == pytest.approx(10, rel=0.01)       # ~$10
    assert float(bracket["base_size"]) == float(buy["base_size"])
    pos = guard.state.positions["PEPE"]
    tp, sl = float(bracket["limit_price"]), float(bracket["stop_trigger_price"])
    # targets are measured from the cost per coin, buy fee included
    assert pos.entry_price * 1.06 - 1e-8 < tp <= pos.entry_price * 1.06            # rounded down
    assert pos.entry_price * 0.92 <= sl < pos.entry_price * 0.92 + 1e-8            # rounded up: never past -8%
    assert pos.bracket_id == "bracket-2" and not guard.state.pending_buys


def test_never_buys_twice_while_holding(tmp_path):
    t, fake, guard, out = make(tmp_path, BOUNCE_SHAPE)
    t.tick()
    t.tick()
    assert [k for k, _ in fake.placed] == ["buy", "bracket"]


def test_stop_loss_fill_is_recorded_and_counts_toward_daily_limit(tmp_path):
    t, fake, guard, out = make(tmp_path, BOUNCE_SHAPE)
    t.tick()
    fake.fill_bracket("bracket-2", 0.87 * 0.92)
    t.tick()
    assert "PEPE" not in guard.state.positions
    assert -1.0 < guard.state.realized_pnl_usd < -0.8
    rows = [json.loads(l) for l in (tmp_path / "trades.jsonl").read_text().splitlines()]
    assert [r["side"] for r in rows] == ["buy", "sell"] and rows[1]["reason"] == "stop-loss"


def test_take_profit_fill(tmp_path):
    t, fake, guard, out = make(tmp_path, BOUNCE_SHAPE)
    t.tick()
    fake.fill_bracket("bracket-2", 0.87 * 1.06)
    t.tick()
    assert guard.state.realized_pnl_usd > 0.4
    assert any("take profit" in line for line in out)


def test_cancelled_bracket_is_replaced(tmp_path):
    t, fake, guard, out = make(tmp_path, BOUNCE_SHAPE)
    t.tick()
    fake.orders["bracket-2"]["status"] = "CANCELLED"
    t.tick()
    assert [k for k, _ in fake.placed] == ["buy", "bracket", "bracket"]
    assert guard.state.positions["PEPE"].bracket_id == "bracket-3"


def test_restart_recovers_buy_that_was_in_flight(tmp_path):
    t, fake, guard, out = make(tmp_path, BOUNCE_SHAPE)
    # simulate a crash right after the buy was sent: order exists, nothing recorded
    oid = t.orders.start_buy("PEPE", 10)
    guard.set_pending_buy("PEPE", oid)
    t2 = Trader(t.mode, t.ex, RiskGuard(CFG, data_dir=tmp_path), t.orders, ["PEPE"], tmp_path / "trades.jsonl",
                out=out.append)
    t2.tick()
    pos = t2.guard.state.positions["PEPE"]
    assert pos.bracket_id is not None                      # protected right away
    assert [k for k, _ in fake.placed] == ["buy", "bracket"]


def test_restart_protects_position_without_bracket(tmp_path):
    t, fake, guard, out = make(tmp_path, FLAT)
    guard.record_buy("PEPE", 10_000_000, 10)               # e.g. crashed before the bracket was sent
    t.tick()
    assert [k for k, _ in fake.placed] == ["bracket"]


def test_unfilled_buy_is_cancelled_and_nothing_recorded(tmp_path):
    t, fake, guard, out = make(tmp_path, BOUNCE_SHAPE)
    fake.fill_buys = False
    t.tick()
    assert fake.cancelled == ["buy-1"]
    assert not guard.state.positions and not guard.state.pending_buys


def test_risk_guard_blocks_after_two_dollar_loss(tmp_path):
    t, fake, guard, out = make(tmp_path, BOUNCE_SHAPE)
    guard.record_buy("PEPE", 1, 10)
    guard.record_sell("PEPE", 8.0)                          # -$2 today
    t.tick()
    assert fake.placed == []
    assert any("risk guard says no" in line for line in out)


def test_kill_switch_blocks_buys(tmp_path):
    t, fake, guard, out = make(tmp_path, BOUNCE_SHAPE)
    guard.halt()
    t.tick()
    assert fake.placed == []


def test_dry_run_never_sends_orders(tmp_path):
    t, fake, guard, out = make(tmp_path, BOUNCE_SHAPE, live=False)
    t.tick()
    assert fake.placed == []                               # nothing reached "Coinbase"
    assert "PEPE" in guard.state.positions                 # but the simulated trade happened
    assert all("[DRY-RUN]" in line for line in out)
    fake.closes[-1] = 0.87e-6 * 0.90                        # price falls through the stop
    t.tick()
    assert fake.placed == [] and "PEPE" not in guard.state.positions
    assert guard.state.realized_pnl_usd < 0


def test_rejects_modes_without_profit_target(tmp_path):
    from yida_bot.modes import get_mode
    t, fake, guard, out = make(tmp_path, FLAT)
    with pytest.raises(ValueError, match="bounce"):
        Trader(get_mode("swing"), t.ex, guard, t.orders, ["PEPE"], tmp_path / "x.jsonl")


def test_errors_dont_stop_the_loop(tmp_path):
    t, fake, guard, out = make(tmp_path, FLAT)
    fake.get_candles = lambda *a: (_ for _ in ()).throw(ConnectionError("network down"))
    t.tick()
    assert any("error, will retry" in line for line in out)


def test_real_pepe_scale_stop_never_past_eight_percent(tmp_path):
    """Real PEPE: ~3.4e-6 with 1e-8 price steps, so rounding is coarse. The stop must still be within -8%."""
    for entry in (3.43e-6, 3.47e-6, 2.91e-6, 5.05e-6):
        fake = FakeCoinbase([entry * 1e6])
        fake.get_product = lambda pid: {"price": "0", "base_increment": "1", "quote_increment": "0.00000001",
                                        "base_min_size": "1", "quote_min_size": "1"}
        orders = LiveOrders(CoinbaseExchange(client=fake, allow_orders=True))
        orders.place_bracket("PEPE", 2_900_000, entry * 1.06, entry * 0.92)
        b = fake.placed[-1][1]
        assert float(b["stop_trigger_price"]) >= entry * 0.92
        assert float(b["limit_price"]) <= entry * 1.06
