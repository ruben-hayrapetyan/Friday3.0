"""An event moved to another calendar (11 Dec, the user: "there is no way to easily change the clanedar of an event in
friday"; Claude had made one in a calendar they hide): `event_calendar` queues it, the write job moves it in Google
(the same event, kept whole), or out to only Friday and back; it shows where it's going at once, the next readings
find it where it is (not deleted from one calendar and new on the other), and later changes go to it there."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from friday.api.commands import MacCalendar
from friday.commands.eventwrites import write_events
from friday.commands.fetching import named, sync
from friday.commands.mac import source_names
from friday.commands.moving import targets_of
from friday.commands.registry import run
from friday.core.items import FieldError
from friday.sim.fakes import FakeGoogle, event
from tests.commands.helpers import App, new_app
from tests.sync.test_mac_calendars import GMAIL, WRITABLE, mac_event, post, written

CLASSES, WORK = "Classes@group", "Work@group"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def calendars() -> FakeGoogle:
    return FakeGoogle({CLASSES: [event("a1", "CS 1110 Lecture", "2026-10-20T10:00", "2026-10-20T11:15")], WORK: []})


def read(app: App, google: FakeGoogle, minutes_later: int = 0, also: tuple[str, ...] = ()) -> None:
    app.do("settings_set", key="gcal", value={"read": ["Classes", *also], "trusted": ["Classes", *also]})
    sync(app.conn, app.now_utc + minutes_later, google=google)


def lecture(app: App) -> dict:
    return next(i for i in app.table("items") if i["title"].startswith("CS 1110"))


def calendar(app: App) -> str | None:
    return app.do("item", id=lecture(app)["id"])["item"]["calendar"]


def ids(google: FakeGoogle, calendar_id: str) -> list[str]:
    return [e["id"] for e in google.calendars_by_id[calendar_id]]


def test_moved_within_google_the_same_event_goes_and_is_read_there_from_then_on(app: App) -> None:
    google = calendars()
    read(app, google)
    said = app.do("event_calendar", id=lecture(app)["id"], calendar=WORK)
    assert said["message"] == "Moved to Work"
    assert calendar(app) == "Work"  # at once, before Google has it
    assert write_events(app.conn, app.now_utc, google=google) == 1
    assert (ids(google, CLASSES), ids(google, WORK)) == ([], ["a1"])  # the same event, moved
    assert google.writes == ["move"]
    read(app, google, minutes_later=60, also=("Work",))  # read from both: found where it is, nothing new or gone
    assert lecture(app)["status"] == "todo" and calendar(app) == "Work"
    assert app.do("inbox")["suggestions"] == []
    assert len([i for i in app.table("items") if i["title"].startswith("CS 1110")]) == 1
    app.do("edit", id=lecture(app)["id"], title="CS 1110 Lecture (Olin 155)")
    write_events(app.conn, app.now_utc, google=google)
    assert google.calendars_by_id[WORK][0]["summary"] == "CS 1110 Lecture (Olin 155)"  # changes go to it there


def test_moved_to_a_calendar_friday_doesnt_read_it_keeps_its_name_and_takes_changes(app: App) -> None:
    google = calendars()
    read(app, google)
    app.do("event_calendar", id=lecture(app)["id"], calendar=WORK)
    write_events(app.conn, app.now_utc, google=google)
    read(app, google, minutes_later=60)  # Classes only: its absence there isn't taken for a cancellation
    assert lecture(app)["status"] == "todo" and calendar(app) == "Work"
    app.do("edit", id=lecture(app)["id"], start="2026-10-20T10:30", end="2026-10-20T11:45")
    write_events(app.conn, app.now_utc, google=google)
    assert google.calendars_by_id[WORK][0]["start"]["dateTime"].startswith("2026-10-20T10:30")


def test_out_to_only_friday_and_back_onto_a_calendar(app: App) -> None:
    google = calendars()
    read(app, google)
    it = lecture(app)["id"]
    assert app.do("event_calendar", id=it, calendar="")["message"] == "Kept only in Friday"
    assert calendar(app) is None
    write_events(app.conn, app.now_utc, google=google)
    assert ids(google, CLASSES) == []  # gone from Google
    read(app, google, minutes_later=60)
    assert app.do("item", id=it)["item"]["status"] == "todo"  # still yours, only in Friday
    app.do("edit", id=it, title="Kept here")
    write_events(app.conn, app.now_utc, google=google)
    assert ids(google, CLASSES) == ids(google, WORK) == []  # and changes stay here
    assert app.do("event_calendar", id=it, calendar=WORK)["message"] == "Moved to Work"
    assert app.do("item", id=it)["item"]["calendar"] == "Work"
    write_events(app.conn, app.now_utc, google=google)
    assert [e["summary"] for e in google.calendars_by_id[WORK]] == ["Kept here"]  # made there, as Friday has it


def test_one_on_its_way_somewhere_is_simply_aimed_elsewhere(app: App) -> None:
    google = calendars()
    read(app, google)
    made = app.do("add", title="Chess club", when="fixed", start="2026-10-21T19:00", end="2026-10-21T21:00",
                  calendar=CLASSES)["item"]  # fmt: skip
    app.do("event_calendar", id=made["id"], calendar=WORK)
    write_events(app.conn, app.now_utc, google=google)
    assert [e["summary"] for e in google.calendars_by_id[WORK]] == ["Chess club"]
    assert [e["summary"] for e in google.calendars_by_id[CLASSES]] == ["CS 1110 Lecture"]  # never made there


def test_where_it_is_already_nothing_is_queued(app: App) -> None:
    google = calendars()
    read(app, google)
    assert app.do("event_calendar", id=lecture(app)["id"], calendar=CLASSES)["message"] == "It's in Classes already"
    assert app.table("event_writes") == []


def test_one_on_its_way_and_aimed_there_again_is_already_there(app: App) -> None:
    google = calendars()
    read(app, google)
    made = app.do("add", title="Chess club", when="fixed", start="2026-10-21T19:00", end="2026-10-21T21:00",
                  calendar="")["item"]  # fmt: skip
    assert app.do("event_calendar", id=made["id"], calendar="")["message"] == "It's in Only Friday already"
    assert app.do("event_calendar", id=made["id"], calendar=WORK)["message"] == "Moved to Work"
    assert app.do("event_calendar", id=made["id"], calendar=WORK)["message"] == "It's in Work already"
    assert [(w["op"], w["calendar_id"]) for w in app.table("event_writes")] == [("save", WORK)]  # one, not two


def test_one_on_its_way_takes_changes_and_moves_again_before_it_is_read_back(app: App) -> None:
    """Made here or just moved, not read back yet: its changes go with it, so its Calendar row stays a choice."""
    google = calendars()
    read(app, google, also=("Work",))
    made = app.do("add", title="Chess club", when="fixed", start="2026-10-21T19:00", end="2026-10-21T21:00",
                  calendar="")["item"]  # fmt: skip
    assert app.do("item", id=made["id"])["item"]["saves_to_calendar"] is False  # only in Friday: no calendar
    app.do("event_calendar", id=made["id"], calendar=WORK)
    shown = app.do("item", id=made["id"])["item"]
    assert (shown["calendar"], shown["saves_to_calendar"]) == ("Work", True)
    assert app.do("event_calendar", id=made["id"], calendar=CLASSES)["message"] == "Moved to Classes"
    write_events(app.conn, app.now_utc, google=google)
    assert [e["summary"] for e in google.calendars_by_id[CLASSES]] == ["CS 1110 Lecture", "Chess club"]
    shown = app.do("item", id=made["id"])["item"]
    assert (shown["calendar"], shown["saves_to_calendar"]) == ("Classes", True)  # and once there
    app.do("calendar_set", id=CLASSES, editable=False)
    assert app.do("item", id=made["id"])["item"]["saves_to_calendar"] is False  # a calendar that keeps its own


def test_aimed_at_a_calendar_then_kept_here_before_it_went_it_stays_only_in_friday(app: App) -> None:
    """New events go to Work; one aimed at Classes and taken back before it went never goes anywhere, edits and all."""
    google = calendars()
    read(app, google, also=("Work",))
    app.do("settings_set", key="gcal", value={"new_events_to": WORK})
    made = app.do("add", title="Chess club", when="fixed", start="2026-10-21T19:00", end="2026-10-21T21:00",
                  calendar="")["item"]  # fmt: skip
    app.do("event_calendar", id=made["id"], calendar=CLASSES)
    assert app.do("event_calendar", id=made["id"], calendar="")["message"] == "Kept only in Friday"
    app.do("edit", id=made["id"], title="Chess club (B)")
    write_events(app.conn, app.now_utc, google=google)
    assert ids(google, WORK) == [] and ids(google, CLASSES) == ["a1"]
    assert app.do("item", id=made["id"])["item"]["calendar"] is None


def test_moved_again_with_a_change_waiting_is_already_there(app: App) -> None:
    """A change made between two moves to the same calendar doesn't hide where it's going."""
    google = calendars()
    read(app, google, also=("Work",))
    app.do("event_calendar", id=lecture(app)["id"], calendar=WORK)
    app.do("edit", id=lecture(app)["id"], title="CS 1110 Lecture (moved)")
    assert {w["op"] for w in app.table("event_writes")} == {"move", "save"}  # the change waits too
    assert app.do("event_calendar", id=lecture(app)["id"], calendar=WORK)["message"] == "It's in Work already"
    assert [w["calendar_id"] for w in app.table("event_writes") if w["op"] == "move"] == [WORK]


def test_moved_back_where_it_is_before_it_went_it_stays(app: App) -> None:
    """Not a move of Classes' event onto Classes: the move waiting is simply taken back."""
    google = calendars()
    read(app, google)
    app.do("event_calendar", id=lecture(app)["id"], calendar=WORK)
    assert app.do("event_calendar", id=lecture(app)["id"], calendar=CLASSES)["message"] == "Moved to Classes"
    assert app.table("event_writes") == [] and calendar(app) == "Classes"
    assert app.do("event_calendar", id=lecture(app)["id"], calendar=CLASSES)["message"] == "It's in Classes already"
    write_events(app.conn, app.now_utc, google=google)
    assert ids(google, CLASSES) == ["a1"] and ids(google, WORK) == []


