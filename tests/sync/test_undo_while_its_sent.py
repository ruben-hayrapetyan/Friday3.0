"""Undo pressed while Friday is sending the change to a calendar (24 Dec, the audit). It took the change back here, and
the rest was sent all the same: a repeat of 52 times, deleted and brought back, was emptied out of Google, and at the
next readings out of Friday; an event moved and moved back stayed at two times; one added and undone stayed in Google.

A change being sent counts as sent: the calendar is told how it is now, once it has gone. One not begun isn't sent.
Monday 19 Oct 2026, 9am."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from friday.commands.eventwrites import write_events
from friday.commands.fetching import sync
from friday.core.items import FieldError
from friday.sim.fakes import Events, FakeGoogle, event
from tests.commands.helpers import App, new_app
from tests.sync.test_mac_calendars import GMAIL, LECTURE, WRITABLE, creates, events, mac_event, post

WORK, HOME = "Work@group", "Home@group"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def google_with(app: App, *its: dict[str, Any], new_events_to: str | None = WORK) -> FakeGoogle:
    google = FakeGoogle({WORK: list(its), HOME: []})
    app.do("settings_set", key="gcal", value={"read": ["Work", "Home"], "trusted": ["Work", "Home"]})
    sync(app.conn, app.now_utc, google=google)
    if new_events_to:
        app.do("settings_set", key="gcal", value={"read": ["Work", "Home"], "trusted": ["Work", "Home"],
                                                  "new_events_to": new_events_to})  # fmt: skip
    return google


DENTIST = event("e1", "Dentist", "2026-10-22T09:00", "2026-10-22T10:00")


@pytest.fixture
def during(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """Something happens as Google makes the nth change of a kind: after it's made, before Friday hears."""

    def when(kind: str, happens: Callable[[], Any], nth: int = 1) -> None:
        ordinary, seen = Events.write, []

        def write(self: Events, made: str, its: dict[str, Any]) -> dict[str, Any]:
            out = ordinary(self, made, its)
            seen.extend([made] if made == kind else [])
            if made == kind and len(seen) == nth:
                happens()
            return out

        monkeypatch.setattr(Events, "write", write)

    return when


def change(app: App, name: str, **payload: Any) -> int:
    return app.full(name, payload=payload, provisional=False).command_id or 0


def there(google: FakeGoogle, calendar: str = WORK) -> list[tuple[str, str]]:
    return sorted((e["summary"], e["start"]["dateTime"][:16]) for e in google.calendars_by_id[calendar])


def here(app: App) -> list[tuple[str, str]]:
    ids = [i["id"] for i in app.table("items") if i["when_kind"] == "fixed" and i["status"] == "todo"]
    return sorted((i["title"], i["start"]) for i in (app.do("item", id=n)["item"] for n in ids))


def on(app: App, google: FakeGoogle, rounds: int = 4) -> None:
    """The next minutes: what waits is sent, and the calendars are read."""
    for _ in range(rounds):
        app.now_utc += 30
        write_events(app.conn, app.now_utc, google=google)
        sync(app.conn, app.now_utc, google=google)


def dentist(app: App) -> int:
    return next(i["id"] for i in app.table("items") if i["title"] == "Dentist")


def settled(app: App) -> bool:
    return not [w for w in app.table("event_writes") if w["done_utc"] is None]


# A repeat of many times


@pytest.mark.parametrize("nth", [1, 2, 10, 24])
def test_a_deleted_repeat_brought_back_is_whole_again_here_and_there(app: App, during: Any, nth: int) -> None:
    google = google_with(app)
    app.do("add", title="Gym", when="fixed", start="2026-10-19T17:00", end="2026-10-19T18:00", every="mon,wed")
    write_events(app.conn, app.now_utc, google=google)
    whole = there(google)
    assert len(whole) >= 24 and whole == here(app)
    gone = change(app, "series_delete", id=app.table("series")[0]["id"])
    during("delete", lambda: app.do("undo", command_id=gone), nth)
    write_events(app.conn, app.now_utc, google=google)
    assert here(app) == whole
    on(app, google)
    assert there(google) == here(app) and set(whole) <= set(here(app)) and settled(app)


@pytest.mark.parametrize(("press", "more"), [
    ("series_delete", {}), ("series_stop", {}), ("series_edit", {"title": "Gym class", "every": "tue,thu"}),
])  # fmt: skip
def test_a_new_repeat_deleted_stopped_or_changed_while_its_made(
    app: App, during: Any, press: str, more: dict[str, str]
) -> None:
    """The time being made just then isn't left behind in Google, unseen here."""
    google = google_with(app)
    gym = app.do("add", title="Gym", when="fixed", start="2026-10-19T17:00", end="2026-10-19T18:00", every="mon,wed")
    during("insert", lambda: app.do(press, id=gym["series_id"], **more), 3)
    write_events(app.conn, app.now_utc, google=google)
    on(app, google)
    assert there(google) == here(app) and settled(app)
    titles = [title for title, _ in here(app)]
    assert titles.count("Gym class") > 10 if more else titles == []


