from dataclasses import dataclass
from enum import Enum

from yida_bot.signals import Context


class Action(str, Enum):
    BUY = "buy"
    SELL = "sell"
    HOLD = "hold"


@dataclass
class Signal:
    action: Action
    confidence: float = 0.5   # 0..1, used for position sizing
    reason: str = ""


class Mode:
    name = "base"

    def decide(self, ctx: Context) -> Signal:
        raise NotImplementedError
