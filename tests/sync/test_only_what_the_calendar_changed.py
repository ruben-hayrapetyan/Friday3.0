"""What you changed here stays through a calendar's next reading, unless the calendar changed that too (24 Dec, the
audit). A link's event moved and given a room in Friday went back to the calendar's time, its room gone, when someone
edited its description there, or a guest answered; from a calendar that asks, a card appeared that offered nothing.
Monday 19 Oct 2026, 9am."""

import json
from pathlib import Path
from typing import Any

import pytest

from friday.commands import suggesting
from friday.commands.eventwrites import write_events
from friday.commands.fetching import sync
from friday.sim.fakes import FakeGoogle, event
from tests.commands.helpers import App, new_app
from tests.sync.test_a_calendar_link_read_right import NY, accept_all, component, feed, read

CAL = "Classes@group"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


@pytest.fixture(params=[True, False], ids=["trusted", "asking"])
def link(request: pytest.FixtureRequest, app: App) -> App:
    app.do("source_add", name="School", url="https://example.edu/feed.ics", trusted=request.param)
    return app


def talk(start: str = "20261022T180000", end: str = "20261022T190000", *more: str, title: str = "Career talk") -> str:
    return feed(component("talk", title, f"DTSTART;{NY}:{start}", f"DTEND;{NY}:{end}", *more))


def the(app: App, title: str) -> dict[str, Any]:
    return next(i for i in app.table("items") if i["title"].startswith(title) and i["status"] == "todo")


def shown(app: App, title: str) -> dict[str, Any]:
    return app.do("item", id=the(app, title)["id"])["item"]


NOTED = "DESCRIPTION:Bring a resume"
ANSWERED = "ATTENDEE;PARTSTAT=ACCEPTED:mailto:sam@example.edu"


@pytest.mark.parametrize("change", [NOTED, ANSWERED])
def test_your_time_and_place_stay_when_its_calendar_changed_something_else(link: App, change: str) -> None:
    read(link, talk())
    accept_all(link)
    its = the(link, "Career")["id"]
    link.do("edit", id=its, start="2026-10-22T18:30", end="2026-10-22T19:30", location="Room 1")
    read(link, talk("20261022T180000", "20261022T190000", change), 60)
    assert link.do("inbox")["suggestions"] == []
    now = shown(link, "Career")
    assert (now["start"], now["end"], now["location"]) == ("2026-10-22T18:30", "2026-10-22T19:30", "Room 1")


@pytest.mark.parametrize("own", [{"alert_min": 30}, {"preset": "Meeting"}, {"title": "Career talk with Sam"},
                                 {"location": "Room 1"}, {"start": "2026-10-22T18:30", "end": "2026-10-22T19:30"},
                                 {"free": True}])  # fmt: skip
def test_nothing_is_asked_when_the_calendar_changed_nothing_friday_reads(app: App, own: dict[str, Any]) -> None:
    app.do("source_add", name="School", url="https://example.edu/feed.ics")
    read(app, talk())
    accept_all(app)
    app.do("edit", id=the(app, "Career")["id"], **own)
    read(app, talk("20261022T180000", "20261022T190000", NOTED), 60)
    assert app.do("inbox")["suggestions"] == []


def test_a_kind_or_an_alert_of_its_calendars_own_is_never_a_question(app: App) -> None:
    """Accepting one changed nothing: a kind stays yours, and an alert is followed quietly."""
    app.do("source_add", name="School", url="https://example.edu/feed.ics")
    alarm = "BEGIN:VALARM\r\nACTION:DISPLAY\r\nTRIGGER:-PT10M\r\nEND:VALARM"
    read(app, talk())
    accept_all(app)
    read(app, talk("20261022T180000", "20261022T190000", alarm), 60)
    assert app.do("inbox")["suggestions"] == [] and shown(app, "Career")["alert_min"] == 10


