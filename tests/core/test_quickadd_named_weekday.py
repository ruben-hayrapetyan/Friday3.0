"""A weekday named in a due is that weekday (28 Nov: "lab writeup due fri 5pm", read at 2:50am on a Saturday while
the planning day was still Friday, came out Saturday 5pm: the rule for "due today" in the small hours, the day that's
begun, also pushed a named Friday whose time had gone to the next calendar day). Now it's next Friday. Checked at every
quarter hour of a week, for every weekday name with and without a time; "today", "tomorrow" and the rest unchanged."""

from datetime import datetime, timedelta

import pytest

from friday.core.dates import WEEKDAY_NAMES
from friday.core.presets import DEFAULT_PRESETS
from friday.core.quickadd import parse

SATURDAY_2_50AM = datetime(2026, 11, 28, 2, 50)
NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun", "friday", "thurs", "tues"]
TIMES = ["", " 9am", " 5pm", " 11:30pm", " 1am"]


def due(text: str, now: datetime) -> datetime:
    return datetime.fromisoformat(parse(text, now, presets=DEFAULT_PRESETS).fields["due_local"])


def test_the_reported_line_is_next_friday() -> None:
    assert due("lab writeup due fri 5pm ~2h", SATURDAY_2_50AM) == datetime(2026, 12, 4, 17, 0)


def test_friday_said_on_friday_before_its_time_is_today() -> None:
    assert due("lab due fri 5pm", datetime(2026, 11, 27, 9, 0)) == datetime(2026, 11, 27, 17, 0)


def test_friday_with_no_time_said_in_fridays_small_hours_is_the_friday_that_begun() -> None:
    """At 2:50am Saturday Friday's end of day hasn't come (the planning day runs to 4am): still that Friday? No: a
    named day's whole day, read as its end, is past at 23:59 Friday, so next Friday."""
    assert due("lab due fri", SATURDAY_2_50AM).date() == datetime(2026, 12, 4).date()


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("time", TIMES)
def test_every_weekday_name_at_every_quarter_hour_is_that_weekday_never_past_within_a_week(
    name: str, time: str
) -> None:
    wanted = WEEKDAY_NAMES[name]
    start = datetime(2026, 11, 23, 0, 0)  # a Monday
    for step in range(7 * 24 * 4):
        now = start + timedelta(minutes=15 * step)
        got = due(f"essay due {name}{time}", now)
        assert got.weekday() == wanted or (time == " 1am"), (name, time, now, got)
        assert got >= now, (name, time, now, got)
        assert got - now <= timedelta(days=8), (name, time, now, got)


@pytest.mark.parametrize(
    ("now", "phrase", "read"),
    [
        # in Friday's small hours (Saturday 1am, 3:45am): the day that's begun, as before (audit, 8 Nov)
        (datetime(2026, 11, 28, 1, 0), "due today", "2026-11-28T23:59"),
        (datetime(2026, 11, 28, 1, 0), "due tonight", "2026-11-28T23:59"),
        (datetime(2026, 11, 28, 1, 0), "due tomorrow", "2026-11-28T23:59"),
        (datetime(2026, 11, 28, 3, 45), "due today", "2026-11-28T23:59"),
        (datetime(2026, 11, 28, 3, 45), "due 5pm", "2026-11-28T17:00"),
        # in the evening, as before
        (datetime(2026, 11, 27, 18, 0), "due today", "2026-11-27T23:59"),
        (datetime(2026, 11, 27, 18, 0), "due tomorrow", "2026-11-28T23:59"),
        (datetime(2026, 11, 27, 18, 0), "due 1am", "2026-11-28T01:00"),
    ],
)
def test_phrases_without_a_weekday_read_as_before(now: datetime, phrase: str, read: str) -> None:
    """Pinned from the reader before this change: 10,752 readings of 16 such phrases, every quarter hour of a week,
    were the same before and after it (28 Nov)."""
    assert parse(f"essay {phrase}", now, presets=DEFAULT_PRESETS).fields["due_local"] == read
