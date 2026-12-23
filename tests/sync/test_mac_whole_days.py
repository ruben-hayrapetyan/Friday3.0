"""Whole-day repeats from the Mac's calendars (birthdays, trash day) stay in Friday when the Mac changes time zone.

23 Dec, the audit: the Mac app named each of their times by its start, which for a whole day is the Mac's own midnight,
so in Chicago every birthday read in New York came under another id: the ones here were dropped as gone, and the new
ones set aside as the same as those. A whole day is now named by its date (its midnight in UTC), and one known under
an older id takes the new one, so neither the change of ids nor a zone drops anything or loses what you edited."""

from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from friday.commands.fetching import sync
from tests.commands.helpers import App, new_app
from tests.sync.test_mac_calendars import HOME, SINCE, UNTIL, calendar, mac_event

DAYS = ("2026-10-23", "2026-10-30", "2026-11-06")


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def whole(series: str, title: str, day: str, zone: str = "UTC", calendar_id: str = "home", **extra: Any) -> dict:
    """One whole-day time of a repeat, its id its midnight in `zone`: the Mac's own until 23 Dec, UTC's since."""
    start = date.fromisoformat(day)
    at = int(datetime(start.year, start.month, start.day, tzinfo=ZoneInfo(zone)).timestamp())
    end = date.fromordinal(start.toordinal() + 1).isoformat()
    return {"id": f"{series}@{at}", "calendar": calendar_id, "title": title, "start": day, "end": end, "all_day": True,
            "series": series} | extra  # fmt: skip


def trash(zone: str = "UTC") -> list[dict]:
    return [whole("trash", "Trash day", day, zone) for day in DAYS]


def post(app: App, found: list[dict], minutes_later: int = 0, calendars: list[dict] | None = None) -> None:
    app.do("mac_sync", calendars=calendars or [HOME], events=found, since=SINCE, until=UNTIL)
    sync(app.conn, app.now_utc + minutes_later)


def kept(app: App, title: str = "Trash day") -> list[tuple[int, str]]:
    return [(i["id"], i["status"]) for i in app.table("items") if i["title"] == title]


def test_whole_day_repeats_known_by_the_macs_midnight_take_their_new_ids(app: App) -> None:
    post(app, trash("America/New_York"))
    before = kept(app)
    assert [status for _, status in before] == ["todo"] * 3
    first = before[0][0]
    app.do("edit", id=first, title="Trash and recycling", notes="blue bin too")
    post(app, trash(), minutes_later=5)
    post(app, trash(), minutes_later=15)
    assert [(i["id"], i["status"]) for i in app.table("items")] == before  # nothing dropped, nothing twice
    edited = app.do("item", id=first)["item"]
    assert (edited["title"], edited["notes"]) == ("Trash and recycling", "blue bin too")
    assert app.do("inbox")["suggestions"] == []


@pytest.mark.parametrize("zone", ["America/Chicago", "Europe/Vienna", "Asia/Tokyo"])
def test_a_mac_app_from_before_this_moving_zone_drops_nothing_either(app: App, zone: str) -> None:
    post(app, trash("America/New_York"))
    before = kept(app)
    app.do("settings_set", key="time", value={"timezone": zone})
    post(app, trash(zone), minutes_later=5)
    post(app, trash(zone), minutes_later=15)
    assert kept(app) == before
    post(app, trash("America/New_York"), minutes_later=25)  # and home again
    assert kept(app) == before


def test_one_really_deleted_is_still_dropped_and_a_new_one_still_comes_in(app: App) -> None:
    post(app, trash("America/New_York"))
    ids = [i for i, _ in kept(app)]
    later = whole("trash", "Trash day", "2026-11-13")
    post(app, [*trash()[1:], later], minutes_later=5)
    assert kept(app)[:3] == [(ids[0], "dropped"), (ids[1], "todo"), (ids[2], "todo")]
    assert [status for _, status in kept(app)[3:]] == ["todo"]


def test_only_its_own_day_of_its_own_repeat_on_its_own_calendar(app: App) -> None:
    """One id on two calendars is one event (copies.py), here a birthday shared with you: each calendar's own copy of
    it is the one that takes the new id."""
    work = calendar("work", "Work")
    mine, shared = (whole("mom", "Mom's birthday", "2026-10-23", "America/New_York", c) for c in ("home", "work"))
    dads = whole("dad", "Dad's birthday", "2026-10-23", "America/New_York")
    post(app, [mine, shared, dads], calendars=[HOME, work])
    before = {i["title"]: i["id"] for i in app.table("items")}
    now = [whole("mom", "Mom's birthday", "2026-10-23"), whole("dad", "Dad's birthday", "2026-10-23")]
    post(app, now, minutes_later=5, calendars=[HOME, work])  # work's own is gone from it
    after = {i["title"]: (i["id"], i["status"]) for i in app.table("items")}
    assert after == {title: (before[title], "todo") for title in ("Mom's birthday", "Dad's birthday")}
    names = {c["id"]: c["name"] for c in app.table("sources")}
    assert {(names[r["source_id"]], r["external_id"], r["status"] == "ignored") for r in app.table("raw_inputs")} == {
        ("Home", now[0]["id"], False),
        ("Home", now[1]["id"], False),
        ("Work", shared["id"], True),
    }


def test_an_older_reading_under_the_new_id_makes_way(app: App) -> None:
    # London in winter: its midnight is UTC's, so the old ids there are the new ones; then a Mac app from before this
    # went to Vienna, and dropped them for its own
    post(app, trash("America/New_York"))
    app.conn.execute(
        "INSERT INTO raw_inputs (user_id, source_id, external_id, received_utc, content_hash, title, content, status) "
        "SELECT user_id, source_id, ?, received_utc, content_hash, title, content, 'ignored' FROM raw_inputs LIMIT 1",
        [trash()[0]["id"]],
    )
    before = kept(app)
    post(app, trash(), minutes_later=5)
    post(app, trash(), minutes_later=15)
    assert kept(app) == before


def test_one_time_of_a_repeat_made_a_whole_day_or_timed_again_stays_the_same_event(app: App) -> None:
    at = int(datetime.fromisoformat("2026-10-23T10:00:00-04:00").timestamp())
    timed = mac_event(f"gym@{at}", "home", "Gym", "2026-10-23T10:00", "2026-10-23T11:00", series="gym")
    post(app, [timed])
    ((gym, _),) = kept(app, "Gym")
    post(app, [whole("gym", "Gym", "2026-10-23")], minutes_later=5)
    assert kept(app, "Gym") == [(gym, "todo")]
    assert app.do("item", id=gym)["item"]["start"] == "2026-10-23T00:00"
    post(app, [timed], minutes_later=10)
    assert kept(app, "Gym") == [(gym, "todo")]
    assert app.do("item", id=gym)["item"]["start"] == "2026-10-23T10:00"


def test_the_mac_app_is_asked_for_a_whole_day_by_the_id_it_sends(app: App) -> None:
    writable = calendar("home", "Home", writable=True)
    # a one-off's id drops its start here; put back for the Mac app, it's the day's midnight in UTC, as it sends it
    one = whole("fair", "Career fair", "2026-10-23") | {"series": None}
    post(app, [one], calendars=[writable])
    ((fair, _),) = kept(app, "Career fair")
    app.do("edit", id=fair, title="Career fair, day one")
    (job,) = app.do("mac_writes")
    assert job["event"] == one["id"]
