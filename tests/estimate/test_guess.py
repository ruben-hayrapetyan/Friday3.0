"""How long a to-do takes when Friday decides (DESIGN §6.6; 22 Dec, the user: "even when it is predicting, its usually
not correct"): from the size its words give, or its kind's usual length, moved by what you've timed, the more alike the
more (24 Dec, change 7), with the range it takes two times in three."""

import random
from typing import Any

import pytest

from friday.core.settings import EstimateSettings
from friday.estimate.durations import guess_length
from friday.estimate.size import size_of

EST = EstimateSettings()


def timed(
    title: str, minutes: int, preset: str = "Assignment", area: str | None = None, said: str = ""
) -> dict[str, Any]:
    """`said`: its whole title, with its numbers."""
    return {"norm_title": title, "actual_minutes": minutes, "preset": preset, "area": area, "title": said, "notes": ""}


def guess(title: str, past: list[dict[str, Any]], usual: int | None = 120, area: str | None = None, said: str = "",
          notes: str = "") -> Any:  # fmt: skip
    """`past` as it's kept: newest first."""
    kinds = {"Reading": 60, "Habit": 30} | ({"Assignment": usual} if usual else {})
    return guess_length(title, area, "Assignment", kinds, past, EST, size_of(said, notes))


def test_nothing_timed_is_the_kinds_usual_length() -> None:
    found = guess("problem set 1", [])
    assert found.minutes == 120
    low, high = found.detail.pop("range")
    assert found.detail == {"method": "usual", "like": 0} and low < 90 and high > 180


def test_nothing_like_it_is_what_that_kind_takes_you() -> None:
    past = [timed(x, 30) for x in ("essay", "lab report", "email dean", "poster", "quiz fixes")]
    found = guess("problem set 1", past)
    assert (found.detail["method"], found.detail["like"]) == ("kind", 0) and 30 < found.minutes < 105
    another = [r | {"preset": "Reading", "actual_minutes": 15} for r in past]  # as far under what's usual for Readings
    assert found.minutes < guess("problem set 1", another).minutes < 120, "your own kind says more than your pace"


def test_two_of_a_kind_say_too_little_about_it() -> None:
    assert guess("problem set 1", [timed("essay", 400), timed("lab report", 500)]).detail["method"] == "usual"


def test_the_ones_like_it_pulled_a_little_toward_their_kind() -> None:
    past = [timed("chem problem set", 240)] * 5 + [timed("email dean", 60)] * 6  # the kind's middle: 60 minutes
    found = guess("chem problem set", past)
    assert 150 <= found.minutes <= 240  # nearer the ones like it
    low, high = found.detail.pop("range")
    assert low < found.minutes < high
    assert found.detail == {
        "method": "similar", "like": 5, "range_min": [240, 240], "kind_min": 60,
        "used": [{"title": "chem problem set", "minutes": 240}] * 5,
    }  # fmt: skip


def test_one_like_it_counts_but_only_so_much() -> None:
    """One that took 8 hours, of a kind that takes 2: between, not sure, and the next that takes 2 brings it back."""
    others = [timed("email dean", 40), timed("essay draft", 200), timed("poster", 90), timed("math homework", 130)]
    once = [timed("chem problem set", 480), *others]
    found, after = guess("chem problem set", once), guess("chem problem set", [timed("chem problem set", 120), *once])
    assert 180 <= found.minutes <= 360 and found.detail["range"][0] <= 180 and found.detail["range"][1] >= 480
    assert after.minutes <= 225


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
    assert (
        guess("problem set 4", past, area="CHEM 2090").minutes
        > 1.5 * guess("problem set 4", past, area="MATH 1910").minutes
    )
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
    assert guess("cs demo", [timed("cs demo", 90, preset="Side project")], usual=None).minutes == 90


