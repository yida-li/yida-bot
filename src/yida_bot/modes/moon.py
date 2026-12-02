from datetime import datetime, timezone

from .base import Action, Mode, Signal

SYNODIC_MONTH = 29.530588853
KNOWN_NEW_MOON = datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc)


def moon_phase(when: datetime) -> float:
    """0.0 = new moon, 0.5 = full moon, back to 1.0."""
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    days = (when - KNOWN_NEW_MOON).total_seconds() / 86400
    return (days % SYNODIC_MONTH) / SYNODIC_MONTH


class MoonMode(Mode):
    """Buy around the new moon, sell around the full moon."""
    name = "moon"

    def decide(self, ctx):
        phase = moon_phase(ctx.now)
        if phase < 0.1 or phase > 0.9:
            return Signal(Action.BUY, 0.6, f"new moon (phase {phase:.2f})")
        if 0.4 < phase < 0.6:
            return Signal(Action.SELL, 0.6, f"full moon (phase {phase:.2f})")
        return Signal(Action.HOLD, 0, f"waxing/waning (phase {phase:.2f})")
