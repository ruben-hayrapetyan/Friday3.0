"""Kinds and courses read from titles, and the title keys and fallback ratings for skips (56)."""

import pytest

from friday.core.calendars import fallback_level, rating_key
from friday.core.guess import (
    about_an_exam,
    course_of,
    course_word,
    fallback_kind,
    guess_preset,
    subject_of,
    subjects,
    tag_in,
)

PRESETS = {"Assignment", "Reading", "Exam prep", "Project", "Errand"}


@pytest.mark.parametrize(
    ("title", "preset"),
    [
        ("MATH 2940 HW 7", "Assignment"),
        ("CS 2800 Problem Set 7", "Assignment"),
        ("pset 3", "Assignment"),
        ("PS 4 odds", "Assignment"),
        ("Chem worksheet", "Assignment"),
        ("Study guide for prelim 2", "Exam prep"),
        ("Make review sheet", "Exam prep"),
        ("Practice prelim", "Exam prep"),
        ("Math quiz prep", "Exam prep"),
        ("Prep for midterm", "Exam prep"),
        ("ECON final exam", "Exam prep"),
        # what follows an exam's name decides (9 Dec): nothing, prep, a time or a little word, and it's about the exam
        ("Quiz 3", "Exam prep"),
        ("CS 2110 Prelim 2", "Exam prep"),
        ("Midterm review", "Exam prep"),
        ("Exam review", "Exam prep"),
        ("Midterm exam", "Exam prep"),
        ("Quiz on Friday", "Exam prep"),
        ("Prelim tomorrow", "Exam prep"),
        ("Quiz tonight", "Exam prep"),
        ("Quiz Dec 12", "Exam prep"),
        ("Quiz: chapter 4", "Exam prep"),
        ("Quiz #3 (ch 5)", "Exam prep"),
        ("Prelim II", "Exam prep"),
        ("Quiz CS 2110", "Exam prep"),
        ("Study for quiz", "Exam prep"),
        # ... another word, and it's other work for the exam: schoolwork, or the kind that word says
        ("Quiz corrections", "Assignment"),
        ("Math quiz 3 corrections", "Assignment"),
        ("Midterm exam corrections", "Assignment"),
        ("Quiz corrections for the midterm", "Assignment"),
        ("Exam reflection", "Assignment"),
        ("Midterm paper", "Assignment"),
        ("Final exam project", "Project"),
        ("Exam reading", "Reading"),
        ("History essay draft", "Assignment"),
        ("Lab report 3", "Assignment"),
        ("Read chapter 7", "Reading"),
        ("Psych reading", "Reading"),
        ("Group project", "Project"),
        ("Buy groceries", None),
        ("Call mom", None),
        # "get" that fetches nothing names its kind (24 Dec, the audit)
        ("get through chapter 5", "Reading"),
        ("Get ahead on readings", "Reading"),
        ("get into the reading for psych", "Reading"),
        ("get going on lab report", "Assignment"),
        ("get caught up on psets", "Assignment"),
        ("get help with essay", "Assignment"),
        ("get feedback on essay", "Assignment"),
        ("get some feedback on my essay", "Assignment"),
        ("get chapter 5 done", "Reading"),
        # and one that does is an errand's, whatever it's called
        ("get paper", None),
        ("get lab goggles", None),
        ("get essay from printer", None),
        ("pick up reading glasses", None),
        ("", None),
    ],
)
def test_a_title_says_its_kind(title: str, preset: str | None) -> None:
    assert guess_preset(title, PRESETS) == preset


def test_only_kinds_you_have_are_guessed() -> None:
    assert guess_preset("Study guide", {"Assignment"}) is None
    assert guess_preset("Quiz corrections", {"Exam prep"}) is None  # schoolwork, but you have no Assignment
    assert guess_preset("Quiz 3", {"Assignment"}) is None


@pytest.mark.parametrize("title", ["Quiz 3", "Midterm review", "Quiz on Friday", "Prelim II", "Quiz", "quiz  "])
def test_a_title_about_an_exam_is_about_it(title: str) -> None:
    assert about_an_exam(title)


@pytest.mark.parametrize("title", ["Quiz corrections", "Midterm paper", "Buy groceries", "", "Final project"])
def test_a_title_naming_other_work_or_no_exam_isnt(title: str) -> None:
    assert not about_an_exam(title)
    assert guess_preset("pset 3", set()) is None


