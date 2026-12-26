"""A change you make to an event reaches its calendar, and changes only what you changed (23 Dec, the audit).

- Google couldn't be reached, was busy, or wanted you to sign in again: the change waits for it, however long. It was
  given up after five tries, five minutes, while the status line said "Friday tries again by itself".
- Only what you changed is sent: setting an alert put an event moved in Google since back at its old time.
- Moved to another Google account's calendar, it's made there: Google refused the move, and Friday showed it as moved.
- Moved on the Mac and changed at once, it's one event, not the moved one and a second."""

import socket
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httplib2
import pytest
from google.auth.exceptions import RefreshError, TransportError
from googleapiclient.errors import HttpError

from friday.commands.eventwrites import write_events
from friday.commands.fetching import sync
from friday.commands.unsent import failed_writes, waiting_writes
from friday.core.plain import passing
from friday.planner.hidden import MAX_TRIES
from friday.sim.fakes import FakeGoogle, event
from tests.commands.helpers import App, new_app
from tests.sync.test_mac_calendars import calendar, mac_event

CAL = "Classes@group"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)  # Monday 19 Oct 2026, 9am


def google_with(app: App, *names: str, new_events_to: str | None = CAL) -> FakeGoogle:
    its = event("d1", "Dentist", "2026-10-22T14:00", "2026-10-22T15:00") | {"location": "12 Main St"}
    google = FakeGoogle({CAL: [its], **{f"{n}@group": [] for n in names}})
    read(app, google, 0, None)
    if new_events_to:
        read(app, google, 0, new_events_to)
    return google


def read(app: App, google: Any, minutes: int, new_events_to: str | None = CAL) -> None:
    value: dict[str, Any] = {"read": ["Classes"], "trusted": ["Classes"]}
    app.do("settings_set", key="gcal", value=value | ({"new_events_to": new_events_to} if new_events_to else {}))
    sync(app.conn, app.now_utc + minutes, google=google)


def dentist(app: App) -> dict[str, Any]:
    return next(i for i in app.table("items") if i["title"].startswith("Dentist"))


def there(google: FakeGoogle, cal: str = CAL) -> dict[str, str]:
    """What's on a calendar: each title and its start."""
    return {e["summary"]: (e["start"].get("dateTime") or e["start"]["date"])[:16]
            for e in google.calendars_by_id[cal]}  # fmt: skip


def http(status: int, said: str = "") -> HttpError:
    return HttpError(SimpleNamespace(status=status, reason=said or "Error"), said.encode())  # type: ignore[arg-type]


class Failing:
    """Google while something is wrong: every call fails that way."""

    def __init__(self, error: Exception) -> None:
        self.error, self.asked = error, 0

    def events(self) -> "Failing":
        return self

    def __getattr__(self, call: str) -> Any:
        def fail(**_: Any) -> Any:
            self.asked += 1
            raise self.error

        return fail


PASSING = {
    "no route": OSError(65, "No route to host"),
    "no network": OSError(51, "Network is unreachable"),
    "no name": httplib2.ServerNotFoundError("Unable to find the server at www.googleapis.com"),
    "no lookup": socket.gaierror(8, "nodename nor servname provided, or not known"),
    "dropped": ConnectionResetError("Connection reset by peer"),
    "slow": TimeoutError("The read operation timed out"),
    "no renewal": TransportError("HTTPSConnectionPool: Failed to resolve 'oauth2.googleapis.com'"),
    "signed out": RefreshError("invalid_grant: Token has been expired or revoked."),
    "too many": http(429, "Too Many Requests"),
    "too fast": http(403, "Rate Limit Exceeded"),
    "down": http(503, "Service Unavailable"),
}
REFUSED = {
    "not yours": http(403, "Forbidden"),
    "bad": http(400, "Invalid start time"),
    "gone calendar": LookupError("that calendar isn't in your Google accounts any more"),
    "a bug": KeyError("start"),
    "a file": FileNotFoundError(2, "No such file or directory"),
}


@pytest.mark.parametrize(("error", "waits"), [*((e, True) for e in PASSING.values()),
                                              *((e, False) for e in REFUSED.values())])  # fmt: skip
def test_which_failures_pass_by_themselves(error: Exception, waits: bool) -> None:
    assert passing(error) is waits


# Waiting for Google


@pytest.mark.parametrize("why", PASSING)
def test_made_moved_and_deleted_while_google_couldnt_take_it_all_reach_it_after(app: App, why: str) -> None:
    google = google_with(app)
    google.calendars_by_id[CAL].append(event("l1", "Lunch", "2026-10-23T12:00", "2026-10-23T13:00"))
    read(app, google, 60)
    app.do("edit", id=dentist(app)["id"], start="2026-10-22T11:00", end="2026-10-22T12:00")
    app.do("drop", id=next(i["id"] for i in app.table("items") if i["title"] == "Lunch"))
    app.do("add", title="Chess", when="fixed", start="2026-10-24T19:00", end="2026-10-24T20:00")
    down = Failing(PASSING[why])
    for minute in range(200):
        assert write_events(app.conn, app.now_utc + minute, google=down) == 0
    assert write_events(app.conn, app.now_utc + 200, google=google) == 3
    assert there(google) == {"Dentist": "2026-10-22T11:00", "Chess": "2026-10-24T19:00"}
    assert waiting_writes(app.conn, app.now_utc + 201) == failed_writes(app.conn) == []