def test_kept_only_in_friday_its_changes_stay_here_and_the_others_too(app: App) -> None:
    """Where new events go is Work: one kept only in Friday never goes there, whichever was moved, or moved back."""
    google = calendars()
    read(app, google, also=("Work",))
    app.do("settings_set", key="gcal", value={"new_events_to": WORK})

    def add(title: str) -> int:
        return app.do("add", title=title, when="fixed", start="2026-10-22T19:00", end="2026-10-22T20:00",
                      calendar="")["item"]["id"]  # fmt: skip

    chess, choir = add("Chess club"), add("Choir")
    app.do("event_calendar", id=chess, calendar=CLASSES)
    app.do("edit", id=choir, title="Choir (Sage)")
    write_events(app.conn, app.now_utc, google=google)
    assert [e["summary"] for e in google.calendars_by_id[CLASSES]] == ["CS 1110 Lecture", "Chess club"]
    assert [e["summary"] for e in google.calendars_by_id[WORK]] == []  # Choir: still only in Friday
    app.do("event_calendar", id=chess, calendar="")
    write_events(app.conn, app.now_utc, google=google)
    app.do("edit", id=chess, title="Chess club (B)")
    write_events(app.conn, app.now_utc, google=google)
    assert ids(google, WORK) == [] and [e["summary"] for e in google.calendars_by_id[CLASSES]] == ["CS 1110 Lecture"]
    assert app.do("item", id=chess)["item"]["calendar"] is None


