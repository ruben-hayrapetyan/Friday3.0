"""How long a to-do takes, and how sure Friday is (change 7, 24 Dec). One idea: a weighted average in log minutes, as
lengths spread (twice as long is as far off as half as long), each thing known weighed by how sure it is. It starts
from the work itself, the size its words give (size.py) or its kind's usual length; what you've timed moves it, the
more alike the more. It gives the middle and the range together, and learns how much your own lengths vary: a Gaussian
process, worked out in closed form (Rasmussen and Williams, Gaussian Processes for Machine Learning, 2006, ch. 2, and
5.4 for what it learns of you)."""

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import product

import numpy as np

# How far, in log minutes, a length tends to be from where it starts, by what it has in common with the others: all
# are yours, some are of the same kind, some share a title's words (their course's too).
YOU, KIND, WORDS = 0.25, 0.30, 0.80
FROM_SIZE = 0.7  # of all that, how much is left where the start is a size and not only the kind's usual length
CHANCE = 0.5  # how far apart two of the same are: twice in three times within ×1.6
# What it learns of you, each tried and the likeliest kept: how far your lengths are from their start, and how much
# two of the same differ. `LIKELY`: how far from 1 those tend to be before anything is timed.
SPREADS, CHANCES, LIKELY = (0.7, 1.0, 1.4, 2.0), (0.5, 0.7, 1.0, 1.4, 2.0), 0.4
TWO_IN_THREE = 0.97  # standard deviations each way
LATEST = 200  # of what you timed: enough, and quick


@dataclass(frozen=True)
class Work:
    kind: str | None
    course: str | None
    words: str  # its title as lengths are matched by it (textnorm.type_text)
    start: float  # the minutes it starts from
    sized: bool  # from its size, not only its kind's usual length


@dataclass(frozen=True)
class Range:
    middle: float
    low: float
    high: float  # two times in three it takes between `low` and `high`


Shared = Callable[[Work, Work], float]


def predict(work: Work, past: Sequence[tuple[Work, float]], shared: Shared) -> Range:
    """How long `work` takes, in minutes, from what you timed (`past`, each with its minutes, the latest last)."""
    past = past[-LATEST:]
    everything = [w for w, _ in past] + [work]
    alike = np.array([[likeness(a, b, shared) for b in everything] for a in everything])
    n = len(past)
    off = np.array([math.log(minutes / w.start) for w, minutes in past])
    spread, chance = learned(alike[:n, :n], off)
    known = spread**2 * alike[:n, :n] + chance**2 * np.eye(n)
    near = spread**2 * alike[:n, n]
    weights = np.linalg.solve(known, near)
    unsure = max(spread**2 * alike[n, n] - float(near @ weights), 0.0) + chance**2
    middle, each_way = math.log(work.start) + float(off @ weights), TWO_IN_THREE * math.sqrt(unsure)
    return Range(*(math.exp(middle + x) for x in (0.0, -each_way, each_way)))


def likeness(a: Work, b: Work, shared: Shared) -> float:
    """How much two works' lengths go together, beyond where each starts from."""
    own = (FROM_SIZE if a.sized else 1) * (FROM_SIZE if b.sized else 1)
    return own * (YOU**2 + KIND**2 * (a.kind == b.kind) + WORDS**2 * (1.0 if a is b else shared(a, b) ** 2))


def learned(alike: np.ndarray, off: np.ndarray) -> tuple[float, float]:
    """The spread and chance that make what you timed likeliest, those near what's usual first."""
    best = (-math.inf, 1.0, CHANCE)
    for spread, times in product(SPREADS, CHANCES):
        chance = CHANCE * times
        likely = -(math.log(spread) ** 2 + math.log(times) ** 2) / (2 * LIKELY**2)
        if len(off):
            low = np.linalg.cholesky(spread**2 * alike + chance**2 * np.eye(len(off)))
            white = np.linalg.solve(low, off)
            likely -= float(white @ white) / 2 + float(np.log(np.diag(low)).sum())
        best = max(best, (likely, spread, chance))
    return best[1], best[2]
