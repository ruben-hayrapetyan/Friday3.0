"""A reading the user chose on 24 Dec: "party fri 10pm-1" ends at 1am. Black box: the add box's reading, on Thursday 24
Dec 2026, 2pm; glass box on the range reader in core/dates.py. What it must leave alone is here too."""

from datetime import datetime, timedelta

import pytest

from friday.core.dates import parse_time_range
from friday.core.presets import DEFAULT_PRESETS
from friday.core.quickadd import format_line, parse

THURSDAY = datetime(2026, 12, 24, 14, 0)


def fields(text: str) -> dict:
    return parse(text, THURSDAY, areas=["Biology"], presets=DEFAULT_PRESETS).fields


def event(text: str) -> tuple[str, str | None, str | None]:
    said = fields(text)
    return said["title"], said.get("start_local"), said.get("end_local")


# 1. "party fri 10pm-1": a range with a pm start and an end that says no am or pm ends at the first such time after it,
# past midnight when that's where it is.


@pytest.mark.parametrize(
    ("said", "start", "end"),
    [
        ("10pm-1", "25T22:00", "26T01:00"),
        ("10pm-1:30", "25T22:00", "26T01:30"),
        ("9:30pm-12", "25T21:30", "26T00:00"),
        ("8pm-12", "25T20:00", "26T00:00"),
        ("10pm-12:30", "25T22:00", "26T00:30"),
        ("10pm to 1", "25T22:00", "26T01:00"),
        ("from 10pm until 1", "25T22:00", "26T01:00"),
        ("between 10pm and 1", "25T22:00", "26T01:00"),
        ("10 PM - 1", "25T22:00", "26T01:00"),
        ("22:00-1", "25T22:00", "26T01:00"),
        ("7pm-7", "25T19:00", "26T07:00"),  # a night shift: twelve hours at most
        ("8pm-8", "25T20:00", "26T08:00"),
        # as they were
        ("10pm-1am", "25T22:00", "26T01:00"),
        ("9pm-11", "25T21:00", "25T23:00"),
        ("8pm-10:15", "25T20:00", "25T22:15"),
        ("1pm-3", "25T13:00", "25T15:00"),
        ("12pm-1", "25T12:00", "25T13:00"),
        ("11am-1", "25T11:00", "25T13:00"),
        ("11-1pm", "25T11:00", "25T13:00"),
        ("9am-9", "25T09:00", "25T21:00"),
        ("9am-5", "25T09:00", "25T17:00"),
        ("3pm-04:00", "25T15:00", "25T16:00"),
    ],
)
def test_a_range_from_the_evening_ends_after_midnight(said: str, start: str, end: str) -> None:
    """ "Party fri 10pm-1" was a to-do due Friday called "party 10pm-1"."""
    text = f"party fri {said}"
    assert event(text) == ("party", f"2026-12-{start}", f"2026-12-{end}")
    assert event(format_line(fields(text)))[1:] == (f"2026-12-{start}", f"2026-12-{end}")


def test_so_does_one_that_repeats_and_a_meals() -> None:
    said = fields("band every fri 10pm-1")
    assert (said["title"], said["rrule"]) == ("band", "FREQ=WEEKLY;BYDAY=FR")
    assert (said["start_local"], said["end_local"]) == ("2026-12-25T22:00", "2026-12-26T01:00")
    dinner = fields("dinner 10pm-1")
    assert (dinner["release_local"], dinner["due_local"]) == ("2026-12-24T22:00", "2026-12-25T01:00")


@pytest.mark.parametrize("said", ["1:15-1", "6:30-5", "10-1", "noon-12", "9am-13", "10pm-13", "5pm-3pm", "2pm-noon"])
def test_a_range_that_doesnt_say_it_starts_in_the_evening_is_left(said: str) -> None:
    assert parse_time_range(said) is None


def test_nor_does_an_end_on_a_24_hour_clock_change() -> None:
    assert parse_time_range("13:30-12:00") is None  # noon, before it starts
    assert parse_time_range("22:00-6:00") == (22 * 60, 30 * 60)


def test_the_range_reader_itself() -> None:
    assert parse_time_range("10pm-1") == parse_time_range("10pm-1am") == (22 * 60, 25 * 60)
    assert parse_time_range("8pm-12") == parse_time_range("8pm-midnight") == (20 * 60, 24 * 60)
    assert parse_time_range("9pm-11") == (21 * 60, 23 * 60)


@pytest.mark.parametrize("text", ["email 10pm to 5 people", "email 9pm to 1 friends"])
def test_a_count_after_a_time_is_no_end(text: str) -> None:
    start = fields(text)["start_local"]
    assert datetime.fromisoformat(fields(text)["end_local"]) - datetime.fromisoformat(start) == timedelta(hours=1)
