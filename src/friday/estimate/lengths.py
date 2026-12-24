"""How long a to-do takes, and how sure Friday is (change 7, 24 Dec). One idea: a weighted average in log minutes, as
lengths spread (twice as long is as far off as half as long), each thing known weighed by how sure it is. It starts
from the work itself, the size its words give (size.py) or its kind's usual length; what you've timed moves it, the
more alike the more. It gives the middle and the range together, and learns how much your own lengths vary: a Gaussian
process, worked out in closed form (Rasmussen and Williams, Gaussian Processes for Machine Learning, 2006, ch. 2, and
5.4 for what it learns of you)."""

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from itertools import product

import numpy as np

from friday.core.left import CHANCE, TWO_IN_THREE, Range, still_to_do  # noqa: F401  (what's left is the planner's too)

# How far, in log minutes, a length tends to be from where it starts, by what it has in common with the others: all
# are yours, some are of the same kind, some share a title's words (their course's too).
YOU, KIND, WORDS = 0.25, 0.30, 0.80
FROM_SIZE = 0.7  # of all that, how much is left where the start is a size and not only the kind's usual length
# What it learns of you, each tried and the likeliest kept: how far your lengths are from their start, and how much
# two of the same differ. `LIKELY`: how far from 1 those tend to be before anything is timed.
SPREADS, CHANCES, LIKELY = (0.7, 1.0, 1.4, 2.0), (0.5, 0.7, 1.0, 1.4, 2.0), 0.4
LATEST = 200  # of what you timed: enough, and quick


@dataclass(frozen=True)
class Work:
    kind: str | None
    course: str | None
    words: str  # its title as lengths are matched by it (textnorm.type_text)
    start: float  # the minutes it starts from
    sized: bool  # from its size, not only its kind's usual length


Shared = Callable[[Work, Work], float]


def predict(work: Work, past: Sequence[tuple[Work, float]], shared: Shared) -> Range:
    """How long `work` takes, in minutes, from what you timed (`past`, each with its minutes, the latest last)."""
    timed = tuple(past[-LATEST:])
    spread, chance, off, back = learned(timed, shared)
    near = spread**2 * np.array([likeness(w, work, shared) for w, _ in timed])
    weights = back @ near
    unsure = max(spread**2 * likeness(work, work, shared, same=True) - float(near @ weights), 0.0) + chance**2
    middle, each_way = math.log(work.start) + float(off @ weights), TWO_IN_THREE * math.sqrt(unsure)
    return Range(*(math.exp(middle + x) for x in (0.0, -each_way, each_way)))


def likeness(a: Work, b: Work, shared: Shared, same: bool = False) -> float:
    """How much two works' lengths go together, beyond where each starts from."""
    own = (FROM_SIZE if a.sized else 1) * (FROM_SIZE if b.sized else 1)
    return own * (YOU**2 + KIND**2 * (a.kind == b.kind) + WORDS**2 * (1.0 if same else shared(a, b) ** 2))


@lru_cache(maxsize=8)
def learned(timed: tuple[tuple[Work, float], ...], shared: Shared) -> tuple[float, float, np.ndarray, np.ndarray]:
    """The spread and chance that make what you timed likeliest, those near what's usual first; how far each was from
    its start; and what turns a new one's likeness to each into its weights. Kept, as every to-do's guess asks."""
    n = len(timed)
    alike = np.zeros((n, n))
    for i, (a, _) in enumerate(timed):
        for j, (b, _) in enumerate(timed[: i + 1]):
            alike[i, j] = alike[j, i] = likeness(a, b, shared, same=i == j)
    off = np.array([math.log(minutes / w.start) for w, minutes in timed])
    best = (-math.inf, 1.0, CHANCE)
    for spread, times in product(SPREADS, CHANCES):
        chance = CHANCE * times
        likely = -(math.log(spread) ** 2 + math.log(times) ** 2) / (2 * LIKELY**2)
        if n:
            low = np.linalg.cholesky(spread**2 * alike + chance**2 * np.eye(n))
            white = np.linalg.solve(low, off)
            likely -= float(white @ white) / 2 + float(np.log(np.diag(low)).sum())
        best = max(best, (likely, spread, chance))
    _, spread, chance = best
    return spread, chance, off, np.linalg.inv(spread**2 * alike + chance**2 * np.eye(n))