def test_a_new_repeat_stopped_and_started_again_while_its_made(app: App, during: Any) -> None:
    google = google_with(app)
    gym = app.do("add", title="Gym", when="fixed", start="2026-10-20T07:30", end="2026-10-20T09:00", every="week")
    whole = here(app)

    def off_and_on() -> None:
        app.do("series_stop", id=gym["series_id"])
        app.do("series_resume", id=gym["series_id"])

    during("insert", off_and_on, 3)
    write_events(app.conn, app.now_utc, google=google)
    on(app, google)
    assert there(google) == here(app) and set(whole) <= set(here(app)) and settled(app)


def test_put_on_the_calendar_and_undone_after_the_first(app: App, during: Any) -> None:
    google = google_with(app, new_events_to=None)
    for day in range(20, 28):
        app.do("add", title=f"Chess {day}", when="fixed", start=f"2026-10-{day}T19:00", end=f"2026-10-{day}T20:00")
    google_with_new = {"read": ["Work", "Home"], "trusted": ["Work", "Home"], "new_events_to": WORK}
    app.do("settings_set", key="gcal", value=google_with_new)
    all_of_them = here(app)
    put = change(app, "events_to_calendar")
    during("insert", lambda: app.do("undo", command_id=put))
    write_events(app.conn, app.now_utc, google=google)
    on(app, google)
    assert there(google) == [] and here(app) == all_of_them and settled(app)


# One event


def test_a_delete(app: App, during: Any) -> None:
    google = google_with(app, DENTIST)
    gone = change(app, "drop", id=dentist(app))
    during("delete", lambda: app.do("undo", command_id=gone))
    write_events(app.conn, app.now_utc, google=google)
    on(app, google)
    assert there(google) == here(app) == [("Dentist", "2026-10-22T09:00")] and settled(app)


def test_a_deleted_event_opened_again(app: App, during: Any) -> None:
    google = google_with(app, DENTIST)
    app.do("drop", id=dentist(app))
    during("delete", lambda: app.do("reopen", id=dentist(app)))
    write_events(app.conn, app.now_utc, google=google)
    on(app, google)
    assert there(google) == here(app) == [("Dentist", "2026-10-22T09:00")] and settled(app)


@pytest.mark.parametrize("to", [
    {"start": "2026-10-22T14:00", "end": "2026-10-22T15:00"}, {"title": "Dentist, late"}, {"location": "8 Elm St"},
])  # fmt: skip
def test_a_change(app: App, during: Any, to: dict[str, str]) -> None:
    google = google_with(app, DENTIST)
    changed = change(app, "edit", id=dentist(app), **to)
    during("patch", lambda: app.do("undo", command_id=changed))
    write_events(app.conn, app.now_utc, google=google)
    on(app, google)
    assert there(google) == here(app) == [("Dentist", "2026-10-22T09:00")] and settled(app)
    assert not google.calendars_by_id[WORK][0].get("location")


@pytest.mark.parametrize("to", [HOME, ""])
def test_a_move_to_another_calendar(app: App, during: Any, to: str) -> None:
    google = google_with(app, DENTIST)
    moved = change(app, "event_calendar", id=dentist(app), calendar=to)
    during("move" if to else "delete", lambda: app.do("undo", command_id=moved))
    write_events(app.conn, app.now_utc, google=google)
    assert app.do("item", id=dentist(app))["item"]["calendar"] == "Work"
    on(app, google)
    assert there(google) == here(app) == [("Dentist", "2026-10-22T09:00")] and there(google, HOME) == []
    assert settled(app)


def test_a_new_event(app: App, during: Any) -> None:
    google = google_with(app, DENTIST)
    added = change(app, "add", title="Chess", when="fixed", start="2026-10-21T19:00", end="2026-10-21T20:00")
    during("insert", lambda: app.do("undo", command_id=added))
    write_events(app.conn, app.now_utc, google=google)
    on(app, google)
    assert there(google) == here(app) == [("Dentist", "2026-10-22T09:00")]
    assert app.do("inbox")["suggestions"] == [] and settled(app)


