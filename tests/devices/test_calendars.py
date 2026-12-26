"""An event's calendar goes with it (change 1): the laptop reads Google's calendars and the Mac's; the phone, a page,
can't. It shows each event's calendar all the same, and what you change, move, delete or make there goes to that
calendar, sent by the laptop."""

import os
import random
from collections import Counter
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import pytest

from friday.commands.copies import leavers
from friday.commands.eventwrites import write_events
from friday.commands.fetching import sync
from friday.core.among import DEVICES
from friday.core.db import rows
from friday.core.items import FieldError
from friday.planner.hidden import hidden_of
from friday.planner.snapshot import snapshot_items
from friday.planner.store import kv_get, kv_set, load_settings
from friday.sim.fakes import Events, FakeGoogle, event
from tests.devices.devices import as_it_says, week
from tests.devices.test_link import Around, Device, around, join, settled, share, two  # noqa: F401 (fixtures)
from tests.sync.test_mac_calendars import SINCE, UNTIL, mac_event
from tests.sync.test_mac_calendars import calendar as mac_calendar

CLASSES, WORK = "Classes@group", "Work@group"


def lecture(**extra: Any) -> dict[str, Any]:
    return event("a1", "CS 1110 Lecture", "2026-10-20T10:00", "2026-10-20T11:15", **extra)


def salsa(*days: str) -> list[dict[str, Any]]:
    """A repeat of Google's own, its times as Google lists them."""
    return [event(f"s1_{day.replace('-', '')}T230000Z", "Salsa", f"{day}T19:00", f"{day}T21:00", recurringEventId="s1")
            for day in days]  # fmt: skip


class Both:
    """Your laptop, with Google, and your phone."""

    def __init__(self, devices: list[Device], google: FakeGoogle, read: tuple[str, ...] = ("Classes",),
                 new_events_to: str | None = None) -> None:  # fmt: skip
        self.laptop, self.phone = devices
        self.google, self.minutes = google, 0
        gcal = {"read": list(read), "trusted": list(read), "new_events_to": new_events_to}
        self.laptop.do("settings_set", key="gcal", value=gcal)
        self.reads()

    def share(self) -> None:
        for _ in range(3):
            share([self.laptop, self.phone])

    def reads(self) -> None:
        self.minutes += 60
        sync(self.laptop.conn, self.laptop.app.now_utc + self.minutes, google=self.google)
        self.share()

    def writes(self) -> int:
        """The laptop's next minute."""
        self.share()
        sent = write_events(self.laptop.conn, self.laptop.app.now_utc, google=self.google)
        self.share()
        return sent

    def there(self, calendar: str = CLASSES) -> list[tuple[str, str]]:
        """What Google has on a calendar: each event's title and start."""
        return [(e["summary"], (e["start"].get("dateTime") or e["start"]["date"])[:16])
                for e in self.google.calendars_by_id[calendar]]  # fmt: skip

    def id(self, title: str, device: Device | None = None) -> int:
        found = [i["id"] for i in (device or self.phone).app.table("items") if i["title"] == title]
        assert len(found) == 1, found
        return found[0]

    def as_one(self) -> None:
        """Nothing is left to say, and nothing to send."""
        self.share()
        assert week(self.laptop) == week(self.phone)
        for d in (self.laptop, self.phone):
            as_it_says(d)
        assert self.writes() == 0


@pytest.fixture
def both(two: list[Device]) -> Callable[..., Both]:  # noqa: F811
    return lambda google=None, **more: Both(two, google or FakeGoogle({CLASSES: [lecture()], WORK: []}), **more)


def shown(device: Device, title: str) -> dict[str, Any]:
    return next(device.app.do("item", id=i["id"])["item"] for i in device.app.table("items")
                if i["title"] == title and i["status"] == "todo")  # fmt: skip


# ---- what it shows ----


SAID = ("calendar", "calendar_color", "category", "category_color", "saves_to_calendar", "blocks_time", "left_out",
        "calendar_repeat", "hidden_calendar")  # fmt: skip


def seen(device: Device) -> dict[str, dict[str, Any]]:
    found = {}
    for r in device.app.table("items"):
        if r["when_kind"] == "fixed" and r["status"] == "todo":
            item = device.app.do("item", id=r["id"])["item"]
            found[f"{item['title']} {item['start']}"] = {k: item[k] for k in SAID}
    return found


def test_the_phone_shows_each_events_calendar_as_the_laptop_does(both: Callable[..., Both]) -> None:
    b = both()
    here, there = seen(b.phone), seen(b.laptop)
    assert here == there and len(here) == 1
    (lecture_,) = here.values()
    assert lecture_["calendar"] == "Classes" and lecture_["saves_to_calendar"] is True


def test_a_color_or_a_name_changed_on_the_calendar_is_changed_on_the_phone(both: Callable[..., Both]) -> None:
    b = both()
    b.laptop.do("settings_set", key="calendar_look", value={"colors": {"Classes": "violet"}})
    b.share()
    assert seen(b.phone) == seen(b.laptop)
    assert next(iter(seen(b.phone).values()))["calendar_color"]


def test_one_you_only_look_at_takes_no_changes_from_the_phone_either(both: Callable[..., Both]) -> None:
    b = both(FakeGoogle({CLASSES: [lecture()], WORK: []}, roles={CLASSES: "reader"}))
    assert next(iter(seen(b.phone).values()))["saves_to_calendar"] is False
    b.phone.do("edit", id=b.id("CS 1110 Lecture"), title="Lecture")
    assert b.writes() == 0 and b.phone.app.table("event_writes") == []


def test_one_whose_changes_you_switched_off(both: Callable[..., Both]) -> None:
    b = both()
    b.laptop.do("calendar_set", id=CLASSES, editable=False)
    b.share()
    assert next(iter(seen(b.phone).values()))["saves_to_calendar"] is False
    b.phone.do("edit", id=b.id("CS 1110 Lecture"), title="Lecture")
    assert b.writes() == 0 and b.there() == [("CS 1110 Lecture", "2026-10-20T10:00")]


def test_only_the_laptop_rings_an_alert_of_yours_its_calendar_never_heard_of(both: Callable[..., Both]) -> None:
    """The event has its calendar's own alert or yours, and only the laptop can tell which: twice is once too many."""
    b = both(FakeGoogle({CLASSES: [lecture()], WORK: []}, roles={CLASSES: "reader"}))
    ringing = lambda d: [e["title"] for e in d.app.do("notifications")["events"]]  # noqa: E731
    b.phone.do("add", title="Chess club", when="fixed", start="2026-10-21T19:00", end="2026-10-21T21:00", calendar="")
    b.share()
    assert ringing(b.laptop) == ringing(b.phone) == ["Chess club"]
    b.phone.do("edit", id=b.id("CS 1110 Lecture"), alert_min=60)
    b.share()
    assert ringing(b.laptop) == ["CS 1110 Lecture", "Chess club"] and ringing(b.phone) == ["Chess club"]


HW13 = event("hw", "Math 1920 HW13 due", "2026-10-22T23:00", "2026-10-22T23:59")


