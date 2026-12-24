"""An event you can see on a calendar Friday reads is in Friday, and one you removed isn't (23 Dec, the audit: an event
moved to another calendar in Google or on the Mac, declined and accepted again, deleted and restored, given a new room
for "this and following", or on two calendars of which you switched one off, was dropped here and never came back; the
Inbox said "You deleted" it).

One idea for all of them: an event in Friday can have copies on several of your calendars. It's gone when no calendar
Friday reads has a copy any more; and what left with its calendar comes back with it, as the same event, while what you
deleted yourself stays deleted. Black box: a stand-in Google, or the Mac app's postings, then the sync."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from friday.commands.fetching import sync
from friday.sim.fakes import FakeGoogle, event
from tests.commands.helpers import App, new_app
from tests.sync.test_mac_calendars import calendar, mac_event

SINCE, UNTIL = "2026-10-18T00:00:00-04:00", "2026-12-14T00:00:00-05:00"
WEEKLY = "FREQ=WEEKLY;BYDAY=WE"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)  # Monday 19 Oct 2026, 9am


class Google:
    """Two calendars, A and B (A read first), of an account Friday reads through Google."""

    first, second = "A@group", "B@group"

    def __init__(self, app: App, trusted: bool = True) -> None:
        self.app, self.minutes, self.google = app, 0, FakeGoogle({self.first: [], self.second: []})
        app.do("settings_set", key="gcal", value={"read": ["A", "B"], "trusted": ["A", "B"] if trusted else []})

    def on(self, cal: str) -> list[dict[str, Any]]:
        return self.google.calendars_by_id[cal]

    def put(self, cal: str, eid: str, title: str, start: str, end: str, series: str | None = None, **extra: Any):
        its = event(eid, title, start, end, **extra) | ({"recurringEventId": series} if series else {})
        self.on(cal).append(its)
        if series:
            self.google.rules[series] = WEEKLY

    def move(self, cal: str, to: str) -> None:
        self.on(to).extend(self.on(cal))
        self.on(cal).clear()

    def decline(self, cal: str, said: str) -> None:
        for e in self.on(cal):
            e["attendees"] = [{"self": True, "responseStatus": said}]

    def read(self) -> None:
        self.minutes += 60
        sync(self.app.conn, self.app.now_utc + self.minutes, google=self.google)


class Mac:
    """Two of the Mac's calendars, Home and Work (Home read first), as the Mac app posts them."""

    first, second = "home", "work"

    def __init__(self, app: App, trusted: bool = True) -> None:
        self.app, self.minutes, self.held = app, 0, {self.first: [], self.second: []}
        self.calendars = [calendar("home", "Home", writable=True), calendar("work", "Work", writable=True)]
        self.read()
        if not trusted:
            for c in self.held:
                app.do("calendar_set", id=c, mac=True, trusted=False)

    def on(self, cal: str) -> list[dict[str, Any]]:
        return self.held[cal]

    def put(self, cal: str, eid: str, title: str, start: str, end: str, series: str | None = None, **extra: Any):
        # a repeat's times carry the start they had in it, as EventKit's do
        its = mac_event(f"{eid}@{start}" if series else eid, cal, title, start, end, **extra)
        self.on(cal).append(its | ({"series": series, "rule": WEEKLY} if series else {}))

    def move(self, cal: str, to: str) -> None:
        self.on(to).extend(e | {"calendar": to} for e in self.on(cal))
        self.on(cal).clear()

    def decline(self, cal: str, said: str) -> None:
        for e in self.on(cal):
            e["declined"] = said == "declined"

    def read(self) -> None:
        self.minutes += 1
        events = [e for held in self.held.values() for e in held]
        self.app.do("mac_sync", calendars=self.calendars, events=events, since=SINCE, until=UNTIL)
        sync(self.app.conn, self.app.now_utc + self.minutes)


Side = Google | Mac


@pytest.fixture(params=[Google, Mac])
def side(request: pytest.FixtureRequest, app: App) -> Side:
    return request.param(app)


@pytest.fixture(params=[Google, Mac])
def asking(request: pytest.FixtureRequest, app: App) -> Side:
    """Calendars whose events you're asked about first."""
    return request.param(app, trusted=False)