def test_offline_each_minute_asks_once_not_once_a_change(app: App) -> None:
    """Fifty changes waiting, each waiting out its own look-up, would hold up every other job."""
    google_with(app)
    for day in range(20, 26):
        app.do("add", title=f"Run {day}", when="fixed", start=f"2026-10-{day}T07:00", end=f"2026-10-{day}T08:00")
    down = Failing(PASSING["no route"])
    write_events(app.conn, app.now_utc, google=down)
    assert down.asked == 1
    busy = Failing(PASSING["down"])  # answered: another change may well go through
    write_events(app.conn, app.now_utc, google=busy)
    assert busy.asked == 6


def test_a_refusal_is_still_given_up_and_doesnt_promise_another_try(app: App) -> None:
    google = google_with(app)
    app.do("edit", id=dentist(app)["id"], title="Dentist (Dr. Lee)")
    refusing = Failing(REFUSED["bad"])
    for _ in range(MAX_TRIES + 2):
        write_events(app.conn, app.now_utc, google=refusing)
    assert refusing.asked == MAX_TRIES
    (said,) = failed_writes(app.conn)
    assert said == (
        "Couldn't save Dentist (Dr. Lee) to Google: the calendar said no (400); the details are in Settings → Advanced "
        "→ Diagnose. Friday has stopped trying; change it again to try once more."
    )
    app.do("edit", id=dentist(app)["id"], title="Dentist, Dr. Lee")  # which does
    assert write_events(app.conn, app.now_utc, google=google) == 1
    assert failed_writes(app.conn) == [] and list(there(google)) == ["Dentist, Dr. Lee"]


def test_failures_that_pass_dont_use_up_a_refusals_tries(app: App) -> None:
    google_with(app)
    app.do("edit", id=dentist(app)["id"], title="Dentist (Dr. Lee)")
    for error in [PASSING["no route"], REFUSED["bad"]] * (MAX_TRIES - 1):
        write_events(app.conn, app.now_utc, google=Failing(error))
    (job,) = app.table("event_writes")
    assert job["tries"] == MAX_TRIES - 1


@pytest.mark.parametrize(("error", "sent"), [
    ("OSError: [Errno 65] No route to host", 1),
    ("The calendar failed in a way Friday didn't expect (ServerNotFoundError: Unable to find the server at "
     "www.googleapis.com). Friday tries again by itself; the details are in Settings → Advanced → Diagnose.", 1),
    ("The calendar couldn't be reached. Friday tries again by itself; if it lasts, check the address in Settings.", 1),
    ("The calendar had a problem on its side (503). Friday tries again by itself; nothing to do unless it lasts.", 1),
    ("The calendar said no (400); the details are in Settings → Advanced → Diagnose.", 0),
])  # fmt: skip
def test_what_was_given_up_offline_before_is_sent_now(app: App, error: str, sent: int) -> None:
    google = google_with(app)
    app.do("edit", id=dentist(app)["id"], start="2026-10-22T11:00", end="2026-10-22T12:00")
    app.conn.execute("UPDATE event_writes SET tries = ?, error = ?", [MAX_TRIES, error])
    assert write_events(app.conn, app.now_utc, google=google) == sent


def test_what_waits_is_said_after_a_while_in_words(app: App) -> None:
    google_with(app)
    app.do("edit", id=dentist(app)["id"], title="Dentist (Dr. Lee)")
    write_events(app.conn, app.now_utc, google=Failing(PASSING["no name"]))
    assert waiting_writes(app.conn, app.now_utc + 1) == []  # a moment without Wi-Fi is nothing to say
    late = app.now_utc + 10
    assert waiting_writes(app.conn, late) == [
        "Your change to Dentist (Dr. Lee) isn't in Google yet: Friday can't reach the internet. It sends it once "
        "you're back online."
    ]
    app.do("add", title="Chess", when="fixed", start="2026-10-24T19:00", end="2026-10-24T20:00")
    app.do("add", title="Party", when="fixed", start="2026-10-25T19:00", end="2026-10-25T20:00")
    write_events(app.conn, app.now_utc, google=Failing(PASSING["no route"]))
    assert waiting_writes(app.conn, late) == [
        "Your changes to Dentist (Dr. Lee) and 2 more aren't in Google yet: Friday can't reach the internet. It sends "
        "them once you're back online."
    ]
    write_events(app.conn, app.now_utc, google=Failing(PASSING["signed out"]))
    (said,) = waiting_writes(app.conn, late)
    assert "Connect it again in Settings → Integrations" in said and "invalid_grant" not in said
    write_events(app.conn, app.now_utc, google=Failing(PASSING["down"]))
    (said,) = waiting_writes(app.conn, late)
    assert "had a problem on its side (503)" in said and "tries again by itself" in said


