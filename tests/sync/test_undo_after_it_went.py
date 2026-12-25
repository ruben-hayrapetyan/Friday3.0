"""Undo of a change the calendar already has (23 Dec, the audit: moved, renamed, added or sent to another calendar, an
event could be undone only until Friday had sent it, 20 seconds to a minute; then "event_writes {'id': 1} changed
since"). The event goes back here, and its calendar is told. Monday 19 Oct 2026."""

import json
from pathlib import Path
from typing import Any

import pytest

from friday.commands.eventwrites import write_events
from friday.commands.fetching import sync
from friday.core.items import FieldError
from friday.sim.fakes import FakeGoogle, event
from tests.commands.helpers import App, new_app
from tests.sync.test_mac_calendars import GMAIL, LECTURE, WRITABLE, creates, events, post, written

WORK, HOME = "Work@group", "Home@group"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def read(app: App, google: FakeGoogle, minutes_later: int = 0, **more: Any) -> None:
    names = [c.split("@")[0] for c in google.calendars_by_id]
    app.do("settings_set", key="gcal", value={"read": names, "trusted": names} | more)
    sync(app.conn, app.now_utc + minutes_later, google=google)


def dentist(app: App) -> tuple[FakeGoogle, int]:
    google = FakeGoogle({WORK: [event("e1", "Dentist", "2026-10-22T09:00", "2026-10-22T10:00")], HOME: []})
    read(app, google)
    return google, next(r["id"] for r in app.table("items") if r["title"] == "Dentist")


def send(app: App, google: FakeGoogle) -> None:
    write_events(app.conn, app.now_utc, google=google)


def change(app: App, name: str, **payload: Any) -> int:
    return app.full(name, payload=payload, provisional=False).command_id or 0


def there(google: FakeGoogle, calendar: str) -> list[tuple[str, str]]:
    return [(e["summary"], e["start"].get("dateTime", "")[:16]) for e in google.calendars_by_id[calendar]]


def row(app: App, item: int) -> dict[str, Any]:
    return next(r for r in app.table("items") if r["id"] == item)


def test_a_moved_and_renamed_event_goes_back_here_and_there(app: App) -> None:
    google, item = dentist(app)
    was = row(app, item)
    moved = change(app, "edit", id=item, title="Dentist, late", start="2026-10-22T14:00", end="2026-10-22T15:00")
    send(app, google)
    assert there(google, WORK) == [("Dentist, late", "2026-10-22T14:00")]
    undone = change(app, "undo", command_id=moved)
    assert row(app, item) == was
    send(app, google)
    assert there(google, WORK) == [("Dentist", "2026-10-22T09:00")]
    read(app, google, minutes_later=60)  # the next reading finds nothing new in it
    assert row(app, item) == was and app.do("inbox")["suggestions"] == []
    app.do("undo", command_id=undone)  # and the undo undone, once that has gone too
    send(app, google)
    assert there(google, WORK) == [("Dentist, late", "2026-10-22T14:00")]


def test_an_added_event_goes_from_the_calendar_as_a_deleted_one_does(app: App) -> None:
    google, _ = dentist(app)
    read(app, google, new_events_to=WORK)
    added = change(app, "add", title="Chess", when="fixed", start="2026-10-21T19:00", end="2026-10-21T20:00",
                   area="Clubs")  # fmt: skip
    send(app, google)
    assert ("Chess", "2026-10-21T19:00") in there(google, WORK)
    undone = change(app, "undo", command_id=added)
    assert "Chess" not in {i["title"] for i in app.do("items")}
    send(app, google)
    assert there(google, WORK) == [("Dentist", "2026-10-22T09:00")]
    read(app, google, minutes_later=60, new_events_to=WORK)  # and doesn't come back from there
    assert not [i for i in app.table("items") if i["title"] == "Chess" and i["status"] == "todo"]
    assert app.do("inbox")["suggestions"] == []
    app.do("undo", command_id=undone)
    send(app, google)
    assert ("Chess", "2026-10-21T19:00") in there(google, WORK)
    assert len([i for i in app.table("items") if i["title"] == "Chess" and i["status"] == "todo"]) == 1