def test_moved_twice_before_it_went_only_the_last_is_made(app: App) -> None:
    google = calendars()
    read(app, google)
    app.do("event_calendar", id=lecture(app)["id"], calendar=WORK)
    app.do("event_calendar", id=lecture(app)["id"], calendar="")
    assert [w["calendar_id"] for w in app.table("event_writes") if w["op"] == "move"] == [""]
    write_events(app.conn, app.now_utc, google=google)
    assert ids(google, CLASSES) == ids(google, WORK) == []


def test_undone_it_stays_where_it_was(app: App) -> None:
    google = calendars()
    read(app, google)
    app.do("event_calendar", id=lecture(app)["id"], calendar="")
    app.do("undo", command_id=app.results[-1].command_id)
    assert app.table("event_writes") == [] and calendar(app) == "Classes"
    write_events(app.conn, app.now_utc, google=google)
    assert ids(google, CLASSES) == ["a1"]


@pytest.mark.parametrize(("where", "words"), [("Nowhere@group", "Friday can't save to that calendar"),
                                              ("", None)])  # fmt: skip
def test_what_isnt_a_calendar_friday_writes_to_is_refused(app: App, where: str, words: str | None) -> None:
    google = calendars()
    read(app, google)
    if words:
        with pytest.raises(FieldError, match=words):
            app.do("event_calendar", id=lecture(app)["id"], calendar=where)
    app.do("calendar_set", id=CLASSES, editable=False)  # read-only: Friday never deletes it there
    with pytest.raises(FieldError) as refused:
        app.do("event_calendar", id=lecture(app)["id"], calendar=WORK)
    assert refused.value.field == "calendar"
    assert str(refused.value) == ("calendar: Classes doesn't take changes from Friday: switch on Save changes in "
                                  "Settings → Calendars to move its events")  # fmt: skip