@pytest.mark.parametrize("back", ["undo", "reopen"])
def test_deleted_offline_and_brought_back_offline_it_stays(app: App, back: str) -> None:
    google = google_with(app)
    app.do("drop", id=dentist(app)["id"])
    deleted = app.results[-1].command_id
    for minute in range(3):
        write_events(app.conn, app.now_utc + minute, google=Failing(PASSING["no route"]))
    app.do("undo", command_id=deleted) if back == "undo" else app.do("reopen", id=dentist(app)["id"])
    write_events(app.conn, app.now_utc + 9, google=google)
    assert there(google) == {"Dentist": "2026-10-22T14:00"}
    read(app, google, 60)
    assert dentist(app)["status"] == "todo" and len(app.table("items")) == 1


def test_a_change_made_offline_can_be_undone_offline(app: App) -> None:
    google = google_with(app)
    app.do("edit", id=dentist(app)["id"], start="2026-10-22T11:00", end="2026-10-22T12:00")
    moved = app.results[-1].command_id
    write_events(app.conn, app.now_utc, google=Failing(PASSING["no route"]))
    app.do("undo", command_id=moved)
    write_events(app.conn, app.now_utc + 1, google=google)
    assert there(google) == {"Dentist": "2026-10-22T14:00"} and google.writes == []


# Only what you changed


def moved_there(google: FakeGoogle, start: str, end: str) -> None:
    its = google.calendars_by_id[CAL][0]
    its |= {k: v for k, v in event("d1", "", start, end).items() if k in ("start", "end")}


@pytest.mark.parametrize("change", [{"alert_min": 30}, {"location": "8 Elm St"}, {"title": "Dentist (Dr. Lee)"},
                                    {"notes": "Bring the X-rays"}])  # fmt: skip
def test_what_you_didnt_change_is_left_as_the_calendar_has_it(app: App, change: dict[str, Any]) -> None:
    google = google_with(app)
    moved_there(google, "2026-10-22T16:00", "2026-10-22T17:00")  # and Friday hasn't read it yet
    app.do("edit", id=dentist(app)["id"], **change)
    write_events(app.conn, app.now_utc, google=google)
    assert list(there(google).values()) == ["2026-10-22T16:00"]
    assert all("start" not in body and "end" not in body for body in google.patches)
    read(app, google, 60)
    shown = app.do("item", id=dentist(app)["id"])["item"]
    assert (shown["start"], shown["end"]) == ("2026-10-22T16:00", "2026-10-22T17:00")
    assert all(shown[k] == v for k, v in change.items())


def test_a_time_you_changed_is_sent_and_changed_back_too(app: App) -> None:
    google = google_with(app)
    for start, end in (("11:00", "12:00"), ("14:00", "15:00"), ("14:00", "16:00")):
        app.do("edit", id=dentist(app)["id"], start=f"2026-10-22T{start}", end=f"2026-10-22T{end}")
        assert write_events(app.conn, app.now_utc, google=google) == 1
        assert there(google) == {"Dentist": f"2026-10-22T{start}"}
        assert google.calendars_by_id[CAL][0]["end"]["dateTime"][11:16] == end


def test_on_the_mac_too(app: App) -> None:
    home = calendar("home", "Home", writable=True)
    held = mac_event("d1", "home", "Dentist", "2026-10-22T14:00", "2026-10-22T15:00")
    window = {"since": "2026-10-18T00:00:00-04:00", "until": "2026-12-14T00:00:00-05:00"}
    app.do("mac_sync", calendars=[home], events=[held], **window)
    sync(app.conn, app.now_utc)
    app.do("edit", id=dentist(app)["id"], location="8 Elm St")
    (job,) = app.do("mac_writes")
    assert (job["location"], job["start"], job["end"], job["title"]) == ("8 Elm St", None, None, None)
    # the Mac app sets the place alone; the event had been moved there since
    now = held | {"location": "8 Elm St", "start": "2026-10-22T16:00:00-04:00", "end": "2026-10-22T17:00:00-04:00"}
    app.do("mac_written", id=job["id"], ok=True, event=now)
    app.do("mac_sync", calendars=[home], events=[now], **window)
    sync(app.conn, app.now_utc + 1)
    shown = app.do("item", id=dentist(app)["id"])["item"]
    assert (shown["start"], shown["location"]) == ("2026-10-22T16:00", "8 Elm St")
    app.do("edit", id=dentist(app)["id"], start="2026-10-22T09:00", end="2026-10-22T10:00")
    (job,) = app.do("mac_writes")
    assert (job["start"], job["location"]) == ("2026-10-22T13:00:00Z", None)


