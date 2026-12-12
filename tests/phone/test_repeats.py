"""A calendar's repeat read into the parts the phone draws (core/repeats.py; 11 Dec, "do the proper fix" for the
calendar years ahead), and tests/phone/repeats.json, which the phone's drawing is held to, current."""

import json

import pytest

from friday.core import repeats
from tests.phone.repeats import FILE, made


def test_the_phones_file_is_current() -> None:
    assert json.loads(FILE.read_text()) == made(), "remake it: PYTHONPATH=src:. uv run python -m tests.phone.repeats"


@pytest.mark.parametrize(
    ("rule", "drawn"),
    [
        ("FREQ=WEEKLY;BYDAY=TU,TH", True),
        ("FREQ=MONTHLY;BYDAY=-1FR", True),
        ("FREQ=YEARLY;BYMONTH=11;BYDAY=4TH", True),
        ("FREQ=MONTHLY;BYMONTHDAY=-1,15", True),
        ("RRULE:FREQ=DAILY;INTERVAL=3;COUNT=9", True),
        ("FREQ=YEARLY;BYDAY=20MO", False),  # the 20th Monday of the year: no month to count in
        ("FREQ=WEEKLY;BYDAY=2TU", False),  # a numbered weekday in a week
        ("FREQ=MONTHLY;BYDAY=6TU", False),
        ("FREQ=MONTHLY;BYSETPOS=-1;BYDAY=MO,TU,WE,TH,FR", False),  # the last weekday: a part the phone doesn't know
        ("FREQ=HOURLY", False),
        ("FREQ=WEEKLY;INTERVAL=0", False),
        ("FREQ=WEEKLY;INTERVAL=x", False),
        ("FREQ=MONTHLY;BYMONTHDAY=32", False),
        ("FREQ=YEARLY;BYMONTH=13", False),
        ("FREQ=WEEKLY;BYDAY=XX", False),
        ("FREQ=WEEKLY;WKST=XX", False),
        ("FREQ=MONTHLY;BYDAY=+TU", True),  # a weekday with its sign alone: every one
        ("FREQ=YEARLY;BYMONTH=1,12", True),  # January and December: the months' ends
        ("FREQ=MONTHLY;BYMONTHDAY=31,-31", True),
        ("FREQ=MONTHLY;BYDAY=5FR,-5FR", True),  # a fifth Friday, from either end
        ("FREQ=YEARLY;BYDAY=2MO", False),  # a numbered weekday with no month to count it in
        ("FREQ=YEARLY;BYMONTH=0", False),
    ],
)
def test_the_phone_draws_the_parts_it_knows(rule: str, drawn: bool) -> None:
    assert repeats.drawable(repeats.parse(rule)) is drawn
    assert (repeats.for_phone(rule, "2026-09-01T19:00", "America/New_York") is not None) is drawn


def test_an_end_is_a_local_time() -> None:
    tz = "America/New_York"
    assert repeats.until_local("20280301", tz) == "2028-03-01T23:59"  # a date: after that day
    assert repeats.until_local("20280301T045959Z", tz) == "2028-02-29T23:59"  # UTC, in your zone
    assert repeats.until_local("20280301T090000", tz) == "2028-03-01T09:00"  # as written


def test_a_count_becomes_its_last_time() -> None:
    parts = repeats.parse("FREQ=WEEKLY;BYDAY=FR;COUNT=3")
    assert repeats.last_time(parts, "2026-09-04T15:00") == "2026-09-18T15:00"
    assert repeats.last_time(repeats.parse("FREQ=WEEKLY"), "2026-09-04T15:00") is None
    phone = repeats.for_phone("FREQ=WEEKLY;BYDAY=FR;COUNT=3", "2026-09-04T15:00", "America/New_York")
    assert phone is not None and phone["until"] == "2026-09-18T15:00" and "count" not in phone


def test_the_parts_the_phone_gets() -> None:
    assert repeats.for_phone("FREQ=MONTHLY;INTERVAL=2;BYDAY=2TU,-1FR;WKST=SU", "2026-09-08T18:30", "UTC") == {
        "freq": "MONTHLY", "interval": 2, "by_day": ["2TU", "-1FR"], "by_month_day": [], "by_month": [],
        "until": None, "wkst": "SU",
    }  # fmt: skip


def test_times_keep_the_wall_clock_across_the_clocks_changing_and_leave_out_whats_gone() -> None:
    parts = repeats.parse("FREQ=WEEKLY;BYDAY=SU")
    found = repeats.times(parts, "2026-10-25T19:00", "America/New_York", "2026-10-25T00:00", "2026-11-16T00:00",
                          {"2026-11-08T19:00"})  # fmt: skip
    assert found == ["2026-10-25T19:00", "2026-11-01T19:00", "2026-11-15T19:00"]  # 7pm after 1 November too


def test_an_end_in_utc_is_in_your_zone_not_the_machines() -> None:
    assert repeats.until_local("20280301T045959Z", "Asia/Tokyo") == "2028-03-01T13:59"


def test_its_ends_are_its_own_times() -> None:
    """A time exactly where drawing starts is drawn; an end exactly on a time keeps it; a count of none is its first."""
    parts = repeats.parse("FREQ=WEEKLY;BYDAY=TU;UNTIL=20260915T190000")
    tz = "America/New_York"
    assert repeats.times(parts, "2026-09-01T19:00", tz, "2026-09-01T19:00", "2026-10-01T00:00") == [
        "2026-09-01T19:00", "2026-09-08T19:00", "2026-09-15T19:00"]  # fmt: skip
    assert repeats.last_time(repeats.parse("FREQ=WEEKLY;COUNT=0"), "2026-09-01T19:00") == "2026-09-01T19:00"