def test_what_the_calendar_did_change_still_comes_and_only_that(link: App) -> None:
    read(link, talk())
    accept_all(link)
    link.do("edit", id=the(link, "Career")["id"], location="Room 1", alert_min=45)
    read(link, talk("20261022T170000", "20261022T180000", NOTED), 60)
    for s in link.do("inbox")["suggestions"]:  # asked by its name, with the time alone
        assert s["input"]["title"] == "Career talk" and s["input"]["start"] == "2026-10-22T17:00"
        assert "location" not in s["input"] and "alert_min" not in s["input"] and "preset" not in s["input"]
    accept_all(link)
    now = shown(link, "Career")
    assert (now["start"], now["location"], now["alert_min"]) == ("2026-10-22T17:00", "Room 1", 45)
    link.do("edit", id=now["id"], start="2026-10-22T20:00", end="2026-10-22T21:00")
    read(link, talk("20261022T170000", "20261022T180000", "LOCATION:Olin 155"), 120)  # then its place alone
    accept_all(link)
    now = shown(link, "Career")
    assert (now["start"], now["location"]) == ("2026-10-22T20:00", "Olin 155")


def test_a_change_you_havent_answered_is_still_asked_after_the_next_edit(app: App) -> None:
    """What counts is what you took of the calendar, not what it last said."""
    app.do("source_add", name="School", url="https://example.edu/feed.ics")
    read(app, talk())
    accept_all(app)
    read(app, talk("20261022T170000", "20261022T180000"), 60)
    read(app, talk("20261022T170000", "20261022T180000", NOTED), 120)
    (asked,) = app.do("inbox")["suggestions"]
    assert asked["input"]["start"] == "2026-10-22T17:00"
    read(app, talk("20261022T180000", "20261022T190000", NOTED), 180)  # and back where it was, there's nothing to ask
    assert app.do("inbox")["suggestions"] == []


def test_a_due_you_moved_stays_too(app: App) -> None:
    app.do("source_add", name="School", url="https://example.edu/feed.ics")
    due = [f"DTSTART;{NY}:20261023T235900", f"DTEND;{NY}:20261023T235900"]
    read(app, feed(component("hw", "HW 5 due", *due)))
    accept_all(app)
    app.do("edit", id=the(app, "HW 5")["id"], due="2026-10-24T17:00")
    read(app, feed(component("hw", "HW 5 due", *due, NOTED)), 60)
    assert app.do("inbox")["suggestions"] == [] and shown(app, "HW 5")["due"] == "2026-10-24T17:00"


def test_a_repeats_name_and_place_of_yours_stay(link: App) -> None:
    club = ("club", "Chess club", f"DTSTART;{NY}:20261021T190000", f"DTEND;{NY}:20261021T200000", "RRULE:FREQ=WEEKLY")
    read(link, feed(component(*club)))
    accept_all(link)
    first = the(link, "Chess")
    link.do("edit", id=first["id"], location="Room 1", from_date=first["occurrence_date"])
    read(link, feed(component(*club, NOTED)), 60)
    assert link.do("inbox")["suggestions"] == [] and shown(link, "Chess")["location"] == "Room 1"


def test_read_again_in_another_time_zone_your_time_stays(app: App) -> None:
    """The same moment is another hour on the clock there: that's no change of the calendar's."""
    app.do("source_add", name="School", url="https://example.edu/feed.ics", trusted=True)
    read(app, talk())
    app.do("edit", id=the(app, "Career")["id"], start="2026-10-22T18:30", end="2026-10-22T19:30")
    app.now_utc += 30
    app.do("settings_set", key="time", value={"timezone": "America/Chicago"})
    read(app, talk("20261022T180000", "20261022T190000", NOTED), 60)
    assert shown(app, "Career")["start"] == "2026-10-22T17:30"
    read(app, talk("20261022T190000", "20261022T200000", NOTED), 120)  # moved there after all: 7pm in New York
    assert shown(app, "Career")["start"] == "2026-10-22T18:00"


def test_the_copy_on_a_second_calendar_changes_nothing_it_didnt_change(app: App) -> None:
    app.do("source_add", name="Club", url="https://example.edu/a.ics", trusted=True)
    app.do("source_add", name="School", url="https://example.edu/b.ics", trusted=True)
    both = {"a.ics": talk(), "b.ics": talk().replace("UID:talk", "UID:other")}
    sync(app.conn, app.now_utc, fetch=lambda url: both[url[-5:]])
    app.do("edit", id=the(app, "Career")["id"], start="2026-10-22T18:30", end="2026-10-22T19:30")
    both["b.ics"] = both["b.ics"].replace("END:VEVENT", f"{NOTED}\r\nEND:VEVENT")
    sync(app.conn, app.now_utc + 60, fetch=lambda url: both[url[-5:]])
    assert shown(app, "Career")["start"] == "2026-10-22T18:30"
    assert len([i for i in app.table("items") if i["status"] == "todo"]) == 1


