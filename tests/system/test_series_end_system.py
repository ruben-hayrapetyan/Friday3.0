"""A repeating event's stop date, the whole system (4 Dec, the user: "add functionality for making an repeat have a stop
date", then "update the stop date for calendar into google and mac calendars"): a real `fridayd serve`, the Mac app's
side played over HTTP as it plays it. Friday's own weekly event ends after two times; a weekly event on a Mac calendar
Friday saves to ends on a day here, the Mac app is asked to end it there, and a stop date taken away is sent too."""

from collections.abc import Iterator
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tests.system.test_beat_plan_system import TZ, Friday

HOME = {"id": "home", "name": "Home", "account": "iCloud", "type": "caldav", "color": "#3a5a8c", "writable": True}


@pytest.fixture(scope="module")
def friday(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Friday]:
    server = Friday(tmp_path_factory.mktemp("series_end"))
    yield server
    server.stop()


def row(friday: Friday, series: int) -> dict | None:
    return next((r for r in friday.q("series_list") if r["id"] == series), None)


def test_fridays_own_weekly_event_ends_after_two_times(friday: Friday) -> None:
    day = (datetime.now(ZoneInfo(TZ)) + timedelta(days=1)).date()
    made = friday.c("add", title="Choir", when="fixed", start=f"{day}T19:00", end=f"{day}T20:00",
                    every="rrule:FREQ=WEEKLY", after=[], before=[], exceptions=[])  # fmt: skip
    out = friday.c("series_end", id=made["series_id"], times=2)
    assert out["description"].endswith(", 2 times")
    ended = row(friday, made["series_id"])
    assert ended is not None and ended["ends"] == f"{day + timedelta(days=7)}" and ended["left"] == 2
    friday.c("series_end", id=made["series_id"])  # never again
    assert row(friday, made["series_id"])["ends"] is None


def test_a_mac_calendars_repeat_is_ended_there_by_the_mac_app(friday: Friday) -> None:
    now = datetime.now(ZoneInfo(TZ))
    first = (now + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    times = [first + timedelta(days=7 * n) for n in range(5)]
    events = [
        {"id": f"GYM@{int(t.timestamp())}", "calendar": "home", "title": "Gym", "start": t.isoformat(),
         "end": (t + timedelta(hours=1)).isoformat(), "series": "GYM"}
        for t in times
    ]  # fmt: skip
    friday.c("mac_sync", calendars=[HOME], events=events, since=(now - timedelta(days=1)).isoformat(),
             until=(now + timedelta(days=60)).isoformat())  # fmt: skip
    series = friday.until(lambda: next((r["id"] for r in friday.q("series_list") if r["title"] == "Gym"), None))
    last = times[2].date()
    friday.c("series_end", id=series, last=f"{last}")
    assert row(friday, series)["ends"] == f"{last}"
    (job,) = [j for j in friday.q("mac_writes") if j["op"] == "end_repeat"]
    assert job["rule"] == f"UNTIL={last:%Y%m%d}" and job["calendar"] == "home"
    assert friday.c("mac_written", id=job["id"], ok=True)["message"] == "Its end is in your calendar"
    assert [j for j in friday.q("mac_writes") if j["op"] == "end_repeat"] == []
    friday.c("series_end", id=series)  # taken away: sent too
    (again,) = [j for j in friday.q("mac_writes") if j["op"] == "end_repeat"]
    assert again["rule"] == ""
