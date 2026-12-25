"""Friday's lengths against made-up students whose real times come from a process of their own, which the rule isn't
told (change 7's plan, item 6; 25 Dec): each has a pace, courses harder or easier for them, their own usual time for
each family of work, weeks that get harder and days that go wrong. Over 40 of them it was off by 1.38 times typically
(1.47 with the rule before it) and right about its range 71 times in 100 before it's rounded to quarter hours, 78
after; this holds twelve of them to that, with a little room."""

import math
import random
from collections.abc import Iterator
from statistics import median

import pytest

from friday.core.settings import DEFAULTS
from friday.core.textnorm import norm, type_text
from friday.core.time import UNIT_MIN
from friday.estimate.durations import guess_length
from friday.estimate.size import size_of

USUAL = {name: kind.duration_units * UNIT_MIN for name, kind in DEFAULTS["presets"].items() if kind.duration_units}
COURSES = ("BIO 1500", "CHEM 2080", "CS 2100", "ECON 3020", "HIST 2240", "MATH 2210", "PHYS 2213", "ENGL 2030")
# title, kind, what it takes most students, in minutes; or how many the title counts, from and to, and minutes for each
WORK = (
    ("Problem set {week}", "Assignment", 190), ("HW {week}: problems 1-{many}", "Assignment", (4, 12, 17)),
    ("Lab report {week}", "Assignment", 170), ("Read pp. {first}-{last}", "Reading", (12, 45, 2.6)),
    ("Reading {week}", "Reading", 75), ("Response {week}", "Assignment", 60), ("Essay {week}", "Assignment", 300),
    ("A{week}", "Assignment", 420), ("Study for quiz {week}", "Exam prep", 70),
)  # fmt: skip
CHORES = (
    ("Groceries", "Errand", 50),
    ("Laundry", "Chore", 35),
    ("Meal prep", "Chore", 70),
    ("Call home", "Errand", 25),
)


def semester(seed: int) -> Iterator[tuple[str, str | None, str, int]]:
    """What one student timed, in order: title, course, kind, minutes."""
    rng = random.Random(seed)

    def about(spread: float) -> float:
        return math.exp(rng.gauss(0, spread))

    pace, jobs = about(0.28), []
    for course in rng.sample(COURSES, rng.randint(3, 5)):
        for_them = pace * about(0.22)
        for title, kind, usual in rng.sample(WORK, rng.randint(1, 3)):
            jobs.append((title, course, kind, usual, for_them * about(0.4), 0.32, 0.5))
    jobs += [(title, None, kind, usual, about(0.35), 0.4, 0.5) for title, kind, usual in rng.sample(CHORES, 3)]
    for week in range(1, 15):
        for title, course, kind, usual, own, spread, timed in jobs:
            many = rng.randint(usual[0], usual[1]) if isinstance(usual, tuple) else 0
            minutes = (
                (many * usual[2] if isinstance(usual, tuple) else usual) * own * (1 + 0.012 * week) * about(spread)
            )
            if rng.random() < 0.06:  # a day that went wrong
                minutes *= rng.uniform(1.6, 2.8)
            if rng.random() < timed:
                said = title.format(week=week, many=many, first=week * 40, last=week * 40 + many - 1)
                yield said, course, kind, max(5, round(minutes))


@pytest.fixture(scope="module")
def judged() -> list[tuple[int, bool, float, bool]]:
    """Each guess, from only what was timed before it: how many those were, whether its title counts something, the
    guess over what it took, and whether that fell in the range."""
    out = []
    for seed in range(12):
        past: list[dict] = []
        for title, course, kind, took in semester(seed):
            words, size = type_text(norm(title, DEFAULTS["text"].rules(), course)), size_of(title)
            guess = guess_length(words, course, kind, USUAL, past, DEFAULTS["estimate"], size)
            assert guess is not None
            low, high = guess.detail["range"]
            out.append((len(past), size is not None, guess.minutes / took, low <= took <= high))
            past.insert(0, {"preset": kind, "area": course, "norm_title": words, "title": title, "notes": "",
                            "size": None, "actual_minutes": took})  # fmt: skip
    return out


def off(found: list) -> float:
    """How many times too long or too short a guess typically is."""
    return math.exp(median(abs(math.log(ratio)) for _, _, ratio, _ in found))


def test_a_guess_is_about_a_third_off_and_seldom_twice(judged: list) -> None:
    assert len(judged) > 700 and off(judged) < 1.45
    assert sum(not 0.5 <= ratio <= 2 for _, _, ratio, _ in judged) / len(judged) < 0.2


def test_the_range_holds_what_it_says(judged: list) -> None:
    """Two times in three, and a little more for being said in whole quarter hours."""
    assert 0.65 < sum(held for *_, held in judged) / len(judged) < 0.85


def test_it_gets_better_with_what_is_timed(judged: list) -> None:
    few, many = ([j for j in judged if j[0] < 10], [j for j in judged if j[0] >= 25])
    assert off(many) < 1.4 and off(many) < off(few) / 1.1


def test_a_title_that_counts_its_work_is_guessed_better(judged: list) -> None:
    """Most of all before much is timed: later, what you timed puts right a size that's wrong for you."""
    counted, not_counted = ([j for j in judged if j[1] is counts] for counts in (True, False))
    early = [j for j in counted if j[0] < 15]
    assert len(counted) > 100 and off(counted) < off(not_counted)
    assert len(early) > 20 and off(early) < 1.65


def test_it_leans_neither_way_by_more_than_rounding(judged: list) -> None:
    assert 0.95 < median(ratio for _, _, ratio, _ in judged) < 1.2  # up to the next quarter hour