# Its alert, from the calendar it's read from


def test_two_calendars_with_different_alerts_leave_yours_alone(app: App) -> None:
    """24 Dec, the audit: the alert went none, 10, none, 10 with each calendar read."""
    alarm = "BEGIN:VALARM\r\nACTION:DISPLAY\r\nTRIGGER:-PT{}M\r\nEND:VALARM"
    app.do("source_add", name="Club", url="https://example.edu/a.ics", trusted=True)
    app.do("source_add", name="School", url="https://example.edu/b.ics", trusted=True)
    both = {"a.ics": talk("20261022T180000", "20261022T190000", alarm.format(10)),
            "b.ics": talk().replace("UID:talk", "UID:other")}  # fmt: skip
    sync(app.conn, app.now_utc, fetch=lambda url: both[url[-5:]])
    assert shown(app, "Career")["alert_min"] == 10
    app.do("edit", id=the(app, "Career")["id"], alert_min=30)
    for poll in (60, 120, 180):
        sync(app.conn, app.now_utc + poll, fetch=lambda url: both[url[-5:]])
        assert shown(app, "Career")["alert_min"] == 30
    both["b.ics"] = both["b.ics"].replace("END:VEVENT", f"{alarm.format(20)}\r\nEND:VEVENT")  # the copy's own
    sync(app.conn, app.now_utc + 240, fetch=lambda url: both[url[-5:]])
    assert shown(app, "Career")["alert_min"] == 30
    both["a.ics"] = talk("20261022T180000", "20261022T190000", alarm.format(5))  # the calendar it's read from
    sync(app.conn, app.now_utc + 300, fetch=lambda url: both[url[-5:]])
    assert shown(app, "Career")["alert_min"] == 5


# Google's


def google_with(app: App, trusted: bool = True, **more: Any) -> FakeGoogle:
    google = FakeGoogle({CAL: [event("d1", "Info session", "2026-10-22T14:00", "2026-10-22T15:00") | more]})
    app.do("settings_set", key="gcal", value={"read": ["Classes"]} | ({"trusted": ["Classes"]} if trusted else {}))
    sync(app.conn, app.now_utc, google=google)
    accept_all(app)
    return google


def changed_there(app: App, google: FakeGoogle, minutes: int, **change: Any) -> None:
    google.calendars_by_id[CAL][0].update(change)
    write_events(app.conn, app.now_utc + minutes, google=google)  # what waited of yours goes first
    sync(app.conn, app.now_utc + minutes, google=google)
    accept_all(app)


@pytest.mark.parametrize("choice", ["skip", "through"])
@pytest.mark.parametrize("change", [
    {"location": "Olin 155"}, {"summary": "Info session (Olin)"},
    {k: v for k, v in event("d1", "", "2026-10-22T16:00", "2026-10-22T17:00").items() if k in ("start", "end")},
], ids=["room", "name", "time"])  # fmt: skip
def test_an_event_you_skip_or_work_through_leaves_its_time_free_still(
    app: App, choice: str, change: dict[str, Any]
) -> None:
    """24 Dec, the audit: a new room there, and it blocked its time again, though Friday still listed it as one you
    work through."""
    google = google_with(app)
    its = the(app, "Info")["id"]
    app.do("event_choice", id=its, choice=choice)
    before = next(i for i in app.table("items") if i["id"] == its)["blocks_time"]
    changed_there(app, google, 60, **change)
    now = next(i for i in app.table("items") if i["id"] == its)
    assert now["blocks_time"] == before == 0
    assert now["location"] == change.get("location") and now["title"] == change.get("summary", "Info session")
    assert now["start_utc"][11:16] == ("20:00" if "start" in change else "18:00")