def test_work_and_a_calendars_own_repeat_stay_where_they_are(app: App) -> None:
    google = calendars()
    read(app, google)
    essay = app.do("add", title="Essay", duration_min=60)["item"]
    with pytest.raises(FieldError, match="only an event is on a calendar"):
        app.do("event_calendar", id=essay["id"], calendar=WORK)


# the Mac's calendars (the Mac app moves them through EventKit), and repeats


def test_moved_between_the_macs_calendars_by_the_mac_app_and_read_there(app: App) -> None:
    dentist = mac_event("d1", "home", "Dentist", "2026-10-20T10:00", "2026-10-20T11:00")
    post(app, [WRITABLE, GMAIL], [dentist])
    it = next(i for i in app.table("items") if i["title"] == "Dentist")["id"]
    app.do("event_calendar", id=it, calendar="gmail-cal")
    assert app.do("item", id=it)["item"]["calendar"] == "you@gmail.com"  # at once
    (job,) = app.do("mac_writes")
    assert (job["op"], job["calendar"], job["to"]) == ("move", "home", "gmail-cal")
    written(app, job, eid="d9", cid="gmail-cal", title="Dentist", start="2026-10-20T10:00", end="2026-10-20T11:00")
    assert app.do("mac_writes") == []
    moved = mac_event("d9", "gmail-cal", "Dentist", "2026-10-20T10:00", "2026-10-20T11:00")
    post(app, [WRITABLE, GMAIL], [moved], minutes_later=5)  # the next reading: there, and gone from Home
    dentists = [i for i in app.table("items") if i["title"] == "Dentist"]
    assert [(i["id"], i["status"]) for i in dentists] == [(it, "todo")]  # the same event, not one gone and one new
    assert app.do("inbox")["suggestions"] == []
    app.do("edit", id=it, title="Dentist (Dr. Lee)")
    (change,) = app.do("mac_writes")
    assert (change["op"], change["calendar"]) == ("save", "gmail-cal") and change["event"].startswith(
        "d9@"
    )  # there now


