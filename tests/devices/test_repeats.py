"""A calendar's repeating events (your lectures, a club) wait in the Inbox as one message each, on the phone too (change
1; 26 Dec: the phone's Inbox had none of them, so on the phone alone your classes never came in). Brought in or left out
there, they are on the laptop, which reads the calendar, and the weeks to come follow what you said."""

from typing import Any

import pytest

from friday.commands.fetching import sync
from friday.sim.fakes import FakeGoogle, event
from tests.devices.devices import as_it_says, week
from tests.devices.test_calendars import CLASSES, WORK
from tests.devices.test_link import Around, Device, around, join, settled, share, two  # noqa: F401 (fixtures)

WEEKLY = {"lec": "FREQ=WEEKLY;BYDAY=TU", "club": "FREQ=WEEKLY;INTERVAL=2;BYDAY=WE"}


def times(of: str, title: str, *days: str, at: str = "10:00", to: str = "11:15") -> list[dict[str, Any]]:
    return [event(f"{of}_{day.replace('-', '')}", title, f"{day}T{at}", f"{day}T{to}", recurringEventId=of,
                  location="Olin 155") for day in days]  # fmt: skip


LECTURES = ("2026-10-20", "2026-10-27", "2026-11-03")
CLUB = ("2026-10-21", "2026-11-04")


class Reads:
    """A laptop that reads a calendar whose events wait in the Inbox, and a phone."""

    def __init__(self, devices: list[Device], computers: int = 1) -> None:
        self.devices = devices
        self.laptop, self.phone = devices[0], devices[-1]
        self.google = FakeGoogle({CLASSES: [*times("lec", "CS 1110 Lecture", *LECTURES),
                                            *times("club", "Chess club", *CLUB, at="19:00", to="21:00")], WORK: []},
                                 rules=dict(WEEKLY))  # fmt: skip
        self.computers, self.minutes = devices[:computers], 0
        for d in self.computers:
            d.do("settings_set", key="gcal", value={"read": ["Classes"], "trusted": []})
        self.read()

    def read(self) -> None:
        self.minutes += 60
        for d in self.computers:
            sync(d.conn, d.app.now_utc + self.minutes, google=self.google)
        self.share()

    def share(self) -> None:
        for _ in range(3):
            share(self.devices)

    def next_week(self) -> None:
        self.google.calendars_by_id[CLASSES] += times("lec", "CS 1110 Lecture", "2026-11-10")
        self.read()

    def waiting(self) -> list[list[dict[str, Any]]]:
        return [d.app.do("calendar_repeats") for d in self.devices]

    def titled(self, title: str) -> list[list[tuple[str, str]]]:
        """Each time of it still to do, on each device."""
        return [sorted((i["start_utc"][:10], i["status"]) for i in d.app.table("items")
                       if i["title"] == title and i["status"] == "todo") for d in self.devices]  # fmt: skip

    def as_one(self) -> None:
        settled(self.devices)
        assert all(week(d) == week(self.devices[0]) for d in self.devices)
        assert all(w == self.waiting()[0] for w in self.waiting())
        for d in self.devices:
            as_it_says(d)


@pytest.fixture
def reads(two: list[Device]) -> Reads:  # noqa: F811
    return Reads(two)


def batch(d: Device, title: str) -> str:
    (found,) = [r["batch"] for r in d.app.do("calendar_repeats") if r["title"] == title]
    return found


def test_they_wait_on_the_phone_as_on_the_laptop(reads: Reads) -> None:
    here, there = reads.waiting()
    assert here == there and [r["title"] for r in here] == ["CS 1110 Lecture", "Chess club"]
    assert [r["pattern"] for r in here] == ["Every Tuesday, 10am–11:15am", "Every other Wednesday, 7pm–9pm"]
    assert here[0]["calendar"] == "Classes" and here[0]["location"] == "Olin 155" and here[0]["count"] == 3


def test_their_times_arent_asked_about_one_by_one(reads: Reads) -> None:
    for d in reads.devices:
        inbox = d.app.do("inbox")
        assert inbox["suggestions"] == [] and inbox["repeats"] == 2
        assert d.app.do("status")["suggestions"] == 0 and d.app.do("notifications")["waiting"] == []