def test_made_all_day_or_busy_there_it_is_so_here_whatever_you_chose(app: App) -> None:
    google = google_with(app, transparency="transparent")
    its = the(app, "Info")["id"]
    assert the(app, "Info")["free"] == 1
    changed_there(app, google, 60, transparency="opaque")
    assert the(app, "Info")["free"] == 0
    app.do("settings_set", key="gcal", value={"read": ["Classes"], "trusted": ["Classes"], "include_all_day": True})
    changed_there(app, google, 120, start={"date": "2026-10-22"}, end={"date": "2026-10-23"})
    assert the(app, "Info")["blocks_time"] == 0
    app.do("edit", id=its, blocks_time=True)  # a day you count as busy
    changed_there(app, google, 180, summary="Info day")
    assert the(app, "Info day")["blocks_time"] == 1
    timed = event("d1", "", "2026-10-22T14:00", "2026-10-22T15:00")
    changed_there(app, google, 240, start=timed["start"], end=timed["end"])
    assert the(app, "Info day")["blocks_time"] == 1 and shown(app, "Info day")["start"] == "2026-10-22T14:00"


def test_marked_free_there_your_own_time_for_it_stays(app: App) -> None:
    app.do("source_add", name="School", url="https://example.edu/feed.ics", trusted=True)
    read(app, talk())
    app.do("edit", id=the(app, "Career")["id"], start="2026-10-22T18:30", end="2026-10-22T19:30")
    read(app, talk("20261022T180000", "20261022T190000", "TRANSP:TRANSPARENT"), 60)
    assert (shown(app, "Career")["start"], the(app, "Career")["free"]) == ("2026-10-22T18:30", 1)
    assert the(app, "Career")["blocks_time"] == 1


def test_one_made_in_friday_and_skipped_stays_skipped(app: App) -> None:
    """Its calendar never said when it is, as Friday did: a name changed there says nothing of its time."""
    google = google_with(app)
    app.do("settings_set", key="gcal", value={"read": ["Classes"], "trusted": ["Classes"], "new_events_to": CAL})
    app.do("add", title="Chess", when="fixed", start="2026-10-23T19:00", end="2026-10-23T20:00")
    write_events(app.conn, app.now_utc, google=google)
    app.do("event_choice", id=the(app, "Chess")["id"], choice="skip")
    google.calendars_by_id[CAL][1]["summary"] = "Chess club"
    sync(app.conn, app.now_utc + 60, google=google)
    assert the(app, "Chess club")["blocks_time"] == 0