def test_each_user_moves_their_own_events(app: App) -> None:
    """Friday's test users share a Mac's Friday (H224): a second user's event on their Mac's calendar is moved there."""
    dentist = mac_event("d2", "home", "Dentist", "2026-10-20T10:00", "2026-10-20T11:00")
    since, until = "2026-10-18T00:00:00-04:00", "2026-12-14T00:00:00-05:00"
    zone = {"key": "time", "value": {"timezone": "America/New_York"}}  # as setup asks it
    run(app.conn, "settings_set", zone, now_utc=app.now_utc, user_id=2)
    run(app.conn, "mac_sync", {"calendars": [WRITABLE, GMAIL], "events": [dentist], "since": since, "until": until},
        now_utc=app.now_utc, user_id=2)  # fmt: skip
    sync(app.conn, app.now_utc, user_id=2)
    it = next(i for i in app.table("items") if i["title"] == "Dentist" and i["user_id"] == 2)["id"]
    run(app.conn, "event_calendar", {"id": it, "calendar": "gmail-cal"}, now_utc=app.now_utc, user_id=2)
    assert [w["op"] for w in app.table("event_writes")] == ["move"]  # off Home, as an event of Home's
    # and what each keeps only in Friday is their own: user 2 moving one of theirs leaves user 1's alone, and theirs
    mine = app.do("add", title="Mine", when="fixed", start="2026-10-22T19:00", end="2026-10-22T20:00", calendar="")
    theirs = [run(app.conn, "add", {"title": t, "when": "fixed", "start": "2026-10-22T19:00", "end": "2026-10-22T20:00",
                                    "calendar": ""}, now_utc=app.now_utc, user_id=2).result["item"]["id"]
              for t in ("Theirs", "Also theirs")]  # fmt: skip
    run(app.conn, "event_calendar", {"id": theirs[0], "calendar": "gmail-cal"}, now_utc=app.now_utc, user_id=2)
    kept = {r["user_id"]: json.loads(r["value"]) for r in app.table("kv") if r["key"] == "friday_only_events"}
    assert kept == {1: [mine["item"]["id"]], 2: [theirs[1]]}


def test_one_gone_from_the_macs_calendar_is_made_where_its_going(app: App) -> None:
    post(app, [WRITABLE, GMAIL], [mac_event("d1", "home", "Dentist", "2026-10-20T10:00", "2026-10-20T11:00")])
    it = next(i for i in app.table("items") if i["title"] == "Dentist")["id"]
    app.do("event_calendar", id=it, calendar="gmail-cal")
    (job,) = app.do("mac_writes")
    written(app, job)  # the Mac app found nothing to move: done, with no event
    (made,) = app.do("mac_writes")
    assert (made["op"], made["calendar"], made["title"]) == ("create", "gmail-cal", "Dentist")


def test_off_the_macs_calendar_to_only_friday(app: App) -> None:
    post(app, [WRITABLE], [mac_event("d1", "home", "Dentist", "2026-10-20T10:00", "2026-10-20T11:00")])
    it = next(i for i in app.table("items") if i["title"] == "Dentist")["id"]
    app.do("event_calendar", id=it, calendar="")
    (job,) = app.do("mac_writes")
    assert job["op"] == "delete" and job["event"].startswith("d1@")  # the Mac app deletes it there
    written(app, job)
    post(app, [WRITABLE], [], minutes_later=5)
    assert app.do("item", id=it)["item"]["status"] == "todo" and app.do("item", id=it)["item"]["calendar"] is None


LINKED = "Join: https://meet.example/abc\n\nBring the poster."


def off_the_mac(app: App, to: str = "") -> tuple[int, dict]:
    post(app, [WRITABLE, GMAIL], [mac_event("d1", "home", "Dentist", "2026-10-20T10:00", "2026-10-20T11:00")])
    it = next(i for i in app.table("items") if i["title"] == "Dentist")["id"]
    app.do("event_calendar", id=it, calendar=to)
    (job,) = app.do("mac_writes")
    return it, job


def test_off_the_macs_calendar_its_description_comes_along(app: App) -> None:
    """24 Dec: Friday doesn't read the Mac's descriptions, so an event moved off it lost its meeting's link with the
    copy there. The Mac app sends it back with its answer, asked for only when the delete is a move."""
    it, job = off_the_mac(app)
    assert (job["op"], job["moving"]) == ("delete", True)
    app.do("mac_written", id=job["id"], ok=True, notes=LINKED)
    assert app.do("item", id=it)["item"]["notes"] == LINKED


def test_notes_you_wrote_here_stay_yours(app: App) -> None:
    it, job = off_the_mac(app)
    app.do("edit", id=it, notes="Ask about the crown")
    app.do("mac_written", id=job["id"], ok=True, notes=LINKED)
    assert app.do("item", id=it)["item"]["notes"] == "Ask about the crown"


def test_an_older_mac_app_that_sends_none_changes_nothing(app: App) -> None:
    it, job = off_the_mac(app)
    app.do("mac_written", id=job["id"], ok=True)
    assert not app.do("item", id=it)["item"]["notes"]