def test_a_change_waiting_keeps_its_time_when_the_calendar_changes_something_else(app: App) -> None:
    google = google_with(app)
    app.do("edit", id=dentist(app)["id"], start="2026-10-22T11:00", end="2026-10-22T12:00", location="8 Elm St")
    google.calendars_by_id[CAL][0]["summary"] = "Dentist: Dr. Lee"
    read(app, google, 60)  # read before the change is sent
    shown = app.do("item", id=dentist(app)["id"])["item"]
    assert (shown["title"], shown["start"], shown["location"]) == ("Dentist: Dr. Lee", "2026-10-22T11:00", "8 Elm St")
    write_events(app.conn, app.now_utc, google=google)
    assert there(google) == {"Dentist: Dr. Lee": "2026-10-22T11:00"}
    google.calendars_by_id[CAL][0]["summary"] = "Dentist"
    moved_there(google, "2026-10-22T16:00", "2026-10-22T17:00")
    read(app, google, 120)  # and with nothing waiting, all of it counts
    assert app.do("item", id=dentist(app)["id"])["item"]["start"] == "2026-10-22T16:00"


def test_made_all_day_and_timed_again_google_takes_both(app: App) -> None:
    """Google keeps what a change doesn't name: `date` sent alone left `dateTime` beside it, which it refuses."""
    google = google_with(app)
    for start, end, shown in (("2026-10-22T00:00", "2026-10-23T00:00", {"date": "2026-10-22"}),
                              ("2026-10-22T10:00", "2026-10-22T11:00", None)):  # fmt: skip
        app.do("edit", id=dentist(app)["id"], start=start, end=end)
        assert write_events(app.conn, app.now_utc, google=google) == 1
        its = google.calendars_by_id[CAL][0]
        assert its["start"] == shown if shown else its["start"]["dateTime"].startswith("2026-10-22T10:00")
        assert set(its["start"]) == set(its["end"]) and len(its["start"]) == 1


# To another account's calendar


def two_accounts(app: App, shared: bool = False) -> tuple[dict[str, FakeGoogle], FakeGoogle, FakeGoogle]:
    its = event("d1", "Dentist", "2026-10-22T14:00", "2026-10-22T15:00") | {"description": "Zoom: https://zoom.us/j/1"}
    mine = FakeGoogle({"me@g": [its]} | ({"school@g": []} if shared else {}), primary="me@g")
    school = FakeGoogle({"school@g": []}, primary="school@g")
    if shared:
        school.calendars_by_id["school@g"] = mine.calendars_by_id["school@g"]
    accounts = {"me@g": mine, "school@g": school}
    app.do("settings_set", key="gcal", value={"read": ["me", "school"], "trusted": ["me", "school"]})
    sync(app.conn, app.now_utc, google=accounts)
    return accounts, mine, school


def test_moved_to_another_accounts_calendar_its_made_there_and_gone_here(app: App) -> None:
    accounts, mine, school = two_accounts(app)
    its = dentist(app)["id"]
    app.do("event_calendar", id=its, calendar="school@g")
    assert write_events(app.conn, app.now_utc, google=accounts) == 1
    assert there(mine, "me@g") == {} and there(school, "school@g") == {"Dentist": "2026-10-22T14:00"}
    assert school.calendars_by_id["school@g"][0]["description"] == "Zoom: https://zoom.us/j/1"
    for minutes in (60, 120):
        sync(app.conn, app.now_utc + minutes, google=accounts)
        assert [i["status"] for i in app.table("items")] == ["todo"]
        assert app.do("item", id=its)["item"]["calendar"] == "school"
    app.do("edit", id=its, title="Dentist (Dr. Lee)")
    write_events(app.conn, app.now_utc, google=accounts)
    assert list(there(school, "school@g")) == ["Dentist (Dr. Lee)"]


@pytest.mark.parametrize("then", ["read first", "sent first"])
def test_kept_only_in_friday_as_its_deleted_there_it_stays(app: App, then: str) -> None:
    """You had just said it's to be in Friday alone: whether its calendar has it says nothing of it any more (26 Dec)."""
    accounts, mine, _ = two_accounts(app)
    its = dentist(app)["id"]
    app.do("event_calendar", id=its, calendar="")
    mine.calendars_by_id["me@g"].clear()
    if then == "sent first":
        write_events(app.conn, app.now_utc, google=accounts)
    for minutes in (60, 120):
        sync(app.conn, app.now_utc + minutes, google=accounts)
        write_events(app.conn, app.now_utc + minutes, google=accounts)
        assert [i["status"] for i in app.table("items")] == ["todo"]
    assert app.do("item", id=its)["item"]["calendar"] is None
    assert there(mine, "me@g") == {}


def test_the_answer_lost_halfway_its_still_one_event(app: App) -> None:
    """Made there, and then no connection for taking it off here: the next try finds what it made."""
    accounts, mine, school = two_accounts(app)
    app.do("event_calendar", id=dentist(app)["id"], calendar="school@g")

    class CantDelete:
        def events(self) -> Any:
            real = mine.events()

            class Some:
                get, move = real.get, real.move
                delete = Failing(PASSING["no route"]).delete

            return Some()

    assert write_events(app.conn, app.now_utc, google=accounts | {"me@g": CantDelete()}) == 0
    assert write_events(app.conn, app.now_utc + 1, google=accounts) == 1
    assert there(mine, "me@g") == {} and len(school.calendars_by_id["school@g"]) == 1