def test_moved_here_while_the_ai_reads_its_change_there_both_stand(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """24 Dec, the audit: the AI takes seconds to a minute; an event moved in Friday meanwhile went back to its old
    time with its new name, and the move never reached Google."""
    google = google_with(app)
    its = the(app, "Info")["id"]
    ordinary = suggesting.sort_fresh

    def slowly(*args: Any, **more: Any) -> Any:
        app.do("edit", id=its, start="2026-10-22T09:00", end="2026-10-22T10:00")
        return ordinary(*args, **more)

    monkeypatch.setattr(suggesting, "sort_fresh", slowly)
    google.calendars_by_id[CAL][0]["summary"] = "Info session, Olin"
    sync(app.conn, app.now_utc + 60, google=google)
    assert (shown(app, "Info")["title"], shown(app, "Info")["start"]) == ("Info session, Olin", "2026-10-22T09:00")
    write_events(app.conn, app.now_utc + 61, google=google)
    there = google.calendars_by_id[CAL][0]
    assert (there["summary"], there["start"]["dateTime"][:16]) == ("Info session, Olin", "2026-10-22T09:00")


# A calendar that asks: its change waiting in the Inbox, or turned down


def moved(google: FakeGoogle, hour: int) -> None:
    its = event("d1", "", f"2026-10-22T{hour}:00", f"2026-10-22T{hour + 1}:00")
    google.calendars_by_id[CAL][0].update(start=its["start"], end=its["end"])


def at(google: FakeGoogle) -> str:
    return google.calendars_by_id[CAL][0]["start"]["dateTime"][11:16]


@pytest.mark.parametrize("answer", ["none", "no"])
@pytest.mark.parametrize("change", [{"notes": "Bring a card"}, {"alert_min": 30}, {"preset": "Meeting"},
                                    {"location": "Room 1"}, {"title": "Info session with Sam"}])  # fmt: skip
def test_a_time_changed_there_isnt_put_back_by_another_change_here(app: App, answer: str, change: dict) -> None:
    """24 Dec, the audit: while Google's new time waited in the Inbox (or after a No), a note added here moved the
    event back to its old time in Google, for everyone invited."""
    google = google_with(app, trusted=False)
    moved(google, 16)
    sync(app.conn, app.now_utc + 60, google=google)
    (asked,) = app.do("inbox")["suggestions"]
    if answer == "no":
        app.do("suggestion_reject", id=asked["id"])
    app.do("edit", id=the(app, "Info")["id"], **change)
    write_events(app.conn, app.now_utc + 61, google=google)
    assert at(google) == "16:00" and all("start" not in body for body in google.patches)
    sync(app.conn, app.now_utc + 120, google=google)
    assert [s["input"]["start"] for s in app.do("inbox")["suggestions"]] == (["2026-10-22T16:00"] * (answer == "none"))
    assert shown(app, "Info")["start"] == "2026-10-22T14:00"
    app.do("edit", id=the(app, "Info")["id"], start="2026-10-22T11:00", end="2026-10-22T12:00")  # yours goes
    write_events(app.conn, app.now_utc + 121, google=google)
    assert at(google) == "11:00"
    app.do("edit", id=the(app, "Info")["id"], start="2026-10-22T14:00", end="2026-10-22T15:00")  # and back again
    write_events(app.conn, app.now_utc + 122, google=google)
    assert at(google) == "14:00"


def test_taken_the_new_time_is_the_calendars_and_yours(app: App) -> None:
    google = google_with(app, trusted=False)
    for hour, minute in ((16, 60), (17, 120)):
        moved(google, hour)
        sync(app.conn, app.now_utc + minute, google=google)
        accept_all(app)
        app.do("edit", id=the(app, "Info")["id"], notes=f"at {hour}")
        write_events(app.conn, app.now_utc + minute + 1, google=google)
        assert at(google) == f"{hour}:00" and google.patches == []


def test_a_change_waiting_since_before_the_update_isnt_put_back_either(app: App) -> None:
    """Accepted by a Friday that kept no times: they're what the calendar said until now."""
    google = google_with(app, trusted=False)
    for s in app.table("suggestions"):
        kept = {k: v for k, v in json.loads(s["input"]).items() if k != "times"}
        app.conn.execute("UPDATE suggestions SET input = ? WHERE id = ?", [json.dumps(kept), s["id"]])
    moved(google, 16)
    sync(app.conn, app.now_utc + 60, google=google)
    app.do("edit", id=the(app, "Info")["id"], notes="Bring a card")
    write_events(app.conn, app.now_utc + 61, google=google)
    assert at(google) == "16:00"


def test_one_made_in_friday_then_moved_there_isnt_put_back_either(app: App) -> None:
    google = google_with(app, trusted=False)
    app.do("settings_set", key="gcal", value={"read": ["Classes"], "new_events_to": CAL})
    google.calendars_by_id[CAL].clear()
    app.do("add", title="Chess", when="fixed", start="2026-10-23T19:00", end="2026-10-23T20:00")
    write_events(app.conn, app.now_utc, google=google)
    its = event("x", "", "2026-10-23T21:00", "2026-10-23T22:00")
    google.calendars_by_id[CAL][0].update(start=its["start"], end=its["end"])
    sync(app.conn, app.now_utc + 60, google=google)
    app.do("edit", id=the(app, "Chess")["id"], notes="Bring the board")
    write_events(app.conn, app.now_utc + 61, google=google)
    assert at(google) == "21:00"


def test_on_a_mac_calendar_that_asks_too(app: App) -> None:
    from tests.sync.test_mac_calendars import calendar, mac_event, post

    home = calendar("home", "Home", writable=True)
    post(app, [home], [mac_event("d1", "home", "Dentist", "2026-10-22T14:00", "2026-10-22T15:00")])
    app.do("calendar_set", id="home", mac=True, trusted=False)
    post(app, [home], [mac_event("d1", "home", "Dentist", "2026-10-22T16:00", "2026-10-22T17:00")], 5)
    app.do("edit", id=the(app, "Dentist")["id"], location="8 Elm St")
    (job,) = app.do("mac_writes")
    assert (job["location"], job["start"], job["end"]) == ("8 Elm St", None, None)