@pytest.mark.parametrize("seed", range(40))
def test_any_history_gives_a_length_inside_what_it_was_read_from(seed: int) -> None:
    rng = random.Random(seed)
    names = ["chem problem set", "math homework", "essay draft", "email dean", "cs design doc"]
    kinds = ["Assignment", "Reading"]
    past = [timed(rng.choice(names), rng.randint(1, 900), rng.choice(kinds)) for _ in range(rng.randint(0, 30))]
    found = guess(rng.choice(names), past)
    seen = [120, *(r["actual_minutes"] for r in past)]
    low, high = found.detail["range"]
    assert found.minutes % 15 == low % 15 == high % 15 == 0 and 15 <= low <= found.minutes <= high
    assert min(seen) / 1.5 <= found.minutes < 1.5 * max(seen) + 15
    assert found.detail["like"] <= EST.k


# ---- its size, and how sure (24 Dec, change 7) ----


def test_a_longer_problem_set_is_longer_with_nothing_timed() -> None:
    four, sixteen = (guess("problem set", [], said=f"Problem set 3, problems 1-{n}") for n in (4, 16))
    assert four.minutes == 60 and sixteen.minutes == 240
    assert sixteen.detail["method"] == "size" and sixteen.detail["size"] == {"problems": 16}


def test_what_you_timed_counts_by_its_size() -> None:
    """Eight problems took two hours three times: sixteen aren't two hours too."""
    past = [timed("problem set", 120, said=f"Problem set {n}, problems 1-8") for n in (1, 2, 3)]
    same = guess("problem set", past, said="Problem set 4, problems 1-8")
    double = guess("problem set", past, said="Problem set 4, problems 1-16")
    assert same.minutes == 120 and double.minutes == 240
    assert double.detail["method"] == "similar" and double.detail["like"] == 3


def test_its_notes_say_its_size_when_its_title_doesnt() -> None:
    assert guess("problem set", [], notes="Do problems 1-16 of section 4.2").detail["size"] == {"problems": 16}


def test_the_range_is_narrower_the_more_you_timed_that_took_as_long() -> None:
    def width(n: int) -> float:
        low, high = guess("chem problem set", [timed("chem problem set", 240)] * n).detail["range"]
        return high / low

    assert width(12) < width(3) < width(0)


def test_only_what_this_kind_starts_from_changes_with_its_size() -> None:
    """An old one kept without its title (its to-do deleted) still counts, from its kind's usual length."""
    gone = [
        {
            "norm_title": "problem set",
            "actual_minutes": 240,
            "preset": "Assignment",
            "area": None,
            "title": None,
            "notes": None,
        }
    ] * 5
    assert guess("problem set", gone).minutes > 180


# ---- why, as the details say it (24 Dec, change 7: "and your last two problem sets ran over") ----


def test_with_a_size_it_says_how_those_like_it_ran_against_theirs() -> None:
    past = [timed("chem problem set", 160, said="Chem problem set 3: problems 1-8"), timed("chem problem set", 200)]
    found = guess("chem problem set", past, said="Chem problem set 4: problems 1-8").detail
    assert found["size"] == {"problems": 8} and found["like"] == 2
    assert found["over"] == round(((160 / 120) * (200 / 120)) ** 0.5, 2)  # eight of 15 minutes, and a kind's usual 2h


def test_one_over_and_one_under_say_neither() -> None:
    past = [timed("chem problem set", 160), timed("chem problem set", 80)]
    assert "over" not in guess("chem problem set", past, said="problems 1-8").detail


def test_with_a_size_and_nothing_like_it_it_says_how_many_you_timed() -> None:
    past = [timed("essay draft", 160), timed("lab report", 80)]
    assert guess("chem problem set", past, said="problems 1-8").detail["timed"] == 2
    assert "timed" not in guess("chem problem set", [], said="problems 1-8").detail


def test_without_a_size_those_like_it_say_it_themselves() -> None:
    found = guess("chem problem set", [timed("chem problem set", 240)] * 3).detail
    assert "over" not in found and "timed" not in found
