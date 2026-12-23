"""Undo of switching a calendar on or off, after Friday has read the calendars since. 23 Dec, the audit: a minute
later it was refused, "kv sync_now changed since", as the next reading takes that note and writes when it read."""

from pathlib import Path

import pytest

from friday.commands.eventwrites import write_events
from friday.commands.fetching import sync
from friday.sim.fakes import FakeGoogle
from tests.commands.helpers import App, new_app
from tests.sync.test_mac_calendars import calendar, events, mac_event, post

WORK = calendar("work", "Work")
STANDUP = mac_event("s1", "work", "Standup", "2026-10-20T10:00", "2026-10-20T10:30")
REVIEW = mac_event("s2", "work", "Review", "2026-10-21T10:00", "2026-10-21T10:30")


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def switched(app: App, on: bool) -> int:
    app.do("calendar_set", id="work", on=on, mac=True)
    made = app.results[-1].command_id
    assert made is not None
    return made


def is_on(app: App) -> bool:
    return app.do("mac_calendars")[0]["on"]


def test_switching_one_off_is_undone_after_the_next_reading(app: App) -> None:
    post(app, [WORK], [STANDUP])
    off = switched(app, False)
    sync(app.conn, app.now_utc + 1)
    assert events(app) == {}
    app.do("undo", command_id=off)
    assert is_on(app) and set(events(app)) == {"Standup"}
    post(app, [WORK], [STANDUP, REVIEW], minutes_later=2)  # and it's read again
    assert set(events(app)) == {"Standup", "Review"}


def test_switching_one_on_is_undone_with_what_came_in_since(app: App) -> None:
    post(app, [WORK], [STANDUP])
    switched(app, False)
    on = switched(app, True)
    post(app, [WORK], [STANDUP, REVIEW], minutes_later=1)
    assert set(events(app)) == {"Standup", "Review"}
    app.do("undo", command_id=on)
    assert not is_on(app) and events(app) == {}
    sync(app.conn, app.now_utc + 2)
    assert events(app) == {}


def test_that_undo_can_be_undone(app: App) -> None:
    post(app, [WORK], [STANDUP])
    off = switched(app, False)
    app.do("undo", command_id=off)
    undone = app.results[-1].command_id
    sync(app.conn, app.now_utc + 1)
    app.do("undo", command_id=undone)
    assert not is_on(app) and events(app) == {}


def test_a_new_link_is_undone_after_it_was_read(app: App) -> None:
    app.do("source_add", name="Canvas", url="https://example.edu/old.ics")
    empty = "BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//x//EN\nEND:VCALENDAR\n"
    sync(app.conn, app.now_utc, fetch=lambda url: empty)
    app.do("source_edit", id=app.table("sources")[0]["id"], url="https://example.edu/new.ics")
    changed = app.results[-1].command_id
    sync(app.conn, app.now_utc + 1, fetch=lambda url: empty)
    app.do("undo", command_id=changed)
    seen: list[str] = []
    sync(app.conn, app.now_utc + 2, fetch=lambda url: seen.append(url) or empty)
    assert seen == ["https://example.edu/old.ics"]


def undo(app: App, command: int | None) -> int | None:
    app.do("undo", command_id=command)
    return app.results[-1].command_id


def test_an_event_you_made_there_stays_on_its_calendar(app: App) -> None:
    """Found putting two of the audit's fixes together (23 Dec): undoing the switch takes its events out of Friday, and
    an undo that takes out an event made here deletes it from its calendar too. This one only stops reading it."""
    google = FakeGoogle({"work": []})
    app.do("settings_set", key="gcal", value={"read": ["work"], "trusted": ["work"], "new_events_to": "work"})
    sync(app.conn, app.now_utc, google=google)
    app.do("add", title="Chess", when="fixed", start="2026-10-21T19:00", end="2026-10-21T20:00")
    write_events(app.conn, app.now_utc, google=google)
    app.do("calendar_set", id="work", on=False)
    app.do("calendar_set", id="work", on=True)
    undone = undo(app, app.results[-1].command_id)  # off again: here it's gone, there it's not
    assert events(app) == {}
    write_events(app.conn, app.now_utc, google=google)
    assert [e["summary"] for e in google.calendars_by_id["work"]] == ["Chess"]
    undo(app, undo(app, undone))  # on, and off once more, by undos undone
    write_events(app.conn, app.now_utc, google=google)
    assert [e["summary"] for e in google.calendars_by_id["work"]] == ["Chess"]