def test_an_added_repeat_goes_from_the_calendar_every_time_of_it(app: App) -> None:
    google, _ = dentist(app)
    read(app, google, new_events_to=WORK)
    added = change(app, "add", title="Gym", when="fixed", start="2026-10-20T07:30", end="2026-10-20T09:00",
                   every="week")  # fmt: skip
    send(app, google)
    app.at("2026-10-27T09:00").do("materialize")  # the night's later times, sent too
    send(app, google)
    many = len(there(google, WORK))
    undone = change(app, "undo", command_id=added)
    assert not app.table("series") and "Gym" not in {i["title"] for i in app.do("items")}
    send(app, google)
    assert there(google, WORK) == [("Dentist", "2026-10-22T09:00")]
    app.do("undo", command_id=undone)
    send(app, google)
    assert len(there(google, WORK)) == many and len(app.table("series")) == 1


def test_an_event_moved_to_another_calendar_goes_back_to_the_one_it_came_from(app: App) -> None:
    google, item = dentist(app)
    moved = change(app, "event_calendar", id=item, calendar=HOME)
    send(app, google)
    assert (there(google, WORK), len(there(google, HOME))) == ([], 1)
    app.do("undo", command_id=moved)
    assert app.do("item", id=item)["item"]["calendar"] == "Work"
    send(app, google)
    assert there(google, WORK) == [("Dentist", "2026-10-22T09:00")] and there(google, HOME) == []


def test_an_event_kept_only_in_friday_goes_back_on_its_calendar(app: App) -> None:
    google, item = dentist(app)
    other = app.do("add", title="Nap", when="fixed", start="2026-10-21T13:00", end="2026-10-21T14:00", calendar="")
    kept = change(app, "event_calendar", id=item, calendar="")
    send(app, google)
    assert there(google, WORK) == []
    app.do("undo", command_id=kept)
    send(app, google)
    assert there(google, WORK) == [("Dentist", "2026-10-22T09:00")]
    only = json.loads(next(r["value"] for r in app.table("kv") if r["key"] == "friday_only_events"))
    assert only == [other["item"]["id"]]


def test_an_event_put_on_a_calendar_goes_back_to_only_friday(app: App) -> None:
    google, _ = dentist(app)
    nap = app.do("add", title="Nap", when="fixed", start="2026-10-21T13:00", end="2026-10-21T14:00", calendar="")
    put = change(app, "event_calendar", id=nap["item"]["id"], calendar=HOME)
    send(app, google)
    assert there(google, HOME) == [("Nap", "2026-10-21T13:00")]
    app.do("undo", command_id=put)
    send(app, google)
    assert there(google, HOME) == [] and row(app, nap["item"]["id"])["status"] == "todo"
    app.do("edit", id=nap["item"]["id"], title="Long nap")
    send(app, google)
    assert there(google, HOME) == []  # it stays only here


def test_one_aimed_elsewhere_before_it_went_is_aimed_back(app: App) -> None:
    """The write it had been waiting with was thrown away for good: undone, the event was never made anywhere."""
    google, _ = dentist(app)
    made = app.do("add", title="Chess", when="fixed", start="2026-10-21T19:00", end="2026-10-21T20:00", calendar=WORK)
    aimed = change(app, "event_calendar", id=made["item"]["id"], calendar=HOME)
    app.do("undo", command_id=aimed)
    send(app, google)
    assert ("Chess", "2026-10-21T19:00") in there(google, WORK) and there(google, HOME) == []


def test_a_failed_try_doesnt_stop_an_undo(app: App) -> None:
    google, item = dentist(app)
    moved = change(app, "edit", id=item, start="2026-10-22T14:00", end="2026-10-22T15:00")

    class Down:
        def events(self) -> "Down":
            raise ConnectionError("offline")

    write_events(app.conn, app.now_utc, google=Down())
    assert "couldn't be reached" in app.table("event_writes")[0]["error"]  # noted, no try used up: it waits
    app.do("undo", command_id=moved)
    assert app.table("event_writes") == [] and row(app, item)["start_utc"] == "2026-10-22T13:00Z"
    send(app, google)
    assert google.writes == []


