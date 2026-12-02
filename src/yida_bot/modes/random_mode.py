import random

from .base import Action, Mode, Signal


class RandomMode(Mode):
    """Coin flip. The control group every other mode has to beat."""
    name = "random"

    def __init__(self, seed: int | None = None):
        self.rng = random.Random(seed)

    def decide(self, ctx):
        action = self.rng.choice(list(Action))
        return Signal(action, self.rng.random(), "the dice have spoken")
