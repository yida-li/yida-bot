"""bounce: Yida's bear-market strategy.

The idea: in a bear market prices drift down, but not in a straight line.
They fall, bounce, and fall again. This mode waits for a real dip below the
recent high, buys a little once the price starts climbing back, and sells
into the bounce as soon as the profit target is reached.

Selling quickly is the point: in a downtrend, bounces are short. A bounce that
fails is handled by the risk guard's stop-loss, not by this mode.

Settings live in config/strategy.toml, per coin.
"""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, replace
from pathlib import Path

from .base import Action, Mode, Signal

CONFIG_FILE = Path(__file__).resolve().parents[3] / "config" / "strategy.toml"


@dataclass(frozen=True)
class BounceParams:
    high_lookback: int = 72
    low_lookback: int = 6
    dip_pct: float = 0.05
    bounce_pct: float = 0.01
    take_profit_pct: float = 0.03


def load_params(path: Path = CONFIG_FILE) -> tuple[BounceParams, dict[str, BounceParams]]:
    if not path.is_file():
        return BounceParams(), {}
    raw = tomllib.loads(path.read_text()).get("bounce", {})
    per_coin_raw = {k.upper(): v for k, v in raw.items() if isinstance(v, dict)}
    base = BounceParams(**{k: v for k, v in raw.items() if not isinstance(v, dict)})
    return base, {c: replace(base, **v) for c, v in per_coin_raw.items()}


class BounceMode(Mode):
    name = "bounce"

    def __init__(self, base: BounceParams | None = None, per_coin: dict[str, BounceParams] | None = None):
        if base is None and per_coin is None:
            base, per_coin = load_params()
        self.base = base or BounceParams()
        self.per_coin = per_coin or {}

    def params(self, symbol: str) -> BounceParams:
        return self.per_coin.get(symbol.split("-")[0].upper(), self.base)

    def decide(self, ctx):
        p = self.params(ctx.symbol)
        prices = ctx.prices
        if len(prices) < max(p.high_lookback, p.low_lookback, 2):
            return Signal(Action.HOLD, 0, f"need {p.high_lookback} candles of history, have {len(prices)}")
        price = prices[-1]

        # Holding: sell into the bounce once the target is reached.
        if ctx.position > 0:
            if not ctx.entry_price:
                return Signal(Action.HOLD, 0, "holding, entry price unknown")
            gain = price / ctx.entry_price - 1
            if gain >= p.take_profit_pct:
                return Signal(Action.SELL, 1.0, f"take profit: up {gain:+.1%} (target {p.take_profit_pct:.1%})")
            return Signal(Action.HOLD, 0, f"holding at {gain:+.1%}, target {p.take_profit_pct:+.1%}")

        # Not holding: wait for a dip, then for the bounce to start.
        high = max(prices[-p.high_lookback:])
        low = min(prices[-p.low_lookback:])
        drop = price / high - 1          # negative: how far below the recent high
        up = price / low - 1             # positive: how far off the recent low

        if drop > -p.dip_pct:
            return Signal(Action.HOLD, 0, f"{drop:.1%} from recent high, waiting for a {p.dip_pct:.0%} dip")
        if up < p.bounce_pct or price <= prices[-2]:
            return Signal(Action.HOLD, 0, f"dipped {drop:.1%}, waiting for a bounce (up {up:.1%} from low)")
        confidence = min(1.0, 0.5 + (-drop - p.dip_pct) / p.dip_pct * 0.5)
        return Signal(Action.BUY, confidence, f"bounce: {drop:.1%} below recent high, up {up:.1%} from low")