ORDERS = pytest.mark.parametrize("old_read_first", [True, False])


def ends(side: Side, old_read_first: bool) -> tuple[str, str]:
    """The calendar an event leaves and the one it goes to: whichever is read first, it isn't lost."""
    return (side.first, side.second) if old_read_first else (side.second, side.first)


def open_items(side: Side) -> list[dict[str, Any]]:
    return [i for i in side.app.table("items") if i["status"] == "todo"]


def titles(side: Side) -> list[str]:
    return sorted(i["title"] for i in open_items(side))


def the(side: Side, title: str) -> dict[str, Any]:
    (its,) = [i for i in open_items(side) if i["title"] == title]
    return side.app.do("item", id=its["id"])["item"]


def asked(side: Side) -> list[dict[str, Any]]:
    return side.app.do("inbox")["suggestions"]


def dentist(side: Side, cal: str) -> int:
    side.put(cal, "d1", "Dentist", "2026-10-22T14:00", "2026-10-22T15:00")
    side.read()
    return the(side, "Dentist")["id"]


def named(side: Side, cal: str) -> str:
    return {"A@group": "A", "B@group": "B", "home": "Home", "work": "Work"}[cal]


# Moved to another calendar there


@ORDERS
def test_moved_to_another_calendar_it_is_the_same_event_there(side: Side, old_read_first: bool) -> None:
    old, new = ends(side, old_read_first)
    its = dentist(side, old)
    side.app.do("edit", id=its, notes="Bring the X-rays")
    side.move(old, new)
    for _ in range(3):  # and it stays, however often it's read
        side.read()
        shown = the(side, "Dentist")
        assert (shown["id"], shown["calendar"], shown["notes"]) == (its, named(side, new), "Bring the X-rays")
        assert asked(side) == []
    # it's that calendar's now: what changes there changes here, and gone from there it's gone
    side.on(new).clear()
    side.put(new, "d1", "Dentist", "2026-10-23T09:00", "2026-10-23T10:00")
    side.read()
    assert the(side, "Dentist")["start"] == "2026-10-23T09:00" and titles(side) == ["Dentist"]
    side.on(new).clear()
    side.read()
    assert titles(side) == []


@ORDERS
def test_moved_and_changed_there_it_takes_the_change(side: Side, old_read_first: bool) -> None:
    old, new = ends(side, old_read_first)
    its = dentist(side, old)
    side.on(old).clear()
    side.put(new, "d1", "Dentist", "2026-10-22T14:15", "2026-10-22T15:30", location="12 Main St")
    side.read()
    shown = the(side, "Dentist")
    assert (shown["id"], shown["start"], shown["end"], shown["location"]) == (
        its, "2026-10-22T14:15", "2026-10-22T15:30", "12 Main St")  # fmt: skip


@ORDERS
def test_your_own_name_for_it_stays_as_it_moves(side: Side, old_read_first: bool) -> None:
    old, new = ends(side, old_read_first)
    its = dentist(side, old)
    side.app.do("edit", id=its, title="Dentist (Mom drives)")
    side.app.conn.execute("DELETE FROM event_writes")  # not sent yet
    side.move(old, new)
    side.read()
    assert titles(side) == ["Dentist (Mom drives)"]


@ORDERS
def test_an_exam_moved_keeps_the_prep_you_took_for_it(side: Side, old_read_first: bool) -> None:
    old, new = ends(side, old_read_first)
    side.put(old, "x1", "CS 2110 Prelim 1", "2026-11-03T19:30", "2026-11-03T21:00")
    side.read()
    (prep,) = asked(side)
    side.app.do("suggestion_accept", id=prep["id"])
    before = {i["title"]: i["id"] for i in open_items(side)}
    assert len(before) == 2
    side.move(old, new)
    for _ in range(2):
        side.read()
        assert {i["title"]: i["id"] for i in open_items(side)} == before and asked(side) == []
    side.on(new).clear()  # called off: both go, as from its first calendar
    side.read()
    assert titles(side) == []


