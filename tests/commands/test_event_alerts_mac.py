"""The Mac's calendars and Google keep an event's alert both ways (21 Dec, approved: UI/goals-4-2/notifications.html):
an event from the Mac's Calendar brings its alarm, and follows it quietly; an alert you change here, or a new event
made here, goes back to the calendar Friday saves to (the Mac app's alarms, Google's pop-up reminder).

Black box over the Mac app's side as it plays it (mac_sync in, mac_writes out); glass box for Google's bodies.
Monday 19 Oct 2026, 9am in New York.
"""

from pathlib import Path
from typing import Any

import pytest

from friday.commands.eventwrites import change_body, event_body
from friday.commands.fetching import read_mac
from friday.core.items import Item
from friday.planner.store import load_settings
from tests.commands.helpers import TZ, App, new_app

HOME = {"id": "home", "name": "Home", "account": "iCloud", "type": "caldav", "color": "#3a5a8c", "writable": True}


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def sync(app: App, **dentist: Any) -> None:
    event = {"id": "DENTIST@1792944000", "calendar": "home", "title": "Dentist", "start": "2026-10-20T10:00:00-04:00",
             "end": "2026-10-20T11:00:00-04:00"} | dentist  # fmt: skip
    app.do("mac_sync", calendars=[HOME], events=[event], since="2026-10-18T00:00:00-04:00",
           until="2026-12-01T00:00:00-05:00")  # fmt: skip
    read_mac(app.conn, load_settings(app.conn, 1), app.now_utc, 1)  # as the server's job reads what the app sent


def dentist(app: App) -> dict[str, Any]:
    (item,) = [r for r in app.table("items") if r["title"] == "Dentist" and r["status"] == "todo"]
    return item


def test_an_event_from_the_macs_calendar_brings_its_alarm_and_follows_it(app: App) -> None:
    sync(app, alert_min=15)
    assert dentist(app)["alert_min"] == 15
    asked = len(app.table("suggestions"))
    sync(app, alert_min=5)
    assert dentist(app)["alert_min"] == 5 and len(app.table("suggestions")) == asked
    sync(app, alert_min=15)  # and back
    assert dentist(app)["alert_min"] == 15


def test_one_with_no_alarm_has_none_not_fridays_10_minutes(app: App) -> None:
    sync(app)
    assert dentist(app)["alert_min"] is None


def test_an_alert_changed_here_goes_to_the_mac_app(app: App) -> None:
    sync(app, alert_min=15)
    app.do("edit", id=dentist(app)["id"], alert_min=30)
    (job,) = [j for j in app.do("mac_writes") if j["op"] == "save"]
    assert job["alerts"] == [30]
    app.do("mac_written", id=job["id"], ok=True)
    app.do("edit", id=dentist(app)["id"], alert_min=None)
    (none,) = [j for j in app.do("mac_writes") if j["op"] == "save"]
    assert none["alerts"] == []  # taken off there too


def test_one_changed_here_isnt_put_back_by_a_read_before_it_goes_there(app: App) -> None:
    sync(app, alert_min=15)
    app.do("edit", id=dentist(app)["id"], alert_min=30)
    sync(app, alert_min=15)  # the calendar still says 15: the Mac app hasn't set it yet
    assert dentist(app)["alert_min"] == 30
    (job,) = [j for j in app.do("mac_writes") if j["op"] == "save"]
    assert job["alerts"] == [30]


def test_a_move_here_leaves_the_calendars_alarms_as_they_are(app: App) -> None:
    sync(app, alert_min=15)
    app.do("edit", id=dentist(app)["id"], start="2026-10-20T11:00", end="2026-10-20T12:00")
    (job,) = [j for j in app.do("mac_writes") if j["op"] == "save"]
    assert job["alerts"] is None


def test_a_new_event_made_here_on_a_mac_calendar_has_its_alert_there(app: App) -> None:
    sync(app)
    app.do("add", title="Study group", when="fixed", start="2026-10-21T15:00", end="2026-10-21T16:00", calendar="home")
    (job,) = [j for j in app.do("mac_writes") if j["op"] == "create"]
    assert job["alerts"] == [10]


def event(alert: int | None) -> Item:
    return Item(id=1, title="Dentist", when="fixed", start_utc="2026-10-20T14:00Z", end_utc="2026-10-20T15:00Z",
                alert_min=alert)  # fmt: skip


def test_googles_bodies_say_its_pop_up_reminder(app: App) -> None:
    assert event_body(event(30), TZ)["reminders"] == {
        "useDefault": False,
        "overrides": [{"method": "popup", "minutes": 30}],
    }
    assert event_body(event(None), TZ)["reminders"] == {"useDefault": False, "overrides": []}
    assert change_body(app.conn, event(10), TZ)["reminders"]["overrides"] == [{"method": "popup", "minutes": 10}]
