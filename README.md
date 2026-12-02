# yida-bot 🤖

A modular trading bot that places trades through APIs on betting apps, crypto exchanges (Coinbase, etc.) and stock brokers. It decides what to trade from public sentiment, market analysis and a set of selectable **modes**.

> ⚠️ **Paper trading is the default.** Live trading only runs if you set `YIDA_LIVE=1` and supply real API keys. Trading and betting carry real financial risk. Use at your own risk.

## Modes

| Mode | Idea |
|------|------|
| `risk` | Sizes positions by volatility and a configurable risk budget |
| `swing` | Multi-day trend-following on moving-average crossovers |
| `random` | Coin-flip baseline. Useful as a control to compare other modes against |
| `moon` | Trades on lunar phase (buy near new moon, sell near full moon) |
| `yinyang` | Mean reversion that balances long and short exposure |
| `astrology` | Signals from planetary events (for example, Mercury retrograde means stand aside) |

Each mode is a class in `src/yida_bot/modes/` that implements `Mode.decide(context) -> Signal`.

## Layout

```
src/yida_bot/
  modes/       # strategy modes (risk, swing, random, moon, yinyang, astrology)
  exchanges/   # API adapters (paper, coinbase, stocks, betting…)
  signals/     # sentiment and analysis inputs
  bot.py       # main loop: gather signals, ask the mode, place the order
  cli.py       # `yida-bot --mode moon --symbol BTC-USD`
config/        # example settings
tests/
```

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
yida-bot --mode random --symbol BTC-USD --steps 5
```

## Roadmap

- [ ] Coinbase Advanced Trade adapter
- [ ] Stock broker adapter (e.g. Alpaca)
- [ ] Betting / prediction-market adapter
- [ ] Sentiment sources (news, Reddit, X)
- [ ] Backtesting harness
- [ ] Real ephemeris for the astrology mode
