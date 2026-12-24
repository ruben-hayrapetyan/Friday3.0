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


# "work tomorrow 9am-5" was a to-do due that day, "9am-5" in its title and nothing said.


@pytest.mark.parametrize(
    ("said", "start", "end"),
    [
        ("9am-5", "09:00", "17:00"),
        ("9am to 5", "09:00", "17:00"),
        ("from 9am to 5", "09:00", "17:00"),
        ("between 9am and 5", "09:00", "17:00"),
        ("10:30-12", "10:30", "12:00"),
        ("9:30-11", "09:30", "11:00"),
        ("noon-1", "12:00", "13:00"),
        ("9am-12", "09:00", "12:00"),
        ("4:30-6", "16:30", "18:00"),
        ("11am-1", "11:00", "13:00"),
        ("8pm-10", "20:00", "22:00"),
    ],
)
def test_an_end_with_no_am_or_pm_is_the_next_such_hour(said: str, start: str, end: str) -> None:
    assert event(f"work fri {said}") == ("work", f"2026-12-25T{start}", f"2026-12-25T{end}")
    assert parse(format_line(fields(f"work fri {said}")), THURSDAY, presets=DEFAULT_PRESETS).fields["end_local"] == (
        f"2026-12-25T{end}"
    )


@pytest.mark.parametrize("said", ["1:15-1", "6:30-5"])
def test_over_midnight_only_from_a_time_that_says_pm(said: str) -> None:
    """Until 24 Dec "10pm-1" and "8pm-12" were here too; the user chose to read them past midnight
    (test_quickadd_hours_and_work.py). A start that says no half of the day still isn't guessed so far."""
    assert parse_time_range(said) is None and "start_local" not in fields(f"party fri {said}")
    assert parse_time_range("10pm-1am") == parse_time_range("10pm-1") == (22 * 60, 25 * 60)


@pytest.mark.parametrize("text", ["work 9-5", "work 9 to 5", "problems 10-20", "gym 9am-13", "email 9am to 5 people"])
def test_two_bare_numbers_or_a_count_are_no_range(text: str) -> None:
    said = fields(text)
    assert said.get("end_local") is None or "T10:00" in said["end_local"]  # "gym 9am" with an hour assumed at most
    assert not str(said.get("end_local")).endswith("T17:00")


def test_the_range_reader_itself() -> None:
    assert parse_time_range("9am-5") == (9 * 60, 17 * 60)
    assert parse_time_range("9-5") is None and parse_time_range("9am-13") is None and parse_time_range("9am-0") is None


# "party at midnight" was 11:59pm to 12:59am.


@pytest.mark.parametrize(
    ("text", "start", "end"),
    [
        ("party at midnight", "2026-12-25T00:00", "2026-12-25T01:00"),
        ("party fri at midnight", "2026-12-26T00:00", "2026-12-26T01:00"),  # the end of Friday
        ("party fri@midnight", "2026-12-26T00:00", "2026-12-26T01:00"),
        ("party dec 31 at midnight 2h", "2027-01-01T00:00", "2027-01-01T02:00"),
        ("party midnight fri", "2026-12-26T00:00", "2026-12-26T01:00"),
        ("fri party at midnight", "2026-12-26T00:00", "2026-12-26T01:00"),
        ("party fri 11:59pm", "2026-12-25T23:59", "2026-12-26T00:59"),  # that minute, as typed
        ("party fri from midnight to 2am", "2026-12-25T00:00", "2026-12-25T02:00"),
    ],
)
def test_an_event_at_midnight_starts_as_the_day_ends(text: str, start: str, end: str) -> None:
    assert event(text) == ("party", start, end)
    assert event(format_line(fields(text)))[1:] == (start, end)


def test_a_due_at_midnight_is_still_the_end_of_its_day() -> None:
    assert fields("essay due fri midnight")["due_local"] == "2026-12-25T23:59"
    assert parse_time("midnight") == 23 * 60 + 59


# "breakfast tomorrow 6:30" was in the evening.


@pytest.mark.parametrize(
    ("text", "start", "end"),
    [
        ("breakfast tomorrow 6:30", "release_local 2026-12-25T06:30", "due_local 2026-12-25T07:30"),
        ("breakfast with Sam tomorrow 6:30", "start_local 2026-12-25T06:30", "end_local 2026-12-25T07:30"),
        ("breakfast 5:45-7:00 fri", "release_local 2026-12-25T05:45", "due_local 2026-12-25T07:00"),
        ("breakfast with Sam fri 6:30pm", "start_local 2026-12-25T18:30", "end_local 2026-12-25T19:30"),  # as typed
        ("breakfast with Sam fri 18:30", "start_local 2026-12-25T18:30", "end_local 2026-12-25T19:30"),
        ("gym with Sam fri 6:30", "start_local 2026-12-25T18:30", "end_local 2026-12-25T19:30"),
        ("dinner with Sam fri 6:30", "start_local 2026-12-25T18:30", "end_local 2026-12-25T19:30"),
    ],
)
def test_breakfast_is_in_the_morning(text: str, start: str, end: str) -> None:
    said = fields(text)
    for name, value in (s.split() for s in (start, end)):
        assert said[name] == value
    assert parse(format_line(said), THURSDAY, presets=DEFAULT_PRESETS).fields == said
