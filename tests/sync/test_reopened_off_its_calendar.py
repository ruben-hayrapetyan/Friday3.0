"""An event deleted in Google itself, or cancelled there, and opened again in Friday: it's in your week, and says it's
only there (25 Dec: it still read "Classes" and "saves to calendar", with nothing on that calendar)."""

from pathlib import Path

import pytest

from friday.commands.eventwrites import write_events
from friday.commands.fetching import sync
from friday.sim.fakes import FakeGoogle, event
from tests.commands.helpers import App, new_app

CAL = "Classes@group"


def dentist() -> dict:
    return event("d1", "Dentist", "2026-10-22T14:00", "2026-10-22T15:00")


@pytest.fixture
def google() -> FakeGoogle:
    return FakeGoogle({CAL: [dentist()]})


@pytest.fixture
def app(tmp_path: Path, google: FakeGoogle) -> App:
    app = new_app(tmp_path)
    app.do("settings_set", key="gcal", value={"read": ["Classes"], "trusted": ["Classes"]})
    sync(app.conn, app.now_utc, google=google)
    google.calendars_by_id[CAL].clear()
    sync(app.conn, app.now_utc + 60, google=google)
    return app


def the_item(app: App) -> dict:
    return app.table("items")[0]


@pytest.mark.parametrize("back", ["reopen", "undo"])
def test_it_says_its_only_in_friday(app: App, google: FakeGoogle, back: str) -> None:
    item = the_item(app)
    assert item["status"] == "dropped"
    if back == "undo":  # deleted here as well, and taken back
        app.do("reopen", id=item["id"])
        app.do("drop", id=item["id"])
        app.do("undo", command_id=app.results[-1].command_id)
    else:
        app.do("reopen", id=item["id"])
    shown = app.do("item", id=item["id"])["item"]
    assert (shown["status"], shown["calendar"], shown["saves_to_calendar"]) == ("todo", None, False)
    assert write_events(app.conn, app.now_utc, google=google) == 0
    sync(app.conn, app.now_utc + 120, google=google)
    assert the_item(app)["status"] == "todo" and google.calendars_by_id[CAL] == []


def test_and_can_be_put_on_a_calendar(app: App, google: FakeGoogle) -> None:
    item = the_item(app)["id"]
    app.do("reopen", id=item)
    app.do("event_calendar", id=item, calendar=CAL)
    write_events(app.conn, app.now_utc, google=google)
    assert [e["summary"] for e in google.calendars_by_id[CAL]] == ["Dentist"]


def test_back_on_its_calendar_its_that_one(app: App, google: FakeGoogle) -> None:
    app.do("reopen", id=the_item(app)["id"])
    google.calendars_by_id[CAL].append(dentist())
    sync(app.conn, app.now_utc + 120, google=google)
    (item,) = app.table("items")
    assert app.do("item", id=item["id"])["item"]["calendar"] == "Classes"
    google.calendars_by_id[CAL][0] |= {"summary": "Orthodontist"}  # and followed, as before
    sync(app.conn, app.now_utc + 180, google=google)
    assert [i["title"] for i in app.table("items")] == ["Orthodontist"]
