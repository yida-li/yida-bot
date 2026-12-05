"""Risk guard: hard limits every live order must pass.

The guard keeps its state in data/risk_state.json, so restarting the bot never
resets today's losses or forgets open positions.

The daily limit is enforced on the worst case, not just realised losses:
a new buy is only allowed if

    today's realised loss
  + loss if every open position hits its stop (fees included)
  + loss if the new trade hits its stop (fees included)
  <= daily_loss_limit_usd

Caveat: a stop-loss sells at the next price the bot sees. In a sudden crash
the price can gap past the stop, so the real loss can be somewhat larger.
"""
from __future__ import annotations

import json
import tomllib
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
CONFIG_FILE = PROJECT_ROOT / "config" / "risk.toml"


@dataclass(frozen=True)
class RiskConfig:
    daily_loss_limit_usd: float = 1.00
    max_total_usd: float = 200.00
    trade_size_usd: float = 25.00
    stop_loss_pct: float = 0.03
    allowed_coins: tuple[str, ...] = ("BTC", "ETH", "SOL", "HYPE", "PEPE")
    fee_rate: float = 0.005
    watch_coins: tuple[str, ...] = ()     # shown in the dashboard only, never traded
    coins: dict[str, dict[str, float]] = field(
        default_factory=lambda: {
            "HYPE": {"trade_size_usd": 10.0, "stop_loss_pct": 0.08},
            "PEPE": {"trade_size_usd": 10.0, "stop_loss_pct": 0.08},
        }
    )

    @classmethod
    def load(cls, path: Path = CONFIG_FILE) -> "RiskConfig":
        if not path.is_file():
            return cls()
        raw = tomllib.loads(path.read_text())
        for key in ("allowed_coins", "watch_coins"):
            if key in raw:
                raw[key] = tuple(c.upper() for c in raw[key])
        raw["coins"] = {k.upper(): dict(v) for k, v in raw.get("coins", {}).items()}
        return cls(**raw)

    @property
    def dashboard_coins(self) -> tuple[str, ...]:
        """Traded coins first, then watch-only ones, without duplicates."""
        return tuple(dict.fromkeys(self.allowed_coins + self.watch_coins))

    def trade_size(self, coin: str) -> float:
        return self.coins.get(coin, {}).get("trade_size_usd", self.trade_size_usd)

    def stop_pct(self, coin: str) -> float:
        return self.coins.get(coin, {}).get("stop_loss_pct", self.stop_loss_pct)

    def worst_case_loss(self, cost_usd: float, coin: str = "") -> float:
        """Loss if a position costing cost_usd (fees included) is stopped out and sold."""
        exit_value = cost_usd * (1 - self.stop_pct(coin))
        return cost_usd - exit_value * (1 - self.fee_rate)


@dataclass
class Position:
    units: float
    cost_usd: float      # what we paid, buy fee included
    entry_price: float
    bracket_id: str | None = None   # the take-profit/stop-loss order waiting on the exchange


@dataclass
class RiskState:
    day: str = ""
    realized_pnl_usd: float = 0.0
    positions: dict[str, Position] = field(default_factory=dict)
    pending_buys: dict[str, str] = field(default_factory=dict)   # coin -> order id sent but not yet recorded


@dataclass
class Decision:
    allowed: bool
    reason: str
    amount_usd: float = 0.0


def coin(symbol: str) -> str:
    return symbol.split("-")[0].upper()