def test_the_description_is_asked_for_only_by_a_move_off_the_mac(app: App) -> None:
    it, job = off_the_mac(app, "gmail-cal")  # between the Mac's own the event itself goes, with all it has
    assert (job["op"], job["moving"]) == ("move", False)
    written(app, job, eid="d9", cid="gmail-cal", title="Dentist", start="2026-10-20T10:00", end="2026-10-20T11:00")
    app.do("drop", id=it)
    (gone,) = app.do("mac_writes")
    assert (gone["op"], gone["moving"]) == ("delete", False)


def test_from_google_to_the_macs_calendar_deleted_there_and_made_here(app: App) -> None:
    google = calendars()
    read(app, google)
    post(app, [GMAIL], [])
    app.do("event_calendar", id=lecture(app)["id"], calendar="gmail-cal")
    write_events(app.conn, app.now_utc, google=google)
    assert ids(google, CLASSES) == []
    (job,) = app.do("mac_writes")
    assert (job["op"], job["calendar"], job["title"]) == ("create", "gmail-cal", "CS 1110 Lecture")


def test_a_calendars_own_repeat_stays_with_its_calendar(app: App) -> None:
    times = [mac_event(f"lec@{d}", "gmail-cal", "Chem lecture", f"2026-10-{d}T10:00", f"2026-10-{d}T11:00",
                       series="lec", rule="FREQ=WEEKLY;BYDAY=TU,TH") for d in (20, 22, 27)]  # fmt: skip
    post(app, [GMAIL, WRITABLE], times)
    one = next(i for i in app.table("items") if i["title"] == "Chem lecture")
    with pytest.raises(FieldError, match="it repeats in your calendar"):
        app.do("event_calendar", id=one["id"], calendar="home")


def test_friday_s_own_repeat_moves_this_time_and_the_later_ones(app: App) -> None:
    google = calendars()
    read(app, google)
    gym = app.do("add", title="Gym", when="fixed", start="2026-10-20T07:30", end="2026-10-20T08:30", calendar=CLASSES,
                 every="rrule:FREQ=WEEKLY", after=[], before=[], exceptions=[])  # fmt: skip
    write_events(app.conn, app.now_utc, google=google)
    times = sorted((i for i in app.table("items") if i["series_id"] == gym["series_id"]), key=lambda i: i["start_utc"])
    app.do("event_calendar", id=times[1]["id"], calendar=WORK)
    write_events(app.conn, app.now_utc, google=google)
    gyms = lambda cid: sum(e["summary"] == "Gym" for e in google.calendars_by_id[cid])  # noqa: E731
    assert gyms(CLASSES) == 1 and gyms(WORK) == len(times) - 1  # the first stays; this one and the later ones moved
    assert app.do("item", id=times[0]["id"])["item"]["calendar"] == "Classes"


def test_the_calendars_an_event_can_be_on_as_the_macs_editor_lists_them() -> None:
    """The web's own case (web/src/lib/calendars.test.ts): Gmail read through the Mac once, through the Mac; one read
    through Google, through Google; one on both read through neither, through Google; read-only ones never."""
    paint = {"MAC-GMAIL": "green", "student@school.edu": "blue", "family@group": "pink", "MAC-HOME": "violet"}

    def c(cid: str, name: str, writable: bool, on: bool, account: str | None = None) -> SimpleNamespace:
        return SimpleNamespace(id=cid, name=name, writable=writable, on=on, account=account, color=paint.get(cid))

    google = [c("holidays@group", "Holidays in United States", False, False),
              c("you@gmail.com", "you@gmail.com", True, False, "you@gmail.com"),
              c("student@school.edu", "student@school.edu", True, True, "student@school.edu"),
              c("family@group", "Family", True, False, "you@gmail.com")]  # fmt: skip
    mac = [c("MAC-GMAIL", "you@gmail.com", True, True, "Google"),
           c("MAC-FAMILY-G", "Family (Google)", True, False, "Google"),
           c("MAC-HOME", "Home", True, False, "iCloud")]  # fmt: skip
    found = {t.name: (t.id, t.via, t.account, t.color) for t in targets_of(google, mac)}
    assert found == {"you@gmail.com": ("MAC-GMAIL", "mac", "Google", "green"),
                     "student@school.edu": ("student@school.edu", "google", "student@school.edu", "blue"),
                     "Family": ("family@group", "google", "you@gmail.com", "pink"),
                     "Home": ("MAC-HOME", "mac", "iCloud", "violet")}  # fmt: skip


