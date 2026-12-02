import random

from .base import Exchange


class PaperExchange(Exchange):
    """Fake exchange with a random-walk price. No real money involved."""

    def __init__(self, cash: float = 10_000, start_price: float = 100.0, seed: int | None = None):
        self._cash = cash
        self._positions: dict[str, float] = {}
        self._prices: dict[str, float] = {}
        self._start = start_price
        self.rng = random.Random(seed)

    def tick(self, symbol: str) -> float:
        p = self._prices.get(symbol, self._start)
        p *= 1 + self.rng.gauss(0, 0.01)
        self._prices[symbol] = p
        return p

    def price(self, symbol):
        return self._prices.get(symbol, self._start)

    def position(self, symbol):
        return self._positions.get(symbol, 0.0)

    def cash(self):
        return self._cash

    def buy(self, symbol, amount_usd):
        amount_usd = min(amount_usd, self._cash)
        self._cash -= amount_usd
        self._positions[symbol] = self.position(symbol) + amount_usd / self.price(symbol)

    def sell(self, symbol, units):
        units = min(units, self.position(symbol))
        self._cash += units * self.price(symbol)
        self._positions[symbol] = self.position(symbol) - units
