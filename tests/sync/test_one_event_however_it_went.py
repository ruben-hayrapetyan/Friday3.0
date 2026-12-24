"""One event stays one on your calendars, however its change went (24 Dec, the audit). Google made a move and its answer
was lost, or the calendar it went back to had held it before: the next try found it gone from where it was, and made it
a second time, without its guests or its video call. An event on two accounts was made again beside its own copy; a new
one read back before its answer came was tied to nothing, so its next change made another.

Monday 19 Oct 2026, 9am."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from friday.commands.eventwrites import write_events
from friday.commands.fetching import sync
from friday.planner.store import event_links
from friday.sim.fakes import Events, FakeGoogle, event
from tests.commands.helpers import App, new_app
from tests.sync.test_a_change_reaches_its_calendar import PASSING, Failing
from tests.sync.test_mac_calendars import calendar as mac_calendar
from tests.sync.test_mac_calendars import mac_event, post

HOME, WORK = "Home@group", "Work@group"
BOTH = {"read": ["Home", "Work"], "trusted": ["Home", "Work"]}
GUEST = [{"email": "sam@example.com"}]


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def dentist_event() -> dict[str, Any]:
    return event("d1", "Dentist", "2026-10-22T14:00", "2026-10-22T15:00") | {"attendees": GUEST}


@pytest.fixture
def lost(monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
    """Google makes the next change of a kind, and its answer never comes."""

    def lose(kind: str) -> None:
        ordinary, left = Events.write, [1]

        def write(self: Events, made: str, its: dict[str, Any]) -> dict[str, Any]:
            out = ordinary(self, made, its)
            if made == kind and left:
                left.pop()
                raise TimeoutError("The read operation timed out")
            return out

        monkeypatch.setattr(Events, "write", write)

    return lose


def dentist(app: App) -> int:
    (its,) = [i["id"] for i in app.table("items") if i["title"].startswith("Dentist") and i["status"] == "todo"]
    return its


def where(app: App) -> str | None:
    return app.do("item", id=dentist(app))["item"]["calendar"]


def held(google: Any, calendar: str) -> list[tuple[str, str, str]]:
    """What's on a calendar: each event's id, title and start."""
    return [(e["id"], e["summary"], e["start"]["dateTime"][:16]) for e in google.calendars_by_id[calendar]]


def round_of(app: App, google: Any, minutes: int = 1, reading: bool = False) -> None:
    app.now_utc += minutes
    write_events(app.conn, app.now_utc, google=google)
    if reading:
        sync(app.conn, app.now_utc, google=google)


# A move whose answer was lost


@pytest.mark.parametrize("reading", [False, True], ids=["tried again", "read in between"])
def test_a_move_whose_answer_was_lost(app: App, lost: Any, reading: bool) -> None:
    google = FakeGoogle({HOME: [], WORK: [dentist_event()]})
    app.do("settings_set", key="gcal", value=BOTH)
    sync(app.conn, app.now_utc, google=google)
    app.do("event_calendar", id=dentist(app), calendar=HOME)
    lost("move")
    round_of(app, google, reading=reading)
    for _ in range(3):
        round_of(app, google)
    assert held(google, HOME) == [("d1", "Dentist", "2026-10-22T14:00")] and held(google, WORK) == []
    assert google.calendars_by_id[HOME][0]["attendees"] == GUEST
    round_of(app, google, 60, reading=True)
    assert where(app) == "Home" and app.do("inbox")["suggestions"] == []
    app.do("edit", id=dentist(app), start="2026-10-22T10:00", end="2026-10-22T11:00")  # and it's that one's from now on
    round_of(app, google)
    assert held(google, HOME) == [("d1", "Dentist", "2026-10-22T10:00")]
    app.do("drop", id=dentist(app))
    round_of(app, google)
    assert held(google, HOME) == []


def test_moved_and_changed_with_the_moves_answer_lost(app: App, lost: Any) -> None:
    google = FakeGoogle({HOME: [], WORK: [dentist_event()]})
    app.do("settings_set", key="gcal", value=BOTH)
    sync(app.conn, app.now_utc, google=google)
    app.do("event_calendar", id=dentist(app), calendar=HOME)
    lost("move")
    round_of(app, google)
    app.do("edit", id=dentist(app), start="2026-10-22T10:00", end="2026-10-22T11:00", title="Dentist (Dr. Lee)")
    for _ in range(3):
        round_of(app, google)
    assert held(google, HOME) == [("d1", "Dentist (Dr. Lee)", "2026-10-22T10:00")] and held(google, WORK) == []


def two_accounts(app: App, invited: bool = False) -> tuple[dict[str, FakeGoogle], FakeGoogle, FakeGoogle]:
    mine = FakeGoogle({"me@g": [dentist_event()]}, primary="me@g")
    copy = event("d1", "Dentist", "2026-10-22T14:00", "2026-10-22T15:00") | {"hangoutLink": "https://meet.example/x"}
    school = FakeGoogle({"school@g": [copy] if invited else []}, primary="school@g")
    accounts = {"me@g": mine, "school@g": school}
    app.do("settings_set", key="gcal", value={"read": ["me", "school"], "trusted": ["me", "school"]})
    sync(app.conn, app.now_utc, google=accounts)
    return accounts, mine, school


@pytest.mark.parametrize("change", [{}, {"title": "Dentist (Dr. Lee)"}])
@pytest.mark.parametrize("kind", ["insert", "delete"])  # made there, then taken off here: either's answer
def test_to_another_accounts_calendar_with_an_answer_lost(
    app: App, lost: Any, kind: str, change: dict[str, str]
) -> None:
    accounts, mine, school = two_accounts(app)
    app.do("event_calendar", id=dentist(app), calendar="school@g")
    lost(kind)
    round_of(app, accounts)
    if change:  # changed here before the next try
        app.do("edit", id=dentist(app), **change)
    for _ in range(3):
        round_of(app, accounts)
    assert held(mine, "me@g") == []
    assert [title for _, title, _ in held(school, "school@g")] == [change.get("title", "Dentist")]
    assert where(app) == "school"


# One that's on both accounts


@pytest.mark.parametrize("change", [{}, {"start": "2026-10-22T10:00", "end": "2026-10-22T11:00"}])
def test_an_invitation_both_addresses_have_moves_onto_its_copy(app: App, change: dict[str, str]) -> None:
    accounts, mine, school = two_accounts(app, invited=True)
    assert where(app) == "me"
    app.do("event_calendar", id=dentist(app), calendar="school@g")
    if change:
        app.do("edit", id=dentist(app), **change)
    for _ in range(3):
        round_of(app, accounts)
    assert held(mine, "me@g") == []
    assert held(school, "school@g") == [("d1", "Dentist", change.get("start", "2026-10-22T14:00"))]
    assert school.calendars_by_id["school@g"][0]["hangoutLink"] == "https://meet.example/x"  # its own, left alone
    round_of(app, accounts, 60, reading=True)
    assert where(app) == "school" and app.do("inbox")["suggestions"] == []


# Back to a calendar it was on before


def test_moved_there_in_google_and_back_in_friday(app: App) -> None:
    google = FakeGoogle({HOME: [], WORK: [dentist_event()]})
    app.do("settings_set", key="gcal", value=BOTH)
    sync(app.conn, app.now_utc, google=google)
    google.events().move(calendarId=WORK, eventId="d1", destination=HOME).execute()  # by hand, in Google
    round_of(app, google, 60, reading=True)
    assert where(app) == "Home"
    app.do("event_calendar", id=dentist(app), calendar=WORK)
    round_of(app, google)
    assert not [w for w in app.table("event_writes") if w["done_utc"] is None]  # the first try does it
    round_of(app, google)
    assert held(google, WORK) == [("d1", "Dentist", "2026-10-22T14:00")] and held(google, HOME) == []
    round_of(app, google, 60, reading=True)
    assert where(app) == "Work" and app.do("inbox")["suggestions"] == []
    app.do("edit", id=dentist(app), start="2026-10-22T10:00", end="2026-10-22T11:00")
    round_of(app, google)
    assert held(google, WORK) == [("d1", "Dentist", "2026-10-22T10:00")]


def test_on_the_mac_back_to_a_calendar_switched_off_here(app: App) -> None:
    calendars = [mac_calendar("home", "Home", writable=True), mac_calendar("work", "Work", writable=True)]
    at = ("Dentist", "2026-10-22T14:00", "2026-10-22T15:00")
    post(app, calendars, [mac_event("d1", "home", *at)])
    post(app, calendars, [mac_event("d1", "work", *at)], minutes_later=5)  # moved in the Calendar app
    app.do("calendar_set", id="home", mac=True, on=False)
    assert where(app) == "Work"
    app.do("event_calendar", id=dentist(app), calendar="home")
    (job,) = app.do("mac_writes")
    app.do("mac_written", id=job["id"], ok=True, event=mac_event("d1", "home", *at))
    assert app.do("mac_writes") == []
    post(app, calendars, [mac_event("d1", "home", *at)], minutes_later=10)
    assert dentist(app)
    app.do("edit", id=dentist(app), title="Dentist (Dr. Lee)")
    (job,) = app.do("mac_writes")
    assert (job["op"], job["calendar"], job["event"].split("@")[0]) == ("save", "home", "d1")


# A new one, read back before its answer came


@pytest.mark.parametrize("trusted", [True, False])
def test_a_new_event_read_before_the_second_try(app: App, lost: Any, trusted: bool) -> None:
    google = FakeGoogle({HOME: [], WORK: []})
    app.do("settings_set", key="gcal", value={"read": ["Work"], "trusted": ["Work"] if trusted else []})
    sync(app.conn, app.now_utc, google=google)
    app.do("settings_set", key="gcal", value={"read": ["Work"], "trusted": ["Work"] if trusted else [],
                                              "new_events_to": WORK})  # fmt: skip
    app.do("add", title="Dentist", when="fixed", start="2026-10-22T19:00", end="2026-10-22T20:00")
    lost("insert")
    round_of(app, google, reading=True)
    round_of(app, google, reading=True)
    assert dentist(app) in event_links(app.conn) and app.do("inbox")["suggestions"] == []
    app.do("edit", id=dentist(app), start="2026-10-22T18:00", end="2026-10-22T19:00")
    round_of(app, google)
    assert [start for _, _, start in held(google, WORK)] == ["2026-10-22T18:00"]
    app.do("drop", id=dentist(app))
    round_of(app, google)
    assert held(google, WORK) == []


@pytest.mark.parametrize("between", [None, "no route", "signed out", "down"])
def test_a_new_event_undone_when_its_answer_was_lost(app: App, lost: Any, between: str | None) -> None:
    """Undone at once, or after more tries that reached nobody: it may be there still."""
    google = FakeGoogle({HOME: [], WORK: []})
    app.do("settings_set", key="gcal", value={"read": ["Work"], "trusted": ["Work"]})
    sync(app.conn, app.now_utc, google=google)
    app.do("settings_set", key="gcal", value={"read": ["Work"], "trusted": ["Work"], "new_events_to": WORK})
    added = app.full("add", payload={"title": "Dentist", "when": "fixed", "start": "2026-10-22T19:00",
                                     "end": "2026-10-22T20:00"}, provisional=False).command_id  # fmt: skip
    lost("insert")
    round_of(app, google)
    if between:
        round_of(app, Failing(PASSING[between]))
    app.do("undo", command_id=added)
    for _ in range(3):
        round_of(app, google, reading=True)
    assert held(google, WORK) == [] and app.do("inbox")["suggestions"] == []
    assert [i for i in app.table("items") if i["status"] == "todo"] == []


def dentist_made_and_unheard_of(app: App, lost: Any) -> FakeGoogle:
    """A new event Google has made, as it says so, but its answer never came."""
    google = FakeGoogle({HOME: [], WORK: []})
    app.do("settings_set", key="gcal", value={"read": ["Work"], "trusted": ["Work"]})
    sync(app.conn, app.now_utc, google=google)
    app.do("settings_set", key="gcal", value={"read": ["Work"], "trusted": ["Work"], "new_events_to": WORK})
    app.do("add", title="Dentist", when="fixed", start="2026-10-22T19:00", end="2026-10-22T20:00")
    lost("insert")
    round_of(app, google)
    google.calendars_by_id[WORK][0] |= {"created": "2026-10-19T13:01:05.000Z", "updated": "2026-10-19T13:01:05.310Z"}
    return google


@pytest.mark.parametrize("reading", [False, True], ids=["tried again", "read in between"])
@pytest.mark.parametrize("to", [
    {"title": "Dr. Lee"}, {"location": "Room 2"}, {"alert_min": 30},
    {"start": "2026-10-23T18:00", "end": "2026-10-23T19:00"},
])  # fmt: skip
def test_a_new_event_changed_when_its_answer_was_lost(app: App, lost: Any, to: dict[str, Any], reading: bool) -> None:
    """Tried again, Google has it already, as it was then: what you changed since is still to go."""
    google = dentist_made_and_unheard_of(app, lost)
    app.do("edit", id=dentist(app), **to)
    if reading:
        sync(app.conn, app.now_utc, google=google)
    for _ in range(3):
        round_of(app, google, 30, reading=True)
    (there,) = google.calendars_by_id[WORK]
    (here,) = [app.do("item", id=i["id"])["item"] for i in app.table("items") if i["status"] == "todo"]
    alerts = [r["minutes"] for r in there["reminders"]["overrides"]]
    assert {
        "title": there["summary"],
        "location": there.get("location"),
        "alert_min": alerts[0] if alerts else None,
        "start": there["start"]["dateTime"][:16],
        "end": there["end"]["dateTime"][:16],
    } == {k: here[k] for k in ("title", "location", "alert_min", "start", "end")}
    assert {k: here[k] for k in to} == to and app.do("inbox")["suggestions"] == []


def test_a_new_event_moved_in_google_when_its_answer_was_lost(app: App, lost: Any) -> None:
    """The second try finds it moved there: that's the calendar's news, not something to put back."""
    google = dentist_made_and_unheard_of(app, lost)
    (there,) = google.calendars_by_id[WORK]
    moved = event("d1", "Dentist", "2026-10-22T21:00", "2026-10-22T22:00")
    there |= {"start": moved["start"], "end": moved["end"], "updated": "2026-10-19T13:01:40.000Z"}
    for _ in range(3):
        round_of(app, google, 30, reading=True)
    assert [start for _, _, start in held(google, WORK)] == ["2026-10-22T21:00"]
    assert app.do("item", id=dentist(app))["item"]["start"] == "2026-10-22T21:00"


@pytest.mark.parametrize("why", ["slow", "dropped", "down"])
def test_a_new_event_undone_that_never_got_there_isnt_made_after_all(app: App, why: str) -> None:
    """Not even for a minute, to be deleted again: Friday looks whether it's there."""
    google = FakeGoogle({HOME: [], WORK: []})
    app.do("settings_set", key="gcal", value={"read": ["Work"], "trusted": ["Work"]})
    sync(app.conn, app.now_utc, google=google)
    app.do("settings_set", key="gcal", value={"read": ["Work"], "trusted": ["Work"], "new_events_to": WORK})
    added = app.full("add", payload={"title": "Dentist", "when": "fixed", "start": "2026-10-22T19:00",
                                     "end": "2026-10-22T20:00"}, provisional=False).command_id  # fmt: skip
    round_of(app, Failing(PASSING[why]))
    app.do("undo", command_id=added)
    for _ in range(3):
        round_of(app, google, reading=True)
    assert google.writes == [] and [w for w in app.table("event_writes") if w["done_utc"] is None] == []