@pytest.mark.parametrize("command, more", [
    ("edit", {"due": "2026-10-25T23:59"}), ("edit", {"title": "HW13"}), ("edit", {"notes": "Problems 1 to 9"}),
    ("done", {}), ("drop", {}), ("pin", {"start": "2026-10-20T15:00"}),
], ids=["due", "title", "notes", "done", "drop", "pin"])  # fmt: skip
def test_a_to_do_its_calendar_made_is_changed_on_the_phone(
    both: Callable[..., Both], command: str, more: dict[str, Any]
) -> None:
    """The laptop couldn't read what the phone said then, nor anything said along with it (26 Dec): a to-do, though it
    came from a calendar, isn't an event of it."""
    b = both(FakeGoogle({CLASSES: [lecture(), dict(HW13)], WORK: []}))
    (waits,) = [s for s in b.laptop.app.do("inbox")["suggestions"] if "HW13" in s["input"]["title"]]
    b.laptop.do("suggestion_accept", id=waits["id"])
    b.share()
    (hw,) = [i["id"] for i in b.phone.app.table("items") if "HW13" in i["title"]]
    b.phone.do("add", text="buy strings due fri ~1h")
    b.phone.do(command, id=hw, **more)
    b.as_one()
    assert "buy strings" in [i["title"] for i in b.laptop.app.table("items")]
    assert ("Math 1920 HW13 due", "2026-10-22T23:00") in b.there()


def test_the_questions_name_the_laptops_calendars_too(both: Callable[..., Both]) -> None:
    b = both(read=("Classes", "Work"))
    here, there = (d.app.do("setup") for d in (b.phone, b.laptop))
    assert here["events"] == there["events"] and here["answers"]["calendars"] == there["answers"]["calendars"]
    assert [c["name"] for c in here["answers"]["calendars"]] == ["Classes", "Work"]


def test_a_repeats_calendar_is_named_on_the_phone(both: Callable[..., Both]) -> None:
    """In the list of what repeats it said you had made it (26 Dec)."""
    b = both(FakeGoogle({CLASSES: [*salsa("2026-10-20", "2026-10-27")], WORK: []}))
    for title, calendar in (("Gym", ""), ("Run", CLASSES)):
        b.phone.do("add", title=title, every="wed", when="fixed", start="2026-10-21T07:00",
                   end="2026-10-21T08:00", calendar=calendar)  # fmt: skip
    b.writes()
    here, there = ({s["title"]: s["source"] for s in d.app.do("series_list")} for d in (b.phone, b.laptop))
    assert here == there == {"Salsa": "Classes", "Gym": "you", "Run": "Classes"}


def test_a_break_can_pause_the_same_calendars_on_the_phone(both: Callable[..., Both]) -> None:
    """One with nothing repeating on it yet too (26 Dec: the phone had only those of the repeats)."""
    b = both(read=("Classes", "Work"))
    here, there = (d.app.do("break_choices") for d in (b.phone, b.laptop))
    assert here == there and [c["name"] for c in here["calendars"]] == ["Classes", "Work"]


def test_a_calendar_you_hide_is_hidden_on_the_phone(both: Callable[..., Both]) -> None:
    b = both()
    b.phone.do("settings_set", key="calendar_look", value={"toolbar": ["Classes"]})
    b.share()
    assert all(i["hidden_calendar"] == "Classes" for d in (b.laptop, b.phone) for i in seen(d).values())
    for d in (b.laptop, b.phone):
        assert set(hidden_of(d.conn, load_settings(d.conn), 1).events) == {b.id("CS 1110 Lecture")}


def test_one_hidden_and_no_longer_read_stays_out_of_sight(both: Callable[..., Both]) -> None:
    b = both()
    b.laptop.do("settings_set", key="calendar_look", value={"toolbar": ["Classes"]})
    b.laptop.do("calendar_set", id=CLASSES, on=False)
    b.share()
    here, there = (hidden_of(d.conn, load_settings(d.conn), 1) for d in (b.phone, b.laptop))
    assert here.events == there.events and here.names == there.names


def test_an_event_on_two_calendars_shows_while_one_of_them_does(both: Callable[..., Both]) -> None:
    same = [event(i, "Thanksgiving dinner", "2026-10-22T17:00", "2026-10-22T19:00") for i in ("t1", "t2")]
    b = both(FakeGoogle({CLASSES: [same[0]], WORK: [same[1]]}), read=("Classes", "Work"))
    assert len(seen(b.phone)) == 1
    first = next(iter(seen(b.phone).values()))["calendar"]
    b.phone.do("settings_set", key="calendar_look", value={"toolbar": [first]})
    b.share()
    here, there = seen(b.phone), seen(b.laptop)
    assert here == there and next(iter(here.values()))["calendar"] != first
    assert next(iter(here.values()))["hidden_calendar"] is None


def test_both_plan_around_the_same_events(both: Callable[..., Both]) -> None:
    """A calendar you said isn't busy is worked through on both."""
    b = both()
    b.laptop.do("settings_set", key="busy", value={"calendars": {"Classes": False}})
    b.share()
    assert seen(b.phone) == seen(b.laptop)
    here, there = (snapshot_items(d.conn, d.app.now_utc, load_settings(d.conn), 1) for d in (b.phone, b.laptop))
    assert [i for i in here if i.when == "fixed"] == [i for i in there if i.when == "fixed"]
    assert not next(i for i in here if i.when == "fixed").blocks_time


def test_the_phone_lists_the_laptops_calendars_and_says_whose_they_are(both: Callable[..., Both]) -> None:
    b = both()
    listed = b.phone.ask("calendars_elsewhere")
    laptop = kv_get(b.phone.conn, DEVICES, {})[str(b.laptop.step.device)]
    assert [(c["name"], c["device"]) for c in listed] == [("Classes", laptop)]  # Work isn't read
    targets = {(t["name"], t["device"]) for t in b.phone.ask("calendar_targets")}
    assert targets == {("Classes", laptop), ("Work", laptop)}
    assert b.laptop.ask("calendars_elsewhere") == []
    assert {t["device"] for t in b.laptop.ask("calendar_targets")} == {None}
    b.laptop.do("calendar_set", id=CLASSES, on=False)
    b.share()
    assert b.phone.ask("calendars_elsewhere") == []


# ---- what you change there ----


def test_a_change_on_the_phone_goes_to_google_and_isnt_read_back_as_news(both: Callable[..., Both]) -> None:
    b = both()
    b.phone.do("edit", id=b.id("CS 1110 Lecture"), title="CS 1110 (Olin 155)", start="2026-10-20T10:10",
               end="2026-10-20T11:25")  # fmt: skip
    assert b.writes() == 1
    assert b.there() == [("CS 1110 (Olin 155)", "2026-10-20T10:10")]
    b.reads()
    assert b.laptop.ask("inbox")["suggestions"] == []
    assert b.id("CS 1110 (Olin 155)") and b.id("CS 1110 (Olin 155)", b.laptop)
    b.as_one()


def test_the_phone_sends_nothing_itself(both: Callable[..., Both]) -> None:
    b = both()
    b.phone.do("edit", id=b.id("CS 1110 Lecture"), title="Lecture")
    assert write_events(b.phone.conn, b.phone.app.now_utc, google=b.google) == 0
    assert b.there() == [("CS 1110 Lecture", "2026-10-20T10:00")]