@pytest.mark.parametrize("when", ["at once", "once it's made", "once it's gone again"])
@pytest.mark.parametrize("gone", ["undo", "drop"])
def test_a_new_event_taken_back_and_wanted_again(app: App, during: Any, gone: str, when: str) -> None:
    google = google_with(app)
    added = change(app, "add", title="Chess", when="fixed", start="2026-10-21T19:00", end="2026-10-21T20:00")
    its = app.table("items")[0]["id"]
    taken_back: list[int] = []

    def take_back() -> None:
        taken_back.append(change(app, gone, **({"command_id": added} if gone == "undo" else {"id": its})))
        if when == "at once":
            app.do("undo", command_id=taken_back[0])

    during("insert", take_back)
    write_events(app.conn, app.now_utc, google=google)
    if when == "once it's gone again":
        on(app, google)
        assert there(google) == here(app) == [] and settled(app)
    if when != "at once":
        app.do("undo", command_id=taken_back[0])
    on(app, google)
    assert there(google) == here(app) == [("Chess", "2026-10-21T19:00")] and settled(app)


def test_a_new_repeat_undone_after_some_of_it_went(app: App, during: Any) -> None:
    google = google_with(app, DENTIST)
    added = change(app, "add", title="Gym", when="fixed", start="2026-10-19T17:00", end="2026-10-19T18:00",
                   every="mon,wed")  # fmt: skip
    during("insert", lambda: app.do("undo", command_id=added), 3)
    write_events(app.conn, app.now_utc, google=google)
    on(app, google)
    assert there(google) == here(app) == [("Dentist", "2026-10-22T09:00")] and settled(app)


def test_a_new_event_sent_elsewhere_while_its_made(app: App, during: Any) -> None:
    google = google_with(app)
    app.do("add", title="Chess", when="fixed", start="2026-10-21T19:00", end="2026-10-21T20:00")
    its = app.table("items")[0]["id"]
    during("insert", lambda: app.do("event_calendar", id=its, calendar=HOME))
    write_events(app.conn, app.now_utc, google=google)
    on(app, google)
    assert there(google) == [] and there(google, HOME) == here(app) == [("Chess", "2026-10-21T19:00")]


# What isn't under way


def test_what_hadnt_begun_isnt_sent_and_a_try_that_failed_is_taken_back(app: App) -> None:
    google = google_with(app, DENTIST)
    moved = change(app, "edit", id=dentist(app), start="2026-10-22T14:00", end="2026-10-22T15:00")
    ordinary, google.events = google.events, lambda: 1 / 0  # Google fails
    write_events(app.conn, app.now_utc, google=google)
    google.events = ordinary
    app.do("undo", command_id=moved)
    assert app.table("event_writes") == []
    on(app, google)
    assert there(google) == [("Dentist", "2026-10-22T09:00")] and google.patches == []


def test_friday_quit_while_a_delete_was_sent_and_it_was_undone(app: App, during: Any) -> None:
    """Whether Google had it, Friday never heard: brought back, the event is there again, once."""

    class Quit(BaseException):
        pass

    def quit_now() -> None:
        raise Quit

    google = google_with(app, DENTIST)
    gone = change(app, "drop", id=dentist(app))
    during("delete", quit_now)
    with pytest.raises(Quit):
        write_events(app.conn, app.now_utc, google=google)
    app.do("undo", command_id=gone)
    on(app, google)
    assert there(google) == here(app) == [("Dentist", "2026-10-22T09:00")] and settled(app)


def test_a_waiting_changes_number_is_never_anothers(app: App) -> None:
    """The one just taken back had its number given to the next, which was then marked as sent."""
    google_with(app, DENTIST)
    moved = change(app, "edit", id=dentist(app), start="2026-10-22T14:00", end="2026-10-22T15:00")
    first = app.table("event_writes")[-1]["id"]
    app.do("undo", command_id=moved)
    app.do("edit", id=dentist(app), title="Dentist, late")
    assert app.table("event_writes")[-1]["id"] > first


# The Mac's calendars: the Mac app is handed what waits, and makes it one by one


def job(app: App) -> dict[str, Any]:
    (waiting,) = app.do("mac_writes")
    return waiting


def test_a_delete_the_mac_app_is_making_is_undone(app: App) -> None:
    post(app, [WRITABLE], [LECTURE])
    its = events(app)["Dentist"]["id"]
    gone = change(app, "drop", id=its)
    handed = job(app)
    app.do("mac_write_start", id=handed["id"])
    app.do("undo", command_id=gone)
    app.do("mac_written", id=handed["id"], ok=True)
    again = creates(app)[0]
    assert (again["op"], again["title"], again["start"][:16]) == ("create", "Dentist", "2026-10-20T14:00")
    post(app, [WRITABLE], [], minutes_later=5)  # the Mac's next reading: not there yet, and still here
    assert "Dentist" in events(app)


