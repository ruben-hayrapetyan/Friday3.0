"""What an event's calendar has of it that another service's can't take along: its guests, its attachments, its video
call (24 Dec, the user's answer: "The line under each calendar says what stays behind, before you pick. Only calendars
of another service say it, and only for what this event has."). Counted as it's read, kept beside what's compared: a
guest added is no change to ask you about."""

import json
from pathlib import Path
from typing import Any

import pytest

from friday.commands.eventwrites import write_events
from friday.commands.fetching import sync
from friday.sim.fakes import FakeGoogle, event
from tests.commands.helpers import App, new_app
from tests.sync.test_google_accounts import ME, SCHOOL
from tests.sync.test_mac_calendars import GMAIL, WRITABLE, calendar, mac_event, post, written

CLASSES, WORK = "Classes@group", "Work@group"
YOU = {"email": "you@example.com", "self": True, "responseStatus": "accepted"}
SAM, ANA, LEE = ({"email": f"{n}@example.com"} for n in ("sam", "ana", "lee"))
ROOM = {"email": "room@example.com", "resource": True}
CALL = {"hangoutLink": "https://meet.google.com/abc", "conferenceData": {"entryPoints": [{"entryPointType": "video"}]}}
PHONE_ONLY = {"conferenceData": {"entryPoints": [{"entryPointType": "phone"}]}}


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def google_with(**extra: Any) -> FakeGoogle:
    lecture = event("a1", "Lab meeting", "2026-10-20T10:00", "2026-10-20T11:15", **extra)
    return FakeGoogle({CLASSES: [lecture], WORK: []})


def read(app: App, google: FakeGoogle, minutes_later: int = 0) -> None:
    app.do("settings_set", key="gcal", value={"read": ["Classes"], "trusted": ["Classes"]})
    sync(app.conn, app.now_utc + minutes_later, google=google)


def meeting(app: App, title: str = "Lab meeting") -> dict[str, Any]:
    """Its details: what the page's Calendar menu goes by."""
    return app.do("item", id=next(i["id"] for i in app.table("items") if i["title"] == title))


def said(app: App, title: str = "Lab meeting") -> str | None:
    return meeting(app, title)["stays_behind"]


@pytest.mark.parametrize(
    ("has", "words"),
    [
        ({"attendees": [YOU, SAM, ANA, LEE]} | CALL, "Its 3 guests and video call stay behind"),
        ({"attendees": [YOU, SAM]}, "Its guest stays behind"),
        ({"attendees": [SAM, ANA]}, "Its 2 guests stay behind"),
        (CALL, "Its video call stays behind"),
        ({"attachments": [{"title": "Agenda"}]}, "Its attachment stays behind"),
        (
            {"attendees": [YOU, SAM, ANA], "attachments": [{"title": "a"}, {"title": "b"}]} | CALL,
            "Its 2 guests, 2 attachments and video call stay behind",
        ),
        ({"attendees": [YOU, ROOM]}, None),  # you, and a room: nobody you'd lose
        ({"attendees": [YOU]} | PHONE_ONLY, None),
        ({}, None),
    ],
)
def test_only_what_this_event_has_is_said(app: App, has: dict[str, Any], words: str | None) -> None:
    read(app, google_with(**has))
    assert said(app) == words


def test_a_calendar_it_goes_to_whole_is_named(app: App) -> None:
    read(app, google_with(attendees=[YOU, SAM]))
    assert set(meeting(app)["whole_to"]) == {CLASSES, WORK}  # Google moves it there itself, guests and all


def test_another_accounts_calendar_is_another_service_unless_one_account_has_both(app: App) -> None:
    read(app, google_with(attendees=[YOU, SAM]))
    listed = json.loads(next(k["value"] for k in app.table("kv") if k["key"] == "google_calendars"))
    for c in listed:
        c["account"] = ME if c["id"] == CLASSES else SCHOOL
    keep = "UPDATE kv SET value = ? WHERE key = 'google_calendars'"
    app.conn.execute(keep, [json.dumps(listed)])
    assert meeting(app)["whole_to"] == [CLASSES]
    next(c for c in listed if c["id"] == WORK)["accounts"] = [SCHOOL, ME]  # shared with the account it's in
    app.conn.execute(keep, [json.dumps(listed)])
    assert set(meeting(app)["whole_to"]) == {CLASSES, WORK}