def test_a_calendar_both_accounts_may_change_keeps_the_event_whole(app: App) -> None:
    accounts, mine, _school = two_accounts(app, shared=True)
    app.do("event_calendar", id=dentist(app)["id"], calendar="school@g")
    write_events(app.conn, app.now_utc, google=accounts)
    assert mine.writes == ["move"] and [e["id"] for e in mine.calendars_by_id["school@g"]] == ["d1"]


def test_a_move_given_up_shows_the_event_where_it_is_and_can_be_asked_again(app: App) -> None:
    google = google_with(app, "Work")
    its = dentist(app)["id"]
    app.do("event_calendar", id=its, calendar="Work@group")
    assert app.do("item", id=its)["item"]["calendar"] == "Work"
    for _ in range(MAX_TRIES):
        write_events(app.conn, app.now_utc, google=Failing(REFUSED["not yours"]))
    assert app.do("item", id=its)["item"]["calendar"] == "Classes"
    assert app.do("event_calendar", id=its, calendar="Work@group")["message"] == "Moved to Work"
    assert write_events(app.conn, app.now_utc, google=google) == 1
    assert there(google, "Work@group") == {"Dentist": "2026-10-22T14:00"} and failed_writes(app.conn) == []


# Off Google, or gone from it


def test_taken_off_google_its_description_stays_with_it(app: App) -> None:
    google = google_with(app, new_events_to=None)
    its = dentist(app)["id"]
    google.calendars_by_id[CAL][0]["description"] = "<p>Zoom: <a href='https://zoom.us/j/1'>join</a>, pass 22</p>"
    app.do("event_calendar", id=its, calendar="")
    assert write_events(app.conn, app.now_utc, google=google) == 1
    notes = dentist(app)["notes"]
    assert "pass 22" in notes and "https://zoom.us/j/1" in notes and "<" not in notes
    app.do("event_calendar", id=its, calendar=CAL)
    write_events(app.conn, app.now_utc, google=google)
    assert "pass 22" in google.calendars_by_id[CAL][0]["description"]


def test_your_own_notes_are_kept_over_its_description(app: App) -> None:
    google = google_with(app, new_events_to=None)
    its = dentist(app)["id"]
    google.calendars_by_id[CAL][0]["description"] = "Zoom"
    app.do("edit", id=its, notes="Bring the X-rays")
    app.do("event_calendar", id=its, calendar="")
    write_events(app.conn, app.now_utc, google=google)
    assert dentist(app)["notes"] == "Bring the X-rays"


def test_moved_when_it_was_already_deleted_there_its_made_where_it_goes(app: App) -> None:
    google = google_with(app, "Work")
    google.calendars_by_id[CAL].clear()
    app.do("event_calendar", id=dentist(app)["id"], calendar="Work@group")
    for minute in range(3):
        write_events(app.conn, app.now_utc + minute, google=google)
    assert there(google, "Work@group") == {"Dentist": "2026-10-22T14:00"} and failed_writes(app.conn) == []


def test_a_failed_save_isnt_said_once_the_event_is_gone(app: App) -> None:
    google_with(app)
    its = dentist(app)["id"]
    app.do("edit", id=its, title="Dentist (Dr. Lee)")
    for _ in range(MAX_TRIES):
        write_events(app.conn, app.now_utc, google=Failing(REFUSED["bad"]))
    assert len(failed_writes(app.conn)) == 1
    app.conn.execute("UPDATE items SET status = 'dropped'")  # gone from the calendar, the sync says
    assert failed_writes(app.conn) == []


def test_one_it_couldnt_delete_is_still_said(app: App) -> None:
    google_with(app)
    app.do("drop", id=dentist(app)["id"])
    for _ in range(MAX_TRIES):
        write_events(app.conn, app.now_utc, google=Failing(REFUSED["not yours"]))
    (said,) = failed_writes(app.conn)
    assert said.startswith("Couldn't delete Dentist from Google: the calendar refused Friday's access (403)")
    assert said.endswith("delete it there too.")


@pytest.mark.parametrize("back", ["undo", "reopen"])
def test_added_deleted_and_brought_back_it_still_reaches_google(app: App, back: str) -> None:
    google = google_with(app)
    made = app.do("add", title="Chess", when="fixed", start="2026-10-24T19:00", end="2026-10-24T20:00")["item"]
    app.do("drop", id=made["id"])
    deleted = app.results[-1].command_id
    write_events(app.conn, app.now_utc, google=google)
    assert "Chess" not in there(google)
    app.do("undo", command_id=deleted) if back == "undo" else app.do("reopen", id=made["id"])
    write_events(app.conn, app.now_utc, google=google)
    assert there(google)["Chess"] == "2026-10-24T19:00"


# Moved on the Mac and changed at once