@ORDERS
def test_moved_between_calendars_that_ask_nothing_is_asked(asking: Side, old_read_first: bool) -> None:
    old, new = ends(asking, old_read_first)
    asking.put(old, "d1", "Dentist", "2026-10-22T14:00", "2026-10-22T15:00")
    asking.read()
    asking.app.do("suggestion_accept", id=asked(asking)[0]["id"])
    its = the(asking, "Dentist")["id"]
    asking.move(old, new)
    for _ in range(2):
        asking.read()
        assert asked(asking) == []  # not "it's gone: drop it?", which would have lost it
        assert (the(asking, "Dentist")["id"], the(asking, "Dentist")["calendar"]) == (its, named(asking, new))


# On two calendars


@ORDERS
def test_on_two_calendars_it_goes_when_both_have_let_it_go(side: Side, old_read_first: bool) -> None:
    one, other = ends(side, old_read_first)
    for cal, eid in ((one, "d1"), (other, "d2")):
        side.put(cal, eid, "Dentist", "2026-10-22T14:00", "2026-10-22T15:00")
    side.read()
    assert titles(side) == ["Dentist"]
    side.on(one).clear()
    for _ in range(2):
        side.read()
        assert the(side, "Dentist")["calendar"] == named(side, other)
    side.on(other).clear()
    side.read()
    assert titles(side) == []


def test_both_copies_deleted_at_once_it_goes(side: Side) -> None:
    for cal, eid in ((side.first, "d1"), (side.second, "d2")):
        side.put(cal, eid, "Dentist", "2026-10-22T14:00", "2026-10-22T15:00")
    side.read()
    side.on(side.first).clear()
    side.on(side.second).clear()
    side.read()
    assert titles(side) == []


# Gone, and back


def restored(side: Side, start: str = "2026-10-22T14:00", end: str = "2026-10-22T15:00") -> None:
    side.on(side.first).clear()
    side.read()
    assert titles(side) == []
    side.put(side.first, "d1", "Dentist", start, end)
    side.read()


def test_deleted_there_and_restored_it_comes_back_the_same(side: Side) -> None:
    its = dentist(side, side.first)
    side.app.do("edit", id=its, notes="Bring the X-rays")
    side.app.conn.execute("DELETE FROM event_writes")
    restored(side)
    shown = the(side, "Dentist")
    assert (shown["id"], shown["notes"], shown["start"]) == (its, "Bring the X-rays", "2026-10-22T14:00")
    assert asked(side) == []


def test_restored_at_another_time_it_comes_back_then(side: Side) -> None:
    its = dentist(side, side.first)
    restored(side, "2026-10-23T09:00", "2026-10-23T09:30")
    shown = the(side, "Dentist")
    assert (shown["id"], shown["start"], shown["end"]) == (its, "2026-10-23T09:00", "2026-10-23T09:30")


def test_declined_and_then_accepted_it_comes_back(side: Side) -> None:
    its = dentist(side, side.first)
    for _ in range(2):  # you may change your mind more than once
        side.decline(side.first, "declined")
        side.read()
        assert titles(side) == []
        side.decline(side.first, "accepted")
        side.read()
        assert the(side, "Dentist")["id"] == its


def test_from_a_calendar_that_asks_you_are_asked_again(asking: Side) -> None:
    asking.put(asking.first, "d1", "Dentist", "2026-10-22T14:00", "2026-10-22T15:00")
    asking.read()
    asking.app.do("suggestion_accept", id=asked(asking)[0]["id"])
    its = the(asking, "Dentist")["id"]
    asking.on(asking.first).clear()
    asking.read()
    (gone,) = asked(asking)
    asking.app.do("suggestion_accept", id=gone["id"])  # yes, it's off
    asking.put(asking.first, "d1", "Dentist", "2026-10-22T14:00", "2026-10-22T15:00")
    asking.read()
    (back,) = asked(asking)
    assert (back["command"], back["duplicate_of"]) == ("add", None)
    asking.app.do("suggestion_accept", id=back["id"])
    assert titles(asking) == ["Dentist"] and the(asking, "Dentist")["id"] == its


# What you removed stays removed


@ORDERS
def test_one_you_deleted_stays_deleted_wherever_it_goes(side: Side, old_read_first: bool) -> None:
    old, new = ends(side, old_read_first)
    its = dentist(side, old)
    side.app.do("drop", id=its)
    side.app.conn.execute("DELETE FROM event_writes")  # a calendar that doesn't take changes keeps it
    side.move(old, new)
    for _ in range(2):
        side.read()
        assert titles(side) == [] and asked(side) == []


