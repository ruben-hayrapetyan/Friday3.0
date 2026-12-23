"""Your plan published to Google as a calendar called "Friday", and the same Google account in the computer's own
calendars. 23 Dec, the audit: the computer's copy of it was read back as real events, so the planner worked round its
own old plan, published that, and read it back again; and each first publish the connection cut short left one more
"Friday" calendar in Google."""

from pathlib import Path
from typing import Any

import pytest

from friday.commands.fetching import sync
from friday.commands.google import publish_plan
from friday.planner.service import replan
from friday.planner.store import kv_get
from friday.sim.fakes import Call, Events, FakeGoogle
from friday.sync.gcal import Block, event_body, same
from tests.commands.helpers import App, new_app

ACCOUNT = "me@example.com"


def published(app: App, calendar: str = "friday1@group") -> None:
    app.conn.execute(
        "INSERT INTO kv (user_id, key, value) VALUES (1, 'gcal_publish', json(?))",
        [f'{{"calendar": "{calendar}", "account": "{ACCOUNT}", "plan": 1, "at": "2026-10-19T12:00Z"}}'],
    )


def calendar(cid: str, name: str, account: str = ACCOUNT, kind: str = "caldav") -> dict[str, Any]:
    return {"id": cid, "name": name, "account": account, "type": kind, "writable": True}


def event(cid: str, title: str) -> dict[str, Any]:
    at = {"start": "2026-10-20T15:00:00-04:00", "end": "2026-10-20T16:00:00-04:00"}
    return {"id": f"{title}@1", "calendar": cid, "title": title} | at


def posted(app: App, calendars: list[dict[str, Any]], events: list[dict[str, Any]]) -> None:
    window = {"since": "2026-10-18T00:00:00-04:00", "until": "2026-11-16T00:00:00-05:00"}
    app.do("mac_sync", calendars=calendars, events=events, **window)
    sync(app.conn, app.now_utc)


def on(app: App) -> dict[str, bool]:
    return {c["name"]: c["on"] for c in app.do("mac_calendars")}


def titles(app: App) -> list[str]:
    return sorted(i["title"] for i in app.table("items") if i["status"] == "todo")


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


@pytest.mark.parametrize("account", [ACCOUNT, "Google", "Cornell"])  # a Mac names an account as you called it
def test_the_computers_copy_of_the_published_plan_starts_off(app: App, account: str) -> None:
    published(app)
    posted(
        app,
        [calendar("plan", "Friday", account), calendar("home", "Home", "iCloud")],
        [event("plan", "Essay draft"), event("home", "Dinner with Ana")],
    )
    assert on(app) == {"Friday": False, "Home": True} and titles(app) == ["Dinner with Ana"]


def test_one_already_read_stops_once_and_its_events_leave(app: App) -> None:
    calendars, events = [calendar("plan", "Friday")], [event("plan", "Essay draft")]
    posted(app, calendars, events)
    assert titles(app) == ["Essay draft"]
    published(app)
    posted(app, calendars, events)
    assert on(app) == {"Friday": False} and titles(app) == []


def test_a_calendar_of_yours_called_friday_can_be_switched_back_on(app: App) -> None:
    calendars, events = [calendar("mine", "Friday")], [event("mine", "Game night")]
    published(app)
    posted(app, calendars, events)
    app.do("calendar_set", id="mine", on=True, mac=True)
    for _ in range(2):  # and stays on, however often the calendars are read
        posted(app, calendars, events)
    assert on(app) == {"Friday": True} and titles(app) == ["Game night"]


def test_another_friday_is_read_as_ever(app: App) -> None:
    # not Google's: iCloud's, one kept on this Mac; and with nothing published, any
    published(app)
    posted(app, [calendar("a", "Friday", "iCloud"), calendar("b", "Friday", "On My Mac", "local")], [])
    assert all(on(app).values())


def test_with_nothing_published_a_google_calendar_called_friday_is_read(app: App) -> None:
    posted(app, [calendar("a", "Friday")], [event("a", "Game night")])
    assert on(app) == {"Friday": True} and titles(app) == ["Game night"]


def test_the_plan_is_published_as_free_time() -> None:
    # as the Mac's own plan calendar is: a copy that slips through never blocks time
    block = Block(key="1", title="Essay", start="2026-10-20T15:00:00-04:00", end="2026-10-20T16:00:00-04:00",
                  tentative=False, link=None)  # fmt: skip
    body = event_body(block)
    assert body["transparency"] == "transparent" and same(body, body)
    before = {k: v for k, v in body.items() if k != "transparency"}
    assert not same(before, body)  # one published before is made free


class CutShort(FakeGoogle):
    """Its connection drops on the first few events added."""

    failing = 3

    def events(self) -> Events:
        google = self

        class Dropping(Events):
            def insert(self, **given: Any) -> Call:
                if google.failing:
                    google.failing -= 1
                    raise ConnectionError("dropped")
                return super().insert(**given)

        return Dropping(self)


def test_a_first_publish_cut_short_goes_on_in_the_calendar_it_made(app: App) -> None:
    app.do("add", text="essay due wed 17:00 ~3h")
    replan(app.conn, app.now_utc)
    app.do("settings_set", key="gcal", value={"publish": True})
    google = CutShort()
    before = set(google.names)
    for minute in range(3):
        with pytest.raises(ConnectionError):
            publish_plan(app.conn, app.now_utc + minute, google=google)
    assert publish_plan(app.conn, app.now_utc + 3, google=google)
    (made,) = set(google.names) - before
    assert kv_get(app.conn, "gcal_publish", {})["calendar"] == made
    assert "essay" in {e["summary"] for e in google.calendars_by_id[made]}
