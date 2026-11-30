"""Close to the exam's date is close to the exam (30 Nov, the user's rule "put prep for exams close to the actual exam
date" was saved for exam prep named "actual", "exam" and "date", which none is, so it held nothing and the Rules page
said it was kept). Words for the exam itself, its day, date or time, said with "actual", "real", "exact" or
"scheduled", are the exam; a named one ("the math quiz") still picks its own prep."""

import re

import pytest

from friday.core.rule_text import Reading, read, sentence, spec

EXAM_PREP = Reading("close", "exam prep", events=None, before_min=None)


@pytest.mark.parametrize(
    "text",
    [
        "put prep for exams close to the actual exam date",
        "put prep for exams close to the exam date",
        "exam prep as close to the actual exam as possible",
        "study for tests close to the real test date",
        "exam prep right up to the exact exam day",
        "prep for exams close to the scheduled exam",
        "exam prep as close to the actual date of the exam as possible",
        "put exam prep close to the exam's date",
        "studying as close to the actual exam date as i can",
    ],
)
def test_the_exams_date_said_any_way_is_the_exam(text: str) -> None:
    assert read(text)[0] == EXAM_PREP, text


def test_the_users_rule_covers_every_exams_prep() -> None:
    reading, strength = read("put prep for exams close to the actual exam date")
    assert reading is not None
    made = spec(reading, strength, "you:prep", [], ["Exam prep", "Reading"])
    assert made["scope"] == {"preset": "Exam prep"}  # no title filter: every exam's prep
    assert sentence(reading) == "Exam prep as close to the exam as possible"


@pytest.mark.parametrize(
    ("text", "named", "yes", "no"),
    [
        ("prep for the math quiz close to the quiz date", "math quiz", "Prep: Math 1920 Quiz 3", "Prep: Chem Final"),
        ("interview prep as close to the actual interview as possible", "interview", "Interview prep", "Prep: Final"),
    ],
)
def test_a_named_exam_still_picks_its_own_prep(text: str, named: str, yes: str, no: str) -> None:
    reading, strength = read(text)
    assert reading is not None and reading.events == (named,)
    (words,) = spec(reading, strength, "you:prep", [], ["Exam prep"])["scope"]["title_regex"]
    assert re.search(words, yes) and not re.search(words, no)


def test_random_ways_of_saying_the_exams_date_read_as_the_exam() -> None:
    import random

    rng = random.Random(30)
    leads = ["put prep for exams", "exam prep", "study for tests", "schedule exam prep", "prep for my exams", "study"]
    links = ["close to", "as close to {} as possible", "right up to", "closer to", "as close to {} as i can"]
    whats = ["exam", "exams", "test", "tests"]
    for _ in range(400):
        words = (rng.choice(["the", "my", ""]), rng.choice(["", "actual", "real", "exact", "scheduled"]),
                 rng.choice(whats), rng.choice(["", "date", "day"]))  # fmt: skip
        said = " ".join(w for w in words if w)
        if rng.random() < 0.3:
            said = f"the {rng.choice(['actual ', 'real ', ''])}{rng.choice(['date', 'day'])} of the {rng.choice(whats)}"
        link = rng.choice(links)
        text = f"{rng.choice(leads)} {link.format(said) if '{}' in link else f'{link} {said}'}"
        reading = read(text)[0]
        assert reading is not None and reading.kind == "close" and reading.subject == "exam prep", text
        assert reading.events is None, text  # every exam's prep, no name to match
