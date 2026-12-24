"""Lines the add box read as something else, and saved so (24 Dec, the audit): counts taken for dates, "tonight" at 8
this morning, days as a timetable writes them, a length in words, a weekday of next week, a repeat's end typed before
the repeat. Each is read as meant, or stays in the title. Now: Thursday 24 Dec 2026, 2pm, unless said."""

from datetime import datetime

import pytest

from friday.core.presets import DEFAULT_PRESETS
from friday.core.quickadd import ParseResult, parse

THURSDAY = datetime(2026, 12, 24, 14, 0)
MAY = datetime(2027, 5, 11, 14, 0)


def read(text: str, now: datetime = THURSDAY) -> ParseResult:
    return parse(text, now, areas=["Biology"], presets=DEFAULT_PRESETS)


def quick(text: str, now: datetime = THURSDAY) -> dict:
    return read(text, now).fields


def due(text: str, now: datetime = THURSDAY) -> tuple[str, str | None]:
    fields = quick(text, now)
    assert "start_local" not in fields and "rrule" not in fields, fields
    return fields["title"], fields.get("due_local")


def event(text: str, now: datetime = THURSDAY) -> tuple[str, str | None, str | None]:
    fields = quick(text, now)
    return fields["title"], fields.get("start_local"), fields.get("end_local")


# Numbers of things, not a day of January.


@pytest.mark.parametrize("now", [THURSDAY, MAY])
@pytest.mark.parametrize(
    "text",
    [
        "finish 1/2 of essay",
        "read 2/3 of the book",
        "buy 2-3 lemons",
        "wash 1-2 loads",
        "bake 1/2 loaves",
        "call 10-12 parents",
        "unit 1-3 review",
        "unit 1/2 review",
        "watch season 1-2",
        "part 1/3",
        "module 1/2",
        "read act 1-2",
        "review weeks 1-3",
        "week 1-3 notes",
        "hw 1-3",
        "lab 1-2",
        "problem set 1-2",
        "homework 3-4",
        "read page 1/2",
    ],
)
def test_two_numbers_of_things_stay_in_the_title(text: str, now: datetime) -> None:
    """ "Finish 1/2 of essay" was "finish of essay", due January 2."""
    assert due(text, now) == (text, None)


@pytest.mark.parametrize(
    ("text", "title", "day"),
    [
        ("groceries 1-2", "groceries", "2027-01-02"),
        ("1-2 groceries", "groceries", "2027-01-02"),
        ("return books 1-5", "return books", "2027-01-05"),
        ("dentist 1/4", "dentist", "2027-01-04"),
        ("dentist 1/4 call first", "dentist call first", "2027-01-04"),
        ("essay due 1/2", "essay", "2027-01-02"),
        ("hw due 1-3", "hw", "2027-01-03"),
        ("lab 1/5", "lab", "2027-01-05"),
        ("hw 1-30", "hw", "2027-01-30"),
        ("lab 01-03", "lab", "2027-01-03"),
        ("send 1/15 invoices", "send invoices", "2027-01-15"),
        ("buy 1-2 groceries", "buy groceries", "2027-01-02"),
    ],
)
def test_a_day_is_still_a_day(text: str, title: str, day: str) -> None:
    assert due(text) == (title, f"{day}T23:59")


def test_half_an_essay_in_may_is_not_due_next_january() -> None:
    assert due("finish 1/2 essay", MAY) == ("finish 1/2 essay", None)
    assert due("dentist on 1/4", MAY) == ("dentist", "2028-01-04T23:59")
    assert due("dentist 1/4", MAY) == ("dentist", "2028-01-04T23:59")
    assert event("dentist 1/4 3pm", MAY)[1] == "2028-01-04T15:00"


def test_a_lab_at_a_time_is_on_its_day() -> None:
    assert event("lab 1-2 3pm")[:2] == ("lab", "2027-01-02T15:00")


# Words read as a day, then a due that says another: they're the title's.


@pytest.mark.parametrize(
    ("text", "title"),
    [
        ("hw 1-3 due fri", "hw 1-3"),
        ("lab 1-2 due fri", "lab 1-2"),
        ("problem set 1-2 due fri", "problem set 1-2"),
        ("read act 1-2 due fri", "read act 1-2"),
        ("module 1/2 due fri", "module 1/2"),
        ("finish 2/3 of pset due fri", "finish 2/3 of pset"),
        ("form 1/9 due fri", "form 1/9"),
        ("worksheet 1/9 by fri", "worksheet 1/9"),
        ("sat groceries due fri", "sat groceries"),
        ("essay fri by 5pm", "essay"),  # the due's own day
        ("essay fri due friday", "essay"),  # the same day twice
    ],
)
def test_a_due_said_later_gives_the_first_day_back_to_the_title(text: str, title: str) -> None:
    """ "Hw 1-3 due fri" was saved as "hw": which one it was, gone."""
    got, day = due(text)
    assert (got, (day or "")[:10]) == (title, "2026-12-25")


def test_so_does_a_due_that_repeats() -> None:
    fields = quick("form 1/9 due every friday")
    assert (fields["title"], fields["rrule"]) == ("form 1/9", "FREQ=WEEKLY;BYDAY=FR")


@pytest.mark.parametrize(
    ("text", "title", "rule", "start"),
    [
        ("yoga until jan 29 every tue 6pm", "yoga", "TU", "2026-12-29T18:00"),
        ("yoga until jan 29 tuesdays 6pm", "yoga", "TU", "2026-12-29T18:00"),
        ("until jan 29 yoga every tue 6pm", "yoga", "TU", "2026-12-29T18:00"),
        ("yoga until jan 29 mon-tue 6pm", "yoga", "MO,TU", "2026-12-28T18:00"),
        ("yoga 6pm until jan 29 every tue", "yoga", "TU", "2026-12-29T18:00"),
    ],
)
def test_a_repeats_end_typed_first_is_its_end(text: str, title: str, rule: str, start: str) -> None:
    """ "Yoga until jan 29 every tue 6pm" began February 2 and never ended."""
    fields = quick(text)
    assert fields["title"] == title and fields["start_local"] == start
    assert fields["rrule"] == f"FREQ=WEEKLY;BYDAY={rule};UNTIL=20270129T235959"


def test_until_with_no_repeat_reads_as_before() -> None:
    assert due("extend library loan until jan 29") == ("extend library loan until", "2027-01-29T23:59")
