"""How long a to-do takes and how sure Friday is (estimate/lengths.py; change 7, 24 Dec): the middle and the range."""

import math
import random

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from friday.estimate import lengths
from friday.estimate.durations import shared_words
from friday.estimate.lengths import Range, Work, predict, still_to_do


def work(words: str = "problem set", kind: str = "Assignment", course: str | None = "CHEM", start: float = 120,
         sized: bool = False) -> Work:  # fmt: skip
    return Work(kind, course, words, start, sized)


def shared(a: Work, b: Work) -> float:
    return shared_words(a.words, a.course, b.words, b.course)


def guess(what: Work, past: list[tuple[Work, float]] | None = None) -> Range:
    return predict(what, past or [], shared)


def times(what: Work, *minutes: float) -> list[tuple[Work, float]]:
    return [(what, m) for m in minutes]


def width(found: Range) -> float:
    return math.log(found.high / found.low)


def test_with_nothing_timed_it_is_where_the_work_starts_from_in_a_wide_range() -> None:
    found = guess(work())
    assert found.middle == pytest.approx(120) and found.low < 80 and found.high > 180


def test_one_whose_size_is_known_is_surer() -> None:
    assert width(guess(work(sized=True))) < width(guess(work()))


def test_what_you_timed_moves_it_the_more_the_more_there_is() -> None:
    middles = [guess(work(), times(work(), *[240] * n)).middle for n in range(8)]
    assert middles == sorted(middles) and middles[0] == pytest.approx(120) and 200 < middles[-1] < 240


def test_it_gets_surer_with_each_that_took_as_long() -> None:
    widths = [width(guess(work(), times(work(), *[240] * n))) for n in (0, 2, 5, 10)]
    assert widths == sorted(widths, reverse=True)


def test_work_that_varies_keeps_a_wide_range() -> None:
    """15 minutes one week and 9 hours another: no middle is sure, and it says so."""
    steady, wild = times(work(), *[180, 200] * 5), times(work(), *[15, 540] * 5)
    assert width(guess(work(), wild)) > 1.5 * width(guess(work(), steady))


def test_the_more_alike_the_more_it_counts() -> None:
    same = guess(work(), times(work(), 300, 300, 300)).middle
    other_words = guess(work(), times(work("essay draft"), 300, 300, 300)).middle
    other_kind = guess(work(), times(work("errand", "Errand", None), 300, 300, 300)).middle
    assert same > other_words > other_kind > 120


def test_twice_the_size_of_what_you_timed_takes_about_twice_as_long() -> None:
    past = times(work(start=100, sized=True), 150, 150, 150, 150)
    small, big = (guess(work(start=s, sized=True), past).middle for s in (100, 200))
    assert big / small == pytest.approx(2, rel=0.01) and small > 120


def test_two_times_in_three_it_takes_between_the_two() -> None:
    """A made-up person whose lengths vary as they do: the range is true about as often as it says."""
    rng = random.Random(7)
    inside = total = 0
    for _ in range(12):
        pace, spread = rng.gauss(0, 0.3), rng.uniform(0.3, 0.7)
        kinds = [work("problem set"), work("reading response", start=60), work("lab report", course="PHYS")]
        own = {id(k): rng.gauss(0, 0.5) for k in kinds}
        past: list[tuple[Work, float]] = []
        for n in range(40):
            what = rng.choice(kinds)
            took = what.start * math.exp(pace + own[id(what)] + rng.gauss(0, spread))
            if n >= 8:
                found = guess(what, past)
                inside, total = inside + (found.low <= took <= found.high), total + 1
            past.append((what, took))
    assert 0.58 < inside / total < 0.76


@settings(max_examples=60, deadline=None)
@given(st.lists(st.tuples(st.sampled_from(["problem set", "essay", "reading"]), st.floats(1, 3000)), max_size=25))
def test_it_is_always_a_range_a_person_could_spend_whatever_was_timed(timed: list[tuple[str, float]]) -> None:
    past = [(work(words), minutes) for words, minutes in timed]
    found = guess(work(), past)
    assert 0 < found.low < found.middle < found.high < 60 * 24 * 60
    again = guess(work(), past[::-1])  # the order they were timed in says nothing
    assert again.middle == pytest.approx(found.middle, rel=1e-6)


