"""An event from your calendar keeps its calendar's alert, quietly (21 Dec, approved: UI/goals-4-2/notifications.html):
read again with another alert, the event Friday made of it changes with it, and nothing is asked in the Inbox; an
event made from your calendar never gets Friday's own 10 minutes.

Black box over the reading pipeline (suggesting.take, as the Google and Mac calendars use it): a trusted calendar's
event, its reminder 30 minutes before, then 10, then none. Monday 19 Oct 2026 in New York.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from friday.commands.suggesting import take
from friday.core.time import parse_local, to_utc
from friday.ingest import ics
from friday.planner.store import load_settings
from tests.commands.helpers import TZ, App, new_app

READ = ics.reading(r"^(due|deadline)[: ]", r"\bexam\b", r"\blecture\b", kind="Event")


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def calendar(app: App) -> dict[str, Any]:
    app.conn.execute(
        "INSERT INTO sources (user_id, kind, name, config, trusted, enabled) VALUES (1, 'gcal', 'Cornell', '{}', 1, 1)"
    )
    return dict(app.conn.execute("SELECT * FROM sources ORDER BY id DESC LIMIT 1").fetchone())


def reading(reminders: dict[str, Any] | None) -> Callable[[], list[ics.Found]]:
    event: dict[str, Any] = {"id": "dentist", "summary": "Dentist", "start": {"dateTime": "2026-10-21T15:00:00-04:00"},
                             "end": {"dateTime": "2026-10-21T16:00:00-04:00"}}  # fmt: skip
    if reminders is not None:
        event["reminders"] = reminders
    found = ics.google_event(event, TZ, READ)
    assert found is not None
    return lambda: [found]


def read(app: App, source: dict[str, Any], reminders: dict[str, Any] | None) -> None:
    until = to_utc(parse_local("2026-11-30T00:00"), TZ)
    take(app.conn, source, reading(reminders), load_settings(app.conn, 1), app.now_utc, 1, until)


def dentist(app: App) -> dict[str, Any]:
    (item,) = [r for r in app.table("items") if r["title"] == "Dentist" and r["status"] == "todo"]
    return item


def popup(minutes: int) -> dict[str, Any]:
    return {"useDefault": False, "overrides": [{"method": "popup", "minutes": minutes}]}


def test_an_event_from_your_calendar_keeps_its_alert_and_follows_it_quietly(app: App) -> None:
    source = calendar(app)
    read(app, source, popup(30))
    assert dentist(app)["alert_min"] == 30
    asked = len(app.table("suggestions"))
    read(app, source, popup(10))  # changed in Google: only its reminder
    assert dentist(app)["alert_min"] == 10
    assert len(app.table("suggestions")) == asked, "nothing asked about"
    read(app, source, {"useDefault": False})  # taken off there
    assert dentist(app)["alert_min"] is None


def test_one_with_no_alert_there_has_none_here_not_fridays_10_minutes(app: App) -> None:
    read(app, calendar(app), {"useDefault": False})
    assert dentist(app)["alert_min"] is None
