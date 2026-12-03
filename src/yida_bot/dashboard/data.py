"""Data helpers for the dashboard. Kept free of Streamlit so they can be tested."""
from __future__ import annotations

import json
import math
import random
import time
from datetime import datetime, timezone

from yida_bot.modes import MODES, get_mode
from yida_bot.risk import DATA_DIR
from yida_bot.signals import Context

TIMEFRAMES = {
    "1 day · 5-min candles": ("FIVE_MINUTE", 288),
    "2 days · 15-min candles": ("FIFTEEN_MINUTE", 192),
    "7 days · 1-hour candles": ("ONE_HOUR", 168),
    "60 days · 6-hour candles": ("SIX_HOUR", 240),
    "1 year · daily candles": ("ONE_DAY", 350),
}
STEP_SECONDS = {"FIVE_MINUTE": 300, "FIFTEEN_MINUTE": 900, "ONE_HOUR": 3600, "SIX_HOUR": 21600, "ONE_DAY": 86400}
DEMO_START = {"BTC": 60_000.0, "ETH": 3_000.0, "SOL": 150.0, "HYPE": 67.0, "PEPE": 0.00000344}


def demo_candles(symbol: str, granularity: str = "ONE_HOUR", count: int = 168, seed: int = 7) -> list[dict]:
    """A believable random walk, for demo mode and tests. Oldest first."""
    rng = random.Random(f"{symbol}-{granularity}-{seed}")
    step = STEP_SECONDS[granularity]
    vol = 0.004 * math.sqrt(step / 300) * (2.5 if symbol in ("PEPE", "HYPE") else 1)
    price = DEMO_START.get(symbol, 100.0)
    now = int(time.time()) // step * step
    rows = []
    for i in range(count):
        o = price
        c = o * math.exp(rng.gauss(0, vol))
        h = max(o, c) * (1 + abs(rng.gauss(0, vol / 2)))
        l = min(o, c) * (1 - abs(rng.gauss(0, vol / 2)))
        rows.append({"start": now - (count - i) * step, "open": o, "high": h, "low": l, "close": c,
                     "volume": abs(rng.gauss(1, 0.4)) * 1e6 / max(c, 1e-9) * 1e-3})
        price = c
    return rows


def sma(values: list[float], n: int) -> list[float | None]:
    out: list[float | None] = []
    total = 0.0
    for i, v in enumerate(values):
        total += v
        if i >= n:
            total -= values[i - n]
        out.append(total / n if i >= n - 1 else None)
    return out


def mode_signals(closes: list[float], now: datetime | None = None, position: float = 0.0,
                 symbol: str = "", entry_price: float | None = None) -> list[dict]:
    """What every mode would do right now on these prices. The random mode is seeded so it doesn't flicker."""
    ctx = Context(symbol=symbol, now=now or datetime.now(timezone.utc), prices=closes,
                  position=position, entry_price=entry_price)
    out = []
    for name in MODES:
        kwargs = {"seed": int(ctx.now.timestamp()) // 3600} if name == "random" else {}
        sig = get_mode(name, **kwargs).decide(ctx)
        out.append({"mode": name, "action": sig.action.value, "confidence": sig.confidence, "reason": sig.reason})
    return out


def price_decimals(price: float) -> int:
    """Enough decimals to show ~4 significant digits, so PEPE doesn't render as 0.00."""
    if price <= 0:
        return 2
    return max(2, 3 - math.floor(math.log10(price)))


def fmt_price(price: float) -> str:
    return f"{price:,.{price_decimals(price)}f}"


def load_trades(path=None) -> list[dict]:
    """Trades the live bot appends to data/trades.jsonl (one JSON object per line)."""
    path = path or DATA_DIR / "trades.jsonl"
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows
