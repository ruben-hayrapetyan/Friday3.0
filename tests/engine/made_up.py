"""Weeks of every kind made up from a number, for comparing two ways of planning over as many of them as you like."""

import numpy as np

from friday.engine.problem import Problem
from tests.bench.generator import ADVERSARIAL
from tests.engine.instances import EXTRA_RULES
from tests.engine.test_engine_properties import DAY_DIALS, REFERENCE, ZONES, Case

FAMILIES = ("reference", "reference", "reference", "tiny", *ADVERSARIAL)


def made_up_week(seed: int) -> Problem:
    """Any mix of the rules, weights, learned numbers, paces, time zones, pins and waits, planned before or not."""
    rng = np.random.default_rng(seed)
    some = lambda values: values[int(rng.integers(0, len(values)))]  # noqa: E731
    every = len(REFERENCE) + len(EXTRA_RULES)
    rules = tuple(int(i) for i in np.flatnonzero(rng.random(every) < 0.5)) or (int(rng.integers(0, every)),)
    p = Case(
        family=some(FAMILIES),
        size=some([3, 5, 10, 20, 40]),
        seed=int(rng.integers(0, 10**6)),
        zone=int(rng.integers(0, len(ZONES))),
        load=some([0.2, 0.45, 0.9, 1.4]),
        pins=int(rng.integers(0, 6)),
        deps=int(rng.integers(0, 7)),
        rules=rules,
        weights=tuple(some([0.5, 1.0, 2.0, 3.0, 7.3, 10.0]) for _ in rules),
        thetas=tuple(float(t) for t in rng.uniform(0.2, 4.0, len(rules))) if rng.random() < 0.5 else None,
        days=tuple(int(d) for d in rng.integers(0, len(DAY_DIALS), 14)) if rng.random() < 0.5 else None,
        previous=bool(rng.random() < 0.5),
        quotas=bool(rng.random() < 0.5),
        warm=bool(rng.random() < 0.5),
    ).problem()
    seldom_seen(p, rng)
    return p


def seldom_seen(p: Problem, rng: np.random.Generator) -> None:
    """What the made-up families never have and the walls count: a longest piece, a goal's most a day, what's already
    done today, tight days, and the to-do you're timing now, whose piece may be shorter than its shortest."""
    for it in p.items.values():
        if it.shape == "split" and rng.random() < 0.25:
            it.max_chunk = it.min_chunk + int(rng.integers(0, 7))
        if it.amount == "target" and rng.random() < 0.5:
            it.day_most = it.min_chunk + int(rng.integers(0, 7))
        if it.amount in ("target", "open"):
            it.progress_today = int(rng.integers(0, 5))
    if rng.random() < 0.3:
        p.day_caps = [int(cap * rng.uniform(0.3, 1)) for cap in p.day_caps]
    free = [
        it for it in p.items.values() if it.shape == "split" and it.allowed and not it.locked and it.amount == "fixed"
    ]
    if free and rng.random() < 0.5:
        it = free[int(rng.integers(0, len(free)))]
        run = [s for n, s in enumerate(it.allowed[:4]) if s == it.allowed[0] + n][: int(rng.integers(1, 4))]
        it.held, it.current, it.held_least, it.min_chunk = frozenset(run), frozenset(run), 1, max(3, it.min_chunk)
        it.max_chunk = it.max_chunk and max(it.max_chunk, it.min_chunk)
