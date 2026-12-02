class Exchange:
    """Common interface every venue adapter (Coinbase, stocks, betting…) implements."""

    def price(self, symbol: str) -> float:
        raise NotImplementedError

    def position(self, symbol: str) -> float:
        raise NotImplementedError

    def cash(self) -> float:
        raise NotImplementedError

    def buy(self, symbol: str, amount_usd: float) -> None:
        raise NotImplementedError

    def sell(self, symbol: str, units: float) -> None:
        raise NotImplementedError
