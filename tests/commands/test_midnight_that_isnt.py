"""Where clocks go forward at midnight (Santiago, Cairo, Beirut), one day a year begins at 1am. An all-day event of that
day, or of the day before, was a timed one from 1am and counted for the day before (23 Dec, the audit)."""

from datetime import date, timedelta
from pathlib import Path

import pytest

from friday.commands.eventwrites import event_body
from friday.commands.series import as_series
from friday.core.series import materialize
from friday.core.time import all_day_dates, event_day, event_on_day, local_midnight, parse_utc, to_local, to_utc
from friday.planner.store import load_item
from tests.commands.helpers import App, new_app

DAYS = [("America/Santiago", date(2027, 9, 5)), ("Africa/Cairo", date(2027, 4, 30)), ("Asia/Beirut", date(2027, 3, 28))]


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


@pytest.mark.parametrize(("tz", "day"), DAYS)
@pytest.mark.parametrize("before", [0, 1, 2, -1])
@pytest.mark.parametrize("days", [1, 3])
def test_an_all_day_event_is_on_its_dates(tz: str, day: date, before: int, days: int) -> None:
    first = day - timedelta(days=before)
    start, end = (to_utc(local_midnight(first + timedelta(days=n)), tz) for n in (0, days))
    assert all_day_dates(start, end, tz) == (first, first + timedelta(days=days - 1))
    assert event_day(start, end, tz, 240) == first
    around = [d for n in range(-2, 6) if event_on_day(start, end, d := first + timedelta(days=n), tz, 240)]
    assert around == [first + timedelta(days=n) for n in range(days)]


@pytest.mark.parametrize(("tz", "day"), DAYS)
def test_a_timed_event_that_day_stays_timed(tz: str, day: date) -> None:
    one = to_utc(local_midnight(day), tz)
    assert to_local(one, tz).hour == 1  # there is no midnight that day
    assert all_day_dates(one, one + 60, tz) is None  # 1am to 2am
    next_one = to_utc(local_midnight(day + timedelta(days=1)), tz) + 60
    assert all_day_dates(next_one, next_one + 1440, tz) is None  # 1am to 1am the day after, a real 1am


@pytest.mark.parametrize("day", ["2027-09-04", "2027-09-05", "2027-09-06"])
def test_the_pages_and_the_calendar_are_given_whole_days(app: App, day: str) -> None:
    app.do("settings_set", key="time", value={"timezone": "America/Santiago", "horizon_days": 7})
    after = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
    made = app.do("add", title="Holiday", when="fixed", start=f"{day}T00:00", end=f"{after}T00:00")["item"]
    assert (made["start"], made["end"]) == (f"{day}T00:00", f"{after}T00:00")
    body = event_body(load_item(app.conn, made["id"], 1), "America/Santiago")
    assert (body["start"], body["end"]) == ({"date": day}, {"date": after})


@pytest.mark.parametrize(
    ("zone", "day"),
    [("America/New_York", "2026-11-01"), ("America/New_York", "2027-03-14"), ("America/Santiago", "2027-09-05"),
     ("America/Santiago", "2027-09-04"), ("America/New_York", "2026-10-25")],
)  # fmt: skip
@pytest.mark.parametrize("changed", [False, True])
def test_a_whole_day_repeat_begun_the_day_clocks_change_stays_whole_days(
    app: App, zone: str, day: str, changed: bool
) -> None:
    """Found beside it: that day is 23 or 25 hours, and every later one was made that long, from midnight to 11pm."""
    app.do("settings_set", key="time", value={"timezone": zone, "horizon_days": 7})
    after = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
    whole = {"start": f"{day}T00:00", "end": f"{after}T00:00"}
    series = app.do("add", title="Rest", when="fixed", every="week", **whole)["series_id"]
    if changed:  # a new pattern with its times, from the first one on
        app.do("series_edit", id=series, from_date=day, every="week", title="Rest day", **whole)
    first = date.fromisoformat(day)
    row = next(s for s in app.table("series") if s["active"] and "UNTIL" not in s["rrule"])
    made = [r for r in app.table("items") if r["status"] == "todo"]
    made += [vars(i) for i in materialize(as_series(row), first, 30, zone, {(r["occurrence_date"], 1) for r in made})]
    dates = sorted(all_day_dates(parse_utc(r["start_utc"]), parse_utc(r["end_utc"]), zone) or () for r in made)
    assert dates == [(first + timedelta(days=7 * n),) * 2 for n in range(len(made))] and len(made) >= 4
