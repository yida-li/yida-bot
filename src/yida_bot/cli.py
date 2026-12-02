import argparse
import os

from yida_bot.bot import Bot
from yida_bot.exchanges import PaperExchange
from yida_bot.modes import MODES, get_mode


def main(argv=None):
    ap = argparse.ArgumentParser(prog="yida-bot")
    ap.add_argument("--mode", choices=sorted(MODES), default="swing")
    ap.add_argument("--symbol", default="BTC-USD")
    ap.add_argument("--steps", type=int, default=30)
    ap.add_argument("--cash", type=float, default=10_000)
    args = ap.parse_args(argv)

    if os.getenv("YIDA_LIVE") == "1":
        raise SystemExit("Live trading isn't implemented yet. Unset YIDA_LIVE to paper trade.")

    bot = Bot(get_mode(args.mode), PaperExchange(cash=args.cash), args.symbol)
    for _ in range(args.steps):
        price, sig = bot.step()
        print(f"{args.symbol} {price:10.2f}  {sig.action.value:4}  {sig.reason}")
    print(f"\nFinal equity: ${bot.equity():,.2f} (started ${args.cash:,.2f})")


if __name__ == "__main__":
    main()