@pytest.mark.parametrize("gone", ["drop", "undo"])
def test_a_new_event_taken_back_and_wanted_again_when_its_answer_was_lost(app: App, lost: Any, gone: str) -> None:
    google = dentist_made_and_unheard_of(app, lost)
    added = app.conn.execute("SELECT max(id) FROM command_log WHERE command = 'add'").fetchone()[0]
    payload = {"id": dentist(app)} if gone == "drop" else {"command_id": added}
    taken_back = app.full(gone, payload=payload, provisional=False).command_id
    round_of(app, google)  # it's there: its delete goes next
    round_of(app, google)
    assert held(google, WORK) == []
    app.do("undo", command_id=taken_back)
    for _ in range(3):
        round_of(app, google, 30, reading=True)
    assert [(title, start) for _, title, start in held(google, WORK)] == [("Dentist", "2026-10-22T19:00")]
    assert where(app) == "Work" and app.do("inbox")["suggestions"] == []


@pytest.mark.parametrize("name", ["drop", "edit"])
def test_a_change_undone_when_its_answer_was_lost(app: App, lost: Any, name: str) -> None:
    google = FakeGoogle({HOME: [], WORK: [dentist_event()]})
    app.do("settings_set", key="gcal", value=BOTH)
    sync(app.conn, app.now_utc, google=google)
    its = {"id": dentist(app)} | ({"title": "Dentist (Dr. Lee)"} if name == "edit" else {})
    changed = app.full(name, payload=its, provisional=False).command_id
    lost("delete" if name == "drop" else "patch")
    round_of(app, google)
    app.do("undo", command_id=changed)
    for _ in range(3):
        round_of(app, google, 30, reading=True)
    assert [(title, start) for _, title, start in held(google, WORK)] == [("Dentist", "2026-10-22T14:00")]
    assert where(app) == "Work"