def test_two_calendars_with_one_name_are_both_listed() -> None:
    """23 Dec, the audit: of "Calendar" in iCloud and "Calendar" in Exchange only the first was listed, so nothing could
    be put on the other. The web's own cases (web/src/lib/calendars.test.ts)."""

    def ids(google: list[tuple], mac: list[tuple]) -> list[str]:
        def named(rows: list[tuple]) -> list[SimpleNamespace]:
            return [SimpleNamespace(id=i, name=n, account=a, on=on, writable=True, color=None) for i, n, a, on in rows]

        return [t.id for t in targets_of(named(google), named(mac))]

    icloud, exchange = ("A", "Calendar (iCloud)", "iCloud", True), ("B", "Calendar (Exchange)", "Exchange", True)
    assert ids([], [icloud, exchange]) == ["A", "B"]
    assert ids([], [("A", "Work (iCloud)", "iCloud", True), ("B", "Work (iCloud) 2", "iCloud", True)]) == ["A", "B"]
    for g, m in ((True, True), (True, False), (False, True), (False, False)):  # two calendars, whichever Friday reads
        assert ids([("G", "Work", "you@gmail.com", g)], [("M", "Work", "iCloud", m)]) == ["G", "M"]
    assert ids([("G", "Work", "you@gmail.com", False)], [("M", "Work", "You@gmail.com", True)]) == ["M"]  # one calendar
    family = [("M1", "Family (Google)", "Google", True), ("M2", "Family (Google) 2", "Google", True)]
    assert ids([("G", "Family", "you@gmail.com", True)], family) == ["G", "M2"]  # one stands for one, not for two


@pytest.mark.parametrize("a_on", ["mac", "google", None])
@pytest.mark.parametrize("b_on", ["mac", "google", None])
def test_two_google_accounts_with_one_name_are_each_listed_once(a_on: str | None, b_on: str | None) -> None:
    """24 Dec, the audit: with a "Work" in two Google accounts, both on the Mac too, the menu had three entries for the
    two. Named as Friday names them, by `named` and `source_names`; the web's own case is lib/calendars.test.ts."""
    listed = [{"name": "Work", "account": "a@x.com"}, {"name": "Work", "account": "b@x.com"}]
    names = [c["source_name"] for c in named(listed)]
    assert names == ["Work", "Work (b@x.com)"]
    macs = [MacCalendar(id=i, name="Work", type="caldav", account=a, writable=True) for i, a in
            (("Ma", "a@x.com"), ("Mb", "b@x.com"))]  # fmt: skip
    said = source_names(macs)

    def c(cid: str, name: str, account: str, on: bool) -> SimpleNamespace:
        return SimpleNamespace(id=cid, name=name, account=account, on=on, writable=True, color=None)

    google = [c("Ga", names[0], "a@x.com", a_on == "google"), c("Gb", names[1], "b@x.com", b_on == "google")]
    mac = [c("Ma", said["Ma"], "a@x.com", a_on == "mac"), c("Mb", said["Mb"], "b@x.com", b_on == "mac")]
    want = ["Ma" if a_on == "mac" else "Ga", "Mb" if b_on == "mac" else "Gb"]
    assert [t.id for t in targets_of(google, mac)] == want
    assert [t.id for t in targets_of(google, mac[::-1])] == want


def test_a_mac_that_says_only_google_leaves_both_accounts_calendars_listed() -> None:
    """24 Dec: "Work (Google)" may be either account's Work, so neither is guessed away; with one Work in Google it's
    that one."""

    def c(cid: str, name: str, account: str, on: bool) -> SimpleNamespace:
        return SimpleNamespace(id=cid, name=name, account=account, on=on, writable=True, color=None)

    google = [c("Ga", "Work", "a@x.com", False), c("Gb", "Work (b@x.com)", "b@x.com", True)]
    mac = [c("M1", "Work (Google)", "Google", True), c("M2", "Work (Google) 2", "Google", False)]
    assert [t.id for t in targets_of(google, mac)] == ["Ga", "Gb", "M1", "M2"]
    assert [t.id for t in targets_of(google[:1], mac[:1])] == ["M1"]
    assert [t.id for t in targets_of(google, [c("Mb", "Work", "b@x.com", False)])] == ["Ga", "Gb"]


