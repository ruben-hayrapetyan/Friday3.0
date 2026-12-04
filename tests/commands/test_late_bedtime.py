"""A bedtime at or after 4am (3 Dec, a tester: "a bug with the times and (only if due)" and "with the sleeping and how
long the sleeping is for"). The calendar decided which night a bedtime is by its own rule, after midnight only before
the day starts (4am), so a 4:30am bedtime waking at 12:30pm was drawn as that same morning's: its "only if due"
wind-down at 4:30am of the evening's own date, then a night of 32 hours to the next day's 12:30pm. The planner's rule
(bedtime before the day starts or before you wake: after midnight) is now the calendar's too.

Black box: what the calendar says for bedtimes either side of 4am. Glass box: the calendar's nights are the
planner's (planner/build.py night_times), for every bedtime and wake on a grid, so the two can't part again."""

from datetime import date, timedelta
from pathlib import Path

import pytest

from friday.core.time import format_local, parse_local, to_local
from friday.planner.build import night_times
from friday.planner.store import load_settings
from tests.commands.helpers import TZ, App, new_app

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def every_night(bedtime: str, wake: str, margin: int = 60) -> dict:
    return {d: {"bedtime": bedtime, "wake": wake, "margin_min": margin} for d in DAYS}


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)  # Monday 19 Oct 2026, 9am


def first_night(app: App, bedtime: str, wake: str, margin: int = 60) -> dict:
    app.do("settings_set", key="sleep", value=every_night(bedtime, wake, margin))
    return app.do("calendar", start="2026-10-19", days=3)


# --- black box: what the calendar draws ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("bedtime", "wake", "bed_at", "wake_at"),
    [
        # the tester's: in bed at 4:30am, up at 12:30pm: Monday's night is Tuesday morning's
        ("04:30", "12:30", "2026-10-20T04:30", "2026-10-20T12:30"),
        ("04:00", "11:00", "2026-10-20T04:00", "2026-10-20T11:00"),  # right at the day's start
        ("05:45", "13:30", "2026-10-20T05:45", "2026-10-20T13:30"),
        ("07:00", "15:00", "2026-10-20T07:00", "2026-10-20T15:00"),  # a night worker's morning sleep
        # as before: after midnight before 4am, and an ordinary evening
        ("01:15", "09:30", "2026-10-20T01:15", "2026-10-20T09:30"),
        ("23:30", "07:30", "2026-10-19T23:30", "2026-10-20T07:30"),
    ],
)
def test_a_night_is_drawn_after_its_evening(app: App, bedtime: str, wake: str, bed_at: str, wake_at: str) -> None:
    monday = first_night(app, bedtime, wake)["days"][0]
    assert (monday["bedtime"], monday["wake"]) == (bed_at, wake_at)


def test_only_if_due_is_the_hour_after_bedtime_on_the_night_it_belongs_to(app: App) -> None:
    """The wind-down band ("only if due", plan/Pieces.tsx SleepBand) runs from bedtime to the core of the night."""
    monday = first_night(app, "04:30", "12:30", margin=60)["days"][0]
    assert (monday["bedtime"], monday["core"]) == ("2026-10-20T04:30", "2026-10-20T05:30")


@pytest.mark.parametrize(
    ("bedtime", "wake", "hours"), [("04:30", "12:30", 8), ("05:00", "11:00", 6), ("23:00", "07:00", 8)]
)
def test_a_night_is_as_long_as_the_sleep_set(app: App, bedtime: str, wake: str, hours: int) -> None:
    for day in first_night(app, bedtime, wake)["days"]:
        length = parse_local(day["wake"]) - parse_local(day["bedtime"])
        assert length == timedelta(hours=hours), day


def test_the_hours_shown_end_after_they_start(app: App) -> None:
    """The axis went from 12:30pm to 5:30am, its end before its start."""
    calendar = first_night(app, "04:30", "12:30")
    assert calendar["axis_end_min"] > calendar["axis_start_min"]
    assert calendar["axis_start_min"] == 12 * 60 + 30
    assert calendar["axis_end_min"] == 24 * 60 + 5 * 60 + 30  # the wind-down's end, 5:30am


def test_a_different_bedtime_one_day_moves_only_that_night(app: App) -> None:
    sleep = every_night("23:30", "07:30") | {"tue": {"bedtime": "04:30", "wake": "12:30", "margin_min": 60}}
    app.do("settings_set", key="sleep", value=sleep)
    days = app.do("calendar", start="2026-10-19", days=3)["days"]
    # Monday's night ends at Tuesday's wake (12:30pm); Tuesday's begins at 4:30am Wednesday
    assert (days[0]["bedtime"], days[0]["wake"]) == ("2026-10-19T23:30", "2026-10-20T12:30")
    assert (days[1]["bedtime"], days[1]["wake"]) == ("2026-10-21T04:30", "2026-10-21T07:30")
    assert (days[2]["bedtime"], days[2]["wake"]) == ("2026-10-21T23:30", "2026-10-22T07:30")


# --- glass box: the calendar's nights are the planner's ---------------------------------------------------------------

BEDTIMES = ["21:00", "23:30", "00:00", "01:15", "03:59", "04:00", "04:30", "05:45", "07:00", "09:00"]
WAKES = ["05:30", "07:30", "09:30", "11:00", "12:30", "15:00"]


@pytest.mark.parametrize("bedtime", BEDTIMES)
@pytest.mark.parametrize("wake", WAKES)
def test_the_calendar_and_the_planner_agree_on_every_night(app: App, bedtime: str, wake: str) -> None:
    calendar = first_night(app, bedtime, wake)
    loaded = load_settings(app.conn, 1)  # what the planner reads
    for n, day in enumerate(calendar["days"]):
        bed_utc, wake_utc, _ = night_times(loaded, {}, date(2026, 10, 19) + timedelta(days=n), TZ, 4 * 60)
        assert day["bedtime"] == format_local(to_local(bed_utc, TZ)), (bedtime, wake, day)
        assert day["wake"] == format_local(to_local(wake_utc, TZ)), (bedtime, wake, day)
