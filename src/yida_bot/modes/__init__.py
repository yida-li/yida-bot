from .astrology import AstrologyMode
from .bounce import BounceMode
from .base import Action, Mode, Signal
from .moon import MoonMode
from .random_mode import RandomMode
from .risk import RiskMode
from .swing import SwingMode
from .yinyang import YinYangMode

MODES: dict[str, type[Mode]] = {
    m.name: m for m in [BounceMode, RiskMode, SwingMode, RandomMode, MoonMode, YinYangMode, AstrologyMode]
}


def get_mode(name: str, **kwargs) -> Mode:
    try:
        return MODES[name](**kwargs)
    except KeyError:
        raise ValueError(f"unknown mode {name!r}, choose from {sorted(MODES)}") from None


__all__ = ["Action", "Mode", "Signal", "MODES", "get_mode"]