def test_one_deleted_on_the_phone_goes_from_google_and_stays_gone(both: Callable[..., Both]) -> None:
    b = both()
    b.phone.do("drop", id=b.id("CS 1110 Lecture"))
    assert b.writes() == 1 and b.there() == []
    b.reads()
    assert [i["status"] for i in b.laptop.app.table("items") if i["when_kind"] == "fixed"] == ["dropped"]
    b.as_one()


def test_one_made_on_the_phone_goes_where_new_events_go_once(both: Callable[..., Both]) -> None:
    b = both(new_events_to=WORK)
    b.phone.do("add", title="Chess club", when="fixed", start="2026-10-21T19:00", end="2026-10-21T21:00")
    assert shown(b.phone, "Chess club")["calendar"] == "Work"
    assert b.writes() == 1 and b.there(WORK) == [("Chess club", "2026-10-21T19:00")]
    b.reads()
    assert shown(b.phone, "Chess club")["calendar"] == "Work"
    b.phone.do("edit", id=b.id("Chess club"), title="Chess club final")
    assert b.writes() == 1 and b.there(WORK) == [("Chess club final", "2026-10-21T19:00")]
    b.as_one()


def test_where_new_events_go_is_one_choice_for_every_device(both: Callable[..., Both]) -> None:
    """The calendars each computer reads are its own; that choice is yours."""
    b = both()
    b.phone.do("settings_set", key="gcal", value={"new_events_to": WORK})
    b.share()
    gcal = b.laptop.ask("settings")["gcal"]
    assert gcal["new_events_to"] == WORK and gcal["read"] == ["Classes"]
    b.laptop.do("settings_set", key="gcal", value={"read": ["Classes", "Work"], "new_events_to": None})
    b.share()
    gcal = b.phone.ask("settings")["gcal"]
    assert gcal["new_events_to"] is None and gcal["read"] == []


def test_moved_to_another_calendar_from_the_phone(both: Callable[..., Both]) -> None:
    b = both(FakeGoogle({CLASSES: [lecture()], WORK: []}), read=("Classes", "Work"))
    assert {c["name"] for c in b.phone.ask("calendar_targets")} == {"Classes", "Work"}
    b.phone.do("event_calendar", id=b.id("CS 1110 Lecture"), calendar=WORK)
    assert shown(b.phone, "CS 1110 Lecture")["calendar"] == "Work", "at once, before Google has it"
    assert b.writes() == 1
    assert (b.there(CLASSES), b.there(WORK)) == ([], [("CS 1110 Lecture", "2026-10-20T10:00")])
    assert shown(b.phone, "CS 1110 Lecture")["calendar"] == "Work"
    b.phone.do("event_calendar", id=b.id("CS 1110 Lecture"), calendar="")
    assert b.writes() == 1 and b.there(WORK) == []
    b.reads()
    assert shown(b.phone, "CS 1110 Lecture")["calendar"] is None
    b.phone.do("event_calendar", id=b.id("CS 1110 Lecture"), calendar=CLASSES)
    assert b.writes() == 1 and b.there() == [("CS 1110 Lecture", "2026-10-20T10:00")]
    b.reads()
    b.as_one()


def test_what_stays_behind_is_said_on_the_phone(both: Callable[..., Both]) -> None:
    """24 Dec, the user's answer: its guests and its call were gone without a word."""
    guests = [{"email": f"{n}@example.com"} for n in "abc"]
    b = both(FakeGoogle({CLASSES: [lecture(attendees=guests)], WORK: []}))
    here, there = (d.app.do("item", id=b.id("CS 1110 Lecture")) for d in (b.phone, b.laptop))
    assert here["stays_behind"] == there["stays_behind"] and here["stays_behind"]
    assert sorted(here["whole_to"]) == sorted(there["whole_to"])


def test_a_repeat_of_googles_deleted_from_one_time_on(both: Callable[..., Both]) -> None:
    google = FakeGoogle({CLASSES: salsa("2026-10-20", "2026-10-27", "2026-11-03"), WORK: []},
                        rules={"s1": "RRULE:FREQ=WEEKLY"})  # fmt: skip
    b = both(google)
    later = sorted((i for i in b.phone.app.table("items") if i["title"] == "Salsa"), key=lambda i: i["start_utc"])
    assert len(later) == 3 and shown(b.phone, "Salsa")["calendar_repeat"] is True
    b.phone.do("series_delete", id=later[0]["series_id"], from_id=later[1]["id"], from_calendar=True)
    b.writes()
    assert b.there() == [("Salsa", "2026-10-20T19:00")]
    b.reads()
    assert [i["status"] for i in sorted(b.phone.app.table("items"), key=lambda i: i["start_utc"])][:1] == ["todo"]
    b.as_one()


def test_one_made_here_and_then_made_to_repeat_on_the_phone_repeats_in_friday(both: Callable[..., Both]) -> None:
    """8 Nov, a user: handed to Google to repeat, it showed one time until the next read."""
    b = both(new_events_to=WORK)
    b.laptop.do("add", title="Gym", when="fixed", start="2026-10-21T07:00", end="2026-10-21T08:00")
    b.writes()
    b.phone.do("repeat", id=b.id("Gym"), every="week")
    assert len([i for i in b.phone.app.table("items") if i["title"] == "Gym"]) > 1, "each of its times is there at once"
    b.writes()
    assert len(b.there(WORK)) > 1
    b.share()
    b.as_one()


# ---- taken back ----


def test_a_change_undone_before_it_went_never_goes(both: Callable[..., Both]) -> None:
    b = both()
    was = b.phone.do("edit", id=b.id("CS 1110 Lecture"), title="Oops")
    b.phone.do("undo", command_id=was["command_id"])
    assert b.writes() == 0 and b.there() == [("CS 1110 Lecture", "2026-10-20T10:00")]
    b.as_one()


@pytest.mark.parametrize("known", [True, False])
def test_a_change_undone_after_it_went_is_put_back_there(both: Callable[..., Both], known: bool) -> None:
    """Also when the phone hadn't heard yet that it went: then it takes the change back, and the laptop, which sent
    it, sends how it is now."""
    b = both()
    was = b.phone.do("edit", id=b.id("CS 1110 Lecture"), title="Oops")
    went(b, known)
    assert b.there() == [("Oops", "2026-10-20T10:00")]
    b.phone.do("undo", command_id=was["command_id"])
    assert b.writes() == 1 and b.there() == [("CS 1110 Lecture", "2026-10-20T10:00")]
    b.reads()
    b.as_one()


@pytest.mark.parametrize("change", [{"title": "Oops"}, {"location": "Room 9"},
                                    {"start": "2026-10-20T13:00", "end": "2026-10-20T14:15"}])  # fmt: skip
def test_the_same_change_on_both_and_taken_back_on_one(both: Callable[..., Both], change: dict[str, Any]) -> None:
    """The laptop had sent its own by then, and the phone's change, taken back before anyone heard of it, left nothing
    to send: Friday said one thing on both, and Google another (26 Dec)."""
    b = both()
    lecture_ = b.id("CS 1110 Lecture")
    was = dict(b.google.calendars_by_id[CLASSES][0])
    b.laptop.do("edit", id=lecture_, **change)
    write_events(b.laptop.conn, b.laptop.app.now_utc, google=b.google)
    made = b.phone.do("edit", id=lecture_, **change)
    b.phone.app.now_utc += 1
    b.phone.do("undo", command_id=made["command_id"])
    b.share()
    b.writes()
    (now,) = b.google.calendars_by_id[CLASSES]
    said = lambda e: (e["summary"], e["start"]["dateTime"][:16], e.get("location") or None)  # noqa: E731
    for d in (b.laptop, b.phone):
        shows = d.app.do("item", id=lecture_)["item"]
        assert (shows["title"], shows["start"], shows["location"]) == said(now) == said(was)
    b.reads()
    b.as_one()