def salsa_every_friday(app: App) -> tuple[FakeGoogle, int, int]:
    google = FakeGoogle({WORK: [event("s1", "Salsa", "2026-10-23T18:15", "2026-10-23T19:30")]})
    read(app, google)
    item = next(i["id"] for i in app.table("items") if i["title"] == "Salsa")
    made = change(app, "repeat", id=item, every="fri")
    send(app, google)
    read(app, google, minutes_later=60)
    assert len(there(google, WORK)) > 4
    return google, item, made


def salsas(app: App) -> list[int]:
    return [i["id"] for i in app.table("items") if i["title"] == "Salsa" and i["status"] == "todo"]


def test_an_event_made_to_repeat_in_its_calendar_happens_once_again(app: App) -> None:
    google, item, made = salsa_every_friday(app)
    undone = change(app, "undo", command_id=made)
    assert salsas(app) == [item] and not app.table("series")
    send(app, google)
    assert there(google, WORK) == [("Salsa", "2026-10-23T18:15")]
    read(app, google, minutes_later=120)
    assert salsas(app) == [item] and app.do("inbox")["suggestions"] == []
    app.do("undo", command_id=undone)
    send(app, google)
    assert "UNTIL" not in google.rules["s1"]  # it repeats there again


def test_a_calendars_repeat_ended_here_goes_on_there(app: App) -> None:
    google, _, _ = salsa_every_friday(app)
    had = sorted(salsas(app))
    series = app.table("series")[0]["id"]
    ended = change(app, "series_end", id=series, last="2026-10-30")
    send(app, google)
    assert "UNTIL=2026103" in google.rules["s1"] and len(salsas(app)) == 2
    read(app, google, minutes_later=120)
    app.do("undo", command_id=ended)
    assert sorted(salsas(app)) == had and app.table("series")[0]["ends_on"] is None
    send(app, google)
    assert "UNTIL" not in google.rules["s1"]


def test_a_repeat_ended_earlier_still_goes_back_to_the_end_it_had(app: App) -> None:
    google, _, _ = salsa_every_friday(app)
    series = app.table("series")[0]["id"]
    app.do("series_end", id=series, last="2026-11-13")
    send(app, google)
    again = change(app, "series_end", id=series, last="2026-10-30")
    send(app, google)
    app.do("undo", command_id=again)
    send(app, google)
    assert "UNTIL=20261114T045959Z" in google.rules["s1"]  # the end of 13 Nov in New York


# On the Mac's calendars, which the Mac app writes.


def test_on_the_mac_a_moved_event_goes_back(app: App) -> None:
    post(app, [WRITABLE], [LECTURE])
    item = events(app)["Dentist"]["id"]
    moved = change(app, "edit", id=item, start="2026-10-20T12:00", end="2026-10-20T13:00")
    (job,) = app.do("mac_writes")
    written(app, job, eid="l1", cid="home", title="Dentist", start="2026-10-20T12:00", end="2026-10-20T13:00")
    app.do("undo", command_id=moved)
    (back,) = app.do("mac_writes")
    assert (back["op"], back["start"]) == ("save", "2026-10-20T14:00:00Z")


def test_on_the_mac_an_added_event_is_deleted(app: App) -> None:
    post(app, [GMAIL], [])
    app.do("settings_set", key="gcal", value={"new_events_to": "gmail-cal"})
    added = change(app, "add", title="Salsa", when="fixed", start="2026-10-23T18:15", end="2026-10-23T19:15")
    (job,) = creates(app)
    written(app, job, eid="s1", cid="gmail-cal", title="Salsa", start="2026-10-23T18:15", end="2026-10-23T19:15")
    app.do("undo", command_id=added)
    (gone,) = app.do("mac_writes")
    assert gone["op"] == "delete" and gone["event"].startswith("s1") and events(app) == {}


# What stays as it was.