def test_one_that_came_back_and_you_then_deleted_stays_deleted(side: Side) -> None:
    its = dentist(side, side.first)
    restored(side)
    side.app.at("2026-10-20T09:00").do("drop", id=its)
    side.app.conn.execute("DELETE FROM event_writes")
    side.move(side.first, side.second)
    side.read()
    assert titles(side) == [] and asked(side) == []


def test_the_inbox_says_which_you_deleted_which_you_skipped_and_which_left(side: Side, app: App) -> None:
    from tests.commands.test_inbox_duplicates import propose  # noqa: PLC0415 (a suggestion from mail)

    mine = dentist(side, side.first)
    side.put(side.first, "h1", "Haircut", "2026-10-23T10:00", "2026-10-23T10:30")
    side.read()
    app.do("drop", id=mine)
    side.on(side.first).clear()
    side.read()  # Haircut is gone from its calendar
    for title, day in (("Dentist", "2026-10-22T14:00"), ("Haircut", "2026-10-23T10:00")):
        propose(app, {"title": title, "preset": "Appointment", "start": day, "end": day[:11] + "17:00"})
    why = {s["title"]: s["why"] for s in app.do("inbox")["set_aside"]}
    assert why == {"Dentist": "You deleted Dentist", "Haircut": "It left your calendar: Haircut"}


# Repeats: "this and following", "all events", and one made to repeat


WEDNESDAYS = ["2026-10-21", "2026-10-28", "2026-11-04", "2026-11-11"]


def lectures(side: Side, series: str, days: list[str], at: str = "10:00", to: str = "11:00", **extra: Any) -> None:
    for day in days:
        # Google's times carry the start they had in the repeat: a new one, as "all events" moves them
        eid = f"{series}_{day}T{at}" if isinstance(side, Google) else series
        side.put(side.first, eid, "BIO 101 Lecture", f"{day}T{at}", f"{day}T{to}", series=series, **extra)


def lecture_times(side: Side) -> list[tuple[str, str | None]]:
    found = [side.app.do("item", id=i["id"])["item"] for i in open_items(side)]
    return sorted((i["start"], i["location"]) for i in found)


def wall(side: Side, day: str, at: str) -> str:
    """The Mac helper's times are all at -04:00, so an hour earlier once the clocks change."""
    hour = int(at[:2]) - (1 if isinstance(side, Mac) and day > "2026-11-01" else 0)
    return f"{day}T{hour:02}{at[2:]}"


def test_a_new_room_for_this_and_following_keeps_every_time(side: Side) -> None:
    lectures(side, "s1", WEDNESDAYS)
    side.read()
    ids = {i["id"] for i in open_items(side)}
    side.on(side.first).clear()
    lectures(side, "s1", WEDNESDAYS[:1])
    lectures(side, "s2", WEDNESDAYS[1:], location="Olin 155")
    for _ in range(3):
        side.read()
        assert lecture_times(side) == [
            (wall(side, day, "10:00"), None if day == WEDNESDAYS[0] else "Olin 155") for day in WEDNESDAYS
        ]
    assert {i["id"] for i in open_items(side)} == ids  # the same events, their notes and all
    assert asked(side) == []


@pytest.mark.parametrize(("at", "to"), [("10:15", "11:15"), ("10:30", "11:30"), ("12:00", "13:00")])
def test_all_of_them_moved_later_they_are_all_there_then(side: Side, at: str, to: str) -> None:
    lectures(side, "s1", WEDNESDAYS)
    side.read()
    side.on(side.first).clear()
    lectures(side, "s2", WEDNESDAYS, at, to)
    for _ in range(3):
        side.read()
        assert lecture_times(side) == [(wall(side, day, at), None) for day in WEDNESDAYS]