def went(b: Both, known: bool) -> None:
    """The laptop sends what it has heard; the phone hears so, or doesn't."""
    b.share()
    write_events(b.laptop.conn, b.laptop.app.now_utc, google=b.google)
    if known:
        b.share()


@pytest.mark.parametrize("known", [True, False])
def test_one_deleted_and_brought_back_after_it_went(both: Callable[..., Both], known: bool) -> None:
    b = both()
    was = b.phone.do("drop", id=b.id("CS 1110 Lecture"))
    went(b, known)
    assert b.there() == []
    b.phone.do("undo", command_id=was["command_id"])
    b.writes()
    assert b.there() == [("CS 1110 Lecture", "2026-10-20T10:00")]
    b.reads()
    assert shown(b.phone, "CS 1110 Lecture")["calendar"] == "Classes"
    b.as_one()


@pytest.mark.parametrize("known", [True, False])
def test_one_made_and_undone_after_it_was_made_there(both: Callable[..., Both], known: bool) -> None:
    b = both(new_events_to=WORK)
    was = b.phone.do("add", title="Chess club", when="fixed", start="2026-10-21T19:00", end="2026-10-21T21:00")
    went(b, known)
    assert b.there(WORK) == [("Chess club", "2026-10-21T19:00")]
    b.phone.do("undo", command_id=was["command_id"])
    b.writes()
    assert b.there(WORK) == []
    b.reads()
    assert not any(i["title"] == "Chess club" and i["status"] == "todo" for d in (b.laptop, b.phone)
                   for i in d.app.table("items"))  # fmt: skip
    b.as_one()


@pytest.mark.parametrize("known", [True, False])
def test_a_move_undone_after_it_went(both: Callable[..., Both], known: bool) -> None:
    b = both(read=("Classes", "Work"))
    was = b.phone.do("event_calendar", id=b.id("CS 1110 Lecture"), calendar=WORK)
    went(b, known)
    assert b.there(WORK) and not b.there(CLASSES)
    b.phone.do("undo", command_id=was["command_id"])
    b.writes()
    assert (b.there(CLASSES), b.there(WORK)) == ([("CS 1110 Lecture", "2026-10-20T10:00")], [])
    b.reads()
    b.as_one()


