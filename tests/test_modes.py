from datetime import datetime, timezone

import pytest

from yida_bot.bot import Bot
from yida_bot.exchanges import PaperExchange
from yida_bot.modes import MODES, Action, get_mode
from yida_bot.modes.moon import moon_phase
from yida_bot.signals import Context


@pytest.mark.parametrize("name", sorted(MODES))
def test_every_mode_returns_a_signal(name):
    ctx = Context("BTC-USD", datetime(2026, 8, 1, tzinfo=timezone.utc), [100 + i for i in range(30)])
    sig = get_mode(name).decide(ctx)
    assert sig.action in Action
    assert 0 <= sig.confidence <= 1


def test_moon_phase_full_moon():
    # 2026-01-03 was a full moon
    assert abs(moon_phase(datetime(2026, 1, 3, 10, tzinfo=timezone.utc)) - 0.5) < 0.05


def test_astrology_mercury_retrograde_holds():
    ctx = Context("X", datetime(2026, 3, 1, tzinfo=timezone.utc), [100])
    assert get_mode("astrology").decide(ctx).action is Action.HOLD


def test_paper_bot_runs_and_never_goes_negative():
    bot = Bot(get_mode("random", seed=1), PaperExchange(seed=1), "BTC-USD")
    for _ in range(200):
        bot.step()
    assert bot.ex.cash() >= 0
    assert bot.ex.position("BTC-USD") >= 0
