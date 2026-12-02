from .base import Action, Mode, Signal


def sma(xs, n):
    return sum(xs[-n:]) / n


class SwingMode(Mode):
    """Fast/slow moving-average crossover, nudged by sentiment."""
    name = "swing"

    def __init__(self, fast: int = 5, slow: int = 20):
        self.fast, self.slow = fast, slow

    def decide(self, ctx):
        if len(ctx.prices) < self.slow:
            return Signal(Action.HOLD, 0, "not enough history")
        gap = (sma(ctx.prices, self.fast) - sma(ctx.prices, self.slow)) / sma(ctx.prices, self.slow)
        score = gap * 50 + ctx.sentiment * 0.3
        if score > 0.1:
            return Signal(Action.BUY, min(score, 1), f"uptrend {gap:+.2%}")
        if score < -0.1:
            return Signal(Action.SELL, min(-score, 1), f"downtrend {gap:+.2%}")
        return Signal(Action.HOLD, 0, "no clear trend")
