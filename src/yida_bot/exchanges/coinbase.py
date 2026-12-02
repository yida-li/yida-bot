"""Coinbase Advanced Trade adapter.

Read-only for now: prices and balances work, buying and selling are deliberately
disabled until the risk guard is in place.
"""
from __future__ import annotations

import os
from pathlib import Path

from .base import Exchange

PROJECT_ROOT = Path(__file__).resolve().parents[3]

GRANULARITY_SECONDS = {
    "FIVE_MINUTE": 300,
    "FIFTEEN_MINUTE": 900,
    "ONE_HOUR": 3600,
    "SIX_HOUR": 21600,
    "ONE_DAY": 86400,
}


class KeyFileError(RuntimeError):
    pass


def resolve_key_file(path: str | None = None) -> Path:
    """Find the CDP key file and refuse to use one stored inside the project."""
    raw = path or os.getenv("COINBASE_KEY_FILE")
    if not raw:
        raise KeyFileError(
            "COINBASE_KEY_FILE is not set. Add it to your .env file, e.g.\n"
            r"  COINBASE_KEY_FILE=C:\Users\you\Documents\secrets\cdp_api_key.json"
        )
    p = Path(raw.strip().strip('"')).expanduser()
    if not p.is_file():
        raise KeyFileError(f"Key file not found: {p}")
    try:
        p.resolve().relative_to(PROJECT_ROOT)
    except ValueError:
        return p  # outside the project: good
    raise KeyFileError(
        f"Your key file is inside the project folder ({p}).\n"
        "Move it somewhere outside yida-bot so it can never be committed to GitHub."
    )


class CoinbaseExchange(Exchange):
    """Spot trading against USDC on Coinbase Advanced Trade."""

    def __init__(self, key_file: str | None = None, quote: str = "USDC", client=None):
        self.quote = quote
        if client is None:
            from coinbase.rest import RESTClient  # imported lazily so tests don't need it

            client = RESTClient(key_file=str(resolve_key_file(key_file)))
        self.client = client

    # ---- read-only -------------------------------------------------------

    def product_id(self, symbol: str) -> str:
        """'BTC' or 'BTC-USD' -> 'BTC-USDC'."""
        return f"{symbol.split('-')[0].upper()}-{self.quote}"

    def price(self, symbol: str) -> float:
        return float(self.client.get_product(self.product_id(symbol))["price"])

    def candles(self, symbol: str, granularity: str = "ONE_HOUR", count: int = 168) -> list[dict]:
        """OHLCV candles, oldest first. granularity e.g. FIFTEEN_MINUTE, ONE_HOUR, ONE_DAY."""
        import time

        seconds = GRANULARITY_SECONDS[granularity]
        end = int(time.time())
        start = end - seconds * min(count, 350)
        resp = self.client.get_candles(self.product_id(symbol), str(start), str(end), granularity).to_dict()
        rows = [
            {k: float(c[k]) for k in ("start", "open", "high", "low", "close", "volume")}
            for c in resp.get("candles", [])
        ]
        return sorted(rows, key=lambda r: r["start"])

    def balances(self) -> dict[str, float]:
        """Available balance per currency, skipping empty ones."""
        out: dict[str, float] = {}
        cursor = None
        while True:
            resp = self.client.get_accounts(limit=250, cursor=cursor).to_dict()
            for acct in resp.get("accounts", []):
                value = float(acct["available_balance"]["value"])
                if value:
                    out[acct["currency"]] = out.get(acct["currency"], 0.0) + value
            if not resp.get("has_next"):
                return out
            cursor = resp.get("cursor")

    def fee_rates(self) -> tuple[float, float] | None:
        """(maker, taker) fee rates for this account, or None if unavailable."""
        try:
            tier = self.client.get_transaction_summary().to_dict()["fee_tier"]
            return float(tier["maker_fee_rate"]), float(tier["taker_fee_rate"])
        except Exception:
            return None

    def cash(self) -> float:
        return self.balances().get(self.quote, 0.0)

    def position(self, symbol: str) -> float:
        return self.balances().get(symbol.split("-")[0].upper(), 0.0)

    # ---- trading: disabled until the risk guard exists -------------------

    def buy(self, symbol, amount_usd):
        raise RuntimeError("Trading is disabled: the Coinbase adapter is read-only for now.")

    def sell(self, symbol, units):
        raise RuntimeError("Trading is disabled: the Coinbase adapter is read-only for now.")