def test_a_calendars_event_you_accepted_is_asked_about_again_never_deleted_there(app: App) -> None:
    google = FakeGoogle({WORK: [event("s1", "Salsa", "2026-10-23T18:15", "2026-10-23T19:30")]})
    app.do("settings_set", key="gcal", value={"read": ["Work"]})
    sync(app.conn, app.now_utc, google=google)
    accepted = change(app, "suggestion_accept", id=app.do("inbox")["suggestions"][0]["id"])
    renamed = change(app, "edit", id=app.table("items")[0]["id"], title="Salsa night")
    send(app, google)
    app.do("undo", command_id=renamed)
    send(app, google)
    app.do("undo", command_id=accepted)
    send(app, google)
    assert there(google, WORK) == [("Salsa", "2026-10-23T18:15")]
    assert [s["origin"] for s in app.do("inbox")["suggestions"]] == ["Salsa"] and app.table("items") == []


def test_a_later_change_is_still_undone_first(app: App) -> None:
    google, item = dentist(app)
    first = change(app, "edit", id=item, start="2026-10-22T14:00", end="2026-10-22T15:00")
    send(app, google)
    change(app, "edit", id=item, title="Dentist (Dr. Lee)")
    with pytest.raises(FieldError, match="Dentist.*edited since"):
        app.do("undo", command_id=first)


# A calendar switched off, read as another kind: Friday's own notes to read it are no change of yours. (Switched on,
# and read since: tests/commands/test_undo_a_calendar_switch.py.)


def test_a_calendar_switched_off_comes_back_after_a_sync(app: App) -> None:
    google, item = dentist(app)
    off = change(app, "calendar_set", id=WORK, on=False)
    sync(app.conn, app.now_utc + 5, google=google)
    assert row(app, item)["status"] == "dropped"
    app.do("undo", command_id=off)
    assert row(app, item)["status"] == "todo"
    assert [c["on"] for c in app.do("google_calendars") if c["id"] == WORK] == [True]
    assert any(r["key"] == "sync_now" for r in app.table("kv"))  # and is read at once


def test_a_calendars_kind_goes_back_after_a_sync(app: App) -> None:
    google, _ = dentist(app)
    kind = change(app, "calendar_set", id=WORK, kind="Class")
    sync(app.conn, app.now_utc + 5, google=google)
    source = next(s for s in app.table("sources") if s["name"] == "Work")
    app.do("undo", command_id=kind)
    after = next(s for s in app.table("sources") if s["name"] == "Work")
    assert json.loads(after["config"]).get("kind") is None
    assert after["last_sync_utc"] == source["last_sync_utc"]  # when it was read is Friday's, not yours to undo


# A change made while the event was still to be made: the calendar got the event with it, so it's told of the undo (24
# Dec, the audit: "Undid", Friday said 3pm, and Google kept 5pm for good).


@pytest.mark.parametrize(
    "changed",
    [
        {"start": "2026-10-21T21:00", "end": "2026-10-21T22:00"},
        {"title": "Chess with Sam"},
        {"location": "Room 2"},
        {"alert_min": 30},
    ],
)
def test_a_change_made_before_the_event_was_there_is_undone_there_too(app: App, changed: dict[str, Any]) -> None:
    google, _ = dentist(app)
    read(app, google, new_events_to=WORK)
    app.do("add", title="Chess", when="fixed", start="2026-10-21T19:00", end="2026-10-21T20:00", alert_min=10)
    chess = max(r["id"] for r in app.table("items"))
    was = row(app, chess)
    edited = change(app, "edit", id=chess, **changed)
    send(app, google)
    undone = change(app, "undo", command_id=edited)
    app.at("2026-10-19T09:01")
    send(app, google)
    (made,) = (e for e in google.calendars_by_id[WORK] if e["id"] != "e1")
    assert (made["summary"], made["start"]["dateTime"][:16]) == ("Chess", "2026-10-21T19:00")
    assert not made.get("location") and made["reminders"]["overrides"][0]["minutes"] == 10
    read(app, google, minutes_later=60, new_events_to=WORK)
    assert row(app, chess) == was and app.do("inbox")["suggestions"] == []
    app.do("undo", command_id=undone)  # and the undo undone
    send(app, google)
    read(app, google, minutes_later=120, new_events_to=WORK)
    after = row(app, chess)
    assert after != was and after["status"] == "todo"
    (made,) = (e for e in google.calendars_by_id[WORK] if e["id"] != "e1")
    assert made["summary"] == after["title"] and (made.get("location") or None) == after["location"]


