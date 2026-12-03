"""The trading loop: `yida-bot trade`.

Every few minutes, for each allowed coin:

  1. Finish anything left over: a buy that was in flight when the bot stopped,
     or a position that has no exit order on the exchange yet.
  2. If holding: check the bracket order (take-profit + stop-loss) that sits on
     Coinbase. If it filled, record the sale. Exits never depend on the bot
     being on.
  3. If not holding: ask the mode. On BUY, ask the risk guard; if allowed, buy
     and immediately place the bracket on Coinbase.

Two order handlers implement the same steps:
  - DryRunOrders simulates fills from live prices. It holds no reference that
    can place an order.
  - LiveOrders sends real orders through the Coinbase adapter.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

from yida_bot.exchanges.coinbase import ceil_to, floor_to, round_to
from yida_bot.modes.base import Action
from yida_bot.risk import RiskGuard, coin
from yida_bot.signals import Context

OPEN_STATES = {"OPEN", "PENDING", "QUEUED"}
DEAD_STATES = {"CANCELLED", "EXPIRED", "FAILED"}


@dataclass
class Fill:
    units: float
    cost_usd: float      # fees included
    price: float


# ---- order handlers -----------------------------------------------------------


class LiveOrders:
    """Real orders on Coinbase."""

    live = True

    def __init__(self, cb, fill_timeout_s: float = 60, poll_s: float = 3, sleep=time.sleep):
        if not cb.allow_orders:
            raise RuntimeError("LiveOrders needs an adapter created with allow_orders=True")
        self.cb, self.fill_timeout_s, self.poll_s, self.sleep = cb, fill_timeout_s, poll_s, sleep

    def start_buy(self, symbol: str, usd: float) -> str:
        rules = self.cb.product(symbol)
        price = round_to(self.cb.best_ask(symbol), rules["quote_increment"])
        size = floor_to(Decimal(str(usd)) / price, rules["base_increment"])
        if size < Decimal(rules["base_min_size"]) or size * price < Decimal(rules["quote_min_size"]):
            raise ValueError(f"${usd} is below Coinbase's minimum order for {symbol}")
        return self.cb.place_limit_buy(symbol, size, price)

    def finish_buy(self, symbol: str, order_id: str) -> Fill | None:
        """Wait for the buy to fill; cancel whatever hasn't filled by the timeout."""
        waited = 0.0
        o = self.cb.order(order_id)
        while o["status"] in OPEN_STATES and waited < self.fill_timeout_s:
            self.sleep(self.poll_s)
            waited += self.poll_s
            o = self.cb.order(order_id)
        if o["status"] in OPEN_STATES:
            self.cb.cancel(order_id)
            o = self.cb.order(order_id)
        if o["filled_size"] <= 0:
            return None
        return Fill(o["filled_size"], o["filled_value"] + o["total_fees"], o["average_filled_price"])

    def place_bracket(self, symbol: str, units: float, take_profit: float, stop: float) -> str:
        rules = self.cb.product(symbol)
        size = floor_to(units, rules["base_increment"])
        # Round the protective way: take profit down (easier to reach), stop up (smaller loss).
        tp = floor_to(take_profit, rules["quote_increment"])
        sl = ceil_to(stop, rules["quote_increment"])
        return self.cb.place_bracket_sell(symbol, size, tp, sl)

    def check_bracket(self, symbol: str, order_id: str, price: float) -> tuple[str, float | None]:
        """("open", None) | ("filled", proceeds after fees) | ("gone", None)"""
        o = self.cb.order(order_id)
        if o["status"] == "FILLED":
            return "filled", o["filled_value"] - o["total_fees"]
        if o["status"] in DEAD_STATES:
            return "gone", None
        return "open", None


class DryRunOrders:
    """Simulated orders on live prices. Never touches the exchange's order endpoints."""

    live = False

    def __init__(self, price_fn, fee_rate: float = 0.005):
        self.price_fn = price_fn
        self.fee_rate = fee_rate
        self._buys: dict[str, tuple[str, float]] = {}
        self._brackets: dict[str, tuple[float, float, float]] = {}
        self._n = 0

    def _id(self, kind: str) -> str:
        self._n += 1
        return f"dry-{kind}-{self._n}"

    def start_buy(self, symbol: str, usd: float) -> str:
        oid = self._id("buy")
        self._buys[oid] = (symbol, usd)
        return oid

    def finish_buy(self, symbol: str, order_id: str) -> Fill | None:
        if order_id not in self._buys:
            return None    # left over from a previous run: nothing was really bought
        _, usd = self._buys.pop(order_id)
        price = self.price_fn(symbol)
        return Fill(usd * (1 - self.fee_rate) / price, usd, price)

    def place_bracket(self, symbol: str, units: float, take_profit: float, stop: float) -> str:
        oid = self._id("bracket")
        self._brackets[oid] = (units, take_profit, stop)
        return oid

    def check_bracket(self, symbol: str, order_id: str, price: float) -> tuple[str, float | None]:
        if order_id not in self._brackets:
            return "gone", None
        units, tp, stop = self._brackets[order_id]
        if price >= tp or price <= stop:
            del self._brackets[order_id]
            exit_price = tp if price >= tp else stop
            return "filled", units * exit_price * (1 - self.fee_rate)
        return "open", None