@pytest.mark.parametrize(
    ("title", "course"),
    [("MATH 2940 HW 7", "MATH 2940"), ("CS2110 A5", "CS 2110"), ("cs 2110 a5", None), ("Essay", None)],
)
def test_a_course_code_is_read_from_the_title(title: str, course: str | None) -> None:
    assert course_of(title) == course


def test_the_course_word_falls_back_to_the_first_word() -> None:
    assert course_word("MATH 2940 Prelim") == "math"
    assert course_word("math 2940 quiz prep") == "math"
    assert course_word("Chem quiz prep") == "chem"
    assert course_word("") == ""


@pytest.mark.parametrize(
    ("title", "level"),
    [
        ("CS 2110 Lecture", "required"),
        ("ECON Discussion", "required"),
        ("Dentist appointment", "required"),
        ("Work shift", "required"),
        ("CS 2110 Office Hours", "optional"),
        ("Poker night", "optional"),
        ("Ping pong", "optional"),
        ("Info session: Jane Street", "optional"),
        ("Dinner with Sam", "likely"),
        ("Club meeting", "likely"),
    ],
)
def test_without_the_ai_a_title_says_how_much_an_event_matters(title: str, level: str) -> None:
    assert fallback_level(title) == level


def test_a_series_shares_one_rating_key() -> None:
    assert (
        rating_key("Big Red Hacks  committee #3") == rating_key("big red hacks committee") == "big red hacks committee"
    )
    assert rating_key("  Poker Night 2 ") == "poker night"


# What a week's hours went to, when nothing has a tag (31 Oct: one "No tag" row held the whole week).
TITLES = [
    "Chem 2090 Problem Set 9 Evens",
    "Chem Chapter 13",
    "CS read Sorting",
    "Prep for CS Oral Exam",
    "Math read 16.5",
    "Prep: MATH 1920 Quiz 3",
    "Math 1920 HW9",
    "Psych website",
    "Psych 1130 WA8 draft",
    "CATC Assignment 2 PR",
    "Read Papers for CUAI",
    "Jane Street application",
    "Jane Street coding round",
    "make schedule",
    "Jump Hour",
]


def test_subjects_come_from_course_codes_capitals_and_shared_first_words() -> None:
    known = subjects(TITLES)
    assert set(known.values()) >= {"Chem", "CS", "Math", "Psych", "CATC", "CUAI", "Jane Street"}
    assert "make" not in known and "jump" not in known  # a verb, and a word one title starts with
    assert "pr" not in known and "wa" not in known  # parts of a task, not what it's for


def test_a_to_do_goes_with_its_course_spelled_as_you_mostly_spell_it() -> None:
    known = subjects(TITLES)
    assert [subject_of(t, known) for t in ("Prep: MATH 1920 Quiz 3", "Math read 16.5", "Prep for CS Oral Exam")] == [
        "Math",
        "Math",
        "CS",
    ]
    assert subject_of("Read Papers for CUAI", known) == "CUAI"
    assert subject_of("CATC Assignment 2 PR", known) == "CATC"
    assert subject_of("make schedule", known) is None


# Everyday to-dos were taken for schoolwork (the audit, 23 Dec): "ready" held "read", one word "exercise", "paper" or
# "lab" was coursework, and "prep for" anything was exam prep, which is never planned once its due has passed.
@pytest.mark.parametrize(
    "title",
    [
        "Get ready for party", "Ready the guest room", "Spread the word", "Already paid?", "Send readouts",
        "Exercise", "exercise 30 min", "Exercise 45m", "Exercise 3 times", "Morning exercise", "exercise 7am",
        "Buy paper towels", "Paper plates for the picnic", "buy paper", "Order lab goggles", "Pick up lab results",
        "Lab results", "Get paper", "grab lab coat", "Paper towels",
        "Prep for camping trip", "Meal prep for the week", "Prep for the party", "prep for work", "Prep for interview",
        "prep for trip 2027",
    ],
)  # fmt: skip
def test_an_everyday_title_is_not_schoolwork(title: str) -> None:
    assert guess_preset(title, PRESETS) is None