def test_the_phone_is_sent_the_calendars_and_where_new_events_go(app: App) -> None:
    google = calendars()
    read(app, google, also=("Work",))
    post(app, [WRITABLE], [])
    app.do("settings_set", key="gcal", value={"new_events_to": "home"})
    app.do("settings_set", key="calendar_look", value={"colors": {"Work": "violet"}})
    said = app.do("phone_snapshot")
    assert {(t["name"], t["via"]) for t in said["calendar_targets"]} >= {("Classes", "google"), ("Work", "google"),
                                                                          ("Home", "mac")}  # fmt: skip
    assert said["new_events_to"] == "home"
    (work,) = [t for t in said["calendar_targets"] if t["name"] == "Work"]
    assert work["color"] == "violet"  # the color you chose for it, as its events wear it on the Mac
    made = app.do("add", title="Chess club", when="fixed", start="2026-10-21T19:00", end="2026-10-21T21:00",
                  calendar=WORK)["item"]  # fmt: skip
    assert app.do("item", id=made["id"])["item"]["calendar_color"] == work["color"]


# 23 Dec, the audit: a calendar changed before the event had been sent, then undone, left it on no calendar at all: the
# write it was waiting on was taken out without Undo knowing. Undo puts back what was waiting
# (and in test_undo_after_it_went.py).


def waiting_writes(app: App) -> list[tuple[str, str]]:
    return [(w["op"], w["calendar_id"]) for w in app.table("event_writes") if w["done_utc"] is None]


def test_a_new_events_calendar_changed_sent_and_undone_it_is_only_where_it_was_added(app: App) -> None:
    """The one still waiting when it was undone: test_undo_after_it_went.py."""
    google = calendars()
    read(app, google, also=("Work",))
    app.do("add", title="Chess club", when="fixed", start="2026-10-22T19:00", end="2026-10-22T20:00", calendar=CLASSES)
    chess = next(i["id"] for i in app.table("items") if i["title"] == "Chess club")
    app.do("event_calendar", id=chess, calendar=WORK)
    aimed = app.results[-1].command_id
    write_events(app.conn, app.now_utc, google=google)
    assert [e["summary"] for e in google.calendars_by_id[WORK]] == ["Chess club"]
    app.do("undo", command_id=aimed)
    write_events(app.conn, app.now_utc, google=google)
    assert [e["summary"] for e in google.calendars_by_id[CLASSES]] == ["CS 1110 Lecture", "Chess club"]
    assert google.calendars_by_id[WORK] == [] and waiting_writes(app) == []


def test_and_the_add_itself_can_still_be_undone(app: App) -> None:
    read(app, calendars(), also=("Work",))
    app.do("add", title="Chess club", when="fixed", start="2026-10-22T19:00", end="2026-10-22T20:00", calendar=CLASSES)
    added = app.results[-1].command_id
    chess = next(i["id"] for i in app.table("items") if i["title"] == "Chess club")
    app.do("event_calendar", id=chess, calendar=WORK)
    app.do("undo", command_id=app.results[-1].command_id)
    app.do("undo", command_id=added)
    assert waiting_writes(app) == [] and all(i["id"] != chess for i in app.table("items"))


def test_moved_twice_and_the_second_undone_it_goes_where_the_first_sent_it(app: App) -> None:
    google = calendars()
    read(app, google)
    app.do("event_calendar", id=lecture(app)["id"], calendar=WORK)
    app.do("event_calendar", id=lecture(app)["id"], calendar="")
    app.do("undo", command_id=app.results[-1].command_id)
    assert waiting_writes(app) == [("move", WORK)] and calendar(app) == "Work"
    write_events(app.conn, app.now_utc, google=google)
    assert ids(google, WORK) == ["a1"] and ids(google, CLASSES) == []
