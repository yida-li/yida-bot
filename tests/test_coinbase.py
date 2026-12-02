import json

import pytest

from yida_bot.exchanges.coinbase import CoinbaseExchange, KeyFileError, PROJECT_ROOT, resolve_key_file


class Resp(dict):
    def to_dict(self):
        return dict(self)


class FakeClient:
    def __init__(self):
        self.pages = [
            Resp(accounts=[
                {"currency": "USDC", "available_balance": {"value": "1400.50"}},
                {"currency": "ETH", "available_balance": {"value": "0"}},
            ], has_next=True, cursor="c1"),
            Resp(accounts=[{"currency": "BTC", "available_balance": {"value": "0.001"}}], has_next=False),
        ]
        self.product_calls = []

    def get_accounts(self, limit=None, cursor=None):
        return self.pages[0 if cursor is None else 1]

    def get_product(self, pid):
        self.product_calls.append(pid)
        return {"price": "95000.12"}

    def get_transaction_summary(self):
        return Resp(fee_tier={"maker_fee_rate": "0.004", "taker_fee_rate": "0.006"})


def test_balances_paginate_and_skip_zero():
    cb = CoinbaseExchange(client=FakeClient())
    assert cb.balances() == {"USDC": 1400.50, "BTC": 0.001}
    assert cb.cash() == 1400.50
    assert cb.position("BTC-USD") == 0.001


def test_price_uses_usdc_pair():
    fake = FakeClient()
    assert CoinbaseExchange(client=fake).price("btc-usd") == 95000.12
    assert fake.product_calls == ["BTC-USDC"]


def test_fee_rates():
    assert CoinbaseExchange(client=FakeClient()).fee_rates() == (0.004, 0.006)


def test_trading_is_disabled():
    cb = CoinbaseExchange(client=FakeClient())
    with pytest.raises(RuntimeError):
        cb.buy("BTC", 10)
    with pytest.raises(RuntimeError):
        cb.sell("BTC", 0.001)


def test_key_file_outside_project_is_accepted(tmp_path):
    f = tmp_path / "key.json"
    f.write_text(json.dumps({"name": "x", "privateKey": "y"}))
    assert resolve_key_file(str(f)) == f


def test_key_file_inside_project_is_refused():
    f = PROJECT_ROOT / "cdp_api_key_test.json"
    f.write_text("{}")
    try:
        with pytest.raises(KeyFileError, match="inside the project"):
            resolve_key_file(str(f))
    finally:
        f.unlink()


def test_missing_key_file_setting(monkeypatch):
    monkeypatch.delenv("COINBASE_KEY_FILE", raising=False)
    with pytest.raises(KeyFileError, match="not set"):
        resolve_key_file()