@pytest.mark.parametrize(
    ("title", "preset"),
    [
        ("Read", "Reading"), ("READING", "Reading"), ("Readings week 3", "Reading"), ("Chapters 4-5", "Reading"),
        ("Ch. 5", "Reading"), ("Get the reading done", "Reading"),
        ("Exercise 5", "Assignment"), ("Exercise 3.2", "Assignment"), ("exercise #4", "Assignment"),
        ("Exercises", "Assignment"), ("Chem exercises 1-10", "Assignment"),
        ("Paper", "Assignment"), ("Paper on Kant", "Assignment"), ("Lab", "Assignment"), ("Lab 4", "Assignment"),
        ("Lab writeup", "Assignment"), ("Get paper done", "Assignment"), ("Finish history paper", "Assignment"),
        ("Lab due Friday", "Assignment"),
        ("Prep for midterm", "Exam prep"), ("Prep for finals", "Exam prep"), ("Prep for chem test", "Exam prep"),
        ("prep for MATH 2940", "Exam prep"), ("Prep for tomorrow's quiz", "Exam prep"), ("Quiz prep", "Exam prep"),
        ("Prep for CS Oral Exam", "Exam prep"),
    ],
)  # fmt: skip
def test_schoolwork_is_still_read_from_its_title(title: str, preset: str) -> None:
    assert guess_preset(title, PRESETS) == preset


# "File FAFSA 2027" made a tag "FAFSA 2027" and an Assignment: four digits after capitals may be a year
@pytest.mark.parametrize("title", ["File FAFSA 2027", "AAA 2027 dues", "WWDC 2026 talk", "Renew ID 2025"])
def test_a_year_after_capitals_is_not_a_course(title: str) -> None:
    assert course_of(title, year=2026) is None
    assert fallback_kind(title, True, PRESETS | {"Task"}, year=2026) == "Task"


def test_a_course_numbered_like_a_year_is_one_once_it_has_its_tag() -> None:
    assert course_of("CS 2027 HW 1", year=2026, tags=["cs2027"]) == "CS 2027"
    assert fallback_kind("CS 2027 quizlet", True, PRESETS | {"Task"}, year=2026, tags=["CS 2027"]) == "Assignment"
    assert course_of("CS 2110 HW 1", year=2026) == "CS 2110"
    assert course_of("MATH 2024 HW 1", year=2026) == "MATH 2024"  # two years ago: no year you'd plan for


# --- a tag from its name alone (25 Dec, the user: "yes but again, classes might not be the only thing this is used for
# so be careful with this") -------------------------------------------------------------------------------------------

TAGS = ["CHEM 2090", "MATH 2940", "Gym", "Home", "ACME redesign", "US 1010", "Chores"]


@pytest.mark.parametrize(
    "title", ["CHEM problems 1-8", "Read CHEM ch 4", "lab report (CHEM)", "CHEM: problem set", "CHEM"]
)
def test_a_tag_that_is_a_name_and_a_number_is_known_by_its_name(title: str) -> None:
    assert tag_in(title, TAGS) == "CHEM 2090"


@pytest.mark.parametrize(
    ("title", "tags"),
    [
        ("CHEM problems 1-8", ["CHEM 2090", "CHEM 3570"]),  # which of the two?
        ("CHEM problems 1-8", ["CHEM 2090", "Chem club"]),
        ("CHEM problems 1-8", ["CHEM 2090", "chem"]),
        ("CHEM 3570 lab", TAGS),  # another course's own code
        ("CHEM3570 lab", TAGS),
        ("Chem problems 1-8", TAGS),  # a word like any other, unless it's written as the tag is
        ("chemistry set for Leo", TAGS),
        ("CHEMISTRY notes", TAGS),
        ("ALCHEM reading", TAGS),
        ("ACME invoice", TAGS),  # a tag of words is known by all of them
        ("Home insurance", TAGS),
        ("Gym shoes", TAGS),
        ("US visa form", TAGS),  # what anyone writes in capitals
        ("Call IT about the laptop", ["IT 1010"]),
        ("RETURN THE CHEM GOGGLES", TAGS),  # a line all in capitals says nothing by them
        ("Groceries", TAGS),
        ("", TAGS),
        ("CHEM problems 1-8", []),
    ],
)
def test_and_never_guessed_at(title: str, tags: list[str]) -> None:
    assert tag_in(title, tags) is None


def test_two_names_in_a_line_are_neither() -> None:
    assert tag_in("Print CHEM and MATH notes", TAGS) is None
    assert tag_in("CHEM notes for the CHEM lab", TAGS) == "CHEM 2090"


def test_a_tag_that_isnt_a_course_works_the_same() -> None:
    """A client by year, a team by number: nothing here is about school, and nothing but the tag is read from it."""
    assert tag_in("Invoice for ACME", ["ACME 2027", "Gym"]) == "ACME 2027"
    assert tag_in("Pack kit for BSA", ["BSA 114"]) == "BSA 114"
    assert fallback_kind("Invoice for ACME", True, PRESETS | {"Task"}, year=2026, tags=["ACME 2027"]) == "Task"