@pytest.fixture
def during(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    """Something happens as Google makes the first change of a kind: after it's made, before the laptop hears."""

    def when(kind: str, happens: Callable[[], Any]) -> None:
        ordinary, waiting = Events.write, [happens]

        def write(self: Events, made: str, its: dict[str, Any]) -> dict[str, Any]:
            out = ordinary(self, made, its)
            if made == kind and waiting:
                waiting.pop()()
            return out

        monkeypatch.setattr(Events, "write", write)

    return when


@pytest.mark.parametrize("known", [True, False])
@pytest.mark.parametrize("what", ["undone", "deleted", "kept only in Friday", "sent to another", "made longer"])
def test_a_new_event_changed_on_the_phone_as_google_makes_it(
    both: Callable[..., Both], during: Callable[..., None], what: str, known: bool
) -> None:
    """The laptop sent it, so what follows is the laptop's to send too, also before it's said where the event is (25
    Dec: "only Friday", asked of the phone just then, was the phone's own to do, and the event stayed in Google)."""
    b = both(new_events_to=WORK, read=("Classes", "Work"))
    was = b.phone.do("add", title="Chess club", when="fixed", start="2026-10-21T19:00", end="2026-10-21T21:00")
    of = b.id("Chess club")

    def press() -> None:
        if known:
            b.share()
        if what == "undone":
            b.phone.do("undo", command_id=was["command_id"])
        elif what == "deleted":
            b.phone.do("drop", id=of)
        elif what == "made longer":
            b.phone.do("edit", id=of, end="2026-10-21T22:00")
        else:
            b.phone.do("event_calendar", id=of, calendar=CLASSES if what == "sent to another" else "")
        if known:
            b.share()

    during("insert", press)
    b.share()
    write_events(b.laptop.conn, b.laptop.app.now_utc, google=b.google)
    for _ in range(3):
        b.writes()
        b.reads()
    ends = [e["end"]["dateTime"][:16] for e in b.google.calendars_by_id[WORK]]
    assert ends == (["2026-10-21T22:00"] if what == "made longer" else [])
    chess = ("Chess club", "2026-10-21T19:00")
    assert (chess in b.there(CLASSES)) == (what == "sent to another")
    assert (chess in b.there(WORK)) == (what == "made longer")
    here = [i for i in b.phone.app.table("items") if i["title"] == "Chess club" and i["status"] == "todo"]
    assert len(here) == (what not in ("undone", "deleted"))
    b.as_one()


@pytest.mark.parametrize("command", ["project_archive", "project_delete"])
def test_what_you_leave_on_the_calendar_stays_there(both: Callable[..., Both], command: str) -> None:
    """A project gone takes its meetings to come off your calendar; the one that's over happened, and stays. The laptop
    hears that both are gone from Friday: it deletes only what it's told to."""
    b = both(new_events_to=WORK, read=("Classes", "Work"))
    b.phone.do("add", title="Thesis", preset="Project", duration_min=600)
    project = b.id("Thesis")
    for title, day in (("Kickoff", "19"), ("Group meeting", "22")):
        b.phone.do("add", title=title, when="fixed", start=f"2026-10-{day}T10:00", end=f"2026-10-{day}T11:00",
                   parent_id=project)  # fmt: skip
    b.writes()
    b.reads()
    assert len(b.there(WORK)) == 2
    for d in (b.laptop, b.phone):
        d.app.now_utc += 24 * 60
    b.phone.do(command, id=project)
    b.writes()
    assert b.there(WORK) == [("Kickoff", "2026-10-19T10:00")]


def test_put_on_a_calendar_by_the_laptop_as_the_phone_deletes_it(both: Callable[..., Both]) -> None:
    """The phone knows of no calendar it's on: its delete is for whichever device has it."""
    b = both(read=("Classes", "Work"))
    b.phone.do("add", title="Chess club", when="fixed", start="2026-10-21T19:00", end="2026-10-21T21:00")
    b.share()
    b.laptop.do("event_calendar", id=b.id("Chess club"), calendar=WORK)
    write_events(b.laptop.conn, b.laptop.app.now_utc, google=b.google)
    dropped = b.phone.do("drop", id=b.id("Chess club"))
    assert b.there(WORK) == [("Chess club", "2026-10-21T19:00")]
    b.writes()
    assert b.there(WORK) == []
    b.phone.do("undo", command_id=dropped["command_id"])
    b.writes()
    assert b.there(WORK) == [("Chess club", "2026-10-21T19:00")]
    b.reads()
    b.as_one()


@pytest.fixture(params=["laptop", "phone"])
def ahead(both: Callable[..., Both], request: pytest.FixtureRequest) -> Both:
    """The clock of one of them two hours ahead of the other's, an event of each made and sent since."""
    b = both(new_events_to=WORK, read=("Classes", "Work"))
    getattr(b, request.param).app.now_utc += 120
    for d, title in ((b.laptop, "Laptop's"), (b.phone, "Phone's")):
        d.do("add", title=title, when="fixed", start="2026-10-21T19:00", end="2026-10-21T20:00")
    b.writes()
    assert len(b.there(WORK)) == 2
    return b


@pytest.mark.parametrize("on", ["laptop", "phone"])
def test_a_change_the_event_was_made_with_undone_whatever_the_clocks_say(ahead: Both, on: str) -> None:
    b, d = ahead, getattr(ahead, on)
    d.do("add", title="Chess", when="fixed", start="2026-10-22T19:00", end="2026-10-22T20:00")
    edited = d.do("edit", id=b.id("Chess", d), location="Room 14")["command_id"]
    b.writes()
    assert [e.get("location") for e in b.google.calendars_by_id[WORK] if e["summary"] == "Chess"] == ["Room 14"]
    d.do("undo", command_id=edited)
    b.writes()
    b.writes()
    assert [e.get("location") or "" for e in b.google.calendars_by_id[WORK] if e["summary"] == "Chess"] == [""]
    b.reads()
    b.as_one()


@pytest.mark.parametrize("on", ["laptop", "phone"])
@pytest.mark.parametrize("title", ["Laptop's", "Phone's"])
def test_an_event_of_fridays_is_known_as_one_whatever_the_clocks_say(ahead: Both, on: str, title: str) -> None:
    """Made to repeat, it's Friday's repeat, not Google's: a calendar's own repeats there."""
    b, d = ahead, getattr(ahead, on)
    d.do("repeat", id=b.id(title), every="wed")
    b.writes()
    assert {w["op"] for x in (b.laptop, b.phone) for w in x.app.table("event_writes")} == {"save"}
    assert [t for t, _ in b.there(WORK)].count(title) > 2


@pytest.mark.parametrize("change", [{"location": "Room 14"}, {"calendar": CLASSES}], ids=["edited", "moved"])
@pytest.mark.parametrize("sent", [True, False])
def test_an_event_undone_on_one_as_the_other_changed_it(
    both: Callable[..., Both], change: dict[str, str], sent: bool
) -> None:
    """It goes from the calendar, and both know of the same changes to it."""
    b = both(read=("Classes", "Work"))
    b.phone.do("add", title="Chess club", when="fixed", start="2026-10-21T19:00", end="2026-10-21T21:00", calendar=WORK)
    added = max(r["id"] for r in b.phone.app.table("command_log"))
    b.share()
    write_events(b.laptop.conn, b.laptop.app.now_utc, google=b.google)
    b.laptop.do("event_calendar" if "calendar" in change else "edit", id=b.id("Chess club", b.laptop), **change)
    if sent:
        write_events(b.laptop.conn, b.laptop.app.now_utc, google=b.google)
    b.phone.do("undo", command_id=added)
    b.writes()
    b.reads()
    assert b.there(WORK) == [] and b.there(CLASSES) == [("CS 1110 Lecture", "2026-10-20T10:00")]
    b.as_one()


def test_kept_only_in_friday_on_one_as_the_other_brought_it_back(both: Callable[..., Both]) -> None:
    """The phone's word is heard after the laptop's, though it was given before: the event left its calendar last, and
    that's where both say it is."""
    b = both(read=("Classes", "Work"))
    b.phone.do("add", title="Chess club", when="fixed", start="2026-10-21T19:00", end="2026-10-21T21:00", calendar=WORK)
    b.writes()
    of = b.id("Chess club")
    b.laptop.do("drop", id=of)
    b.writes()
    b.phone.do("reopen", id=of)
    b.phone.do("event_calendar", id=of, calendar="")
    b.laptop.app.now_utc += 1
    b.laptop.do("reopen", id=of)
    write_events(b.laptop.conn, b.laptop.app.now_utc, google=b.google)
    b.writes()
    b.reads()
    b.as_one()
    on = [("Work", "Chess club")] if b.there(WORK) else [(None, "Chess club")]
    for d in (b.laptop, b.phone):
        assert [(i["calendar"], i["title"]) for i in shown_events(d) if i["title"] == "Chess club"] == on


def test_a_delete_nobody_had_to_send_isnt_sent_later(both: Callable[..., Both]) -> None:
    """Deleted only in Friday and brought back, then put on a calendar: it stays there."""
    b = both(read=("Classes", "Work"))
    b.phone.do("add", title="Chess club", when="fixed", start="2026-10-21T19:00", end="2026-10-21T21:00", calendar="")
    of = b.id("Chess club")
    b.phone.do("drop", id=of)
    b.share()
    b.laptop.do("reopen", id=of)
    b.share()
    b.phone.do("event_calendar", id=of, calendar=WORK)
    b.writes()
    b.reads()
    for d in (b.laptop, b.phone):
        assert b.there(WORK) == [("Chess club", "2026-10-21T19:00")]
        assert not [p for p in d.ask("status")["problems"] if "calendar" in str(p).lower()]
    b.as_one()


# ---- going back to a backup ----
# "Your calendars aren't touched", it says, wherever you go back (tests/commands/test_restore_calendars.py): what they
# have comes in with the laptop's next reading.


class Back(Both):
    def saved(self, on: str) -> str:
        page = getattr(self, on).page
        kept = Path(page.chosen())
        kept.write_bytes(Path(page.to_save()).read_bytes())
        return kept.name

    def go_back(self, on: str, file: str) -> str:
        """Goes back, and says what comes back to today."""
        device = getattr(self, on)
        device.app.now_utc += 5
        return device.do("backup_restore", file=file)["result"]["come_back"]

    def rounds(self) -> None:
        for _ in range(3):
            self.writes()
            self.reads()

    def on_google(self) -> dict[str, list[tuple[str, str]]]:
        return {c: sorted(self.there(c)) for c in (CLASSES, WORK)}

    def in_friday(self) -> list[tuple[str, str]]:
        assert seen(self.phone) == seen(self.laptop)
        return sorted((i["title"], i["start"]) for i in shown_events(self.phone))


def shown_events(device: Device) -> list[dict[str, Any]]:
    return [device.app.do("item", id=r["id"])["item"] for r in device.app.table("items")
            if r["when_kind"] == "fixed" and r["status"] == "todo"]  # fmt: skip


@pytest.fixture
def back(two: list[Device]) -> Back:  # noqa: F811
    google = FakeGoogle({CLASSES: [lecture()], WORK: []})
    return Back(two, google, read=("Classes", "Work"), new_events_to=WORK)


CLUB = {"title": "Chess club", "when": "fixed", "start": "2026-10-21T19:00", "end": "2026-10-21T21:00"}


def since(b: Back, what: str) -> None:
    """What was done after the backup, on the phone, and sent."""
    if what == "added":
        b.phone.do("add", title="Dinner", when="fixed", start="2026-10-22T18:00", end="2026-10-22T19:00")
    elif what == "changed":
        b.phone.do("edit", id=b.id("Chess club"), title="Chess night", start="2026-10-21T20:00", end="2026-10-21T21:00")
        b.phone.do("edit", id=b.id("CS 1110 Lecture"), location="Room 14")
    elif what == "moved":
        b.phone.do("event_calendar", id=b.id("Chess club"), calendar=CLASSES)
        b.phone.do("event_calendar", id=b.id("CS 1110 Lecture"), calendar=WORK)
    elif what == "deleted":
        b.phone.do("drop", id=b.id("Chess club"))
        b.phone.do("drop", id=b.id("CS 1110 Lecture"))
    elif what == "off":
        b.phone.do("event_calendar", id=b.id("Chess club"), calendar="")
    b.rounds()


@pytest.mark.parametrize("on", ["phone", "laptop"])
@pytest.mark.parametrize("what", ["added", "changed", "moved", "deleted", "off", "nothing"])
def test_going_back_leaves_your_calendars_alone(back: Back, what: str, on: str) -> None:
    b = back
    b.phone.do("add", **CLUB)
    b.rounds()
    kept = b.saved(on)
    since(b, what)
    on_google, in_friday, writes = b.on_google(), b.in_friday(), len(b.google.writes)
    come_back = b.go_back(on, kept)
    b.rounds()
    assert b.on_google() == on_google and len(b.google.writes) == writes
    # Kept only in Friday since: the laptop, back when Google had it, reads that Google has it no more
    assert b.in_friday() == [e for e in in_friday if (what, on, e[0]) != ("off", "laptop", "Chess club")]
    b.as_one()
    b.go_back(on, come_back)
    b.rounds()
    assert b.on_google() == on_google and len(b.google.writes) == writes
    assert b.in_friday() == in_friday
    b.as_one()


@pytest.mark.parametrize("on", ["phone", "laptop"])
def test_a_change_never_sent_goes_with_what_you_did(back: Back, on: str) -> None:
    b = back
    b.phone.do("add", **CLUB)
    b.rounds()
    kept = b.saved(on)
    on_google = b.on_google()
    b.phone.do("edit", id=b.id("Chess club"), title="Chess night")
    b.phone.do("add", title="Dinner", when="fixed", start="2026-10-22T18:00", end="2026-10-22T19:00")
    b.phone.do("drop", id=b.id("CS 1110 Lecture"))
    b.share()
    b.go_back(on, kept)
    b.rounds()
    assert b.on_google() == on_google
    b.as_one()


@pytest.mark.parametrize("on", ["phone", "laptop"])
def test_a_change_after_going_back_is_sent(back: Back, on: str) -> None:
    b = back
    b.google.calendars_by_id[CLASSES].append(event("a2", "Lab", "2026-10-22T13:00", "2026-10-22T14:00"))
    b.reads()
    b.phone.do("add", **CLUB)
    b.rounds()
    kept = b.saved(on)
    since(b, "changed")
    b.go_back(on, kept)
    getattr(b, on).do(
        "edit", id=b.id("CS 1110 Lecture", getattr(b, on)), title="Lecture"
    )  # before the other heard you went back
    getattr(b, on).do("drop", id=b.id("Lab", getattr(b, on)))
    b.writes()
    b.phone.do("edit", id=b.id("Lecture"), start="2026-10-20T12:00", end="2026-10-20T13:15")
    b.rounds()
    assert b.on_google() == {CLASSES: [("Lecture", "2026-10-20T12:00")], WORK: [("Chess night", "2026-10-21T20:00")]}
    assert b.in_friday() == [("Chess night", "2026-10-21T20:00"), ("Lecture", "2026-10-20T12:00")]
    b.as_one()


def test_going_back_on_the_phone_keeps_what_the_laptop_says_of_its_calendars(
    both: Callable[..., Both],
) -> None:
    """Where an event is now is a fact of the laptop's: the phone's backup is of when it was on another calendar."""
    b = both(read=("Classes", "Work"))
    b.phone.do("add", title="Chess club", when="fixed", start="2026-10-21T19:00", end="2026-10-21T21:00", calendar=WORK)
    b.writes()
    chess, lecture_ = b.id("Chess club"), b.id("CS 1110 Lecture")
    kept = Path(b.phone.page.chosen())
    kept.write_bytes(Path(b.phone.page.to_save()).read_bytes())
    b.phone.do("event_calendar", id=lecture_, calendar=WORK)
    b.phone.do("edit", id=chess, title="Chess night")
    b.writes()
    b.laptop.do("calendar_set", id=CLASSES, editable=False)
    b.reads()
    b.phone.app.now_utc += 5
    b.phone.do("backup_restore", file=kept.name)
    of = "SELECT item_id, calendar, event_id FROM event_places ORDER BY item_id"
    here, there = ([tuple(r) for r in d.conn.execute(of)] for d in (b.phone, b.laptop))
    assert here == there and len(here) == 2
    assert kv_get(b.phone.conn, "calendars_of") == kv_get(b.laptop.conn, "calendars_of")
    b.writes()
    b.reads()
    b.as_one()
    assert seen(b.phone) == seen(b.laptop)
    assert b.id("Chess night") == chess and b.id("CS 1110 Lecture") == lecture_
    assert sorted(b.there(WORK)) == [("CS 1110 Lecture", "2026-10-20T10:00"), ("Chess night", "2026-10-21T19:00")]


# ---- deleted, and back, before the other has heard ----


@pytest.mark.parametrize("title", ["CS 1110 Lecture", "Chess club"])  # one read from its calendar, one put there
@pytest.mark.parametrize("gone", [False, True])  # whether the laptop's delete went before it heard
def test_deleted_on_both_and_taken_back_on_the_phone(both: Callable[..., Both], title: str, gone: bool) -> None:
    b = both()
    b.laptop.do("add", title="Chess club", when="fixed", start="2026-10-21T19:00", end="2026-10-21T21:00",
                calendar=CLASSES)  # fmt: skip
    b.writes()
    b.laptop.do("drop", id=b.id(title))
    if gone:
        write_events(b.laptop.conn, b.laptop.app.now_utc, google=b.google)
    log = b.phone.do("drop", id=b.id(title))["command_id"]
    b.phone.do("undo", command_id=log)
    b.writes()
    b.writes()
    assert sorted(t for t, _ in b.there()) == ["CS 1110 Lecture", "Chess club"]
    b.reads()
    b.as_one()


def test_opened_again_though_the_phone_had_changed_it_before_it_heard_it_was_deleted(both: Callable[..., Both]) -> None:
    """The phone's changes came after the delete by their numbers, and put it nowhere."""
    b = both()
    for room in ("Room 1", "Room 2"):
        b.phone.do("edit", id=b.id("CS 1110 Lecture"), location=room)
    b.laptop.do("drop", id=b.id("CS 1110 Lecture"))
    write_events(b.laptop.conn, b.laptop.app.now_utc, google=b.google)
    b.writes()
    assert b.there() == []
    b.laptop.do("reopen", id=b.id("CS 1110 Lecture"))
    b.writes()
    b.writes()
    assert b.there() == [("CS 1110 Lecture", "2026-10-20T10:00")]
    b.phone.do("edit", id=b.id("CS 1110 Lecture"), title="Lecture")  # and it's that one a change goes to
    b.writes()
    assert b.there() == [("Lecture", "2026-10-20T10:00")]
    b.as_one()


def test_opened_again_and_deleted_after_all_on_the_phone(both: Callable[..., Both]) -> None:
    b = both()
    b.phone.do("drop", id=b.id("CS 1110 Lecture"))
    b.writes()
    log = b.phone.do("reopen", id=b.id("CS 1110 Lecture"))["command_id"]
    b.writes()
    assert b.there() == [("CS 1110 Lecture", "2026-10-20T10:00")]
    b.phone.do("undo", command_id=log)
    b.writes()
    b.writes()
    assert b.there() == []
    b.reads()
    b.as_one()


# ---- a kind it reads into ----


def test_a_kind_removed_on_the_phone_is_read_into_no_more(both: Callable[..., Both]) -> None:
    b = both()
    b.phone.do("kind_add", name="Checkup", like="Class")
    b.share()
    b.laptop.do("calendar_set", id=CLASSES, kind="Checkup")
    b.google.calendars_by_id[CLASSES].append(event("a3", "Teeth", "2026-10-21T10:00", "2026-10-21T11:00"))
    b.reads()
    assert shown(b.phone, "Teeth")["preset"] == "Checkup"
    b.phone.do("kind_remove", name="Checkup", move_to="Class")
    b.share()
    assert [c["kind"] for c in b.laptop.app.do("google_calendars") if c["id"] == CLASSES] == ["auto"]
    b.google.calendars_by_id[CLASSES].append(event("a2", "CS 1110 Discussion", "2026-10-22T10:00", "2026-10-22T11:00"))
    b.reads()
    for d in (b.laptop, b.phone):
        assert {i["preset"] for i in d.app.table("items")} <= set(d.app.do("settings")["presets"])
    b.as_one()


# ---- the Mac's ----


HOME = mac_calendar("home", "Home", writable=True)


def posts(d: Device, events: list[dict[str, Any]], later: int = 0) -> None:
    d.app.do("mac_sync", calendars=[HOME], events=events, since=SINCE, until=UNTIL)
    sync(d.conn, d.app.now_utc + later)


def test_a_change_on_the_phone_is_handed_to_the_mac_app(two: list[Device]) -> None:  # noqa: F811
    laptop, phone = two
    dentist = mac_event("l1", "home", "Dentist", "2026-10-20T10:00", "2026-10-20T11:00")
    posts(laptop, [dentist])
    settled(two)
    assert shown(phone, "Dentist")["calendar"] == "Home"
    of = shown(phone, "Dentist")["id"]
    phone.do("edit", id=of, title="Dentist (Ithaca)")
    assert phone.app.do("mac_writes") == []
    settled(two)
    (job,) = laptop.app.do("mac_writes")
    assert (job["op"], job["title"], job["event"][:2]) == ("save", "Dentist (Ithaca)", "l1")
    after = dentist | {"title": "Dentist (Ithaca)"}
    laptop.app.do("mac_written", id=job["id"], ok=True, event=after)
    settled(two)
    posts(laptop, [after], later=60)
    settled(two)
    assert laptop.app.do("mac_writes") == [] and week(laptop) == week(phone)


# ---- three devices, two of them computers ----


def test_only_the_computer_that_has_the_calendar_sends(around: Around, tmp_path: Path) -> None:  # noqa: F811
    first, second, phone = around.device(), around.device(), around.device()
    join(first, second, phone, bring=False)
    settled([first, second, phone])
    home, office = (FakeGoogle({f"{n}@group": [event(f"{n}1", f"{n} event", "2026-10-20T10:00", "2026-10-20T11:00")]})
                    for n in ("Home", "Office"))  # fmt: skip
    for d, google, name in ((first, home, "Home"), (second, office, "Office")):
        d.do("settings_set", key="gcal", value={"read": [name], "trusted": [name]})
        sync(d.conn, d.app.now_utc, google=google)
    settled([first, second, phone])
    assert {c["name"] for c in phone.ask("calendar_targets")} == {"Home", "Office"}
    ids = {i["title"]: i["id"] for i in phone.app.table("items")}
    phone.do("edit", id=ids["Home event"], title="Home changed")
    first.do("edit", id=ids["Office event"], title="Office changed")
    settled([first, second, phone])
    assert write_events(second.conn, second.app.now_utc, google=office) == 1
    assert write_events(first.conn, first.app.now_utc, google=home) == 1
    assert [e["summary"] for g in (home, office) for c in g.calendars_by_id.values() for e in c] == \
        ["Home changed", "Office changed"]  # fmt: skip
    # from one computer's calendar to the other's: gone from there, made here
    phone.do("event_calendar", id=ids["Home event"], calendar="Office@group")
    settled([first, second, phone])
    write_events(first.conn, first.app.now_utc, google=home)
    settled([first, second, phone])
    write_events(second.conn, second.app.now_utc, google=office)
    settled([first, second, phone])
    assert [e["summary"] for e in home.calendars_by_id["Home@group"]] == []
    assert sorted(e["summary"] for e in office.calendars_by_id["Office@group"]) == ["Home changed", "Office changed"]
    assert shown(phone, "Home changed")["calendar"] == "Office"


def test_what_waited_when_it_joined_is_still_its_own_to_send(around: Around) -> None:  # noqa: F811
    laptop, phone = around.device(), around.device()
    google = FakeGoogle({CLASSES: [lecture()]})
    laptop.do("settings_set", key="gcal", value={"read": ["Classes"], "trusted": ["Classes"]})
    sync(laptop.conn, laptop.app.now_utc, google=google)
    laptop.conn.execute("DELETE FROM among")  # on its own till now
    of = laptop.app.table("items")[0]["id"]
    laptop.app.do("edit", id=of, title="Lecture")
    assert [w["device"] for w in laptop.app.table("event_writes")] == [None]
    join(laptop, phone)
    settled([laptop, phone])
    assert [w["device"] for w in phone.app.table("event_writes")] == [laptop.step.device]
    assert write_events(phone.conn, phone.app.now_utc, google=google) == 0
    assert write_events(laptop.conn, laptop.app.now_utc, google=google) == 1


# ---- whatever you press, and whenever it's heard ----


def read_now(device: Device, google: FakeGoogle) -> None:
    """Its calendars, read whether or not the half hour is up."""
    kv_set(device.conn, "sync_now", "now")
    sync(device.conn, device.app.now_utc, google=google)


class Pressed:
    """Random presses on both devices, letters that go when they go, and a laptop that sends when it's awake; and what
    you change in Google itself, when you do `there_too`."""

    def __init__(self, b: Both, seed: int, there_too: bool = False) -> None:
        self.b, self.rng, self.made, self.log = b, random.Random(seed), 0, list[str]()
        self.there_too = there_too
        self.commands: dict[int, list[int]] = {id(b.laptop): [], id(b.phone): []}
        self.known, self.let_go = set[str](), set[str]()  # your events, and those you ever deleted or took back

    def press(self) -> None:
        d = self.rng.choice([self.b.laptop, self.b.phone, self.b.phone])
        before = open_events(d)
        self.pressed(d)
        now = open_events(d)
        self.known |= now.keys()
        self.let_go |= (before - now).keys()  # one of two of a name too, there till both devices know they're one

    def pressed(self, d: Device) -> None:
        what = self.rng.choice(["add", "add", "edit", "edit", "edit", "drop", "move", "undo", "undo", "reopen"])
        open_ones = [i for i in d.app.table("items") if i["when_kind"] == "fixed" and i["status"] == "todo"]
        cancelled = leavers(d.conn, 1)  # gone from the calendar itself: opened again, it's Friday's alone
        gone = [i for i in d.app.table("items")
                if i["when_kind"] == "fixed" and i["status"] == "dropped" and i["id"] not in cancelled]  # fmt: skip
        event = self.rng.choice(open_ones) if open_ones else None
        day, hour = self.rng.randint(20, 30), self.rng.randint(8, 20)
        times = {"start": f"2026-10-{day}T{hour:02}:00", "end": f"2026-10-{day}T{hour + 1:02}:00"}
        asked: dict[str, Any] = {}
        if what == "add":
            self.made += 1
            where = self.rng.choice([{}, {}, {"calendar": WORK}, {"calendar": CLASSES}, {"calendar": ""}])
            asked = {"title": f"Event {self.made}", "when": "fixed", **times, **where}
        elif what == "undo" and self.commands[id(d)]:
            asked = {"command_id": self.commands[id(d)].pop()}
        elif what == "reopen" and gone:
            asked = {"id": self.rng.choice(gone)["id"]}
        elif event is not None and what in ("edit", "drop", "move"):
            new = self.rng.choice([times, {"location": f"Room {hour}"}, {"title": f"{event['title']}!"}])
            where = {"calendar": self.rng.choice([WORK, CLASSES, ""])}
            asked = {"id": event["id"], **{"edit": new, "drop": {}, "move": where}[what]}
        if not asked:
            return
        name = "event_calendar" if what == "move" else what
        self.log.append(f"{'laptop' if d is self.b.laptop else 'phone'} {name} {asked}")
        try:
            d.app.do(name, **asked)
        except FieldError as refused:
            self.log[-1] += f" -> {refused}"
            return
        d.link.noted(d.conn)
        if (done := d.app.results[-1].command_id) is not None:
            self.commands[id(d)].append(done)

    def in_google(self) -> None:
        """You rename, move or delete one of its events there, or put a new one there."""
        cid, to = self.rng.sample([WORK, CLASSES], 2)
        events = self.b.google.calendars_by_id[cid]
        what = self.rng.choice(["add", "rename", "time", "place", "move", "delete"])
        day, hour = self.rng.randint(20, 30), self.rng.randint(8, 20)
        start, end = (f"2026-10-{day}T{h:02}:00" for h in (hour, hour + 1))
        if what == "add":
            self.made += 1
            events.append(event(f"g{self.made}", f"Google {self.made}", start, end))
        elif events:
            one = self.rng.choice(events)
            what += f" {one['summary']}"
            if what.startswith("rename"):
                one["summary"] += "?"
            elif what.startswith("time"):
                one |= {k: v for k, v in event("", "", start, end).items() if k in ("start", "end")}
            elif what.startswith("place"):
                one["location"] = f"Hall {hour}"
            else:
                events.remove(one)
                if what.startswith("delete"):
                    self.let_go.add(named(one["summary"]))
                if what.startswith("move"):
                    self.b.google.calendars_by_id[to].append(one)
        self.log.append(f"google {cid} {what}")

    def meanwhile(self) -> None:
        if self.there_too and self.rng.random() < 0.15:
            self.in_google()
        d = self.rng.choice([self.b.laptop, self.b.phone])
        what = self.rng.choice(["says", "says", "hears", "hears", "sends", "sends", "reads", "time"])
        self.log.append(f"  {'laptop' if d is self.b.laptop or what in ('sends', 'reads') else 'phone'} {what}")
        if what == "says":
            d.post.send()
        elif what == "hears":
            d.post.hear(0)
        elif what == "sends":
            write_events(self.b.laptop.conn, self.b.laptop.app.now_utc, google=self.b.google)
        elif what == "reads":
            read_now(self.b.laptop, self.b.google)
        else:
            self.later()

    def later(self) -> None:
        """A few minutes on, for both: what their clocks say apart is tested on its own."""
        minutes = self.rng.randint(1, 4)
        for d in (self.b.laptop, self.b.phone):
            d.app.now_utc += minutes


def named(title: str) -> str:
    """An event's first name: the presses only add to it."""
    return title.rstrip("!?")


def open_events(device: Device) -> Counter[str]:
    items = device.app.table("items")
    return Counter(named(i["title"]) for i in items if i["when_kind"] == "fixed" and i["status"] == "todo")


def all_kept(pressed: Pressed, devices: Iterable[Device]) -> None:
    """Whatever you never deleted, here or in Google, is in your week still, on a calendar or in Friday alone (26 Dec:
    an event taken off its calendar on one computer was gone from both)."""
    for d in devices:
        assert pressed.known - pressed.let_go <= open_events(d).keys(), "\n".join(pressed.log)


def turned_down(devices: tuple[Device, ...]) -> set[str]:
    """What a calendar has that's the same as something you deleted, on every device: nobody takes that in again."""
    said = (
        "SELECT r.external_id FROM raw_inputs r JOIN suggestions s ON s.raw_input_id = r.id GROUP BY r.external_id "
        "HAVING max(s.status IN ('rejected', 'superseded')) "
        "AND NOT max(s.status = 'accepted' AND r.status <> 'ignored')"
    )
    return set.intersection(*({r["external_id"] for r in rows(d.conn, said)} for d in devices))


def as_listed(events: list[dict[str, Any]]) -> list[tuple[str, str, str | None]]:
    return [(e["summary"], e["start"]["dateTime"][:16], e.get("location") or None) for e in events]


@pytest.mark.parametrize("seed", range(int(os.environ.get("FRIDAY_MANY_DEVICES", "12"))))
@pytest.mark.parametrize("there_too", [False, True], ids=["in Friday", "in Google too"])
def test_google_has_what_friday_has_whatever_you_press_and_whenever_its_heard(
    both: Callable[..., Both], seed: int, there_too: bool
) -> None:
    b = both(read=("Classes", "Work"), new_events_to=WORK)
    pressed = Pressed(b, seed, there_too)
    for _ in range(40):
        pressed.press()
        for _ in range(pressed.rng.randint(0, 3)):
            pressed.meanwhile()
    b.laptop.app.now_utc = b.phone.app.now_utc = max(b.laptop.app.now_utc, b.phone.app.now_utc) + 5
    for _ in range(4):
        b.writes()
        b.reads()
    no = turned_down((b.laptop,)) if there_too else set()  # deleted in Friday as you moved it there, say
    on = {name: sorted(as_listed([e for e in b.google.calendars_by_id[cid] if e["id"] not in no]), key=str)
          for name, cid in (("Classes", CLASSES), ("Work", WORK))}  # fmt: skip
    for d in (b.laptop, b.phone):
        here: dict[str, list[Any]] = {"Classes": [], "Work": []}
        for i in d.app.table("items"):
            if i["when_kind"] == "fixed" and i["status"] == "todo":
                item = d.app.do("item", id=i["id"])["item"]
                here.setdefault(item["calendar"] or "", []).append((item["title"], item["start"], item["location"]))
        here.pop("", None)
        assert {k: sorted(v, key=str) for k, v in here.items()} == on, "\n".join(pressed.log)
    all_kept(pressed, (b.laptop, b.phone))
    b.as_one()
