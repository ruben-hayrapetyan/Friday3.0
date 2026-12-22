"""How long a to-do takes when Friday decides (DESIGN §6.6; 22 Dec, the user: "even when it is predicting, its usually
not correct"): the ones most like it that you timed, pulled toward what their kind usually takes."""

import random
from typing import Any

import pytest

from friday.core.settings import EstimateSettings
from friday.estimate.durations import guess_length

EST = EstimateSettings()


def timed(title: str, minutes: int, preset: str = "Assignment", area: str | None = None) -> dict[str, Any]:
    return {"norm_title": title, "actual_minutes": minutes, "preset": preset, "area": area}


def guess(title: str, past: list[dict[str, Any]], usual: int | None = 120, area: str | None = None) -> Any:
    """`past` as it's kept: newest first."""
    return guess_length(title, area, "Assignment", usual, past, EST)


def test_nothing_timed_is_the_kinds_usual_length() -> None:
    found = guess("problem set 1", [])
    assert (found.minutes, found.detail) == (120, {"method": "usual", "like": 0})


def test_nothing_like_it_is_what_that_kind_takes_you() -> None:
    past = [timed("essay", 200), timed("lab report", 100), timed("email dean", 10), timed("gym", 900, preset="Habit")]
    found = guess("problem set 1", past)
    assert (found.minutes, found.detail["method"], found.detail["like"]) == (105, "kind", 0)  # 100, in quarter hours


def test_two_of_a_kind_say_too_little_about_it() -> None:
    assert guess("problem set 1", [timed("essay", 400), timed("lab report", 500)]).detail["method"] == "usual"


def test_the_ones_like_it_pulled_a_little_toward_their_kind() -> None:
    past = [timed("chem problem set", 240)] * 5 + [timed("email dean", 60)] * 6  # the kind's middle: 60 minutes
    found = guess("chem problem set", past)
    assert found.minutes == 165  # five fours of an hour against two of the kind's 1h: nearer the ones like it
    assert found.detail == {
        "method": "similar", "like": 5, "range_min": [240, 240], "kind_min": 60,
        "used": [{"title": "chem problem set", "minutes": 240}] * 5,
    }  # fmt: skip


def test_one_like_it_counts_but_only_so_much() -> None:
    past = [timed("chem problem set", 480), *[timed("email dean", 120)] * 5]
    assert guess("chem problem set", past).minutes == 195  # between the 2h of its kind and that one 8h


def test_the_numbers_in_a_title_dont_make_it_another_kind_of_work() -> None:
    past = [timed("problem set 4", 180), timed("problem set 5", 180), timed("problem set 6", 180)]
    assert guess("problem set 7", past).detail["like"] == 3


def test_words_are_matched_whole_not_by_their_letters() -> None:
    """The bug: titles were kept as "c s   c o m p l e t e", and "peer review" matched "prep interview"."""
    past = [timed("prep interview", 30), timed("cs complete", 500)]
    assert guess("peer review", past).detail["like"] == 0
    assert guess("cs complete", past).detail["like"] == 1


def test_sharing_under_half_the_words_isnt_like_it() -> None:
    past = [timed("cs project milestone writeup", 900)]
    assert guess("cs reading notes", past).detail["like"] == 0
    assert guess("cs project demo", past).detail["like"] == 1  # two of four


def test_its_own_course_comes_before_another_with_the_same_words() -> None:
    math, chem = timed("problem set 3", 60, area="MATH 1910"), timed("problem set 3", 300, area="CHEM 2090")
    past = [math, chem] * 5
    assert {u["minutes"] for u in guess("problem set 4", past, area="CHEM 2090").detail["used"]} == {300}
    assert {u["minutes"] for u in guess("problem set 4", past, area="MATH 1910").detail["used"]} == {60}


@pytest.mark.parametrize(
    ("title", "other"),
    [
        ("essay", "reading"),
        ("cs essay", "cs reading"),
        ("cs essay", "reading"),
        ("essay", "cs reading"),
        ("cs 5", "cs"),
    ],
)
def test_sharing_only_its_tag_isnt_like_it(title: str, other: str) -> None:
    """A one-word "essay" was like every one-word thing of its course: the tag alone is half their words."""
    past = [timed(other, 900, area="CS")]
    alike = 1 if (title, other) == ("cs 5", "cs") else 0  # the same words but for a number: the same work
    assert guess(title, past, area="CS").detail["like"] == alike


def test_a_tags_words_still_help_an_untagged_title_match() -> None:
    past = [timed("chem problem set", 300)]
    assert guess("problem set", past, area="CHEM 2090").detail["like"] == 1


def test_among_those_as_like_it_the_latest_count() -> None:
    past = [timed("math homework", m) for m in (70, 75, 80, 85, 90, 400, 400, 400)]  # newest first
    assert guess("math homework", past).detail["range_min"] == [70, 90]


def test_a_kind_with_no_usual_length_and_nothing_timed_has_no_guess() -> None:
    assert guess("mystery", [], usual=None) is None


def test_a_kind_with_no_usual_length_goes_by_the_ones_like_it() -> None:
    assert guess("cs demo", [timed("cs demo", 90)], usual=None).minutes == 90


@pytest.mark.parametrize("seed", range(40))
def test_any_history_gives_a_length_inside_what_it_was_read_from(seed: int) -> None:
    rng = random.Random(seed)
    names = ["chem problem set", "math homework", "essay draft", "email dean", "cs design doc"]
    kinds = ["Assignment", "Reading"]
    past = [timed(rng.choice(names), rng.randint(1, 900), rng.choice(kinds)) for _ in range(rng.randint(0, 30))]
    found = guess(rng.choice(names), past)
    seen = [120, *(r["actual_minutes"] for r in past)]
    assert found.minutes % 15 == 0 and 15 <= found.minutes < max(seen) + 15
    assert found.minutes >= min(seen)
    assert found.detail["like"] <= EST.k