def test_the_changed_ones_repeat_as_their_new_event_does(side: Side) -> None:
    """One repeat to answer for, not half of each: a later time of it comes in without asking, one taken off goes."""
    lectures(side, "s1", WEDNESDAYS[:3])
    side.read()
    side.on(side.first).clear()
    lectures(side, "s2", WEDNESDAYS[:3], location="Olin 155")
    side.read()
    assert len({i["series_id"] for i in open_items(side)}) == 1
    lectures(side, "s2", WEDNESDAYS[3:], location="Olin 155")
    side.read()
    assert [start[:10] for start, _ in lecture_times(side)] == WEDNESDAYS
    assert len({i["series_id"] for i in open_items(side)}) == 1
    del side.on(side.first)[1]
    side.read()
    assert [start[:10] for start, _ in lecture_times(side)] == [WEDNESDAYS[0], *WEDNESDAYS[2:]]


def test_an_event_made_to_repeat_there_keeps_its_first_time(side: Side) -> None:
    side.put(side.first, "s1", "BIO 101 Lecture", f"{WEDNESDAYS[0]}T10:00", f"{WEDNESDAYS[0]}T11:00")
    side.read()
    side.on(side.first).clear()
    lectures(side, "s1", WEDNESDAYS)
    for _ in range(2):
        side.read()
        assert [start[:10] for start, _ in lecture_times(side)] == WEDNESDAYS


def test_a_repeat_made_a_single_event_there_keeps_that_one(side: Side) -> None:
    lectures(side, "s1", WEDNESDAYS)
    side.read()
    side.on(side.first).clear()
    side.put(side.first, "s1", "BIO 101 Lecture", f"{WEDNESDAYS[0]}T10:00", f"{WEDNESDAYS[0]}T11:00")
    for _ in range(2):
        side.read()
        ((start, _),) = lecture_times(side)
        assert start == f"{WEDNESDAYS[0]}T10:00"
    assert open_items(side)[0]["series_id"] is None


def test_a_repeat_moved_to_another_calendar_goes_there(side: Side) -> None:
    lectures(side, "s1", WEDNESDAYS)
    side.read()
    side.move(side.first, side.second)
    for _ in range(2):
        side.read()
        assert [start[:10] for start, _ in lecture_times(side)] == WEDNESDAYS
        assert {side.app.do("item", id=i["id"])["item"]["calendar"] for i in open_items(side)} == {
            named(side, side.second)
        }


# A calendar switched off, or gone and back


def switch(side: Side, cal: str, on: bool) -> None:
    side.app.do("calendar_set", id=cal, mac=isinstance(side, Mac), on=on)


def twins(side: Side) -> None:
    """One calendar read twice (the Mac's copy of Google's Family): a one-off and a repeat, on both."""
    for cal, prefix in ((side.first, "a"), (side.second, "b")):
        side.put(cal, f"{prefix}1", "Dentist", "2026-10-22T14:00", "2026-10-22T15:00")
        for day in WEDNESDAYS[:3]:
            its = f"{prefix}s"
            eid = f"{its}_{day}" if isinstance(side, Google) else its
            side.put(cal, eid, "Recital", f"{day}T18:00", f"{day}T19:00", series=its)


ALL = ["Dentist", "Recital", "Recital", "Recital"]


@ORDERS
def test_one_of_two_copies_switched_off_its_events_stay(side: Side, old_read_first: bool) -> None:
    off, kept = ends(side, old_read_first)
    twins(side)
    side.read()
    assert titles(side) == ALL
    switch(side, off, on=False)
    assert titles(side) == ALL  # at once, not from the next reading on
    for _ in range(2):
        side.read()
        assert titles(side) == ALL and asked(side) == []
    shown = the(side, "Dentist")
    assert shown["calendar"] == named(side, kept)
    side.on(kept)[:] = [e for e in side.on(kept) if "Dentist" not in str(e)]  # it's the kept calendar's now
    side.read()
    assert titles(side) == ALL[1:]
    switch(side, kept, on=False)
    side.read()
    assert titles(side) == []


def repeats_on(side: Side) -> list[tuple[str, bool]]:
    return [(s["title"], s["active"]) for s in side.app.do("series_list")]


@ORDERS
def test_a_repeat_on_both_goes_on_when_one_is_switched_off(side: Side, old_read_first: bool) -> None:
    """24 Dec, the audit: Settings → Repeating listed it as switched off, while its new weeks kept coming in. It's
    listed once, whichever calendar it's read from."""
    off, kept = ends(side, old_read_first)
    twins(side)
    side.read()
    assert repeats_on(side) == [("Recital", True)]
    switch(side, off, on=False)
    assert repeats_on(side) == [("Recital", True)]
    side.read()
    switch(side, kept, on=False)  # neither read: paused, as any calendar's
    assert repeats_on(side) == [("Recital", False)] and titles(side) == []
    for cal in (off, kept):
        switch(side, cal, on=True)
        side.read()
        assert repeats_on(side) == [("Recital", True)] and titles(side) == ALL