# --- halfway through -------------------------------------------------------------------------------------------------

FOUR = Range(240, 160, 360)


def test_halfway_what_you_timed_moves_what_is_left() -> None:
    slow, quick = still_to_do(FOUR, 180, 0.5), still_to_do(FOUR, 90, 0.5)
    assert 120 < slow.middle < 180 and 90 < quick.middle < 120  # toward as long again as it took so far


def test_nearly_done_is_a_little_left() -> None:
    assert still_to_do(FOUR, 230, 0.95).middle < 30


def test_without_a_share_it_is_what_is_left_of_the_guess_and_past_it_never_nothing() -> None:
    left = [still_to_do(FOUR, worked, None).middle for worked in (0, 60, 120, 240, 480, 960)]
    assert left[:3] == sorted(left[:3], reverse=True)
    assert min(left) > 45 and left[-1] > left[-2]  # well over: work that ran this long tends to run on


def test_before_a_minute_is_timed_all_of_the_guess_is_left() -> None:
    left = still_to_do(FOUR, 0, None)
    assert (left.low, left.middle, left.high) == pytest.approx((160, 240, 360))


def test_a_little_done_says_little() -> None:
    """ "5% done" after two hours isn't taken for forty hours of work."""
    assert still_to_do(FOUR, 120, 0.05).middle < 300


def test_the_further_along_the_surer() -> None:
    widths = [width(still_to_do(FOUR, 240 * s, s)) + math.log(1 - s) for s in (0.25, 0.5, 0.75)]
    assert widths == sorted(widths, reverse=True)


@given(st.floats(1, 6000), st.floats(1.05, 6), st.floats(0, 20_000), st.none() | st.floats(0, 1))
def test_what_is_left_is_always_a_range_from_nothing_up(
    middle: float, off: float, worked: float, share: float | None
) -> None:
    left = still_to_do(Range(middle, middle / off, middle * off), worked, share)
    assert 0 <= left.low <= left.middle <= left.high < math.inf
    if share == 1:
        assert left.high == 0


# --- how much you said is done, then worked on (24 Dec, change 7: the sentence under a to-do's progress) --------------


def test_said_once_and_worked_on_since_there_is_less_left_each_quarter_hour() -> None:
    left = [still_to_do(FOUR, 150 + more, 0.5, 150).middle for more in range(0, 90, 15)]
    assert left == sorted(left, reverse=True) and left[0] == still_to_do(FOUR, 150, 0.5).middle


def test_said_with_nothing_timed_that_share_of_the_guess_is_done() -> None:
    """Many never press Start: "half done" of four hours is two hours left, not all four."""
    left = still_to_do(FOUR, 0, 0.5)
    assert (left.low, left.middle, left.high) == pytest.approx((80, 120, 180))
    assert 45 < still_to_do(FOUR, 60, 0.5, 0).middle < 75  # and an hour of it timed after that


@given(st.floats(1.05, 6), st.floats(0, 3000), st.floats(0.01, 0.99), st.floats(0, 3000))
def test_worked_on_past_what_was_said_something_is_always_left(
    off: float, said_at: float, share: float, since: float
) -> None:
    left = still_to_do(Range(120, 120 / off, 120 * off), said_at + since, share, said_at)
    assert 0 < left.middle < math.inf


# --- how well it does, each guessed from only those before it ---------------------------------------------------------


@pytest.mark.parametrize("seed", range(5))
def test_all_of_them_guessed_at_once_are_what_each_alone_would_be(seed: int) -> None:
    """Insights says how well the guesses did: the very rule, not another one that could drift from it."""
    rng = random.Random(seed)
    kinds = [work("problem set"), work("reading response", start=60), work("lab report", course="PHYS", sized=True)]
    timed = [(rng.choice(kinds), rng.uniform(10, 600)) for _ in range(30)]
    for i, found in enumerate(lengths.replay(timed, shared)):
        alone = guess(timed[i][0], timed[:i])
        assert (found.middle, found.low, found.high) == pytest.approx((alone.middle, alone.low, alone.high), rel=1e-6)
