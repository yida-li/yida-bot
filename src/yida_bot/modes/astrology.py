from datetime import date

from .base import Action, Mode, Signal

# Approximate Mercury retrograde windows. TODO: replace with a real ephemeris.
MERCURY_RETROGRADE = [
    (date(2026, 2, 26), date(2026, 3, 20)),
    (date(2026, 6, 29), date(2026, 7, 23)),
    (date(2026, 10, 24), date(2026, 11, 13)),
]

# Zodiac sign of the sun, keyed by (month, day) start.
ZODIAC = [
    ((1, 20), "aquarius"), ((2, 19), "pisces"), ((3, 21), "aries"), ((4, 20), "taurus"),
    ((5, 21), "gemini"), ((6, 21), "cancer"), ((7, 23), "leo"), ((8, 23), "virgo"),
    ((9, 23), "libra"), ((10, 23), "scorpio"), ((11, 22), "sagittarius"), ((12, 22), "capricorn"),
]
BOLD_SIGNS = {"aries", "leo", "sagittarius"}      # fire signs: go for it
CAUTIOUS_SIGNS = {"cancer", "virgo", "capricorn"}  # play it safe


def sun_sign(d: date) -> str:
    sign = "capricorn"
    for (m, day), name in ZODIAC:
        if (d.month, d.day) >= (m, day):
            sign = name
    return sign


class AstrologyMode(Mode):
    name = "astrology"

    def decide(self, ctx):
        d = ctx.now.date()
        for start, end in MERCURY_RETROGRADE:
            if start <= d <= end:
                return Signal(Action.HOLD, 0, "Mercury is retrograde, staying out")
        sign = sun_sign(d)
        if sign in BOLD_SIGNS:
            return Signal(Action.BUY, 0.5, f"sun in {sign}, feeling bold")
        if sign in CAUTIOUS_SIGNS and ctx.position > 0:
            return Signal(Action.SELL, 0.4, f"sun in {sign}, taking profits")
        return Signal(Action.HOLD, 0, f"sun in {sign}, vibes neutral")