def test_a_change_the_mac_app_is_making_is_undone(app: App) -> None:
    post(app, [WRITABLE], [LECTURE])
    its = events(app)["Dentist"]["id"]
    moved = change(app, "edit", id=its, start="2026-10-20T15:00", end="2026-10-20T16:00")
    handed = job(app)
    app.do("mac_write_start", id=handed["id"])
    app.do("undo", command_id=moved)
    app.do("mac_written", id=handed["id"], ok=True,
           event=mac_event("l1", "home", "Dentist", "2026-10-20T15:00", "2026-10-20T16:00"))  # fmt: skip
    back = job(app)
    assert (back["op"], back["start"][:16]) == ("save", "2026-10-20T14:00") and back["id"] != handed["id"]


def test_one_the_mac_app_hadnt_begun_is_refused(app: App) -> None:
    post(app, [WRITABLE], [LECTURE])
    its = events(app)["Dentist"]["id"]
    gone = change(app, "drop", id=its)
    handed = job(app)
    app.do("undo", command_id=gone)
    with pytest.raises(FieldError, match="isn't waiting any more"):
        app.do("mac_write_start", id=handed["id"])
    assert app.do("mac_writes") == []


def test_one_that_failed_on_the_mac_is_taken_back(app: App) -> None:
    post(app, [WRITABLE], [LECTURE])
    gone = change(app, "drop", id=events(app)["Dentist"]["id"])
    handed = job(app)
    app.do("mac_write_start", id=handed["id"])
    app.do("mac_written", id=handed["id"], ok=False, error="Calendar said no")
    app.do("undo", command_id=gone)
    assert app.do("mac_writes") == [] and app.table("event_writes") == []


def test_a_delete_tried_and_undone_meanwhile_isnt_made_after_all(app: App) -> None:
    """Failed only after the undo: the event stays, and nothing waits for ever."""
    post(app, [WRITABLE], [LECTURE])
    gone = change(app, "drop", id=events(app)["Dentist"]["id"])
    handed = job(app)
    app.do("mac_write_start", id=handed["id"])
    app.do("undo", command_id=gone)
    app.do("mac_written", id=handed["id"], ok=False, error="Calendar said no")
    for waiting in app.do("mac_writes"):
        if waiting["op"] == "delete":
            with pytest.raises(FieldError):
                app.do("mac_write_start", id=waiting["id"])
    assert [w["op"] for w in app.do("mac_writes")] in ([], ["save"])
    post(app, [WRITABLE], [LECTURE], minutes_later=5)
    assert "Dentist" in events(app)


def test_a_new_event_the_mac_app_is_making_is_undone(app: App) -> None:
    post(app, [WRITABLE, GMAIL], [])
    app.do("settings_set", key="gcal", value={"new_events_to": GMAIL["id"]})
    added = change(app, "add", title="Chess", when="fixed", start="2026-10-21T19:00", end="2026-10-21T20:00")
    (handed,) = creates(app)
    app.do("mac_write_start", id=handed["id"])
    app.do("undo", command_id=added)
    made = {"id": "n1", "calendar": GMAIL["id"], "title": "Chess", "start": handed["start"], "end": handed["end"]}
    app.do("mac_written", id=handed["id"], ok=True, event=made)
    assert events(app) == {} and job(app)["op"] == "delete"


def test_one_deleted_while_the_mac_app_made_it_and_wanted_again_once_gone(app: App) -> None:
    post(app, [WRITABLE, GMAIL], [])
    app.do("settings_set", key="gcal", value={"new_events_to": GMAIL["id"]})
    app.do("add", title="Chess", when="fixed", start="2026-10-21T19:00", end="2026-10-21T20:00")
    (handed,) = creates(app)
    app.do("mac_write_start", id=handed["id"])
    gone = change(app, "drop", id=events(app)["Chess"]["id"])
    made = {"id": "n1", "calendar": GMAIL["id"], "title": "Chess", "start": handed["start"], "end": handed["end"]}
    app.do("mac_written", id=handed["id"], ok=True, event=made)
    delete = job(app)
    app.do("mac_write_start", id=delete["id"])
    app.do("mac_written", id=delete["id"], ok=True)
    app.do("undo", command_id=gone)
    (again,) = creates(app)
    assert (again["title"], again["calendar"], again["start"]) == ("Chess", GMAIL["id"], handed["start"])


def test_starting_one_twice_or_after_its_done(app: App) -> None:
    """The Mac app quit on the way, and asks again: it's still to be made; once made, it isn't."""
    post(app, [WRITABLE], [LECTURE])
    app.do("drop", id=events(app)["Dentist"]["id"])
    handed = job(app)
    app.do("mac_write_start", id=handed["id"])
    app.do("mac_write_start", id=handed["id"])
    app.do("mac_written", id=handed["id"], ok=True)
    with pytest.raises(FieldError):
        app.do("mac_write_start", id=handed["id"])
    with pytest.raises(FieldError):
        app.do("mac_write_start", id=999)
