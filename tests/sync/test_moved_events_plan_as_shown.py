"""24 Dec, the audit: an event on its way to another calendar is on that calendar for the planner too, as its card says.
Moved from a calendar that only shows (its events don't take your time) to one that counts, the plan made for the move
still had work over it, and once the move was written nothing asked for a new plan. And of a repeat across two
calendars, hiding one hides its own times: moved out of a hidden calendar "from this one on", every time stayed
hidden, as the first was still on it."""

from pathlib import Path

import pytest

from friday.commands.eventwrites import write_events
from friday.planner.hidden import hidden_of
from friday.planner.snapshot import take_snapshot
from friday.planner.store import load_settings
from tests.commands.helpers import App, new_app
from tests.sync.test_event_moves import CLASSES, WORK, calendars, lecture, read


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def takes_time(app: App, event: int) -> bool:
    """Whether the planner keeps the event's time off work; its card says the same."""
    planned = next(i for i in take_snapshot(app.conn, app.now_utc).items if i.id == event).blocks_time
    said = app.do("item", id=event)["item"]["left_out"] is None
    assert planned == said, "the plan and the event's card say different things"
    return planned


def only_shown(app: App, name: str) -> None:
    """Settings, Calendars: work may go over this calendar's events."""
    app.do("settings_set", key="busy", value=app.do("settings")["busy"] | {"calendars": {name: False}})


def test_an_event_moved_takes_time_as_its_new_calendar_does_before_it_is_written_and_after(app: App) -> None:
    google = calendars()
    read(app, google, also=("Work",))
    only_shown(app, "Work")
    event = lecture(app)["id"]
    assert takes_time(app, event)
    app.do("event_calendar", id=event, calendar=WORK)
    assert not takes_time(app, event)
    write_events(app.conn, app.now_utc, google=google)
    assert not takes_time(app, event)
    app.do("event_calendar", id=event, calendar=CLASSES)
    assert takes_time(app, event)
    write_events(app.conn, app.now_utc, google=google)
    assert takes_time(app, event)


def test_an_event_made_on_a_calendar_that_only_shows_takes_no_time(app: App) -> None:
    google = calendars()
    read(app, google, also=("Work",))
    only_shown(app, "Work")
    booking = {"title": "Room 5 booking", "when": "fixed", "start": "2026-10-19T14:00", "end": "2026-10-19T17:00"}
    made = app.do("add", **booking, calendar=WORK)["item"]["id"]
    assert not takes_time(app, made)
    write_events(app.conn, app.now_utc, google=google)
    assert not takes_time(app, made)


def test_an_event_kept_only_in_friday_takes_time(app: App) -> None:
    google = calendars()
    read(app, google, also=("Work",))
    only_shown(app, "Work")
    event = lecture(app)["id"]
    app.do("event_calendar", id=event, calendar=WORK)
    write_events(app.conn, app.now_utc, google=google)
    app.do("event_calendar", id=event, calendar="")
    assert takes_time(app, event)


@pytest.fixture
def gyms(app: App) -> list[int]:
    """Gym every Tuesday: the first on Work, moved to Classes from the second on."""
    google = calendars()
    read(app, google, also=("Work",))
    times = {"start": "2026-10-20T18:00", "end": "2026-10-20T19:00"}
    app.do("add", title="Gym", when="fixed", every="tue", **times, calendar=WORK)
    write_events(app.conn, app.now_utc, google=google)
    found = [i["id"] for i in app.table("items") if i["title"] == "Gym"]
    app.do("event_calendar", id=found[1], calendar=CLASSES)
    write_events(app.conn, app.now_utc, google=google)
    return found


@pytest.mark.parametrize("hide, kept", [("Work", slice(1, None)), ("Classes", slice(0, 1))])
def test_a_repeat_across_two_calendars_hides_only_the_hidden_ones(
    app: App, gyms: list[int], hide: str, kept: slice
) -> None:
    look = app.do("settings")["calendar_look"]
    app.do("settings_set", key="calendar_look", value=look | {"toolbar": [hide]})
    hidden = hidden_of(app.conn, load_settings(app.conn), 1)
    assert [g for g in gyms if hidden.calendar(g) is None] == gyms[kept]
    fixed = app.do("plan", start="2026-10-19T00:00", end="2026-11-30T00:00")["fixed"]
    assert {f["id"] for f in fixed if f["title"] == "Gym"} == set(gyms[kept][:6]) & {f["id"] for f in fixed}
    assert any(f["title"] == "Gym" for f in fixed)
    # in Settings, Repeating, while a time of it still to come is on a calendar you see
    assert [s["title"] for s in app.do("series_list")] == ["Gym"]


def test_a_repeat_all_on_a_hidden_calendar_is_out_of_the_repeats_too(app: App) -> None:
    google = calendars()
    read(app, google, also=("Work",))
    times = {"start": "2026-10-20T18:00", "end": "2026-10-20T19:00"}
    app.do("add", title="Gym", when="fixed", every="tue", **times, calendar=WORK)
    write_events(app.conn, app.now_utc, google=google)
    look = app.do("settings")["calendar_look"]
    app.do("settings_set", key="calendar_look", value=look | {"toolbar": ["Work"]})
    assert app.do("series_list") == []
