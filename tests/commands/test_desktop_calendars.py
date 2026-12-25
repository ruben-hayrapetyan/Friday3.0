"""Friday for Linux and the desktop's own calendars, the server's half (22 Dec, the user: "why don't the linux ppl js
sign into google the same way as mac does"): Linux/calendars.py sends them as the Mac app sends the Mac's. A calendar
it lists but couldn't read keeps the events Friday had, whatever that reading says; words about the Mac name this
computer there; and the status says how the desktop stands. On a Mac nothing changes."""

import json
from pathlib import Path
from typing import Any

import pytest

from friday.commands.fetching import FAILURES_FOR_BANNER, failing_sources, gone_calendars, sync
from friday.core import linux_app
from friday.core.items import FieldError
from tests.commands.helpers import App, new_app

SINCE, UNTIL = "2026-10-18T00:00:00-04:00", "2027-10-17T00:00:00-04:00"
WORK = {"id": "work", "name": "Work", "account": "me@example.com", "type": "caldav", "writable": True}
HOME = {"id": "home", "name": "Home", "account": "me@example.com", "type": "caldav", "writable": True}


def event(eid: str, cid: str, title: str, day: str) -> dict[str, Any]:
    return {"id": f"{eid}@1", "calendar": cid, "title": title, "start": f"{day}T10:00:00-04:00",
            "end": f"{day}T11:00:00-04:00"}  # fmt: skip


STANDUP = event("s", "work", "Standup", "2026-10-22")
REVIEW = event("r", "work", "Yearly review", "2027-06-10")  # past Friday's own weeks: kept ahead
DINNER = event("d", "home", "Dinner", "2026-10-22")


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path)
    post(app, [WORK, HOME], [STANDUP, REVIEW, DINNER])
    return app


@pytest.fixture
def linux(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FRIDAY_APP_HOST", "linux")
    monkeypatch.setattr(linux_app, "desktop_calendars", None)


def post(app: App, calendars: list[dict], events: list[dict]) -> None:
    app.do("mac_sync", calendars=calendars, events=events, since=SINCE, until=UNTIL)
    sync(app.conn, app.now_utc)


def planned(app: App) -> set[str]:
    return {i["title"] for i in app.table("items") if i["when_kind"] == "fixed" and i["status"] == "todo"}


def ahead(app: App) -> set[str]:
    return {e["title"] for e in app.do("phone_snapshot")["ahead"]}


def test_a_calendar_that_couldnt_be_read_keeps_its_events(app: App) -> None:
    assert planned(app) == {"Standup", "Dinner"} and ahead(app) == {"Yearly review"}
    for _ in range(FAILURES_FOR_BANNER + 1):
        post(app, [WORK | {"unread": True}, HOME], [])  # Home read, its dinner deleted
    assert planned(app) == {"Standup"} and ahead(app) == {"Yearly review"}
    assert gone_calendars(app.conn, 1) == [] and failing_sources(app.conn, 1) == []
    assert [c["name"] for c in app.do("mac_calendars") if c["on"]] == ["Home", "Work"]
    assert app.do("inbox")["suggestions"] == []


def test_read_again_what_went_meanwhile_goes(app: App) -> None:
    post(app, [WORK | {"unread": True}, HOME], [DINNER])
    post(app, [WORK, HOME], [DINNER])
    assert planned(app) == {"Dinner"} and ahead(app) == set()


def test_events_with_an_unread_calendar_are_refused(app: App) -> None:
    with pytest.raises(FieldError, match="wasn't read"):
        app.do("mac_sync", calendars=[WORK | {"unread": True}], events=[STANDUP], since=SINCE, until=UNTIL)


def test_one_never_read_before_has_no_events_yet(tmp_path: Path) -> None:
    app = new_app(tmp_path)
    post(app, [WORK | {"unread": True}], [])
    assert planned(app) == set() and [c["name"] for c in app.do("mac_calendars")] == ["Work"]


@pytest.mark.parametrize(("host", "computer"), [("linux", "computer"), ("", "Mac")])
def test_a_calendar_thats_gone_names_the_computer_its_gone_from(app: App, monkeypatch: pytest.MonkeyPatch, host: str,
                                                                computer: str) -> None:  # fmt: skip
    monkeypatch.setenv("FRIDAY_APP_HOST", host)
    for _ in range(FAILURES_FOR_BANNER):
        post(app, [HOME], [DINNER])
    assert failing_sources(app.conn, 1) == [f"Work can't be read: No longer on your {computer}"]
    said = app.do("calendar_set", id="work", mac=True, on=False)
    assert said["message"] == f"Stopped reading Work: it's no longer on your {computer}"


@pytest.mark.parametrize(("host", "owner"), [("linux", "This computer"), ("", "The Mac")])
def test_one_that_takes_no_changes_says_whose(app: App, monkeypatch: pytest.MonkeyPatch, host: str, owner: str) -> None:
    monkeypatch.setenv("FRIDAY_APP_HOST", host)
    post(app, [WORK | {"writable": False}, HOME], [STANDUP, DINNER])
    with pytest.raises(FieldError, match=f"{owner} doesn't let you change this calendar's events"):
        app.do("calendar_set", id="work", mac=True, editable=True)
    with pytest.raises(FieldError, match="no such calendar on (this computer|the Mac)"):
        app.do("calendar_set", id="never", mac=True, on=True)


def test_status_says_how_the_desktop_stands(app: App, linux: None, monkeypatch: pytest.MonkeyPatch) -> None:
    assert app.do("status")["desktop_calendars"] is None  # not said yet
    for stands in ("reading", "none", "package", "failed"):
        monkeypatch.setattr(linux_app, "desktop_calendars", stands)
        assert app.do("status")["desktop_calendars"] == stands


def test_on_a_mac_the_status_says_nothing_of_it(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FRIDAY_APP_HOST", raising=False)
    assert app.do("status")["desktop_calendars"] is None


def test_the_events_kept_are_the_ones_last_read(app: App) -> None:
    """Glass box: what the sync job reads (`mac_events`) still holds them, beside what was read this time."""
    post(app, [WORK | {"unread": True}, HOME], [DINNER])
    kept = json.loads(app.conn.execute("SELECT value FROM kv WHERE key = 'mac_events'").fetchone()[0])
    assert [e["summary"] for e in kept["work"]] == ["Standup"] and [e["summary"] for e in kept["home"]] == ["Dinner"]
