"""Lines the second audit found read wrong (24 Dec): a day before its month ("8 jan"), a range whose end says no am or
pm ("9am-5"), an event at midnight, and an early breakfast. Black box: the add box's reading, on Thursday 24 Dec 2026,
2pm; glass box on the readers in core/dates.py."""

from datetime import date, datetime

import pytest

from friday.core.dates import parse_time, parse_time_range, read_date
from friday.core.presets import DEFAULT_PRESETS
from friday.core.quickadd import format_line, parse

THURSDAY = datetime(2026, 12, 24, 14, 0)
TODAY = THURSDAY.date()


def fields(text: str, now: datetime = THURSDAY) -> dict:
    return parse(text, now, presets=DEFAULT_PRESETS).fields


def event(text: str, now: datetime = THURSDAY) -> tuple[str, str | None, str | None]:
    said = fields(text, now)
    return said["title"], said.get("start_local"), said.get("end_local")


# "exam 8 jan 3pm" was today at 3pm, "8 jan" left in the title and nothing said.


@pytest.mark.parametrize(
    ("text", "title", "start"),
    [
        ("exam 8 jan 3pm", "exam", "2027-01-08T15:00"),
        ("exam 3pm 8 jan", "exam", "2027-01-08T15:00"),
        ("exam on 8 January at 3pm", "exam", "2027-01-08T15:00"),
        ("dentist wed 6 jan 9am", "dentist", "2027-01-06T09:00"),
        ("exam 8 jan 2028 3pm", "exam", "2028-01-08T15:00"),
        ("8 jan 3pm exam", "exam", "2027-01-08T15:00"),
        ("exam 8 may 3pm", "exam", "2027-05-08T15:00"),
        ("run 5 march at 9am", "run", "2027-03-05T09:00"),
        ("guest lecture 8 jan 3pm", "guest lecture", "2027-01-08T15:00"),
    ],
)
def test_a_day_before_its_month_is_that_day(text: str, title: str, start: str) -> None:
    assert event(text)[:2] == (title, start)


@pytest.mark.parametrize(
    ("text", "title", "due"),
    [
        ("rent due 1 jan", "rent", "2027-01-01T23:59"),
        ("rent due on 1 may", "rent", "2027-05-01T23:59"),
        ("groceries 2 jan", "groceries", "2027-01-02T23:59"),
        ("essay 5 may", "essay", "2027-05-05T23:59"),  # at the end of the line it's a day
        ("essay due fri 8 jan", "essay", "2027-01-08T23:59"),
        ("essay due 8 jan ~2h", "essay", "2027-01-08T23:59"),
    ],
)
def test_and_when_its_due(text: str, title: str, due: str) -> None:
    said = fields(text)
    assert (said["title"], said.get("due_local")) == (title, due) and "start_local" not in said


@pytest.mark.parametrize(
    "text",
    ["8 may come to dinner", "10 march band uniforms", "read ch 8 jan", "buy 50 jan calendars", "0 jan"],
)
def test_other_numbers_before_such_a_word_stay_in_the_title(text: str) -> None:
    said = fields(text)
    assert said["title"] == text and not {"due_local", "start_local"} & set(said)


def test_a_number_before_a_month_with_its_own_day_is_no_day() -> None:
    assert event("read ch 8 jan 3 5pm")[:2] == ("read ch 8", "2027-01-03T17:00")
    assert event("problems 8 jan 3rd 5pm")[:2] == ("problems 8", "2027-01-03T17:00")


@pytest.mark.parametrize("said", ["30 feb", "31 june", "fri 6 jan"])  # 6 Jan 2027 is a Wednesday
def test_one_that_isnt_a_day_is_said_so(said: str) -> None:
    out = parse(f"party {said} 7pm", THURSDAY, presets=DEFAULT_PRESETS)
    assert "start_local" not in out.fields and f"“{said}” isn't a day Friday knows" in out.warnings[0]


def test_the_reader_itself() -> None:
    assert read_date(["8", "jan"], 0, TODAY) == (date(2027, 1, 8), 2)
    assert read_date(["8", "jan", "2028"], 0, TODAY) == (date(2028, 1, 8), 3)
    assert read_date(["8", "may", "come"], 0, TODAY) is None
    assert read_date(["on", "8", "may", "come"], 1, TODAY) == (date(2027, 5, 8), 2)  # "on" says it's a day
    assert read_date(["8th", "jan"], 0, TODAY) == read_date(["jan", "8"], 0, TODAY) == (date(2027, 1, 8), 2)