class RiskGuard:
    def __init__(self, config: RiskConfig | None = None, data_dir: Path = DATA_DIR, today=date.today):
        self.cfg = config or RiskConfig.load()
        self.data_dir = data_dir
        self.state_file = data_dir / "risk_state.json"
        self.stop_file = data_dir / "STOP"
        self._today = today
        self.state = self._load()
        self._roll_day()

    # ---- persistence -----------------------------------------------------

    def _load(self) -> RiskState:
        if not self.state_file.is_file():
            return RiskState()
        raw = json.loads(self.state_file.read_text())
        raw["positions"] = {k: Position(**v) for k, v in raw.get("positions", {}).items()}
        return RiskState(**raw)

    def save(self):
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self.state), indent=2))
        tmp.replace(self.state_file)

    def _roll_day(self):
        today = self._today().isoformat()
        if self.state.day != today:
            self.state.day = today
            self.state.realized_pnl_usd = 0.0
            self.save()

    # ---- kill switch -----------------------------------------------------

    @property
    def halted(self) -> bool:
        return self.stop_file.exists()

    def halt(self, reason: str = "manual stop"):
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.stop_file.write_text(reason)

    def resume(self):
        self.stop_file.unlink(missing_ok=True)

    # ---- numbers ---------------------------------------------------------

    @property
    def invested_usd(self) -> float:
        return sum(p.cost_usd for p in self.state.positions.values())

    @property
    def open_worst_case_usd(self) -> float:
        return sum(self.cfg.worst_case_loss(p.cost_usd, c) for c, p in self.state.positions.items())

    @property
    def today_loss_usd(self) -> float:
        return max(0.0, -self.state.realized_pnl_usd)

    # ---- checks ----------------------------------------------------------

    def check_buy(self, symbol: str) -> Decision:
        self._roll_day()
        c, cfg = coin(symbol), self.cfg
        if self.halted:
            return Decision(False, "kill switch is on (run `yida-bot resume`)")
        if c not in cfg.allowed_coins:
            return Decision(False, f"{c} is not in allowed_coins {list(cfg.allowed_coins)}")
        if c in self.state.positions:
            return Decision(False, f"already holding {c}")
        if c in self.state.pending_buys:
            return Decision(False, f"a {c} buy is still being processed")
        amount = cfg.trade_size(c)
        if self.invested_usd + amount > cfg.max_total_usd + 1e-9:
            return Decision(False, f"would exceed max_total_usd (${self.invested_usd:.2f} already invested)")
        worst = self.today_loss_usd + self.open_worst_case_usd + cfg.worst_case_loss(amount, c)
        if worst > cfg.daily_loss_limit_usd + 1e-9:
            return Decision(
                False,
                f"worst case today would be ${worst:.2f}, over the ${cfg.daily_loss_limit_usd:.2f} daily limit",
            )
        return Decision(True, f"ok, worst case today ${worst:.2f}", amount)

    def check_sell(self, symbol: str) -> Decision:
        """Selling is always allowed (it only reduces risk), even with the kill switch on."""
        c = coin(symbol)
        if c not in self.state.positions:
            return Decision(False, f"no {c} position")
        return Decision(True, "ok")

    def stops_hit(self, prices: dict[str, float]) -> list[str]:
        """Coins whose price has fallen to or below their stop-loss."""
        out = []
        for c, p in self.state.positions.items():
            price = prices.get(c)
            if price is not None and price <= p.entry_price * (1 - self.cfg.stop_pct(c)):
                out.append(c)
        return out

    # ---- record fills ----------------------------------------------------

    def set_pending_buy(self, symbol: str, order_id: str | None):
        """Saved before an order is sent, so a crash mid-buy is recovered on restart."""
        c = coin(symbol)
        if order_id:
            self.state.pending_buys[c] = order_id
        else:
            self.state.pending_buys.pop(c, None)
        self.save()

    def set_bracket(self, symbol: str, order_id: str | None):
        self.state.positions[coin(symbol)].bracket_id = order_id
        self.save()

    def record_buy(self, symbol: str, units: float, cost_usd: float):
        c = coin(symbol)
        self.state.positions[c] = Position(units, cost_usd, cost_usd / units)
        self.state.pending_buys.pop(c, None)
        self.save()

    def record_sell(self, symbol: str, proceeds_usd: float) -> float:
        """Record a full exit; proceeds are after the sell fee. Returns realised P&L."""
        self._roll_day()
        pos = self.state.positions.pop(coin(symbol))
        pnl = proceeds_usd - pos.cost_usd
        self.state.realized_pnl_usd += pnl
        self.save()
        return pnl