# ---- the loop -----------------------------------------------------------------


class Trader:
    def __init__(self, mode, exchange, guard: RiskGuard, orders, coins, log_path: Path,
                 granularity: str = "ONE_HOUR", candle_count: int = 100, out=print):
        if not hasattr(mode, "params") or not hasattr(mode.params("X"), "take_profit_pct"):
            raise ValueError(f"Mode {mode.name!r} has no profit target; live trading supports 'bounce' for now.")
        self.mode, self.ex, self.guard, self.orders = mode, exchange, guard, orders
        self.coins = [coin(c) for c in coins]
        self.log_path = log_path
        self.granularity, self.candle_count = granularity, candle_count
        self.out = out
        self.tag = "LIVE" if orders.live else "DRY-RUN"

    # -- helpers --

    def say(self, msg: str):
        self.out(f"{datetime.now().strftime('%H:%M:%S')} [{self.tag}] {msg}")

    def log_trade(self, **row):
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        row = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "live": self.orders.live, **row}
        with self.log_path.open("a") as f:
            f.write(json.dumps(row) + "\n")

    def _protect(self, c: str):
        """Make sure a held position has its take-profit/stop-loss order on the exchange."""
        pos = self.guard.state.positions[c]
        tp = pos.entry_price * (1 + self.mode.params(c).take_profit_pct)
        stop = pos.entry_price * (1 - self.guard.cfg.stop_pct(c))
        oid = self.orders.place_bracket(c, pos.units, tp, stop)
        self.guard.set_bracket(c, oid)
        self.say(f"{c}: exit order placed on the exchange: take profit at {tp:.10g}, stop-loss at {stop:.10g}")

    def _complete_buy(self, c: str, order_id: str, reason: str) -> bool:
        fill = self.orders.finish_buy(c, order_id)
        if fill is None:
            self.guard.set_pending_buy(c, None)
            self.say(f"{c}: buy didn't fill, cancelled. Nothing bought.")
            return False
        self.guard.record_buy(c, fill.units, fill.cost_usd)
        self.log_trade(coin=c, side="buy", units=fill.units, price=fill.price, usd=round(fill.cost_usd, 4),
                       reason=reason)
        self.say(f"{c}: BOUGHT {fill.units:,.8g} at {fill.price:.10g} for ${fill.cost_usd:.2f}")
        self._protect(c)
        return True

    # -- one pass --

    def tick(self):
        for c in self.coins:
            try:
                self.tick_coin(c)
            except Exception as e:  # one bad response shouldn't stop the loop
                self.say(f"{c}: error, will retry next round: {e}")

    def tick_coin(self, c: str):
        # 1. leftovers from a crash or restart
        pending = self.guard.state.pending_buys.get(c)
        if pending:
            self.say(f"{c}: finishing a buy that was in progress when the bot stopped")
            self._complete_buy(c, pending, "recovered after restart")
            return
        pos = self.guard.state.positions.get(c)
        if pos and not pos.bracket_id:
            self.say(f"{c}: position has no exit order yet, placing it now")
            self._protect(c)
            return

        candles = self.ex.candles(c, self.granularity, self.candle_count)
        closes = [k["close"] for k in candles]
        price = closes[-1]

        # 2. holding: the exchange handles the exit, we just watch
        if pos:
            status, proceeds = self.orders.check_bracket(c, pos.bracket_id, price)
            if status == "filled":
                pnl = self.guard.record_sell(c, proceeds)
                kind = "take profit" if pnl >= 0 else "stop-loss"
                self.log_trade(coin=c, side="sell", units=pos.units, price=proceeds / pos.units,
                               usd=round(proceeds, 4), pnl=round(pnl, 4), reason=kind)
                self.say(f"{c}: SOLD ({kind}) for ${proceeds:.2f}, P&L ${pnl:+.2f}. "
                         f"Today: ${self.guard.state.realized_pnl_usd:+.2f}")
            elif status == "gone":
                self.say(f"{c}: exit order was cancelled on the exchange, placing a new one")
                self._protect(c)
            else:
                gain = price / pos.entry_price - 1
                self.say(f"{c}: holding at {gain:+.2%}, exit order waiting on the exchange")
            return

        # 3. not holding: ask the mode, then the risk guard
        sig = self.mode.decide(Context(c, datetime.now(timezone.utc), closes))
        if sig.action is not Action.BUY:
            self.say(f"{c}: {sig.action.value.upper()}: {sig.reason}")
            return
        d = self.guard.check_buy(c)
        if not d.allowed:
            self.say(f"{c}: bounce says BUY ({sig.reason}) but the risk guard says no: {d.reason}")
            return
        self.say(f"{c}: BUY ${d.amount_usd:.2f}: {sig.reason}")
        order_id = self.orders.start_buy(c, d.amount_usd)
        self.guard.set_pending_buy(c, order_id)
        self._complete_buy(c, order_id, sig.reason)

    def run(self, interval_s: float, once: bool = False, sleep=time.sleep):
        while True:
            self.tick()
            if once:
                return
            sleep(interval_s)