@pytest.mark.parametrize("on", [0, 1], ids=["laptop", "phone"])
def test_brought_in_with_a_tag_and_its_weeks_to_come_too(reads: Reads, on: int) -> None:
    d = reads.devices[on]
    reads.laptop.do("area_add", name="CS 1110")
    reads.share()
    d.do("repeats_import", repeats=[{"batch": batch(d, "CS 1110 Lecture"), "area": "CS 1110", "kind": "Class"}])
    assert len(reads.titled("CS 1110 Lecture")[on]) == 3, "at once"
    reads.share()
    assert reads.titled("CS 1110 Lecture") == [[(day, "todo") for day in LECTURES]] * 2
    assert [[r["title"] for r in w] for w in reads.waiting()] == [["Chess club"]] * 2
    for of in reads.devices:
        (series,) = of.app.do("series_list")
        assert (series["title"], series["source"], series["area"]) == ("CS 1110 Lecture", "Classes", "CS 1110")
        assert series["pattern"].startswith("Every Tuesday") and series["external"] is True
    reads.next_week()
    assert reads.titled("CS 1110 Lecture") == [[(day, "todo") for day in (*LECTURES, "2026-11-10")]] * 2
    kinds = {(i["preset"], i["area_id"] is not None) for d in reads.devices for i in d.app.table("items")}
    assert kinds == {("Class", True)}
    reads.as_one()


@pytest.mark.parametrize("on", [0, 1], ids=["laptop", "phone"])
def test_left_out_and_its_weeks_to_come_too(reads: Reads, on: int) -> None:
    d = reads.devices[on]
    d.do("repeats_leave_out", batch=batch(d, "CS 1110 Lecture"))
    reads.share()
    assert [[r["title"] for r in w] for w in reads.waiting()] == [["Chess club"]] * 2
    reads.next_week()
    assert [[r["title"] for r in w] for w in reads.waiting()] == [["Chess club"]] * 2
    assert reads.titled("CS 1110 Lecture") == [[], []]
    reads.as_one()


def test_undone_on_the_phone_they_wait_again(reads: Reads) -> None:
    phone = reads.phone
    phone.do("repeats_import", repeats=[{"batch": batch(phone, "Chess club")}])
    reads.share()
    (last,) = phone.conn.execute("SELECT max(id) FROM command_log WHERE command = 'repeats_import'").fetchone()
    phone.do("undo", command_id=last)
    reads.share()
    assert [[r["title"] for r in w] for w in reads.waiting()] == [["CS 1110 Lecture", "Chess club"]] * 2
    assert reads.titled("Chess club") == [[], []]
    reads.as_one()


def test_brought_in_on_both_before_either_hears_its_one_repeat(reads: Reads) -> None:
    for d in reads.devices:
        d.do("repeats_import", repeats=[{"batch": batch(d, "CS 1110 Lecture")}])
    settled(reads.devices)
    assert [len(d.app.do("series_list")) for d in reads.devices] == [1, 1]
    assert reads.titled("CS 1110 Lecture") == [[(day, "todo") for day in LECTURES]] * 2
    reads.next_week()
    assert reads.titled("CS 1110 Lecture") == [[(day, "todo") for day in (*LECTURES, "2026-11-10")]] * 2
    reads.as_one()


@pytest.mark.parametrize("last", ["repeats_import", "repeats_leave_out"])
def test_answered_differently_on_each_the_later_stands(reads: Reads, last: str) -> None:
    first = {"repeats_import": "repeats_leave_out", "repeats_leave_out": "repeats_import"}[last]
    for d, command in ((reads.phone, first), (reads.laptop, last)):
        of = batch(d, "CS 1110 Lecture")
        d.do(command, **({"repeats": [{"batch": of}]} if command == "repeats_import" else {"batch": of}))
        for each in reads.devices:
            each.fast += 60
    reads.share()
    stands = [(day, "todo") for day in LECTURES] if last == "repeats_import" else []
    assert reads.titled("CS 1110 Lecture") == [stands, stands]
    reads.as_one()


def test_a_calendar_you_hide_says_nothing_of_them(reads: Reads) -> None:
    reads.laptop.do("settings_set", key="calendar_look", value={"toolbar": ["Classes"]})
    settled(reads.devices)
    assert reads.waiting() == [[], []]


def test_two_computers_that_read_one_calendar_ask_once(around: Around) -> None:  # noqa: F811
    devices = [around.device() for _ in range(3)]
    join(*devices)
    reads = Reads(devices, computers=2)
    settled(devices)
    assert [[r["title"] for r in w] for w in reads.waiting()] == [["CS 1110 Lecture", "Chess club"]] * 3
    phone = reads.phone
    phone.do("repeats_import", repeats=[{"batch": batch(phone, "CS 1110 Lecture")}])
    settled(devices)
    reads.next_week()
    assert [[r["title"] for r in w] for w in reads.waiting()] == [["Chess club"]] * 3
    assert reads.titled("CS 1110 Lecture") == [[(day, "todo") for day in (*LECTURES, "2026-11-10")]] * 3
    assert [len(d.app.do("series_list")) for d in devices] == [1, 1, 1]
    reads.as_one()


def test_the_phones_open_page_hears_of_them(two: list[Device]) -> None:  # noqa: F811
    two[1].told.clear()
    Reads(two)
    assert ("items.changed", {}) in two[1].told
