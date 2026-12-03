from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Context:
    """Everything a mode may look at when making a decision."""
    symbol: str
    now: datetime
    prices: list[float]                 # oldest -> newest
    sentiment: float = 0.0              # -1 (bearish) .. +1 (bullish)
    position: float = 0.0               # units currently held
    entry_price: float | None = None    # average buy price of the current position, if any
    extra: dict = field(default_factory=dict)
