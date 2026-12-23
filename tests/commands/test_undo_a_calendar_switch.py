"""Undo of switching a calendar on or off, after Friday has read the calendars since. 23 Dec, the audit: a minute
later it was refused, "kv sync_now changed since", as the next reading takes that note and writes when it read."""

from pathlib import Path

import pytest

from friday.commands.fetching import sync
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
