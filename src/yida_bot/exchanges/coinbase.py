"""Coinbase Advanced Trade adapter.

Reading (prices, balances, candles) always works. Placing orders only works if
the adapter was created with allow_orders=True, which the CLI only does in live
mode (YIDA_LIVE=1 and --live).
"""
from __future__ import annotations

import os
import uuid
from decimal import ROUND_DOWN, ROUND_UP, Decimal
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


class OrdersDisabled(RuntimeError):
    pass


class OrderRejected(RuntimeError):
    pass


def floor_to(value: float | Decimal, increment: str) -> Decimal:
    """Round down to the exchange's allowed step, e.g. floor_to(1234.56, "1") -> 1234."""
    inc = Decimal(increment)
    return (Decimal(str(value)) / inc).to_integral_value(rounding=ROUND_DOWN) * inc


def ceil_to(value: float | Decimal, increment: str) -> Decimal:
    inc = Decimal(increment)
    return (Decimal(str(value)) / inc).to_integral_value(rounding=ROUND_UP) * inc


def round_to(value: float | Decimal, increment: str) -> Decimal:
    inc = Decimal(increment)
    return (Decimal(str(value)) / inc).to_integral_value() * inc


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

    def __init__(self, key_file: str | None = None, quote: str = "USDC", client=None,
                 allow_orders: bool = False):
        self.quote = quote
        self.allow_orders = allow_orders
        self._products: dict[str, dict] = {}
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

    def product(self, symbol: str) -> dict:
        """Trading rules for a pair: size and price steps, minimums. Cached."""
        pid = self.product_id(symbol)
        if pid not in self._products:
            p = self.client.get_product(pid)
            self._products[pid] = {k: p[k] for k in
                                   ("base_increment", "quote_increment", "base_min_size", "quote_min_size")}
        return self._products[pid]

    def best_ask(self, symbol: str) -> float:
        book = self.client.get_best_bid_ask(product_ids=[self.product_id(symbol)]).to_dict()
        return float(book["pricebooks"][0]["asks"][0]["price"])

    def order(self, order_id: str) -> dict:
        o = self.client.get_order(order_id).to_dict()["order"]
        return {
            "status": o.get("status", ""),
            "filled_size": float(o.get("filled_size") or 0),
            "filled_value": float(o.get("filled_value") or 0),
            "average_filled_price": float(o.get("average_filled_price") or 0),
            "total_fees": float(o.get("total_fees") or 0),
        }

    # ---- orders: only with allow_orders=True ------------------------------

    def _require_orders(self):
        if not self.allow_orders:
            raise OrdersDisabled("Orders are disabled. Live mode needs YIDA_LIVE=1 and --live.")

    @staticmethod
    def _order_id(resp) -> str:
        r = resp.to_dict() if hasattr(resp, "to_dict") else dict(resp)
        if not r.get("success"):
            err = r.get("error_response") or {}
            raise OrderRejected(err.get("message") or err.get("error") or str(r))
        return r["success_response"]["order_id"]

    def place_limit_buy(self, symbol: str, base_size: Decimal, price: Decimal) -> str:
        self._require_orders()
        resp = self.client.limit_order_gtc_buy(
            client_order_id=str(uuid.uuid4()), product_id=self.product_id(symbol),
            base_size=str(base_size), limit_price=str(price),
        )
        return self._order_id(resp)

    def place_bracket_sell(self, symbol: str, base_size: Decimal, take_profit: Decimal, stop: Decimal) -> str:
        """One order on Coinbase that sells at take_profit OR when the price falls to stop.
        It lives on Coinbase's servers, so it works even when the bot is off."""
        self._require_orders()
        resp = self.client.trigger_bracket_order_gtc_sell(
            client_order_id=str(uuid.uuid4()), product_id=self.product_id(symbol),
            base_size=str(base_size), limit_price=str(take_profit), stop_trigger_price=str(stop),
        )
        return self._order_id(resp)

    def cancel(self, order_id: str):
        self._require_orders()
        self.client.cancel_orders(order_ids=[order_id])

    # The simple Exchange interface isn't used for live trading (see trader.py).
    def buy(self, symbol, amount_usd):
        raise OrdersDisabled("Use the trader (yida-bot trade) for live orders.")

    def sell(self, symbol, units):
        raise OrdersDisabled("Use the trader (yida-bot trade) for live orders.")
