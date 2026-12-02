import argparse
import os
import sys

from dotenv import load_dotenv

from yida_bot.bot import Bot
from yida_bot.exchanges import PaperExchange
from yida_bot.modes import MODES, get_mode


def check(argv):
    """Read-only Coinbase connection test: balances, a live price and fees. Never trades."""
    from yida_bot.exchanges.coinbase import CoinbaseExchange, KeyFileError

    ap = argparse.ArgumentParser(prog="yida-bot check")
    ap.add_argument("--symbol", default="BTC")
    args = ap.parse_args(argv)

    try:
        cb = CoinbaseExchange()
    except KeyFileError as e:
        raise SystemExit(f"❌ {e}")

    print("Connecting to Coinbase (read-only)…\n")
    try:
        balances = cb.balances()
    except Exception as e:
        raise SystemExit(
            f"❌ Coinbase refused the request: {e}\n"
            "Check: key not deleted, View permission on, and your current IP is in the key's whitelist."
        )

    print("Balances:")
    for cur, amt in sorted(balances.items()):
        print(f"  {cur:6} {amt:,.8f}".rstrip("0").rstrip("."))
    if not balances:
        print("  (none: is the key attached to the portfolio that holds your USDC?)")

    pid = cb.product_id(args.symbol)
    try:
        print(f"\n{pid} price: {cb.price(args.symbol):,.2f}")
    except Exception as e:
        print(f"\n⚠️  Couldn't fetch {pid}: {e}")

    fees = cb.fee_rates()
    if fees:
        print(f"Fees: maker {fees[0]:.2%}, taker {fees[1]:.2%}")

    print("\n✅ Key works. Nothing was traded.")


def run(argv):
    ap = argparse.ArgumentParser(prog="yida-bot")
    ap.add_argument("--mode", choices=sorted(MODES), default="swing")
    ap.add_argument("--symbol", default="BTC-USD")
    ap.add_argument("--steps", type=int, default=30)
    ap.add_argument("--cash", type=float, default=10_000)
    args = ap.parse_args(argv)

    if os.getenv("YIDA_LIVE") == "1":
        raise SystemExit("Live trading isn't implemented yet. Set YIDA_LIVE=0 to simulate.")

    bot = Bot(get_mode(args.mode), PaperExchange(cash=args.cash), args.symbol)
    for _ in range(args.steps):
        price, sig = bot.step()
        print(f"{args.symbol} {price:10.2f}  {sig.action.value:4}  {sig.reason}")
    print(f"\nFinal equity: ${bot.equity():,.2f} (started ${args.cash:,.2f})")


def main(argv=None):
    load_dotenv()
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "check":
        return check(argv[1:])
    return run(argv)


if __name__ == "__main__":
    main()
