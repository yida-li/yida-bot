"""yida-bot dashboard. Launch with `yida-bot dashboard` (add `--demo` for fake prices).

Read-only: it shows prices, balances, what each mode thinks and the risk budget.
The only thing it can change is the kill switch.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone

import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv

from yida_bot.dashboard.data import (
    TIMEFRAMES,
    demo_candles,
    fmt_price,
    load_trades,
    mode_signals,
    price_decimals,
    sma,
)
from yida_bot.modes.moon import moon_phase
from yida_bot.risk import RiskConfig, RiskGuard

# ---- theme (dark, from the validated reference palette) ---------------------
SURFACE = "#191919"
GRID = "#2e2e2e"
TEXT = "#efefef"
TEXT_2 = "#9c9c9c"
SERIES = ["#338ced", "#e76624", "#00a888"]  # price, fast SMA, slow SMA (fixed order)
UP, DOWN = "#0aac23", "#dc3c3d"              # status good / critical
ACTION_BADGE = {"buy": "🟢 BUY", "sell": "🔴 SELL", "hold": "⚪ HOLD"}

DEMO = "--demo" in sys.argv
load_dotenv()

st.set_page_config(page_title="Yida's Chart · yida-bot", page_icon="📈", layout="wide")
st.markdown(
    """
    <style>
      .block-container {padding-top: 1.6rem; max-width: 1400px;}
      [data-testid="stMetricValue"] {font-variant-numeric: tabular-nums; font-size: 1.6rem;}
      [data-testid="stMetricLabel"] p {color: #9c9c9c;}
      .pill {display:inline-block; padding:2px 10px; border-radius:999px; font-size:0.8rem;
             border:1px solid #3a3a3a; color:#efefef; margin-right:6px;}
      .brand {display:flex; align-items:baseline; gap:12px; margin-bottom:0.2rem;}
      .brand .name {font-size:2.6rem; font-weight:800; letter-spacing:-0.02em;
             background:linear-gradient(90deg,#338ced,#9887ef 55%,#e24d8b);
             -webkit-background-clip:text; background-clip:text; color:transparent;}
      .brand .by {color:#9c9c9c; font-size:0.95rem;}
      .pill.off {border-color:#0aac23;} .pill.demo {border-color:#e76624;} .pill.stop {border-color:#dc3c3d;}
    </style>
    """,
    unsafe_allow_html=True,
)


# ---- data sources ------------------------------------------------------------
@st.cache_resource
def exchange():
    from yida_bot.exchanges.coinbase import CoinbaseExchange

    return CoinbaseExchange()


@st.cache_data(ttl=30, show_spinner=False)
def get_candles(symbol: str, granularity: str, count: int, demo: bool):
    if demo:
        return demo_candles(symbol, granularity, count)
    return exchange().candles(symbol, granularity, count)


@st.cache_data(ttl=30, show_spinner=False)
def get_balances(demo: bool) -> dict[str, float]:
    if demo:
        return {"USDC": 1401.15, "PEPE": 0.0}
    return exchange().balances()


# ---- sidebar -----------------------------------------------------------------
cfg = RiskConfig.load()
guard = RiskGuard(cfg)

with st.sidebar:
    st.markdown("## 🤖 yida-bot")
    st.caption("Yida's trading assistant")
    coin = st.selectbox(
        "Coin", list(cfg.dashboard_coins),
        format_func=lambda c: c if c in cfg.allowed_coins else f"{c} (watch only)",
    )
    timeframe = st.selectbox("Time range", list(TIMEFRAMES), index=2)
    show_sma = st.toggle("Show moving averages (swing mode)", value=True)
    auto = st.toggle("Auto-refresh every 60 s", value=True)

    st.divider()
    st.markdown("### Kill switch")
    if guard.halted:
        st.error("🛑 ON: no new buys")
        if st.button("Resume trading", width="stretch"):
            guard.resume()
            st.rerun()
    else:
        st.success("✅ Off: trades allowed within limits")
        if st.button("🛑 Stop all new trades", type="primary", width="stretch"):
            guard.halt("stopped from dashboard")
            st.rerun()
    st.caption("Selling is always allowed, even with the kill switch on.")

granularity, count = TIMEFRAMES[timeframe]


# ---- the page (re-runs itself on a timer when auto-refresh is on) -----------
@st.fragment(run_every=60 if auto else None)
def page():
    # Re-read the bot's saved state on every refresh, so trades the bot makes show up live.
    guard = RiskGuard(cfg)
    try:
        candles = get_candles(coin, granularity, count, DEMO)
        balances = get_balances(DEMO)
        error = None
    except Exception as e:  # no key, IP not whitelisted, offline…
        candles, balances, error = [], {}, e

    pills = ['<span class="pill demo">DEMO DATA: fake prices</span>' if DEMO
             else '<span class="pill">LIVE PRICES · Coinbase</span>']
    if os.getenv("YIDA_LIVE") == "1":
        pills.append('<span class="pill stop">LIVE TRADING ENABLED</span>')
    else:
        pills.append('<span class="pill off">TRADING: OFF</span>')
    if guard.halted:
        pills.append('<span class="pill stop">KILL SWITCH ON</span>')
    if coin not in cfg.allowed_coins:
        pills.append('<span class="pill">WATCH ONLY: the bot doesn\'t trade this coin</span>')
    st.markdown('<div class="brand"><span style="font-size:2.2rem">📈</span><span class="name">Yida\'s Chart</span>'
                '<span class="by">powered by yida-bot 🤖</span></div>', unsafe_allow_html=True)
    st.markdown(f"### {coin}-USDC &nbsp; {' '.join(pills)}", unsafe_allow_html=True)
    st.caption(f"Updated {datetime.now().strftime('%H:%M:%S')}")

    if error:
        st.error(
            f"Couldn't reach Coinbase: {error}\n\n"
            "Run `yida-bot check` in the terminal to diagnose, or start the dashboard with "
            "`yida-bot dashboard --demo` to see it with fake prices."
        )
        return
    if not candles:
        st.warning("Coinbase returned no candles for this coin and time range.")
        return

    closes = [c["close"] for c in candles]
    times = [datetime.fromtimestamp(c["start"], tz=timezone.utc).astimezone() for c in candles]
    last, first = closes[-1], closes[0]
    held = balances.get(coin, 0.0)
    dec = price_decimals(last)

    # ---- headline numbers ----
    m1, m2, m3, m4 = st.columns(4)
    m1.metric(f"{coin} price", fmt_price(last), f"{(last - first) / first:+.2%} over range")
    m2.metric("USDC available", f"${balances.get('USDC', 0):,.2f}")
    pnl = guard.state.realized_pnl_usd
    m3.metric(f"{coin} held", f"{held:,.0f}" if held >= 1 else "none")
    m3.caption(f"worth ≈ ${held * last:,.2f}")
    m4.metric("Today's realised P&L", f"{'−' if pnl < 0 else '+'}${abs(pnl):.2f}")
    m4.caption(f"daily loss limit ${cfg.daily_loss_limit_usd:.2f}")

    # ---- price chart ----
    fig = go.Figure()
    fig.add_trace(go.Candlestick(
        x=times, open=[c["open"] for c in candles], high=[c["high"] for c in candles],
        low=[c["low"] for c in candles], close=closes, name="Price",
        increasing=dict(line=dict(color=UP, width=1), fillcolor=UP),
        decreasing=dict(line=dict(color=DOWN, width=1), fillcolor=DOWN),
    ))
    if show_sma:
        for n, color, label in ((5, SERIES[1], "Fast average (5)"), (20, SERIES[2], "Slow average (20)")):
            fig.add_trace(go.Scatter(x=times, y=sma(closes, n), name=label, mode="lines",
                                     line=dict(color=color, width=2)))
    pos = guard.state.positions.get(coin)
    if pos:
        stop = pos.entry_price * (1 - cfg.stop_pct(coin))
        fig.add_hline(y=pos.entry_price, line=dict(color=TEXT_2, width=1, dash="dot"),
                      annotation_text=f"entry {fmt_price(pos.entry_price)}", annotation_font_color=TEXT_2)
        fig.add_hline(y=stop, line=dict(color=DOWN, width=1, dash="dash"),
                      annotation_text=f"stop-loss {fmt_price(stop)}", annotation_font_color=TEXT)
        try:
            from yida_bot.modes.bounce import BounceMode
            target = pos.entry_price * (1 + BounceMode().params(coin).take_profit_pct)
            fig.add_hline(y=target, line=dict(color=UP, width=1, dash="dash"),
                          annotation_text=f"take profit {fmt_price(target)}", annotation_font_color=TEXT)
        except Exception:
            pass
    fig.update_layout(
        height=460, margin=dict(l=8, r=8, t=8, b=8), paper_bgcolor=SURFACE, plot_bgcolor=SURFACE,
        font=dict(color=TEXT), hovermode="x unified", xaxis_rangeslider_visible=False,
        legend=dict(orientation="h", y=1.04, x=0, bgcolor="rgba(0,0,0,0)"),
        yaxis=dict(gridcolor=GRID, tickformat=f",.{dec}f", side="right"),
        xaxis=dict(gridcolor=GRID, showspikes=True, spikecolor=TEXT_2, spikethickness=1, spikedash="dot"),
    )
    st.plotly_chart(fig, width="stretch", config={"displaylogo": False})

    # ---- volume (its own chart, never a second y-axis) ----
    vol = go.Figure(go.Bar(
        x=times, y=[c["volume"] for c in candles], name="Volume",
        marker=dict(color=[UP if c["close"] >= c["open"] else DOWN for c in candles], line_width=0),
        hovertemplate="%{y:,.0f} " + coin + "<extra></extra>",
    ))
    vol.update_layout(height=130, margin=dict(l=8, r=8, t=4, b=8), paper_bgcolor=SURFACE,
                      plot_bgcolor=SURFACE, font=dict(color=TEXT_2), showlegend=False, bargap=0.15,
                      yaxis=dict(gridcolor=GRID, side="right", tickformat="~s", title=None),
                      xaxis=dict(showticklabels=False))
    st.caption("Volume")
    st.plotly_chart(vol, width="stretch", config={"displaylogo": False})

    # ---- modes + risk ----
    left, right = st.columns([3, 2], gap="large")
    with left:
        st.subheader("What each mode says right now")
        sigs = mode_signals(closes, position=held, symbol=coin,
                            entry_price=pos.entry_price if pos else None)
        st.dataframe(
            [{"Mode": s["mode"], "Signal": ACTION_BADGE[s["action"]], "Confidence": s["confidence"],
              "Why": s["reason"]} for s in sigs],
            hide_index=True, width="stretch",
            column_config={"Confidence": st.column_config.ProgressColumn(min_value=0, max_value=1, format="%.2f")},
        )
        st.caption("Advice only. Nothing is traded from this page.")

    with right:
        st.subheader("Today's risk budget")
        if coin not in cfg.allowed_coins:
            st.info(f"👀 {coin} is on the watch list only. The bot trades: {', '.join(cfg.allowed_coins)}. "
                    f"To trade {coin}, add it to allowed_coins in config/risk.toml.")
        size = cfg.trade_size(coin)
        used = guard.today_loss_usd + guard.open_worst_case_usd
        limit = cfg.daily_loss_limit_usd
        st.progress(min(used / limit, 1.0), text=f"${used:.2f} of ${limit:.2f} worst-case loss used")
        d = guard.check_buy(coin)
        if coin in cfg.allowed_coins:
            (st.success if d.allowed else st.warning)(
                f"{'✅ A new' if d.allowed else '⛔ No new'} ${size:.2f} {coin} trade "
                f"{'is allowed' if d.allowed else 'allowed'}: {d.reason}"
            )
        c1, c2, c3 = st.columns(3)
        c1.metric("Trade size", f"${size:.2f}")
        c2.metric("Stop-loss", f"{cfg.stop_pct(coin):.0%}")
        c3.metric("Worst case", f"${cfg.worst_case_loss(size, coin):.2f}")

        phase = moon_phase(datetime.now(timezone.utc))
        moons = "🌑🌒🌓🌔🌕🌖🌗🌘"
        st.metric("Moon phase", f"{moons[int(phase * 8 + 0.5) % 8]} {phase:.2f}")
        st.caption("new moon = 0 · full moon = 0.5")

    # ---- trades ----
    st.subheader("Trade history")
    trades = load_trades()
    if trades:
        st.dataframe(trades[::-1], hide_index=True, width="stretch")
    else:
        st.info("No trades yet. They'll appear here once live trading starts.")


page()