class TheMac:
    """The Mac app's part, as CalendarBridge does it: it asks for the changes once, then makes each in order, finding
    an event only on the calendar the change names."""

    def __init__(self, app: App) -> None:
        self.app, self.minutes = app, 0
        self.calendars = [calendar("home", "Home", writable=True), calendar("work", "Work", writable=True)]
        self.held = [mac_event("d1", "home", "Dentist", "2026-10-22T14:00", "2026-10-22T15:00")]
        self.read()

    def read(self) -> None:
        self.minutes += 1
        self.app.do("mac_sync", calendars=self.calendars, events=self.held, since="2026-10-18T00:00:00-04:00",
                    until="2026-12-14T00:00:00-05:00")  # fmt: skip
        sync(self.app.conn, self.app.now_utc + self.minutes)

    def round(self) -> None:
        for job in self.app.do("mac_writes"):
            self.app.do("mac_written", id=job["id"], **self.make(job))
        self.read()

    def make(self, job: dict[str, Any]) -> dict[str, Any]:
        if job["op"] == "create":
            its = {"id": f"new{job['id']}", "calendar": job["calendar"], "title": job["title"], "start": job["start"],
                   "end": job["end"]}  # fmt: skip
            self.held.append(its)
            return {"ok": True, "event": dict(its)}
        its = next((e for e in self.held if e["id"] == job["event"].split("@")[0] and e["calendar"] == job["calendar"]),
                   None)  # fmt: skip
        if job["op"] == "move" and its is not None:
            its["calendar"] = job["to"]
            return {"ok": True, "event": dict(its)}
        if job["op"] == "delete":
            self.held = [e for e in self.held if e is not its]
            return {"ok": True}
        if its is None:
            return {"ok": job["op"] == "move", "gone": job["op"] == "save"}
        its |= {k: job[k] for k in ("title", "location", "start", "end") if job[k] is not None}
        return {"ok": True, "event": dict(its)}


def test_moved_then_changed_on_the_mac_its_one_event(app: App) -> None:
    mac = TheMac(app)
    its = dentist(app)["id"]
    app.do("event_calendar", id=its, calendar="work")
    app.do("edit", id=its, start="2026-10-22T09:00", end="2026-10-22T10:00", title="Dentist (Dr. Lee)")
    for _ in range(3):
        mac.round()
    assert [(e["calendar"], e["title"], e["start"]) for e in mac.held] == [
        ("work", "Dentist (Dr. Lee)", "2026-10-22T13:00:00Z")]  # fmt: skip
    assert [i["status"] for i in app.table("items")] == ["todo"]
    assert app.do("item", id=its)["item"]["calendar"] == "Work"


def test_moved_then_deleted_on_the_mac_its_gone(app: App) -> None:
    mac = TheMac(app)
    app.do("event_calendar", id=dentist(app)["id"], calendar="work")
    app.do("drop", id=dentist(app)["id"])
    for _ in range(3):
        mac.round()
    assert mac.held == [] and [i["status"] for i in app.table("items")] == ["dropped"]


# 24 Dec, the audit: with the Mac app closed, not allowed Calendars or not sending them, a change to one of the Mac's
# events waited for good, its card saying "changes are saved there too"

TO_DO = (
    "Open the Friday app. If it's open, let it use Calendars in System Settings → Privacy & Security, or switch on "
    '"Send this Mac\'s calendars to Friday" in its settings.'
)


def test_a_change_the_mac_app_doesnt_ask_for_is_said(app: App) -> None:
    mac = TheMac(app)
    app.do("edit", id=dentist(app)["id"], start="2026-10-22T11:00", end="2026-10-22T12:00")
    assert waiting_writes(app.conn, app.now_utc + 2) == []  # the app asks every few seconds: give it a moment
    late = app.now_utc + 10
    assert waiting_writes(app.conn, late) == [f"Your change to Dentist isn't on this Mac's calendar yet. {TO_DO}"]
    app.do("add", title="Chess", when="fixed", start="2026-10-24T19:00", end="2026-10-24T20:00", calendar="home")
    assert waiting_writes(app.conn, late) == [
        f"Your changes to Dentist and 1 more aren't on this Mac's calendar yet. {TO_DO}"
    ]
    mac.round()
    assert waiting_writes(app.conn, late) == [] and len(mac.held) == 2  # made there: nothing left to say