def test_and_one_made_while_it_was_only_in_friday(app: App) -> None:
    """Changed, put on a calendar, and the change undone: the calendar was given the event with it."""
    google, _ = dentist(app)
    app.do("add", title="Chess", when="fixed", start="2026-10-21T19:00", end="2026-10-21T20:00", calendar="")
    chess = max(r["id"] for r in app.table("items"))
    edited = change(app, "edit", id=chess, title="Chess with Sam", start="2026-10-21T21:00", end="2026-10-21T22:00")
    app.at("2026-10-19T09:01")
    app.do("event_calendar", id=chess, calendar=WORK)
    send(app, google)
    assert there(google, WORK)[1:] == [("Chess with Sam", "2026-10-21T21:00")]
    app.do("undo", command_id=edited)
    app.at("2026-10-19T09:02")
    send(app, google)
    assert there(google, WORK)[1:] == [("Chess", "2026-10-21T19:00")]


def test_and_one_made_before_a_deleted_event_was_back_there(app: App) -> None:
    google, item = dentist(app)
    dropped = change(app, "drop", id=item)
    send(app, google)
    app.do("undo", command_id=dropped)
    edited = change(app, "edit", id=item, start="2026-10-22T14:00", end="2026-10-22T15:00")
    send(app, google)
    assert there(google, WORK) == [("Dentist", "2026-10-22T14:00")]
    app.do("undo", command_id=edited)
    send(app, google)
    assert there(google, WORK) == [("Dentist", "2026-10-22T09:00")]


def test_on_the_mac_too(app: App) -> None:
    post(app, [GMAIL], [])
    app.do("settings_set", key="gcal", value={"new_events_to": "gmail-cal"})
    app.do("add", title="Salsa", when="fixed", start="2026-10-23T18:15", end="2026-10-23T19:15")
    edited = change(app, "edit", id=events(app)["Salsa"]["id"], start="2026-10-23T20:15", end="2026-10-23T21:15")
    (job,) = creates(app)
    written(app, job, eid="s1", cid="gmail-cal", title="Salsa", start="2026-10-23T20:15", end="2026-10-23T21:15")
    app.do("undo", command_id=edited)
    (back,) = app.do("mac_writes")
    assert (back["op"], back["start"]) == ("save", "2026-10-23T22:15:00Z")


def test_undoing_a_calendars_own_change_you_accepted_sends_nothing(app: App) -> None:
    """The calendar has it that way: it's asked about again, not written over there."""
    google, _ = dentist(app)
    app.do("settings_set", key="gcal", value={"read": ["Work", "Home"], "trusted": [], "new_events_to": WORK})
    app.do("add", title="Chess", when="fixed", start="2026-10-21T19:00", end="2026-10-21T20:00")
    chess = max(r["id"] for r in app.table("items"))
    send(app, google)
    for e in google.calendars_by_id[WORK]:
        if e["summary"] == "Chess":
            e["start"], e["end"] = ({"dateTime": f"2026-10-21T{h}:00:00-04:00"} for h in (21, 22))
    sync(app.conn, app.now_utc + 30, google=google)
    asked = app.do("inbox")["suggestions"]
    if asked:
        accepted = change(app, "suggestion_accept", id=asked[0]["id"])
    else:
        accepted = max(c["id"] for c in app.table("command_log") if c["actor"].startswith("sync:"))
    assert row(app, chess)["start_utc"] == "2026-10-22T01:00Z"
    app.do("undo", command_id=accepted)
    assert [w for w in app.table("event_writes") if w["done_utc"] is None] == []
    send(app, google)
    assert ("Chess", "2026-10-21T21:00") in there(google, WORK)
