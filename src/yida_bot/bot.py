from datetime import datetime, timezone

from yida_bot.exchanges import PaperExchange
from yida_bot.modes import Action, Mode
from yida_bot.signals import Context


class Bot:
    def __init__(self, mode: Mode, exchange: PaperExchange, symbol: str, max_position_pct: float = 0.10):
        self.mode, self.ex, self.symbol = mode, exchange, symbol
        self.max_position_pct = max_position_pct
        self.history: list[float] = []
        self.entry_price: float | None = None

    def equity(self) -> float:
        return self.ex.cash() + self.ex.position(self.symbol) * self.ex.price(self.symbol)

    def step(self, now: datetime | None = None):
        price = self.ex.tick(self.symbol)
        self.history.append(price)
        ctx = Context(
            symbol=self.symbol,
            now=now or datetime.now(timezone.utc),
            prices=self.history,
            position=self.ex.position(self.symbol),
            entry_price=self.entry_price,
        )
        sig = self.mode.decide(ctx)
        if sig.action is Action.BUY:
            before = self.ex.position(self.symbol)
            spend = self.equity() * self.max_position_pct * sig.confidence
            self.ex.buy(self.symbol, spend)
            bought = self.ex.position(self.symbol) - before
            if bought > 0:
                old_cost = (self.entry_price or 0) * before
                self.entry_price = (old_cost + bought * price) / (before + bought)
        elif sig.action is Action.SELL:
            self.ex.sell(self.symbol, self.ex.position(self.symbol) * sig.confidence)
            if self.ex.position(self.symbol) <= 1e-12:
                self.entry_price = None
        return price, sig
