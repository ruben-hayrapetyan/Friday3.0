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

# How far, in log minutes, a length tends to be from where it starts, by what it has in common with the others: all
# are yours, some are of the same kind, some share a title's words (their course's too).
YOU, KIND, WORDS = 0.25, 0.30, 0.80
FROM_SIZE = 0.7  # of all that, how much is left where the start is a size and not only the kind's usual length
CHANCE = 0.5  # how far apart two of the same are: twice in three times within ×1.6
# What it learns of you, each tried and the likeliest kept: how far your lengths are from their start, and how much
# two of the same differ. `LIKELY`: how far from 1 those tend to be before anything is timed.
SPREADS, CHANCES, LIKELY = (0.7, 1.0, 1.4, 2.0), (0.5, 0.7, 1.0, 1.4, 2.0), 0.4
TWO_IN_THREE = 0.97  # standard deviations each way
SHARE_OFF = 0.1  # how far off "half done" tends to be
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


def still_to_do(guess: Range, worked: float, share: float | None) -> Range:
    """What's left of work timed for `worked` minutes, `share` of it done as you say (None: you haven't). The time so
    far over its share is one more thing known of the whole, the surer the more is done; and however long it was
    guessed to take, it takes longer than it has already, so past the guess something is still left."""
    if share is not None and share >= 1:
        return Range(0.0, 0.0, 0.0)
    middle, each_way = math.log(guess.middle), math.log(guess.high / guess.low) / 2
    if share and worked > 0:
        share = max(share, 0.01)
        said = TWO_IN_THREE * math.hypot(SHARE_OFF / share, CHANCE * (1 - share))  # that share, and the rest's pace
        trust = each_way**2 / (each_way**2 + said**2)
        middle, each_way = middle + trust * (math.log(worked / share) - middle), each_way * math.sqrt(1 - trust)
    # Log-logistic: its middle and its range as guessed, and the longer it has run past them, the longer it may yet.
    scale = each_way / math.log(5)
    past = (math.log(worked) - middle) / scale if worked > 0 else -math.inf
    log_left = -(max(past, 0.0) + math.log1p(math.exp(-abs(past))))  # the log of the chance it takes longer than now

    def left(chance: float) -> float:
        """What's left at most, with this much chance."""
        longer = log_left + math.log(1 - chance)
        return max(math.exp(middle + scale * (math.log1p(-math.exp(longer)) - longer)) - worked, 0.0)

    return Range(left(1 / 2), left(1 / 6), left(5 / 6))