def test_on_linux_a_change_whose_calendar_cant_be_reached_is_said(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """Friday for Linux asks for each one every twenty seconds, and says when it can't make it now: its account is
    offline. It isn't made, so it's as it was: it can be taken back, and is said to wait."""
    monkeypatch.setenv("FRIDAY_APP_HOST", "linux")
    TheMac(app)
    app.do("edit", id=dentist(app)["id"], title="Dentist (Dr. Lee)")
    edit = app.results[-1].command_id
    late = app.now_utc + 10
    for _ in range(7):  # it's never given up on
        (job,) = app.do("mac_writes")
        app.now_utc += 1
        app.do("mac_write_start", id=job["id"])
        app.do("mac_written", id=job["id"], ok=False, later=True)
    assert waiting_writes(app.conn, late) == [
        "Your change to Dentist (Dr. Lee) isn't on this computer's calendar yet. Friday goes on trying. If it stays "
        "here, check that calendar's account in the computer's settings."
    ]
    app.do("undo", command_id=edit)
    assert app.do("mac_writes") == [] and waiting_writes(app.conn, late) == []


def test_only_what_the_mac_is_still_to_do_is_said(app: App) -> None:
    TheMac(app)
    late = app.now_utc + 10
    app.do("add", title="Chess", when="fixed", start="2026-10-24T19:00", end="2026-10-24T20:00", calendar="home")
    app.do("drop", id=next(i["id"] for i in app.table("items") if i["title"] == "Chess"))
    assert waiting_writes(app.conn, late) == []  # never made there: nothing to take off
    app.do("event_calendar", id=dentist(app)["id"], calendar="work")
    app.do("event_calendar", id=dentist(app)["id"], calendar="home")
    assert waiting_writes(app.conn, late) == []  # back where it is
    app.do("drop", id=dentist(app)["id"])
    assert waiting_writes(app.conn, late) == [f"Your change to Dentist isn't on this Mac's calendar yet. {TO_DO}"]
    app.do("undo", command_id=app.results[-1].command_id)
    assert waiting_writes(app.conn, late) == []


def test_a_change_the_mac_app_is_making_or_was_refused_isnt_said_to_wait(app: App) -> None:
    TheMac(app)
    app.do("edit", id=dentist(app)["id"], title="Dentist (Dr. Lee)")
    (job,) = app.do("mac_writes")
    late = app.now_utc + 10
    app.now_utc += 8
    app.do("mac_write_start", id=job["id"])
    assert waiting_writes(app.conn, late) == []  # just taken: being made
    assert len(waiting_writes(app.conn, late + 10)) == 1  # never answered for
    app.do("mac_written", id=job["id"], ok=False, error="Calendar said no")
    assert waiting_writes(app.conn, late + 10) == []  # asked again by itself, and said once it's given up


# 25 Dec: deleted here with no connection and moved in Google meanwhile, it was read as another event and came back.
MEANWHILE = {
    "moved": {"start": {"dateTime": "2026-10-23T09:00:00-04:00"}, "end": {"dateTime": "2026-10-23T10:00:00-04:00"}},
    "renamed": {"summary": "Orthodontist"},
}


def open_ones(app: App) -> list[tuple[str, str]]:
    return [(i["title"], app.do("item", id=i["id"])["item"]["start"]) for i in app.table("items")
            if i["status"] == "todo"]  # fmt: skip


@pytest.mark.parametrize("readings", [1, 3])
@pytest.mark.parametrize("how", MEANWHILE)
def test_deleted_here_it_stays_deleted_though_google_changed_it_before_that_went(
    app: App, how: str, readings: int
) -> None:
    google = google_with(app)
    app.do("drop", id=dentist(app)["id"])
    write_events(app.conn, app.now_utc, google=Failing(PASSING["no route"]))
    google.calendars_by_id[CAL][0] |= MEANWHILE[how]
    for n in range(readings):
        read(app, google, 60 + n)
        assert open_ones(app) == []
    write_events(app.conn, app.now_utc, google=google)
    read(app, google, 90)
    assert (open_ones(app), there(google)) == ([], {})


@pytest.mark.parametrize("back", ["undo", "reopen"])
@pytest.mark.parametrize("how", MEANWHILE)
def test_and_kept_after_all_it_has_what_google_changed(app: App, how: str, back: str) -> None:
    google = google_with(app)
    item = dentist(app)["id"]
    app.do("drop", id=item)
    log = app.results[-1].command_id
    google.calendars_by_id[CAL][0] |= MEANWHILE[how]
    read(app, google, 60)
    app.do("undo", command_id=log) if back == "undo" else app.do("reopen", id=item)
    write_events(app.conn, app.now_utc, google=google)
    read(app, google, 90)
    assert open_ones(app) == list(there(google).items())
    assert len(there(google)) == 1 and list(there(google).items())[0] != ("Dentist", "2026-10-22T14:00")
    assert [i["id"] for i in app.table("items") if i["status"] == "todo"] == [item]


def test_but_one_google_wouldnt_delete_is_there_to_be_read(app: App) -> None:
    google = google_with(app)
    app.do("drop", id=dentist(app)["id"])
    app.conn.execute("UPDATE event_writes SET tries = ?, error = 'Google refused'", [MAX_TRIES])
    google.calendars_by_id[CAL][0] |= MEANWHILE["moved"]
    read(app, google, 60)
    assert open_ones(app) == [("Dentist", "2026-10-23T09:00")]


# 26 Dec: moved to another calendar in Google, then changed in Friday before it had read that: a second one was made on
# the calendar it had been on, one deleted here stayed there, and one kept only in Friday was on both.
WHERE = {"read": ["Classes", "Work", "Club"], "trusted": ["Classes", "Work", "Club"]}
THEN = {
    "changed": ("edit", {"title": "Dentist (Dr. Lee)"}, {"Work@group": {"Dentist (Dr. Lee)": "2026-10-22T14:00"}}),
    "deleted": ("drop", {}, {}),
    "moved on": ("event_calendar", {"calendar": "Club@group"}, {"Club@group": {"Dentist": "2026-10-22T14:00"}}),
    "moved back": ("event_calendar", {"calendar": "Work@group"}, {"Work@group": {"Dentist": "2026-10-22T14:00"}}),
    "only in Friday": ("event_calendar", {"calendar": ""}, {}),
}


def in_another(google: FakeGoogle, to: str) -> None:
    google.calendars_by_id[to].append(google.calendars_by_id[CAL].pop())


@pytest.mark.parametrize("read_since", [False, True])
@pytest.mark.parametrize("then", THEN)
def test_moved_in_google_and_then_changed_here_its_that_one(app: App, then: str, read_since: bool) -> None:
    google = google_with(app, "Work", "Club")
    app.do("settings_set", key="gcal", value=WHERE)
    sync(app.conn, app.now_utc + 60, google=google)
    item = dentist(app)["id"]
    in_another(google, "Work@group")
    if read_since:
        sync(app.conn, app.now_utc + 120, google=google)
    command, change, after = THEN[then]
    app.do(command, id=item, **change)
    for minute in range(3):
        write_events(app.conn, app.now_utc + minute, google=google)
    sync(app.conn, app.now_utc + 180, google=google)
    assert {c: there(google, c) for c in google.calendars_by_id if there(google, c)} == after
    assert [i["id"] for i in app.table("items") if i["status"] == "todo"] == ([] if then == "deleted" else [item])
    assert failed_writes(app.conn) == []
    if then != "deleted":
        assert app.do("item", id=item)["item"]["calendar"] == next((c.split("@")[0] for c in after), None)
    assert app.do("inbox")["suggestions"] == []


def test_moved_to_one_friday_doesnt_read_its_made_again_as_before(app: App) -> None:
    google = google_with(app, "Work")
    in_another(google, "Work@group")
    app.do("edit", id=dentist(app)["id"], title="Dentist (Dr. Lee)")
    write_events(app.conn, app.now_utc, google=google)
    assert there(google) == {"Dentist (Dr. Lee)": "2026-10-22T14:00"}


def test_and_while_that_one_doesnt_answer_it_waits(app: App) -> None:
    """Made again meanwhile, it would be there twice."""
    google = google_with(app, "Work")
    app.do("settings_set", key="gcal", value={"read": ["Classes", "Work"], "trusted": ["Classes", "Work"]})
    sync(app.conn, app.now_utc + 60, google=google)
    in_another(google, "Work@group")
    app.do("edit", id=dentist(app)["id"], title="Dentist (Dr. Lee)")
    asked = google.events

    def down() -> Any:
        events, get = asked(), asked().get
        events.get = lambda calendarId, eventId: (  # noqa: N803
            Failing(PASSING["down"]).events().get() if calendarId == "Work@group" else get(calendarId, eventId)
        )
        return events

    google.events = down  # type: ignore[method-assign]
    assert write_events(app.conn, app.now_utc, google=google) == 0
    google.events = asked  # type: ignore[method-assign]
    assert write_events(app.conn, app.now_utc + 5, google=google) == 1
    assert (there(google), there(google, "Work@group")) == ({}, {"Dentist (Dr. Lee)": "2026-10-22T14:00"})


@pytest.mark.parametrize("change", [{"location": "Room 18"}, {"alert_min": 30}, {"title": "Chess finals"}])
def test_one_you_had_already_changed_in_google_then_here(app: App, change: dict[str, Any]) -> None:
    """You wrote it down in Friday before your calendar had it, so what was read there was set aside as the one you had
    (26 Dec: what it said was forgotten once Google's time was taken, and a place added here never went there)."""
    google = google_with(app)
    app.do("add", title="Chess club", when="fixed", start="2026-10-24T19:00", end="2026-10-24T20:00", calendar="")
    google.calendars_by_id[CAL].append(event("c1", "Chess club", "2026-10-24T19:00", "2026-10-24T20:00"))
    read(app, google, 60)
    google.calendars_by_id[CAL][-1] |= {
        "start": {"dateTime": "2026-10-24T18:00:00-04:00"}, "end": {"dateTime": "2026-10-24T19:00:00-04:00"},
    }  # fmt: skip
    read(app, google, 120)
    (chess,) = [i for i in app.table("items") if i["title"] == "Chess club"]
    assert chess["start_utc"] == "2026-10-24T22:00Z"
    app.do("edit", id=chess["id"], **change)
    write_events(app.conn, app.now_utc + 121, google=google)
    now = google.calendars_by_id[CAL][-1]
    alerts = [r["minutes"] for r in (now.get("reminders") or {}).get("overrides", [])]
    said = {"title": now["summary"], "location": now.get("location"), "alert_min": alerts[0] if alerts else None}
    assert {k: said[k] for k in change} == change
    assert now["start"]["dateTime"] == "2026-10-24T18:00:00-04:00"