def test_a_guest_or_a_call_added_later_is_known_and_never_asked_about(app: App) -> None:
    google = google_with()
    read(app, google)
    assert said(app) is None
    google.calendars_by_id[CLASSES][0] |= {"attendees": [YOU, SAM]} | CALL
    read(app, google, minutes_later=60)
    assert said(app) == "Its guest and video call stay behind"
    assert app.do("inbox")["suggestions"] == []
    google.calendars_by_id[CLASSES][0] |= {"attendees": [YOU]}
    read(app, google, minutes_later=120)
    assert said(app) == "Its video call stays behind"


def test_a_real_change_that_comes_with_a_guest_is_still_a_change(app: App) -> None:
    google = google_with(attendees=[YOU, SAM])
    read(app, google)
    google.calendars_by_id[CLASSES][0] |= event("a1", "Lab meeting", "2026-10-20T14:00", "2026-10-20T15:00",
                                                attendees=[YOU, SAM, ANA])  # fmt: skip
    read(app, google, minutes_later=60)
    assert meeting(app)["item"]["start"] == "2026-10-20T14:00" and said(app) == "Its 2 guests stay behind"


def test_a_change_saved_there_keeps_it(app: App) -> None:
    google = google_with(attendees=[YOU, SAM])
    read(app, google)
    app.do("edit", id=meeting(app)["item"]["id"], start="2026-10-20T12:00", end="2026-10-20T13:00")
    write_events(app.conn, app.now_utc, google=google)
    assert said(app) == "Its guest stays behind"


def test_moved_out_there_is_nothing_left_to_stay_behind(app: App) -> None:
    google = google_with(attendees=[YOU, SAM])
    read(app, google)
    it = meeting(app)["item"]["id"]
    app.do("event_calendar", id=it, calendar="")
    write_events(app.conn, app.now_utc, google=google)
    read(app, google, minutes_later=60)
    app.do("event_calendar", id=it, calendar=WORK)
    write_events(app.conn, app.now_utc, google=google)
    assert said(app) is None


def test_one_moved_whole_still_has_it(app: App) -> None:
    google = google_with(attendees=[YOU, SAM])
    read(app, google)
    app.do("event_calendar", id=meeting(app)["item"]["id"], calendar=WORK)
    write_events(app.conn, app.now_utc, google=google)
    assert said(app) == "Its guest stays behind" and WORK in meeting(app)["whole_to"]


def test_a_mac_events_guests_and_call_stay_in_its_account(app: App) -> None:
    other = calendar("family", "Family", writable=True)
    gathering = mac_event("d1", "home", "Dinner", "2026-10-20T19:00", "2026-10-20T21:00", guests=3, call=True)
    post(app, [WRITABLE, other, GMAIL], [gathering])
    assert said(app, "Dinner") == "Its 3 guests and video call stay behind"
    assert set(meeting(app, "Dinner")["whole_to"]) == {"home", "family"}  # iCloud's, not the Google account's
    app.do("edit", id=meeting(app, "Dinner")["item"]["id"], title="Dinner at Sam's")
    (job,) = app.do("mac_writes")
    written(app, job, eid="d1", cid="home", title="Dinner at Sam's", start="2026-10-20T19:00", end="2026-10-20T21:00",
            guests=3, call=True)  # fmt: skip
    assert said(app, "Dinner at Sam's") == "Its 3 guests and video call stay behind"


def test_from_a_mac_app_that_doesnt_say_nothing_is_claimed(app: App) -> None:
    post(app, [WRITABLE], [mac_event("d1", "home", "Dinner", "2026-10-20T19:00", "2026-10-20T21:00")])
    assert said(app, "Dinner") is None


def test_a_to_do_or_an_event_only_in_friday_has_nothing_to_leave(app: App) -> None:
    app.do("add", title="Chess", when="fixed", start="2026-10-21T19:00", end="2026-10-21T21:00", calendar="")
    app.do("add", title="Essay", duration_min=60)
    for title in ("Chess", "Essay"):
        assert (said(app, title), meeting(app, title)["whole_to"]) == (None, [])
