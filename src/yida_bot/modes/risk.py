import statistics

from .base import Action, Mode, Signal


class RiskMode(Mode):
    """Momentum with confidence scaled down when volatility is high."""
    name = "risk"

    def __init__(self, lookback: int = 20, max_vol: float = 0.05):
        self.lookback, self.max_vol = lookback, max_vol

    def decide(self, ctx):
        p = ctx.prices[-self.lookback:]
        if len(p) < 3:
            return Signal(Action.HOLD, 0, "not enough history")
        rets = [(b - a) / a for a, b in zip(p, p[1:])]
        vol = statistics.pstdev(rets)
        if vol > self.max_vol:
            return Signal(Action.HOLD, 0, f"too volatile ({vol:.2%})")
        momentum = (p[-1] - p[0]) / p[0]
        conf = max(0.0, 1 - vol / self.max_vol)
        if momentum > 0:
            return Signal(Action.BUY, conf, f"momentum {momentum:+.2%}, vol {vol:.2%}")
        return Signal(Action.SELL, conf, f"momentum {momentum:+.2%}, vol {vol:.2%}")
