"""Deleting a calendar's own repeat here deletes it on that calendar too, from that time on, when you say so (6 Dec, the
user: classes deleted in Friday on 2 Dec were still on their Google calendar, "i don't have repeating events on this
upcoming tuesday on friday but i do on ruben.hayrapetyan28@gmail.com calendar"; their choice "Ask each time"). Said
no, it's only switched off here, as before (audit, 8 Nov: switching one off had deleted twelve weeks from Google)."""

from pathlib import Path

import pytest

from tests.commands.helpers import App, new_app
from tests.sync.test_mac_calendars import GMAIL, HOME, mac_event, post

DAYS = (20, 22, 27, 29)  # Tue and Thu, from Tue 20 Oct; the app's now is Mon 19 Oct, 9am


def lectures(cid: str) -> list[dict]:
    return [mac_event(f"lec@{d}", cid, "Chem lecture", f"2026-10-{d}T10:00", f"2026-10-{d}T11:00", series="lec",
                      rule="FREQ=WEEKLY;BYDAY=TU,TH") for d in DAYS]  # fmt: skip


def setup(app: App, calendar: dict) -> tuple[int, dict[str, dict]]:
    post(app, [calendar], lectures(calendar["id"]))
    times = {i["start_utc"][:10]: i for i in app.table("items") if i["title"] == "Chem lecture"}
    return next(iter(times.values()))["series_id"], times


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def test_the_card_knows_its_a_calendars_repeat(app: App) -> None:
    _, times = setup(app, GMAIL)
    shown = app.do("item", id=times["2026-10-27"]["id"])["item"]
    assert shown["calendar_repeat"] is True and shown["saves_to_calendar"] is True
    own = app.do("add", title="Gym", when="fixed", start="2026-10-21T07:30", end="2026-10-21T08:30",
                 every="rrule:FREQ=WEEKLY", after=[], before=[], exceptions=[])  # fmt: skip
    one = next(i for i in app.table("items") if i["series_id"] == own["series_id"])
    assert app.do("item", id=one["id"])["item"]["calendar_repeat"] is False


def test_from_a_time_on_your_calendar_too(app: App) -> None:
    series, times = setup(app, GMAIL)
    said = app.do("series_delete", id=series, from_id=times["2026-10-27"]["id"], from_calendar=True)
    assert said["message"] == "Chem lecture deleted from Tue, Oct 27 on, on your calendar too; the times before it stay"
    (job,) = app.do("mac_writes")
    assert (job["op"], job["calendar"], job["event"]) == ("delete_from", "gmail-cal", "lec@27")
    left = {i["start_utc"][:10]: i["status"] for i in app.table("items") if i["series_id"] == series}
    assert left == {"2026-10-20": "todo", "2026-10-22": "todo", "2026-10-27": "dropped", "2026-10-29": "dropped"}


def test_from_a_time_on_only_here_when_you_say_so(app: App) -> None:
    series, times = setup(app, GMAIL)
    said = app.do("series_delete", id=series, from_id=times["2026-10-27"]["id"])
    assert said["message"] == "Chem lecture switched off from Tue, Oct 27; the times before it stay"
    assert app.do("mac_writes") == []


def test_the_whole_repeat_from_today_on_your_calendar_too(app: App) -> None:
    series, _ = setup(app, GMAIL)
    said = app.do("series_delete", id=series, from_calendar=True)
    assert said["message"] == "Chem lecture deleted, from today on on your calendar too"
    (job,) = app.do("mac_writes")
    assert (job["op"], job["event"]) == ("delete_from", "lec@20")


def test_a_calendar_friday_cant_change_keeps_it_and_says_so(app: App) -> None:
    series, times = setup(app, HOME)  # read only
    said = app.do("series_delete", id=series, from_id=times["2026-10-27"]["id"], from_calendar=True)
    assert said["message"] == "Chem lecture switched off from Tue, Oct 27; the times before it stay"
    assert app.do("mac_writes") == []


def test_one_deleted_only_here_before_can_be_deleted_there_after(app: App) -> None:
    """The user's 2 Dec deletes: switched off then, sent to the calendar now from the same time."""
    series, times = setup(app, GMAIL)
    app.do("series_delete", id=series, from_id=times["2026-10-27"]["id"])
    assert app.do("mac_writes") == []
    app.do("series_delete", id=series, from_id=times["2026-10-27"]["id"], from_calendar=True)
    (job,) = app.do("mac_writes")
    assert (job["op"], job["event"]) == ("delete_from", "lec@27")


def test_once_the_mac_has_deleted_them_the_next_reading_changes_nothing(app: App) -> None:
    series, times = setup(app, GMAIL)
    app.do("series_delete", id=series, from_id=times["2026-10-27"]["id"], from_calendar=True)
    (job,) = app.do("mac_writes")
    app.do("mac_written", id=job["id"], ok=True)
    post(app, [GMAIL], lectures("gmail-cal")[:2], minutes_later=1)  # the calendar now ends on the 22nd
    left = {i["start_utc"][:10]: i["status"] for i in app.table("items") if i["series_id"] == series}
    assert left == {"2026-10-20": "todo", "2026-10-22": "todo", "2026-10-27": "dropped", "2026-10-29": "dropped"}
    assert app.do("mac_writes") == [] and app.do("inbox")["suggestions"] == []


def test_and_a_later_time_moved_there_before_the_mac_has_deleted_them_stays_deleted(app: App) -> None:
    series, times = setup(app, GMAIL)
    app.do("series_delete", id=series, from_id=times["2026-10-22"]["id"], from_calendar=True)
    there = {e["id"]: e for e in lectures("gmail-cal")}
    there["lec@27"] |= {"start": "2026-10-27T15:00:00-04:00", "end": "2026-10-27T16:00:00-04:00"}
    there["lec@20"] |= {"title": "Chemistry"}
    post(app, [GMAIL], [*there.values()])
    assert [(i["title"], i["start_utc"][:10]) for i in app.table("items") if i["status"] == "todo"] == [
        ("Chemistry", "2026-10-20")
    ]
