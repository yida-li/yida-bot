from .base import Action, Mode, Signal


class YinYangMode(Mode):
    """Mean reversion: when price strays too far from balance, lean the other way."""
    name = "yinyang"

    def __init__(self, lookback: int = 20, band: float = 0.03):
        self.lookback, self.band = lookback, band

    def decide(self, ctx):
        p = ctx.prices[-self.lookback:]
        if len(p) < 2:
            return Signal(Action.HOLD, 0, "not enough history")
        mean = sum(p) / len(p)
        dev = (p[-1] - mean) / mean
        if dev > self.band:
            return Signal(Action.SELL, min(dev / self.band / 3, 1), f"too much yang ({dev:+.2%})")
        if dev < -self.band:
            return Signal(Action.BUY, min(-dev / self.band / 3, 1), f"too much yin ({dev:+.2%})")
        return Signal(Action.HOLD, 0, "in balance")
