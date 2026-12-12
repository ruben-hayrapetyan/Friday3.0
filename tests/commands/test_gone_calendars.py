"""A calendar Friday reads that's gone from its account (12 Dec, the user: "what is this error? ... Gmail can't be read:
No longer on your Mac", a Mac calendar named Gmail deleted on the Mac; Settings listed only the Mac's calendars, so it
couldn't be switched off, and calendar_set refused it). Friday now stops reading it on its own (the user: "Stop reading
it on its own"): after a sync, as a change of its own, its events put away as when you switch one off; the banner
then says nothing of it, nor of any source you stopped reading. A list that's empty says nothing: nothing's gone."""

from pathlib import Path

import pytest

from friday.commands.fetching import FAILURES_FOR_BANNER, failing_sources, gone_calendars, sync
from friday.core.items import FieldError
from friday.planner.store import load_settings
from friday.server import jobs
from friday.server.events import Hub
from friday.sim.fakes import FakeGoogle
from tests.commands.helpers import App, new_app

SINCE, UNTIL = "2026-10-18T00:00:00-04:00", "2026-12-14T00:00:00-05:00"
HOME = {"id": "home", "name": "Home", "account": "iCloud", "type": "caldav", "color": "#3a5a8c", "writable": True}
GMAIL = {"id": "gmail", "name": "Gmail", "account": "iCloud", "type": "caldav", "color": "#c04040", "writable": True}
TALK = {"id": "t1", "calendar": "gmail", "title": "Career talk", "start": "2026-10-22T17:00:00-04:00",
        "end": "2026-10-22T18:00:00-04:00"}  # fmt: skip


@pytest.fixture
def app(tmp_path: Path) -> App:
    """Gmail read from the Mac, with an event on it; then deleted on the Mac: the Mac app's next list hasn't it."""
    app = new_app(tmp_path)
    app.do("mac_sync", calendars=[HOME, GMAIL], events=[TALK], since=SINCE, until=UNTIL)
    app.do("calendar_set", id="gmail", mac=True, on=True)
    sync(app.conn, app.now_utc)
    assert talk(app)["status"] == "todo"
    for _ in range(FAILURES_FOR_BANNER):  # each of the Mac app's rounds read
        app.do("mac_sync", calendars=[HOME], events=[], since=SINCE, until=UNTIL)
        sync(app.conn, app.now_utc)
    return app


def talk(app: App) -> dict:
    return next(r for r in app.table("items") if r["title"] == "Career talk")


def source(app: App, name: str) -> dict:
    return next(s for s in app.table("sources") if s["name"] == name)


def test_a_calendar_gone_from_the_mac_is_found_and_said_until_its_stopped(app: App) -> None:
    assert gone_calendars(app.conn, 1) == [("gmail", True)]
    assert failing_sources(app.conn, 1) == ["Gmail can't be read: No longer on your Mac"]  # what the user saw


def test_it_can_be_switched_off_though_the_mac_no_longer_lists_it_and_nothing_else(app: App) -> None:
    for refused in ({"on": True}, {"kind": "Event"}, {"trusted": True}, {"on": False, "kind": "Event"}):
        with pytest.raises(FieldError, match="no such calendar on the Mac"):
            app.do("calendar_set", id="gmail", mac=True, **refused)
    said = app.do("calendar_set", id="gmail", mac=True, on=False)
    assert said["message"] == "Stopped reading Gmail: it's no longer on your Mac"
    assert source(app, "Gmail")["enabled"] == 0
    assert talk(app)["status"] == "dropped"  # put away, as switching one off puts its events away
    assert gone_calendars(app.conn, 1) == [] and failing_sources(app.conn, 1) == []
    with pytest.raises(FieldError, match="no such calendar"):  # one Friday never read: nothing to stop
        app.do("calendar_set", id="never", mac=True, on=False)


def test_the_sync_job_stops_reading_it_on_its_own_as_its_own_change(app: App, tmp_path: Path) -> None:
    jobs.sync_sources(app.conn, app.now_utc, load_settings(app.conn), Hub(), None, tmp_path / "backups", 1)
    assert source(app, "Gmail")["enabled"] == 0 and talk(app)["status"] == "dropped"
    (logged,) = [r for r in app.table("command_log") if r["command"] == "calendar_set" and r["actor"] == "job"]
    assert "Stopped reading Gmail: it's no longer on your Mac" in logged["result"]
    assert not any("Gmail" in p for p in jobs.kv_get(app.conn, "server_problems", {}, 1).values())  # no banner
    jobs.sync_sources(app.conn, app.now_utc, load_settings(app.conn), Hub(), None, tmp_path / "backups", 1)
    assert len([r for r in app.table("command_log") if r["command"] == "calendar_set" and r["actor"] == "job"]) == 1


def test_an_empty_list_says_nothing_is_gone(app: App) -> None:
    app.do("mac_sync", calendars=[], events=[], since=SINCE, until=UNTIL)  # the Mac app couldn't see any
    assert gone_calendars(app.conn, 1) == []


def test_one_you_stopped_reading_isnt_said_to_fail(tmp_path: Path) -> None:
    app = new_app(tmp_path)
    app.conn.execute("INSERT INTO sources (user_id, kind, name, enabled, failures, last_error) "
                     "VALUES (1, 'ics', 'canvas', 0, 9, 'Not Found')")  # fmt: skip
    assert failing_sources(app.conn, 1) == []
    app.conn.execute("UPDATE sources SET enabled = 1 WHERE name = 'canvas'")
    assert failing_sources(app.conn, 1) == ["canvas can't be read: Not Found"]


def test_a_google_calendar_gone_from_its_account_too(tmp_path: Path) -> None:
    app = new_app(tmp_path)
    sync(app.conn, app.now_utc, google=FakeGoogle({"Classes@group": [], "Other@group": []}))
    app.do("calendar_set", id="Classes@group", on=True)
    sync(app.conn, app.now_utc, google=FakeGoogle({"Other@group": []}))  # Classes deleted in Google
    assert gone_calendars(app.conn, 1) == [("Classes@group", False)]
    said = app.do("calendar_set", id="Classes@group", on=False)
    assert said["message"] == "Stopped reading Classes: it's no longer in your Google account"
    assert gone_calendars(app.conn, 1) == []
