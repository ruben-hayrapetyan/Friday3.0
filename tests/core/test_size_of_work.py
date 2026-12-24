"""How much work an assignment's own words say it is (estimate/size.py; change 7, 24 Dec): counted on your computer."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from friday.estimate.size import counted, size_of


@pytest.mark.parametrize(
    ("said", "parts"),
    [
        ("Problems 1-8", {"problems": 8}),
        ("problems 1–8, 12 and 15", {"problems": 10}),
        ("8 problems", {"problems": 8}),
        ("eight problems", {"problems": 8}),
        ("HW: exercises 3.1, 3.4, 3.7", {"problems": 3}),
        ("exercises 3.1-3.9", {"problems": 9}),
        ("Do questions 2a, 2b and 5", {"problems": 3}),
        ("read pp. 40-72", {"pages": 33}),
        ("Read pages 40 to 72", {"pages": 33}),
        ("p. 12", {"pages": 1}),
        ("a 5-page paper", {"pages": 5}),
        ("5-7 page paper", {"pages": 6}),
        ("1500 word essay", {"words": 1500}),
        ("1,500 words", {"words": 1500}),
        ("Read ch. 4 and 5", {"chapters": 2}),
        ("Ch 4-6", {"chapters": 3}),
        ("20 slides", {"slides": 20}),
        ("two proofs and 6 problems", {"proofs": 2, "problems": 6}),
        ("Read ch. 3, then problems 1-10", {"chapters": 1, "problems": 10}),
    ],
)
def test_it_counts_what_the_words_count(said: str, parts: dict[str, float]) -> None:
    assert counted(said) == parts


@pytest.mark.parametrize(
    "said",
    ["Problem set 8", "PSET 11", "Essay 2", "Lab 9 report", "CS 2110 A4", "Meet at 4", "Midterm 2", "MATH 1920 HW10",
     "Week 3 discussion", "Pay 40 dollars", "", "Chapter 4 quiz",
     "Ch. 5 homework", "Discuss the problem", "Page the doctor", "a word of thanks"],
)  # fmt: skip
def test_a_name_with_a_number_counts_nothing(said: str) -> None:
    assert counted(said) == {} and size_of(said) is None


def test_its_title_goes_before_its_notes_and_notes_count_when_it_says_nothing() -> None:
    assert size_of("Problems 1-4", "problems 1-40").parts == (("problems", 4.0),)
    assert size_of("PSET 4", "Do problems 1-8 and read pp. 10-19.").parts == (("problems", 8.0), ("pages", 10.0))


def test_a_page_to_write_takes_longer_than_one_to_read() -> None:
    assert size_of("Write a 5-page paper").minutes > 5 * size_of("Read 5 pages").minutes


def test_more_of_the_same_is_never_less_work() -> None:
    sizes = [size_of(f"{n} problems").minutes for n in range(1, 60)]
    assert sizes == sorted(sizes)


def test_a_year_or_a_price_isnt_a_size() -> None:
    assert size_of("Read the 2026 report") is None
    assert size_of("problems 1-90000") is None


@given(st.text(max_size=300), st.text(max_size=300))
def test_anything_can_be_read_and_a_size_is_minutes_a_person_could_spend(title: str, notes: str) -> None:
    size = size_of(title, notes)
    assert size is None or 0 < size.minutes < 60 * 24 * 14