def test_a_repeat_only_on_the_one_switched_off_is_paused(side: Side) -> None:
    twins(side)
    side.on(side.second)[:] = [e for e in side.on(side.second) if "Recital" not in str(e)]
    side.read()
    switch(side, side.first, on=False)
    assert repeats_on(side) == [("Recital", False)] and titles(side) == ["Dentist"]


def test_switched_off_first_and_the_other_on_after_they_come_back(side: Side) -> None:
    """The ordinary move from the Mac's calendars to a Google sign-in."""
    twins(side)
    side.read()
    ids = {i["id"] for i in open_items(side)}
    switch(side, side.second, on=False)
    switch(side, side.first, on=False)
    side.read()
    assert titles(side) == []
    switch(side, side.second, on=True)
    side.read()
    assert titles(side) == ALL and {i["id"] for i in open_items(side)} == ids
    switch(side, side.first, on=True)  # and both on again: still each once
    side.read()
    assert titles(side) == ALL


def test_one_you_deleted_since_isnt_brought_back_by_the_switch(side: Side) -> None:
    twins(side)
    side.read()
    switch(side, side.first, on=False)
    side.read()
    side.app.do("drop", id=the(side, "Dentist")["id"])
    side.app.conn.execute("DELETE FROM event_writes")
    switch(side, side.first, on=True)
    side.read()
    assert "Dentist" not in titles(side)


def test_an_account_signed_out_and_in_again_with_new_ids_keeps_its_events(app: App) -> None:
    """The Mac gives every event of it another id, and maybe the calendar too."""
    mac = Mac(app)
    dentist(mac, "home")
    lectures(mac, "s1", WEDNESDAYS)
    mac.read()
    ids = {i["id"] for i in open_items(mac)}
    mac.calendars[0] = calendar("home-2", "Home", writable=True)
    mac.held = {"home-2": [], "work": []}
    mac.first = "home-2"
    mac.put("home-2", "d9", "Dentist", "2026-10-22T14:00", "2026-10-22T15:00")
    lectures(mac, "s9", WEDNESDAYS)
    for _ in range(2):
        mac.read()
        assert len(titles(mac)) == 5 and {i["id"] for i in open_items(mac)} == ids


# A calendar link


def feed(*events: tuple[str, str, str]) -> Callable[[str], str]:
    body = "".join(
        f"BEGIN:VEVENT\r\nUID:{uid}\r\nSUMMARY:{title}\r\nDTSTART:{start}\r\nDTEND:{start[:9]}235900Z\r\nEND:VEVENT\r\n"
        for uid, title, start in events
    )
    return lambda url: f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//t//EN\r\n{body}END:VCALENDAR\r\n"


FAIR = ("f1", "Career fair", "20261022T180000Z")
HW = (("h5", "HW 5 due", "20261023T035900Z"), ("h6", "HW 6 due", "20261030T035900Z"))


def test_a_link_empty_once_and_full_again_has_everything_back(app: App) -> None:
    app.do("source_add", name="Course", url="https://example.edu/feed.ics", trusted=True)
    sync(app.conn, app.now_utc, fetch=feed(FAIR, *HW))
    for s in app.do("inbox")["suggestions"]:  # work from a link is asked about once
        app.do("suggestion_accept", id=s["id"])
    before = {i["id"]: i["title"] for i in app.table("items") if i["status"] == "todo"}
    assert len(before) == 3
    sync(app.conn, app.now_utc + 60, fetch=feed())
    assert [i for i in app.table("items") if i["status"] == "todo"] == []
    sync(app.conn, app.now_utc + 120, fetch=feed(FAIR, *HW))
    assert {i["id"]: i["title"] for i in app.table("items") if i["status"] == "todo"} == before
    assert app.do("inbox")["suggestions"] == [] and app.do("inbox")["set_aside"] == []
