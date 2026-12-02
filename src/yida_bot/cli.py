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
        shown = f"{amt:,.8f}".rstrip("0").rstrip(".")
        print(f"  {cur:6} {shown if shown != '0' else '< 0.00000001 (dust)'}")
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


def status(argv):
    from yida_bot.risk import RiskGuard

    g = RiskGuard()
    c = g.cfg
    print(f"Day: {g.state.day}")
    print(f"Kill switch: {'ON, no new buys' if g.halted else 'off'}")
    print(f"Realised P&L today: ${g.state.realized_pnl_usd:+.2f}")
    print(f"Worst case if open positions hit their stops: -${g.open_worst_case_usd:.2f}")
    print(f"Daily loss limit: ${c.daily_loss_limit_usd:.2f}")
    print(f"Invested: ${g.invested_usd:.2f} of ${c.max_total_usd:.2f} max")
    if g.state.positions:
        print("Open positions:")
        for name, p in g.state.positions.items():
            stop = p.entry_price * (1 - c.stop_pct(name))
            print(f"  {name}: {p.units:.8f} @ {p.entry_price:,.2f} (cost ${p.cost_usd:.2f}, stop {stop:,.2f})")
    print("Rules per coin:")
    for name in c.allowed_coins:
        size, stop_pct = c.trade_size(name), c.stop_pct(name)
        d = g.check_buy(name)
        print(
            f"  {name:5} ${size:>5.2f} trades, {stop_pct:.0%} stop, worst case ${c.worst_case_loss(size, name):.2f}"
            f"  →  {'can buy now' if d.allowed else 'blocked: ' + d.reason}"
        )


def stop(argv):
    from yida_bot.risk import RiskGuard

    RiskGuard().halt(" ".join(argv) or "manual stop")
    print("🛑 Kill switch ON. The bot won't open new trades until you run `yida-bot resume`.")


def resume(argv):
    from yida_bot.risk import RiskGuard

    RiskGuard().resume()
    print("▶️  Kill switch off. New trades allowed again (within the risk limits).")


def dashboard(argv):
    """Open the web dashboard in your browser. `--demo` uses fake prices."""
    import subprocess
    from pathlib import Path

    app = Path(__file__).parent / "dashboard" / "app.py"
    cmd = [
        sys.executable, "-m", "streamlit", "run", str(app),
        "--theme.base", "dark",
        "--theme.backgroundColor", "#111111",
        "--theme.secondaryBackgroundColor", "#191919",
        "--theme.primaryColor", "#338ced",
        "--browser.gatherUsageStats", "false",
        "--client.toolbarMode", "minimal",
        "--", *argv,
    ]
    print("Opening the dashboard in your browser. Press Ctrl+C here to close it.")
    try:
        subprocess.run(cmd)
    except KeyboardInterrupt:
        pass


COMMANDS = {"dashboard": dashboard, "check": check, "status": status, "stop": stop, "resume": resume}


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
    if argv and argv[0] in COMMANDS:
        return COMMANDS[argv[0]](argv[1:])
    return run(argv)


if __name__ == "__main__":
    main()
