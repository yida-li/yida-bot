# yida-bot 🤖

[![tests](https://github.com/yida-li/yida-bot/actions/workflows/tests.yml/badge.svg)](https://github.com/yida-li/yida-bot/actions/workflows/tests.yml)
![python](https://img.shields.io/badge/python-3.11%2B-blue)
![license](https://img.shields.io/badge/license-MIT-green)

A modular trading bot that turns public signals from **YouTube, X and Reddit** into trades across **crypto, stocks and prediction markets**. Strategy is pluggable through **modes**, from serious (risk-managed momentum) to playful (moon cycles, astrology).

![Yida's Chart, the yida-bot dashboard, on live PEPE-USDC prices](docs/assets/dashboard.png)

**Project page:** [yida-li.github.io/yida-bot](https://yida-li.github.io/yida-bot/)

> ⚠️ **Not financial advice.** This is a personal project. Trading and betting carry real financial risk, and you can lose money. Use at your own risk.

## Architecture

```
 Sources          Signals            Modes             Risk guard          Venues
┌──────────┐    ┌─────────────┐    ┌─────────────┐    ┌──────────────┐    ┌───────────────────┐
│ YouTube  │    │ sentiment   │    │ risk, swing │    │ daily loss   │    │ Coinbase (crypto) │
│ X        │ ─▶ │ events      │ ─▶ │ moon, astro │ ─▶ │ position cap │ ─▶ │ Alpaca (stocks)   │
│ Reddit   │    │ hype/volume │    │ yinyang,    │    │ kill switch  │    │ Kalshi (events)   │
│ News     │    │             │    │ random      │    │              │    │ Paper (testing)   │
└──────────┘    └─────────────┘    └─────────────┘    └──────────────┘    └───────────────────┘
```

- **Sources** collect posts, comments and transcripts.
- **Signals** turn raw text into scores tied to an asset or event (for example, "Reddit is 70% bullish on SOL").
- **Modes** decide buy, sell or hold from prices and signals.
- **Risk guard** checks every order against hard limits, whatever the mode says.
- **Venues** are API adapters behind one shared `Exchange` interface.

## Modes

| Mode | Idea |
|------|------|
| `bounce` | **Yida's bear-market strategy.** Waits for a dip below the recent high, buys a little when the price starts bouncing, sells quickly at a profit target. Per-coin settings in `config/strategy.toml` |
| `risk` | Momentum, with position size cut as volatility rises, and no trading when it's extreme |
| `swing` | Fast/slow moving-average crossover, nudged by sentiment |
| `random` | Coin flip. The baseline every other mode has to beat |
| `moon` | Computes the real lunar phase: buys near the new moon, sells near the full moon |
| `yinyang` | Mean reversion: when price strays too far from balance, lean the other way |
| `astrology` | Stays out during Mercury retrograde, leans in under fire signs |

### Adding a mode

```python
from yida_bot.modes.base import Action, Mode, Signal

class MyMode(Mode):
    name = "mine"

    def decide(self, ctx):
        if ctx.sentiment > 0.5:
            return Signal(Action.BUY, confidence=0.7, reason="crowd is bullish")
        return Signal(Action.HOLD)
```

Register it in `src/yida_bot/modes/__init__.py` and it's available as `--mode mine`.

## Quick start

```bash
git clone https://github.com/yida-li/yida-bot && cd yida-bot
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env        # add your API keys here; .env is never committed
pytest                      # run the test suite
yida-bot --mode moon --symbol BTC-USD --steps 30
```

## Trading

```bash
yida-bot trade              # DRY-RUN: live prices, simulated orders, nothing sent to Coinbase
yida-bot trade --once       # run one check and exit
yida-bot trade --live       # real orders: also needs YIDA_LIVE=1 in .env, and asks you to type "yes"
```

Every 5 minutes the bot checks each allowed coin. When the `bounce` mode sees a dip and a bounce, and the risk guard allows it, it buys and **immediately places a bracket order on Coinbase**: one sell order with a take-profit and a stop-loss. That order lives on Coinbase's servers, so **exits keep working if the bot is closed, crashes or your PC is off.** On restart the bot picks up where it left off: it records fills that happened while it was away, finishes any buy that was in flight, and re-protects any position missing its exit order.

## Dashboard

```bash
yida-bot dashboard          # live prices and balances from Coinbase (read-only)
yida-bot dashboard --demo   # fake prices, no API key needed
```

Opens in your browser: candlestick chart with moving averages, volume, your balances, what every mode would do right now, today's risk budget, the moon phase, trade history, and a kill-switch button.

## Project layout

```
src/yida_bot/
  modes/       # strategy modes
  exchanges/   # venue adapters (paper now; Coinbase, Alpaca, Kalshi next)
  signals/     # data passed to modes; sentiment sources go here
  bot.py       # main loop: gather signals → ask the mode → place the order
  dashboard/   # Streamlit web dashboard
  risk.py      # risk guard: hard limits every order must pass
  cli.py       # command-line entry point
tests/         # pytest suite, run on every push by GitHub Actions
```

## Roadmap

- [x] Pluggable mode system with 7 modes
- [x] Paper exchange and CLI
- [x] CI with GitHub Actions
- [x] Read-only Coinbase connection (`yida-bot check`)
- [x] Risk guard with per-coin rules, `status`, `stop`, `resume`
- [x] Web dashboard with charts
- [x] Bear-market `bounce` strategy with per-coin settings
- [x] Trading loop with dry-run, exchange-side take-profit/stop-loss and crash recovery
- [ ] Telegram alerts
- [ ] Reddit and YouTube sentiment sources
- [ ] Backtesting harness
- [ ] Alpaca (stocks) and Kalshi (prediction markets) adapters
- [ ] Real ephemeris for the astrology mode

## Security

API keys live only in a local `.env` file, which is git-ignored. Exchange keys should have **trade permission only, with withdrawals disabled**. Trade logs and balances are written to `data/`, which is also git-ignored.

## License

[MIT](LICENSE)