# "This and later", with one of them opened again before it went


@pytest.mark.parametrize("opened, left", [
    ("2026-10-28", ["2026-10-21", "2026-10-28"]),  # the very one it was deleted from
    ("2026-11-04", ["2026-10-21", "2026-11-04"]),
    ("2026-11-11", ["2026-10-21", "2026-11-11"]),
])  # fmt: skip
def test_a_time_opened_again_stays_and_the_others_still_go(app: App, opened: str, left: list[str]) -> None:
    times = [event(f"r_{day.replace('-', '')}", "Club", f"{day}T18:00", f"{day}T19:00") | {"recurringEventId": "r"}
             for day in ("2026-10-21", "2026-10-28", "2026-11-04", "2026-11-11", "2026-11-18")]  # fmt: skip
    google = FakeGoogle({WORK: times}, rules={"r": "FREQ=WEEKLY;BYDAY=WE"})
    app.do("settings_set", key="gcal", value={"read": ["Work"], "trusted": ["Work"]})
    sync(app.conn, app.now_utc, google=google)
    ids = {i["occurrence_date"]: i["id"] for i in app.table("items")}
    app.do("series_delete", id=app.table("series")[0]["id"], from_id=ids["2026-10-28"], from_calendar=True)
    app.do("reopen", id=ids[opened])
    for _ in range(3):
        round_of(app, google, 30, reading=True)
    assert [e["start"]["dateTime"][:10] for e in google.calendars_by_id[WORK]] == left
    assert {d for d, n in ids.items() if app.do("item", id=n)["item"]["status"] == "todo"} == set(left)
