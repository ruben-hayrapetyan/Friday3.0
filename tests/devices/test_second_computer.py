"""A second computer that has had a Friday of its own joins (25 Dec, change 1). Both numbered their to-dos 1, 2, 3, so
what the second brings is numbered anew, wherever Friday wrote a number down; and what both had is there once."""

import json
import os
from collections.abc import Callable
from random import Random
from types import SimpleNamespace
from typing import Any

import pytest

from friday.commands.eventwrites import write_events
from friday.commands.fetching import sync
from friday.commands.taken_back import told_too
from friday.core import among, numbers
from friday.core.db import rows
from friday.devices.changes import ONCE, Step
from friday.planner.elsewhere import places
from friday.planner.store import links_here
from friday.server.link import Link
from friday.sim.fakes import FakeGoogle, event
from tests.devices.devices import as_it_says, week
from tests.devices.test_calendars import CLASSES, WORK, Pressed, all_kept, as_listed, lecture, read_now, turned_down
from tests.devices.test_link import Around, Device, around, join, settled  # noqa: F401 (a fixture)


@pytest.fixture(autouse=True)
def numbered_the_same(monkeypatch: pytest.MonkeyPatch) -> None:
    """Which of two said something first goes by their numbers where the clock doesn't tell: any, but each run's."""
    monkeypatch.setattr(numbers, "secrets", SimpleNamespace(randbelow=Random(1).randrange))


def computer(around: Around) -> Device:  # noqa: F811
    """A Friday on its own, as every computer's is till it has others: it numbers 1, 2, 3."""
    device = around.device()
    device.conn.execute("DELETE FROM among WHERE name <> 'own'")
    device.step = Step(device.conn)  # it has no number yet
    return device


def as_one(devices: list[Device]) -> None:
    settled(devices)
    for d in devices:
        as_it_says(d)
        assert week(d) == week(devices[0])


def titles(device: Device) -> list[str]:
    return sorted(i["title"] for i in device.app.table("items") if i["status"] == "todo")


def of(device: Device, title: str) -> dict[str, Any]:
    (found,) = [i for i in device.app.table("items") if i["title"] == title]
    return found


@pytest.fixture
def pair(around: Around) -> tuple[Device, Device]:  # noqa: F811
    return computer(around), computer(around)


# ---- what it brings ----


@pytest.mark.parametrize("planned", [True, False])
def test_what_it_brings_is_beside_what_was_there(pair: tuple[Device, Device], planned: bool) -> None:
    first, second = pair
    first.do("add", text="essay due tue 17:00 ~2h")
    second.do("add", text="buy strings due wed 17:00 ~1h")
    assert of(first, "essay")["id"] == of(second, "buy strings")["id"]
    if planned:
        for d in pair:
            d.makes_its_plan()
    join(first, second)
    if not planned:
        second.makes_its_plan()
    as_one([first, second])
    assert titles(first) == titles(second) == ["buy strings", "essay"]
    assert of(first, "essay")["id"] < numbers.EACH < of(first, "buy strings")["id"]
    assert first.blocks() == second.blocks() == {"essay", "buy strings"}


def test_everything_said_of_what_it_brings_comes_with_it(pair: tuple[Device, Device]) -> None:
    """Its project, its tag, what waits for what, a lock, the time put in, a hold, a project that goes on."""
    first, second = pair
    for n in range(6):
        first.do("add", text=f"mine {n} ~30m")
    first.do("ongoing_add", title="Guitar", hours_per_week=2)
    do = lambda c, **p: second.do(c, **p)["result"]  # noqa: E731
    thesis = do("add", title="Thesis", preset="Project", duration_min=240, area="Lab")["item"]["id"]
    outline, draft = (do("add", title=t, duration_min=60, parent_id=thesis)["item"]["id"] for t in ("Outline", "Draft"))
    call = do("add", title="Call Sam", duration_min=30)["item"]["id"]
    do("depend", item_id=call, depends_on_id=draft)
    do("step_waits", id=draft, after=[])
    do("log", id=outline, start="2026-10-19T07:45", end="2026-10-19T08:30")
    do("pin", id=call, start="2026-10-23T15:00", kind="locked")
    show = do("add", title="Show", when="fixed", start="2026-10-20T21:00", end="2026-10-20T23:00")["item"]["id"]
    do("event_keep", id=show)
    do("ongoing_add", title="Spanish", hours_per_week=2.5)
    spanish = next(p["id"] for p in second.app.do("ongoing_projects") if p["title"] == "Spanish")
    do("ongoing_set", id=spanish, rhythm_days=2, priority=5)
    do("add", title="Milk", duration_min=15)
    do("done", id=of(second, "Milk")["id"])
    was = told(second)
    assert all(was.values())
    join(first, second)
    as_one([first, second])
    for d in pair:
        assert told(d) == was
        assert {i["title"] for i in d.app.table("items")} >= {f"mine {n}" for n in range(6)}
        assert sum(p["title"] == "Guitar" for p in d.app.do("ongoing_projects")) == 1


def told(device: Device) -> dict[str, Any]:
    """What the second computer's things are, by name."""
    ask, ids = device.app.do, {i["title"]: i["id"] for i in device.app.table("items") if i["series_id"] is None}
    names = {i["id"]: i["title"] for i in device.app.table("items")}
    draft, call = ask("item", id=ids["Draft"])["item"], ask("item", id=ids["Call Sam"])["item"]
    kept = lambda key: json.loads(next((r["value"] for r in device.app.table("kv") if r["key"] == key), "null"))  # noqa: E731
    return {
        "project": names[draft["parent_id"]],
        "tag": ask("item", id=ids["Thesis"])["item"]["area"],
        "waits": [names[d["depends_on_id"]] for d in device.app.table("dependencies") if d["item_id"] == call["id"]],
        "doesn't wait": [names[int(k)] for k in kept("step_waits")],
        "locked": [(names[p["item_id"]], p["start_utc"]) for p in device.app.table("pins")],
        "put in": [(names[p["item_id"]], p["minutes"]) for p in device.app.table("progress")],
        "kept": [names[i] for i in kept("events_kept")],
        "finished": [names[c["item_id"]] for c in device.app.table("completions")],
        "goes on": [(p["title"], p["rhythm_days"], p["priority"]) for p in ask("ongoing_projects")
                    if p["title"] == "Spanish"],
    }  # fmt: skip


# ---- what both had ----


SAME: dict[str, dict[str, Any]] = {
    "a to-do": {"text": "essay due tue 17:00 ~2h"},
    "one with no due date": {"text": "sort photos ~1h"},
    "an event": {"title": "Dentist", "when": "fixed", "start": "2026-10-21T10:00", "end": "2026-10-21T11:00"},
}


@pytest.mark.parametrize("what", SAME)
def test_the_same_thing_on_both_is_there_once(pair: tuple[Device, Device], what: str) -> None:
    first, second = pair
    for n in range(3):
        second.do("add", text=f"other {n} ~30m")
    for d in pair:
        d.do("add", **SAME[what])
    title = first.app.table("items")[0]["title"]
    second.do("log", id=of(second, title)["id"], start="2026-10-19T07:45", end="2026-10-19T08:30")
    join(first, second)
    as_one([first, second])
    for d in pair:
        assert [p["item_id"] for p in d.app.table("progress")] == [of(d, title)["id"]]  # the time put in there counts


# 26 Dec: the user's own Friday joined to a copy of it had 13 of its 19 dated to-dos twice, and all it ever deleted.
@pytest.mark.parametrize("later", [False, True])
def test_a_computer_set_up_from_the_others_backup_has_all_of_it_once(
    pair: tuple[Device, Device], google: FakeGoogle, later: bool
) -> None:
    """Deleted, finished with no date, in a project that's deleted: all it has is the first's."""
    first, second = pair
    reads(first, google)
    do = lambda c, **p: first.do(c, **p)["result"]  # noqa: E731
    projects = [do("add", title=t, preset="Project", due="2026-11-20T17:00")["item"]["id"] for t in ("Kept", "Gone")]
    steps = [do("add", title=t, parent_id=p)["item"]["id"] for p in projects for t in ("Outline", "Draft", "Draft")]
    do("add", text="milk ~15m")
    do("done", id=of(first, "milk")["id"])
    do("done", id=steps[0])
    for text in ("sort photos ~1h", "essay due tue 17:00 ~2h", "essay due tue 17:00 ~2h"):
        do("add", text=text)
    do("drop", id=of(first, "sort photos")["id"])
    do("add", text="Gym every tue 18:00-19:00")
    first.do("drop", id=projects[1])
    has = first.app.table("items")
    first.conn.backup(second.conn)
    second.conn.execute("DELETE FROM among")
    second.step = Step(second.conn)
    if later:  # it goes on by itself a while
        second.do("add", text="tea ~15m")
        second.do("done", id=next(i["id"] for i in has if i["title"] == "essay"))
        second.do("done", id=of(second, "tea")["id"])
    join(first, second)
    as_one([first, second])
    for d in pair:
        now = [i for i in d.app.table("items") if i["title"] != "Gym"]
        assert sorted(i["title"] for i in now) == sorted(
            [*(i["title"] for i in has if i["title"] != "Gym"), *(["tea"] if later else [])]
        )
        done = lambda of: sum(i["status"] == "done" for i in of)  # noqa: E731
        assert done(now) == done(has) + 2 * later
        gym = [i["occurrence_date"] for i in d.app.table("items") if i["title"] == "Gym"]
        assert len(gym) == len(set(gym))


@pytest.mark.parametrize("other", [{"text": "essay due thu 17:00 ~2h"}, {"text": "essay 2 due tue 17:00 ~2h"}])
def test_what_only_looks_alike_stays_two(pair: tuple[Device, Device], other: dict[str, Any]) -> None:
    first, second = pair
    first.do("add", **SAME["a to-do"])
    second.do("add", **other)
    join(first, second)
    as_one([first, second])
    assert len(titles(first)) == 2


# 26 Dec: a copy of the user's Friday couldn't join another: "rules: names must be unique".
@pytest.mark.parametrize("on", [(0,), (1,), (0, 1)], ids=["the first", "the second", "both"])
def test_a_project_both_had_has_one_rule_of_its_own(pair: tuple[Device, Device], on: tuple[int, ...]) -> None:
    first, second = pair
    first.do("add", text="other ~30m")
    for n, d in enumerate(pair):
        d.do("add", title="Thesis", preset="Project", duration_min=240, due="2026-11-20T17:00")
        if n in on:
            d.do("project_set", id=of(d, "Thesis")["id"], early_days=3 + n)
    join(first, second)
    as_one([first, second])
    thesis = of(first, "Thesis")["id"]
    for d in pair:
        assert d.app.do("project_options") == [{"id": thesis, "pacing": None, "early_days": 3.0 + on[0]}]
        assert [r["name"] for r in d.app.do("rules") if "project" in r["name"]] == [f"you:project:{thesis}:early"]


def test_two_of_one_name_on_each_are_two(pair: tuple[Device, Device]) -> None:
    first, second = pair
    for d in pair:
        for _ in range(2):
            d.do("add", **SAME["one with no due date"])
    join(first, second)
    as_one([first, second])
    assert len(titles(first)) == 2


def test_finished_on_one_its_finished(pair: tuple[Device, Device]) -> None:
    """The second had it done: it isn't yours to do again."""
    first, second = pair
    for d in pair:
        d.do("add", **SAME["a to-do"])
    second.do("done", id=of(second, "essay")["id"])
    join(first, second)
    as_one([first, second])
    assert of(first, "essay")["status"] == "done"


# ---- one calendar both read ----


@pytest.fixture
def google() -> FakeGoogle:
    return FakeGoogle({CLASSES: [lecture()], WORK: []})


def reads(device: Device, google: FakeGoogle, later: int = 0) -> None:
    device.do("settings_set", key="gcal", value={"read": ["Classes"], "trusted": ["Classes"]})
    sync(device.conn, device.app.now_utc + later, google=google)


def there(google: FakeGoogle) -> list[str]:
    return [e["summary"] for e in google.calendars_by_id[CLASSES]]


def sends(devices: tuple[Device, Device], google: FakeGoogle) -> int:
    sent = 0
    for d in devices:
        settled(list(devices))
        sent += write_events(d.conn, d.app.now_utc, google=google)
    settled(list(devices))
    return sent


@pytest.mark.parametrize("bring", [True, False])
@pytest.mark.parametrize("named", [None, "Lecture with Walker"])
@pytest.mark.parametrize("off", [True, False], ids=["changes switched off", "shared to look at"])
def test_an_event_both_read_is_one(
    pair: tuple[Device, Device], google: FakeGoogle, bring: bool, named: str | None, off: bool
) -> None:
    first, second = pair
    second.do("add", text="other ~30m")
    if not off:
        google.roles[CLASSES] = "reader"
    for d in pair:
        reads(d, google)
    if off:
        first.do("calendar_set", id=CLASSES, editable=False)
    if named:  # its calendar takes no changes from Friday
        first.do("edit", id=of(first, "CS 1110 Lecture")["id"], title=named)
        assert rows(first.conn, "SELECT * FROM event_writes") == []
    join(first, second, bring=bring)
    for later in (60, 120):
        for d in pair:
            sync(d.conn, d.app.now_utc + later, google=google)
        assert sends(pair, google) == 0
    as_one([first, second])
    assert titles(first) == sorted([named or "CS 1110 Lecture", *(["other"] if bring else [])])
    assert there(google) == ["CS 1110 Lecture"]


@pytest.mark.parametrize("bring", [True, False])
@pytest.mark.parametrize("on", [0, 1])
def test_and_what_you_change_of_it_goes_there_once(
    pair: tuple[Device, Device], google: FakeGoogle, bring: bool, on: int
) -> None:
    for d in pair:
        reads(d, google)
    join(*pair, bring=bring)
    settled(list(pair))
    if not bring:  # read again on the second
        sync(pair[1].conn, pair[1].app.now_utc + 60, google=google)
        settled(list(pair))
    pair[on].do("edit", id=of(pair[on], "CS 1110 Lecture")["id"], title="Lecture")
    assert sends(pair, google) == 1 and there(google) == ["Lecture"]
    for d in pair:
        sync(d.conn, d.app.now_utc + 120, google=google)
    as_one(list(pair))
    assert titles(pair[0]) == ["Lecture"] and sends(pair, google) == 0
    pair[1 - on].do("drop", id=of(pair[1 - on], "Lecture")["id"])
    assert sends(pair, google) == 1 and there(google) == []


@pytest.mark.parametrize("gone", [0, 1])
def test_gone_from_the_calendar_its_gone_from_both(pair: tuple[Device, Device], google: FakeGoogle, gone: int) -> None:
    for d in pair:
        reads(d, google)
    join(*pair)
    settled(list(pair))
    google.calendars_by_id[CLASSES].clear()
    for d in (pair[gone], pair[1 - gone]):
        sync(d.conn, d.app.now_utc + 60, google=google)
        settled(list(pair))
    as_one(list(pair))
    assert titles(pair[0]) == []


def test_one_both_read_before_they_heard_of_each_others_is_one(pair: tuple[Device, Device], google: FakeGoogle) -> None:
    """In step, and both awake as the calendar gets something new."""
    join(*pair)
    settled(list(pair))
    for d in pair:
        reads(d, google)
    as_one(list(pair))
    assert titles(pair[0]) == ["CS 1110 Lecture"]
    google.calendars_by_id[CLASSES].append(event("b2", "Office hours", "2026-10-22T15:00", "2026-10-22T16:00"))
    for d in pair:
        sync(d.conn, d.app.now_utc + 60, google=google)
    as_one(list(pair))
    assert titles(pair[0]) == ["CS 1110 Lecture", "Office hours"]
    assert sends(pair, google) == 0 and len(there(google)) == 2


def test_joined_without_it_nothing_of_it_is_taken_off_your_calendar(
    pair: tuple[Device, Device], google: FakeGoogle
) -> None:
    first, second = pair
    reads(second, google)
    second.do("add", title="Party", when="fixed", start="2026-10-23T20:00", end="2026-10-23T22:00", calendar=CLASSES)
    write_events(second.conn, second.app.now_utc, google=google)
    second.do("add", text="buy strings ~1h")
    join(first, second, bring=False)
    assert sends(pair, google) == 0 and sorted(there(google)) == ["CS 1110 Lecture", "Party"]
    sync(second.conn, second.app.now_utc + 60, google=google)
    as_one([first, second])
    assert titles(first) == ["CS 1110 Lecture", "Party"]


# ---- two on one calendar, before either has heard what the other did ----


@pytest.fixture
def both(pair: tuple[Device, Device], google: FakeGoogle) -> tuple[Device, Device]:
    """In step, each reading the one calendar."""
    join(*pair)
    settled(list(pair))
    for d in pair:
        reads(d, google)
        settled(list(pair))
    return pair


PARTY = {"title": "Party", "when": "fixed", "start": "2026-10-23T20:00", "end": "2026-10-23T22:00", "calendar": CLASSES}


def sent(device: Device, google: FakeGoogle) -> int:
    return write_events(device.conn, device.app.now_utc, google=google)


def settle_there(both: tuple[Device, Device], google: FakeGoogle, later: int = 60) -> None:
    for n in range(4):
        for d in both:
            settled(list(both))
            sent(d, google)
            settled(list(both))
            sync(d.conn, d.app.now_utc + later * (n + 1), google=google)
    settled(list(both))
    as_one(list(both))
    assert sends(both, google) == 0


def in_the_end(both: tuple[Device, Device], google: FakeGoogle, later: int = 60) -> list[str]:
    """Everyone hears, sends and reads until nothing's left; what's there, the same on both and on the calendar."""
    settle_there(both, google, later)
    assert titles(both[0]) == sorted(there(google))
    return titles(both[0])


@pytest.mark.parametrize("maker", [0, 1])
@pytest.mark.parametrize("changed", [False, True])
def test_read_off_the_calendar_before_hearing_who_put_it_there(
    both: tuple[Device, Device], google: FakeGoogle, maker: int, changed: bool
) -> None:
    makes, reader = both[maker], both[1 - maker]
    makes.do("add", **PARTY)
    sent(makes, google)
    sync(reader.conn, reader.app.now_utc + 60, google=google)
    assert of(reader, "Party")["id"] != of(makes, "Party")["id"]
    if changed:
        reader.do("edit", id=of(reader, "Party")["id"], notes="Bring cake", area="Fun")
    assert in_the_end(both, google) == ["CS 1110 Lecture", "Party"]
    assert of(reader, "Party")["id"] == of(makes, "Party")["id"]
    assert of(makes, "Party")["notes"] == ("Bring cake" if changed else "")


def test_read_as_its_changed_before_hearing_the_change(both: tuple[Device, Device], google: FakeGoogle) -> None:
    """What the calendar says is newer than what this one had heard, and isn't taken for a change made here."""
    first, second = both
    first.do("add", **PARTY)
    sent(first, google)
    settled(list(both))
    first.do("edit", id=of(first, "Party")["id"], title="Big party")
    sent(first, google)
    sync(second.conn, second.app.now_utc + 60, google=google)
    assert titles(second) == ["Big party", "CS 1110 Lecture"]
    second.do("edit", id=of(second, "Big party")["id"], location="Room 17")
    sent(second, google)
    assert in_the_end(both, google, later=120) == ["Big party", "CS 1110 Lecture"]
    assert google.calendars_by_id[CLASSES][1]["location"] == "Room 17"


def test_but_a_change_still_on_its_way_stands(both: tuple[Device, Device], google: FakeGoogle) -> None:
    first, second = both
    first.do("add", **PARTY)
    sent(first, google)
    settled(list(both))
    second.do("edit", id=of(second, "Party")["id"], title="Small party")
    settled(list(both))
    second.conn.execute("DELETE FROM suggestions WHERE item_id = ?", [of(second, "Small party")["id"]])  # not read yet
    sync(second.conn, second.app.now_utc + 60, google=google)
    assert titles(second) == ["CS 1110 Lecture", "Small party"]
    assert in_the_end(both, google, later=120) == ["CS 1110 Lecture", "Small party"]


def test_put_on_the_calendar_by_both_its_there_once(both: tuple[Device, Device], google: FakeGoogle) -> None:
    first, second = both
    first.do("add", **PARTY | {"calendar": ""})
    settled(list(both))
    first.do("event_calendar", id=of(first, "Party")["id"], calendar=CLASSES)
    second.do("event_calendar", id=of(second, "Party")["id"], calendar=CLASSES)
    second.do("edit", id=of(second, "Party")["id"], location="Barton Hall")
    for d in both:
        sent(d, google)
    assert sorted(there(google)) == ["CS 1110 Lecture", "Party"]
    assert in_the_end(both, google) == ["CS 1110 Lecture", "Party"]
    assert google.calendars_by_id[CLASSES][1]["location"] == "Barton Hall"


def test_deleted_put_there_again_and_deleted_again(both: tuple[Device, Device], google: FakeGoogle) -> None:
    """Google never gives a deleted event's id again: made again it has the next."""
    first, second = both
    first.do("add", **PARTY)
    for _ in range(3):
        assert in_the_end(both, google) == ["CS 1110 Lecture", "Party"]
        first.do("drop", id=of(first, "Party")["id"])
        assert in_the_end(both, google) == ["CS 1110 Lecture"]
        second.do("reopen", id=of(second, "Party")["id"])


def test_deleted_on_one_while_the_other_finds_it_gone_and_makes_it_again(
    both: tuple[Device, Device], google: FakeGoogle
) -> None:
    first, second = both
    first.do("add", **PARTY)
    in_the_end(both, google)
    first.do("drop", id=of(first, "Party")["id"])
    sent(first, google)
    second.do("edit", id=of(second, "Party")["id"], location="Barton Hall")
    sent(second, google)
    assert there(google) == ["CS 1110 Lecture", "Party"]  # as far as the second knew
    assert in_the_end(both, google) == ["CS 1110 Lecture"]


@pytest.mark.parametrize("read", [["Classes"], ["Classes", "Work"]], ids=" and ".join)
def test_moved_by_one_as_the_other_deletes_it_its_gone_from_where_it_went(
    both: tuple[Device, Device], google: FakeGoogle, read: list[str]
) -> None:
    """Where the event had been, the delete finds nothing: it's one of the calendar it was on. A computer that reads
    where it went too deletes it there itself; for one that doesn't, the other does."""
    first, second = both
    for d, its in zip(both, (["Classes", "Work"], read), strict=True):
        d.do("settings_set", key="gcal", value={"read": its, "trusted": its})
        read_now(d, google)
        settled(list(both))
    lecture = of(first, "CS 1110 Lecture")["id"]
    first.do("event_calendar", id=lecture, calendar=WORK)
    second.do("drop", id=lecture)
    for d in both:
        sent(d, google)
    assert len(google.calendars_by_id[WORK]) == ("Work" not in read)
    settle_there(both, google)
    assert google.calendars_by_id == {CLASSES: [], WORK: []}
    assert titles(first) == titles(second) == []


@pytest.mark.parametrize("read", [["Classes"], ["Classes", "Work"], ["Work", "Classes"]], ids=" and ".join)
@pytest.mark.parametrize("heard", [True, False])
@pytest.mark.parametrize("on", [0, 1])
@pytest.mark.parametrize("prep", [False, True])
def test_moved_to_another_calendar_on_one_its_moved_not_gone_on_the_other(
    pair: tuple[Device, Device], google: FakeGoogle, read: list[str], heard: bool, on: int, prep: bool
) -> None:
    """The other finds it gone from where it was, before it has read where it went, or without reading that at all."""
    if prep:
        google.calendars_by_id[CLASSES][0]["summary"] = "CS 1110 Prelim"
    google.calendars_by_id[WORK] = []
    join(*pair)
    settled(list(pair))
    mover, other = pair[on], pair[1 - on]
    for d in pair:
        calendars = read if d is other else ["Classes", "Work"]
        d.do("settings_set", key="gcal", value={"read": calendars, "trusted": calendars})
        read_now(d, google)
        settled(list(pair))
    was = titles(other)
    event = was[0] if not prep else "CS 1110 Prelim"
    mover.do("event_calendar", id=of(mover, event)["id"], calendar=WORK)
    sent(mover, google)
    if heard:
        settled(list(pair))
    assert google.calendars_by_id[CLASSES] == [] != google.calendars_by_id[WORK]
    sync(other.conn, other.app.now_utc + 60, google=google)
    if heard:
        assert titles(other) == was
    settle_there(pair, google, later=120)
    assert titles(mover) == titles(other) == was
    assert [e["summary"] for e in google.calendars_by_id[WORK]] == [event]
    assert all(d.app.do("item", id=of(d, event)["id"])["item"]["calendar"] == "Work" for d in pair)
    # and deleted there after, it's gone from both
    google.calendars_by_id[WORK] = []
    settle_there(pair, google, later=600)
    assert event not in titles(mover) + titles(other)


@pytest.mark.parametrize("read", [["Classes"], ["Classes", "Work"]], ids=" and ".join)
@pytest.mark.parametrize("opens", [0, 1])
@pytest.mark.parametrize("moved_after", [-1, 0, 1])
def test_opened_again_after_a_delete_that_found_it_moved_its_the_one_there(
    both: tuple[Device, Device], google: FakeGoogle, moved_after: int, opens: int, read: list[str]
) -> None:
    """Whichever was first, the delete went last, and took it off the calendar it had been moved to (26 Dec: by when
    each was said, the move seemed to have put it there since, and opened again it was gone from both)."""
    first, second = both
    for d, its in zip(both, (["Classes", "Work"], read), strict=True):
        d.do("settings_set", key="gcal", value={"read": its, "trusted": its})
        read_now(d, google)
        settled(list(both))
    lecture = of(first, "CS 1110 Lecture")["id"]
    first.app.now_utc += 1 + moved_after
    second.app.now_utc += 1
    first.do("event_calendar", id=lecture, calendar=WORK)
    second.do("drop", id=lecture)
    for d in both:
        sent(d, google)
    if opens == 0:
        settled(list(both))
    first.app.now_utc = second.app.now_utc = max(d.app.now_utc for d in both) + 1
    both[opens].do("reopen", id=lecture)
    settle_there(both, google)
    assert sum(len(events) for events in google.calendars_by_id.values()) == 1
    assert titles(first) == titles(second) == ["CS 1110 Lecture"]


def test_put_on_two_calendars_at_once_its_on_the_one_said_last(both: tuple[Device, Device], google: FakeGoogle) -> None:
    first, second = both
    for d in both:
        d.do("settings_set", key="gcal", value={"read": ["Classes", "Work"], "trusted": ["Classes", "Work"]})
        read_now(d, google)
        settled(list(both))
    first.do("add", **PARTY | {"calendar": ""})
    settled(list(both))
    party = of(first, "Party")["id"]
    first.do("event_calendar", id=party, calendar=CLASSES)
    second.app.now_utc += 1
    second.do("event_calendar", id=party, calendar=WORK)
    for d in both:
        sent(d, google)
    settle_there(both, google)
    assert there(google) == ["CS 1110 Lecture"]
    assert [e["summary"] for e in google.calendars_by_id[WORK]] == ["Party"]
    assert titles(first) == titles(second) == ["CS 1110 Lecture", "Party"]
    assert all(d.app.do("item", id=party)["item"]["calendar"] == "Work" for d in both)


@pytest.mark.parametrize("on", [0, 1])
@pytest.mark.parametrize("heard", [True, False])
@pytest.mark.parametrize("asleep", [True, False])
def test_kept_only_in_friday_on_one_its_in_friday_on_both(
    both: tuple[Device, Device], google: FakeGoogle, on: int, heard: bool, asleep: bool
) -> None:
    """The other found it gone from the calendar they both read, took it for cancelled there, and it was gone from
    both (26 Dec). Whether it hears of it first or not; and the one you did it on says so at once, whenever the other
    wakes."""
    mover, other = both[on], both[1 - on]
    lecture = of(mover, "CS 1110 Lecture")["id"]
    mover.do("event_calendar", id=lecture, calendar="")
    sent(mover, google)
    mover.post.send()
    if asleep:
        mover.post.hear(0)
        assert mover.app.do("item", id=lecture)["item"]["calendar"] is None
    if heard:
        other.post.hear(0)
    read_now(other, google)
    settle_there(both, google)
    assert google.calendars_by_id[CLASSES] == []
    for d in both:
        assert titles(d) == ["CS 1110 Lecture"]
        assert d.app.do("item", id=lecture)["item"]["calendar"] is None


@pytest.mark.parametrize("on", [0, 1])
@pytest.mark.parametrize("ahead", [-3, 0, 3])
def test_kept_only_in_friday_as_the_other_moves_it_whatever_their_clocks_say(
    both: tuple[Device, Device], google: FakeGoogle, on: int, ahead: int
) -> None:
    """Said last, knowing of the move: with the mover's clock two minutes ahead, the move seemed the later, and the
    event was gone from both (26 Dec)."""
    google.calendars_by_id[WORK] = []
    for d in both:
        d.do("settings_set", key="gcal", value={"read": ["Classes", "Work"], "trusted": ["Classes", "Work"]})
        read_now(d, google)
        settled(list(both))
    mover, keeper = both[on], both[1 - on]
    mover.app.now_utc += ahead
    lecture = of(mover, "CS 1110 Lecture")["id"]
    mover.do("event_calendar", id=lecture, calendar=WORK)
    settled(list(both))
    keeper.do("event_calendar", id=lecture, calendar="")
    sent(mover, google)
    read_now(keeper, google)
    settle_there(both, google)
    assert titles(mover) == titles(keeper) == ["CS 1110 Lecture"]
    assert google.calendars_by_id[CLASSES] == google.calendars_by_id[WORK] == []
    assert [d.app.do("item", id=lecture)["item"]["calendar"] for d in both] == [None, None]


@pytest.mark.parametrize("on", [0, 1])
@pytest.mark.parametrize("knew", [True, False])
@pytest.mark.parametrize("told", [True, False])
@pytest.mark.parametrize("ahead", [-3, 0, 3])
def test_kept_only_in_friday_as_the_other_moves_it_and_it_finds_it_gone(
    both: tuple[Device, Device], google: FakeGoogle, on: int, knew: bool, told: bool, ahead: int
) -> None:
    """The other computer found it gone from where it had just moved it, before it heard why: it took it for cancelled,
    or for deleted by you, and the event was gone from both (26 Dec)."""
    google.calendars_by_id[WORK] = []
    for d in both:
        d.do("settings_set", key="gcal", value={"read": ["Classes", "Work"], "trusted": ["Classes", "Work"]})
        read_now(d, google)
        settled(list(both))
    mover, keeper = both[on], both[1 - on]
    mover.app.now_utc += ahead
    lecture = of(mover, "CS 1110 Lecture")["id"]
    mover.do("event_calendar", id=lecture, calendar=WORK)
    if knew:
        settled(list(both))
    keeper.do("event_calendar", id=lecture, calendar="")
    if told:
        keeper.post.send()
    sent(mover, google)
    sent(keeper, google)
    assert google.calendars_by_id[CLASSES] == google.calendars_by_id[WORK] == []
    read_now(mover, google)
    mover.post.hear(0)
    settle_there(both, google)
    assert titles(mover) == titles(keeper) == ["CS 1110 Lecture"]


@pytest.mark.parametrize("on", [0, 1])
@pytest.mark.parametrize("apart", [True, False], ids=["each read it", "one read it"])
@pytest.mark.parametrize("ahead", [-3, 0, 3])
def test_kept_only_in_friday_as_the_other_changes_it_and_makes_it_again(
    both: tuple[Device, Device], google: FakeGoogle, on: int, apart: bool, ahead: int
) -> None:
    """Changed on the other computer before it heard, and gone from its calendar by then: it was made there again. That
    one, hearing you'd kept it in Friday, forgot it had just made it, and read it back in as it was there: the week
    said one name and Google another (26 Dec). Said last, it's in Friday alone and Google's goes; changed last, it's on
    its calendar: the same everywhere."""
    google.calendars_by_id[WORK] = []
    for d in both:
        d.do("settings_set", key="gcal", value={"read": ["Classes", "Work"], "trusted": ["Classes", "Work"]})
    settled(list(both))
    google.calendars_by_id[WORK].append(event("c1", "Chess club", "2026-10-21T19:00", "2026-10-21T20:00"))
    keeper, changer = both[on], both[1 - on]
    for d in both:
        read_now(d, google)
        if not apart:
            settled(list(both))
    keeper.app.now_utc += ahead
    chess = of(keeper, "Chess club")["id"]
    keeper.do("event_calendar", id=chess, calendar="")
    sent(keeper, google)
    changer.do("edit", id=chess, title="Chess finals")
    sent(changer, google)
    assert [e["summary"] for e in google.calendars_by_id[WORK]] == ["Chess finals"], "it's gone there: made again"
    settle_there(both, google)
    (said,) = {(i["title"], i["calendar"]) for d in both if (i := d.app.do("item", id=chess)["item"])}
    assert [e["summary"] for e in google.calendars_by_id[WORK]] == ([said[0]] if said[1] else [])
    if ahead > 0:
        assert said[1] is None, "said last"
    if ahead < 0:
        assert said == ("Chess finals", "Work")


@pytest.mark.parametrize("read", [["Classes", "Work"], ["Work", "Classes"]], ids=" and ".join)
@pytest.mark.parametrize("on", [0, 1])
def test_moved_in_google_before_both_know_theirs_are_one(
    pair: tuple[Device, Device], google: FakeGoogle, on: int, read: list[str]
) -> None:
    """Each read it before hearing of the other's, so one has it twice for a moment. Moved in Google just then, that one
    let go of its own for the other's, and it was gone from both once they were one (26 Dec)."""
    google.calendars_by_id[WORK] = []
    for d in pair:
        d.do("settings_set", key="gcal", value={"read": read, "trusted": read})
    read_now(pair[on], google)
    join(*pair)
    read_now(pair[1 - on], google)
    pair[1 - on].post.send()
    pair[on].post.hear(0)
    google.calendars_by_id[WORK].append(google.calendars_by_id[CLASSES].pop())
    read_now(pair[on], google)
    settle_there(pair, google)
    assert titles(pair[0]) == titles(pair[1]) == ["CS 1110 Lecture"]
    assert [d.app.do("item", id=of(d, "CS 1110 Lecture")["id"])["item"]["calendar"] for d in pair] == ["Work", "Work"]


@pytest.mark.parametrize("on", [0, 1])
@pytest.mark.parametrize("to", [CLASSES, WORK])
def test_deleted_and_put_there_anew_before_the_other_hears_its_one_event(
    both: tuple[Device, Device], google: FakeGoogle, on: int, to: str
) -> None:
    """The other computer had read it and found it gone again, and read it once more where it was put anew: it was in
    your week twice, as only what's just been heard was looked at for being the same (26 Dec)."""
    google.calendars_by_id[WORK] = []
    for d in both:
        d.do("settings_set", key="gcal", value={"read": ["Classes", "Work"], "trusted": ["Classes", "Work"]})
        read_now(d, google)
        settled(list(both))
    maker, reader = both[on], both[1 - on]
    maker.do("add", **PARTY | {"calendar": WORK})
    sent(maker, google)
    read_now(reader, google)
    party = of(maker, "Party")["id"]
    maker.do("drop", id=party)
    sent(maker, google)
    maker.do("reopen", id=party)
    maker.do("event_calendar", id=party, calendar=to)
    for d in (reader, maker):
        sent(d, google)
        read_now(d, google)
        for each in both:
            each.post.send()
        for each in both:
            each.post.hear(0)
    settle_there(both, google)
    assert titles(maker) == titles(reader) == ["CS 1110 Lecture", "Party"]
    assert [e["summary"] for e in google.calendars_by_id[to] if e["summary"] == "Party"] == ["Party"]


@pytest.mark.parametrize("on", [0, 1])
@pytest.mark.parametrize("knew", [True, False])
def test_kept_only_in_friday_on_both_before_either_hears(
    both: tuple[Device, Device], google: FakeGoogle, on: int, knew: bool
) -> None:
    """Both said it's to be in Friday alone; the first took it off its calendar, and the other, that found it gone from
    there before it sent its own, took it for cancelled (26 Dec)."""
    for d in both:
        reads(d, google)
        settled(list(both))
    first, other = both[on], both[1 - on]
    first.do("add", **PARTY)
    if knew:
        settled(list(both))
    sent(first, google)
    first.post.send()
    first.do("event_calendar", id=of(first, "Party")["id"], calendar="")
    read_now(other, google)
    other.do("event_calendar", id=of(other, "Party")["id"], calendar="")
    sent(first, google)
    other.post.hear(0)
    read_now(other, google)
    sent(other, google)
    settle_there(both, google)
    assert titles(first) == titles(other) == ["CS 1110 Lecture", "Party"]
    assert there(google) == ["CS 1110 Lecture"]


def test_two_events_made_on_each_in_the_same_minute_are_two_in_google(
    pair: tuple[Device, Device], google: FakeGoogle
) -> None:
    """Before they're joined each names its new events in Google by its own numbers: alike, the second was taken for the
    first (26 Dec)."""
    for d, title in zip(pair, ("Party", "Dinner"), strict=True):
        reads(d, google)
        d.do("add", **PARTY | {"title": title})
    for d in pair:
        sent(d, google)
    assert sorted(there(google)) == ["CS 1110 Lecture", "Dinner", "Party"]
    join(*pair)
    assert in_the_end(pair, google) == ["CS 1110 Lecture", "Dinner", "Party"]


@pytest.mark.parametrize("read", [["Classes", "Work"], ["Work", "Classes"]], ids=" and ".join)
@pytest.mark.parametrize("on", [0, 1])
@pytest.mark.parametrize("heard", [True, False])
@pytest.mark.parametrize("changed", [{"start": "2026-10-21T09:00", "end": "2026-10-21T10:00"}, {"title": "Chem"}, {}],
                         ids=["time", "title", "nothing"])  # fmt: skip
def test_taken_off_and_put_on_another_calendar_its_still_the_one_the_other_has(
    both: tuple[Device, Device], google: FakeGoogle, read: list[str], on: int, heard: bool, changed: dict[str, str]
) -> None:
    """There it's a new event, unlike the one the other just gave another time: that other one is told whose it is (26
    Dec: it had them both)."""
    mover, other = both[on], both[1 - on]
    google.calendars_by_id[WORK] = []
    for d in both:
        calendars = read if d is other else ["Classes", "Work"]
        d.do("settings_set", key="gcal", value={"read": calendars, "trusted": calendars, "new_events_to": WORK})
        read_now(d, google)
        settled(list(both))
    lecture = of(mover, "CS 1110 Lecture")["id"]
    if changed:
        other.do("edit", id=lecture, **changed)
        sent(other, google)
    mover.do("event_calendar", id=lecture, calendar="")
    sent(mover, google)
    mover.do("event_calendar", id=lecture, calendar=WORK)
    sent(mover, google)
    if heard:
        mover.post.send()
        other.post.hear(0)
    read_now(other, google)
    settle_there(both, google)
    called = changed.get("title", "CS 1110 Lecture")
    assert titles(mover) == titles(other) == [called]
    assert google.calendars_by_id[CLASSES] == []
    (event,) = google.calendars_by_id[WORK]
    assert event["summary"] == called
    assert event["start"]["dateTime"][:16] == changed.get("start", "2026-10-20T10:00")


@pytest.mark.parametrize("on", [0, 1])
@pytest.mark.parametrize("anew", [True, False])
@pytest.mark.parametrize("first_reads", [0, 1])
def test_moved_off_in_friday_and_back_in_google_its_there_again(
    both: tuple[Device, Device], google: FakeGoogle, on: int, anew: bool, first_reads: int
) -> None:
    """Nothing of Friday's says it's on its first calendar again, only the calendar does: its later changes count."""
    mover, other = both[on], both[1 - on]
    google.calendars_by_id[WORK] = []
    for d in both:
        d.do("settings_set", key="gcal", value={"read": ["Classes", "Work"], "trusted": ["Classes", "Work"]})
        read_now(d, google)
        settled(list(both))
    lecture = of(mover, "CS 1110 Lecture")["id"]
    if anew:
        mover.do("event_calendar", id=lecture, calendar="")
        sent(mover, google)
    mover.do("event_calendar", id=lecture, calendar=WORK)
    settle_there(both, google)
    google.calendars_by_id[CLASSES].append(google.calendars_by_id[WORK].pop())
    for d in both:
        d.app.now_utc += 600
    for d in (both[first_reads], both[1 - first_reads]):
        read_now(d, google)
        settled(list(both))
    settle_there(both, google)
    assert titles(mover) == titles(other) == ["CS 1110 Lecture"]
    assert [d.app.do("item", id=lecture)["item"]["calendar"] for d in both] == ["Classes", "Classes"]
    for n, d in enumerate(both):
        d.do("edit", id=lecture, title=f"Lecture {n}")
        settle_there(both, google, later=70 + 10 * n)
        assert [e["summary"] for e in google.calendars_by_id[CLASSES]] == [f"Lecture {n}"]
        assert titles(mover) == titles(other) == [f"Lecture {n}"]
        assert [d.app.do("item", id=lecture)["item"]["calendar"] for d in both] == ["Classes", "Classes"]
    google.calendars_by_id[CLASSES] = []
    settle_there(both, google, later=90)
    assert titles(mover) == titles(other) == []


@pytest.mark.parametrize("on", [0, 1])
@pytest.mark.parametrize("changed", [{"start": "2026-10-21T09:00", "end": "2026-10-21T10:00"}, {"location": "Room 9"}],
                         ids=["time", "place"])  # fmt: skip
def test_what_you_changed_as_it_was_deleted_goes_there_once_its_back(
    both: tuple[Device, Device], google: FakeGoogle, on: int, changed: dict[str, str]
) -> None:
    """Changed on one, deleted on the other and brought back before the calendar heard: the change was let go with the
    event, and stayed in Friday (26 Dec)."""
    changer, deleter = both[on], both[1 - on]
    lecture = of(changer, "CS 1110 Lecture")["id"]
    deleter.do("drop", id=lecture)
    deleter.post.send()
    changer.do("edit", id=lecture, **changed)
    deleter.do("reopen", id=lecture)
    changer.post.hear(0)
    sent(changer, google)
    settle_there(both, google)
    (event,) = google.calendars_by_id[CLASSES]
    assert (event["start"]["dateTime"][:16], event.get("location")) == (
        changed.get("start", "2026-10-20T10:00"), changed.get("location"))  # fmt: skip
    for d in both:
        item = d.app.do("item", id=lecture)["item"]
        assert (item["start"], item["location"]) == (changed.get("start", "2026-10-20T10:00"), changed.get("location"))


@pytest.mark.parametrize("sends_first", [True, False])
def test_deleted_on_the_one_that_joins_before_that_went_it_goes(
    pair: tuple[Device, Device], google: FakeGoogle, sends_first: bool
) -> None:
    """What waited there for its calendar goes there still, as it would have had it not joined."""
    first, second = pair
    for d in pair:
        reads(d, google)
    second.do("drop", id=of(second, "CS 1110 Lecture")["id"])
    if sends_first:
        sent(second, google)
    join(first, second)
    assert in_the_end(pair, google) == []


def test_and_what_it_had_changed_stands(pair: tuple[Device, Device], google: FakeGoogle) -> None:
    first, second = pair
    for d in pair:
        reads(d, google)
    second.do("edit", id=of(second, "CS 1110 Lecture")["id"], title="Lecture", location="Room 9")
    join(first, second)
    assert in_the_end(pair, google) == ["Lecture"]
    assert google.calendars_by_id[CLASSES][0]["location"] == "Room 9"


def test_two_of_a_name_on_the_calendar_are_two_when_the_first_had_them_so(
    pair: tuple[Device, Device], google: FakeGoogle
) -> None:
    """The second had taken one for a copy of the other."""
    first, second = pair
    other = event("a2", "CS 1110 Lecture", "2026-10-21T12:00", "2026-10-21T13:15")
    google.calendars_by_id[CLASSES] = [lecture(), other]
    reads(first, google)
    google.calendars_by_id[CLASSES] = [lecture(), other | {k: lecture()[k] for k in ("start", "end")}]
    reads(second, google)
    assert (len(titles(first)), len(titles(second))) == (2, 1)
    google.calendars_by_id[CLASSES] = [lecture(), other]
    join(first, second)
    assert in_the_end(pair, google) == ["CS 1110 Lecture", "CS 1110 Lecture"]


@pytest.mark.parametrize("on", [0, 1])
def test_gone_from_the_calendar_and_opened_again_its_fridays_alone(
    both: tuple[Device, Device], google: FakeGoogle, on: int
) -> None:
    """And says so, on both: it isn't on the calendar any more."""
    google.calendars_by_id[CLASSES].clear()
    in_the_end(both, google)
    lecture = next(i["id"] for i in both[on].app.table("items"))
    both[on].do("reopen", id=lecture)
    settle_there(both, google)
    assert there(google) == [] and titles(both[0]) == titles(both[1]) == ["CS 1110 Lecture"]
    assert [d.app.do("item", id=lecture)["item"]["calendar"] for d in both] == [None, None]


# ---- one calendar you're asked about, event by event, read by both ----


def asks_first(device: Device, google: FakeGoogle, later: int = 0) -> None:
    device.do("settings_set", key="gcal", value={"read": ["Classes"], "trusted": []})
    sync(device.conn, device.app.now_utc + later, google=google)


def asked(device: Device) -> list[dict[str, Any]]:
    return device.ask("inbox")["suggestions"]


def read_by(devices: tuple[Device, ...], google: FakeGoogle, later: int, heard: bool) -> None:
    """Each reads the calendar, having heard what the other found there or not."""
    for d in devices:
        sync(d.conn, d.app.now_utc + later, google=google)
        if heard:
            settled(list(devices))
    settled(list(devices))
    as_one(list(devices))


@pytest.fixture
def unsure(pair: tuple[Device, Device], google: FakeGoogle) -> tuple[Device, Device]:
    join(*pair)
    settled(list(pair))
    return pair


@pytest.mark.parametrize("heard", [True, False])
@pytest.mark.parametrize("on", [0, 1])
@pytest.mark.parametrize("answer", ["accept", "reject"])
def test_an_event_both_read_is_asked_about_once(
    unsure: tuple[Device, Device], google: FakeGoogle, heard: bool, on: int, answer: str
) -> None:
    for d in unsure:
        asks_first(d, google)
        if heard:
            settled(list(unsure))
    settled(list(unsure))
    as_one(list(unsure))
    assert [len(asked(d)) for d in unsure] == [1, 1]
    unsure[on].do(f"suggestion_{answer}", id=asked(unsure[on])[0]["id"])
    for later in (60, 120):
        read_by(unsure, google, later, heard)
        assert [asked(d) for d in unsure] == [[], []]
        assert titles(unsure[0]) == (["CS 1110 Lecture"] if answer == "accept" else [])
    assert sends(unsure, google) == 0 and there(google) == ["CS 1110 Lecture"]


@pytest.mark.parametrize("heard", [True, False])
@pytest.mark.parametrize("on", [0, 1])
def test_and_what_it_says_later_is_asked_once(
    unsure: tuple[Device, Device], google: FakeGoogle, heard: bool, on: int
) -> None:
    for d in unsure:
        asks_first(d, google)
    settled(list(unsure))
    unsure[on].do("suggestion_accept", id=asked(unsure[on])[0]["id"])
    settled(list(unsure))
    google.calendars_by_id[CLASSES] = [event("a1", "CS 1110 Lecture", "2026-10-20T12:00", "2026-10-20T13:15")]
    read_by(unsure, google, 60, heard)
    assert [len(asked(d)) for d in unsure] == [1, 1]
    unsure[1 - on].do("suggestion_accept", id=asked(unsure[1 - on])[0]["id"])
    read_by(unsure, google, 120, heard)
    assert [asked(d) for d in unsure] == [[], []]
    assert of(unsure[0], "CS 1110 Lecture")["start_utc"] == "2026-10-20T16:00Z"
    google.calendars_by_id[CLASSES] = []
    read_by(unsure, google, 180, heard)
    assert [len(asked(d)) for d in unsure] == [1, 1]
    unsure[on].do("suggestion_accept", id=asked(unsure[on])[0]["id"])
    read_by(unsure, google, 240, heard)
    assert [asked(d) for d in unsure] == [[], []] and titles(unsure[0]) == []


@pytest.mark.parametrize("bring", [True, False])
@pytest.mark.parametrize("theirs", [None, "accept", "reject"])
@pytest.mark.parametrize("ours", [None, "accept", "reject"])
def test_asked_on_each_before_they_were_joined(
    pair: tuple[Device, Device], google: FakeGoogle, ours: str | None, theirs: str | None, bring: bool
) -> None:
    """Answered on one, it's answered; added on one, it's there, as all you had on both is. Joined without it, what the
    second was told is gone with the rest of what it had."""
    for d, answer in zip(pair, (ours, theirs), strict=True):
        asks_first(d, google)
        if answer:
            d.do(f"suggestion_{answer}", id=asked(d)[0]["id"])
    join(*pair, bring=bring)
    settled(list(pair))
    for later in (60, 120):
        read_by(pair, google, later, heard=True)
    said = {ours, theirs if bring else None}
    assert [len(asked(d)) for d in pair] == ([1, 1] if said == {None} else [0, 0])
    assert titles(pair[0]) == (["CS 1110 Lecture"] if "accept" in said else [])


# 26 Dec: 24 events of the user's, joined to a copy: an older Friday had made one of them anew beside the one deleted.
@pytest.mark.parametrize("copied", [True, False])
@pytest.mark.parametrize("gone", ["the older", "the newer", "neither"])
def test_two_here_of_one_event_there_stay_as_they_are(
    pair: tuple[Device, Device], google: FakeGoogle, gone: str, copied: bool
) -> None:
    first, second = pair
    reads(first, google)
    lecture_ = of(first, "CS 1110 Lecture")["id"]
    for table, more in (("items", {}), ("suggestions", {"item_id": lecture_ + 1})):
        row = first.app.table(table)[0] | {"id": lecture_ + 1} | more
        first.conn.execute(f"INSERT INTO {table} VALUES ({', '.join('?' * len(row))})", list(row.values()))
    if gone != "neither":
        older_or_newer = lecture_ + (gone == "the newer")
        first.conn.execute("UPDATE items SET status = 'dropped' WHERE id = ?", [older_or_newer])
    has = [(i["id"], i["status"]) for i in first.app.table("items")]
    if copied:
        first.conn.backup(second.conn)
        second.conn.execute("DELETE FROM among")
        second.step = Step(second.conn)
    else:
        reads(second, google)
    join(first, second)
    for later in (60, 120):
        as_one([first, second])
        assert [(i["id"], i["status"]) for i in first.app.table("items")] == has
        for d in pair:
            sync(d.conn, d.app.now_utc + later, google=google)
    assert sends(pair, google) == 0 and there(google) == ["CS 1110 Lecture"]


# 26 Dec: 57 seconds of joining for the user's 2,300: for each that came, every block of every plan here was read.
def test_what_comes_takes_no_longer_with_a_year_of_plans_here(
    around: Around,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    joins, taken = Link.join, [0]

    def counted(link: Link, conn: Any, *given: Any) -> None:
        conn.set_progress_handler(lambda: taken.__setitem__(0, taken[0] + 1), 100)
        joins(link, conn, *given)
        conn.set_progress_handler(None, 0)

    monkeypatch.setattr(Link, "join", counted)

    def steps(todos: int, blocks: int) -> int:
        first, second = computer(around), computer(around)
        for n in range(todos):
            first.do("add", text=f"essay {n} ~1h")
            first.do("log", id=of(first, f"essay {n}")["id"], start="2026-10-19T07:45", end="2026-10-19T08:00")
        second.do("add", text="milk ~15m")
        plan = second.conn.execute(
            "INSERT INTO plans (created_utc, generation, reason, status, stage_values, solve_seconds, report) "
            "VALUES ('2026-10-01T00:00Z', 0, '', 'replaced', '{}', 0, '{}')"
        ).lastrowid
        second.conn.executemany(
            "INSERT INTO blocks (plan_id, item_id, start_utc, end_utc, cost) VALUES (?, ?, ?, '', '{}')",
            [[plan, of(second, "milk")["id"], str(n)] for n in range(blocks)],
        )
        taken[0] = 0
        join(first, second)
        assert taken[0]
        return taken[0]

    of_twenty = steps(30, 10) - steps(10, 10)
    assert steps(30, 3000) - steps(10, 3000) < 2 * of_twenty


def test_whats_the_same_thing_is_found_without_reading_all_thats_said(pair: tuple[Device, Device]) -> None:
    first, second = pair
    for n in range(60):
        first.do("add", text=f"essay {n} ~1h")
    join(first, second)
    once = first.step.stands("items", "[7]")[ONCE]
    assert once is not None
    taken = [0]
    first.conn.set_progress_handler(lambda: taken.__setitem__(0, taken[0] + 1), 1)
    first.step.saying("items", once)
    first.conn.set_progress_handler(None, 0)
    assert 0 < taken[0] < 60 * 20  # it's the same `once` for all sixty (none is a repeat's), and nothing else is read


# 26 Dec: a minute of joining with the user's 1,300 events: for each, where every one of them is was read.
def test_an_event_takes_no_longer_with_more_of_them(around: Around) -> None:  # noqa: F811
    def steps(events: int, of_them: int) -> int:
        first, second = computer(around), computer(around)
        hours = [f"2026-10-{20 + n % 5}T{8 + n % 12:02}" for n in range(events)]
        lectures = [event(f"e{n}", f"Lecture {n}", f"{at}:00", f"{at}:30") for n, at in enumerate(hours)]
        there = FakeGoogle({CLASSES: lectures})
        join(first, second)
        reads(first, there)
        settled([first, second])
        ids = sorted(links_here(first.conn))[:of_them]
        taken = [0]
        first.conn.set_progress_handler(lambda: taken.__setitem__(0, taken[0] + 1), 100)
        told_too(first.conn, {*ids}, first.app.now_utc)
        first.conn.set_progress_handler(None, 0)
        return taken[0]

    of_twenty = steps(30, 25) - steps(30, 5)
    assert steps(150, 25) - steps(150, 5) < 2 * of_twenty


def test_a_calendar_both_have_is_named_once(both: tuple[Device, Device], google: FakeGoogle) -> None:
    phone = both[0].app  # what a third device would show: each place as the others say it
    phone.conn.execute("UPDATE event_places SET device = device + 1")
    phone.conn.execute("UPDATE kv SET value = replace(value, ?, ?) WHERE key = 'calendars_of'",
                       [str(both[0].step.device), str(both[0].step.device + 1)])  # fmt: skip
    at = places(phone.conn, 1, of(both[0], "CS 1110 Lecture")["id"])
    assert [(p.calendar.name, p.also) for p in at.values() if p.calendar] == [("Classes", [])]


# ---- what was done before ----


@pytest.mark.parametrize("bring", [True, False])
def test_undo_of_what_you_did_before_never_touches_what_the_first_had(pair: tuple[Device, Device], bring: bool) -> None:
    first, second = pair
    first.do("add", text="essay ~2h")
    log = second.do("add", text="buy strings ~1h")["command_id"]
    join(first, second, bring=bring)
    settled([first, second])
    status, _ = second.page.answer("POST", "/api/c/undo", json.dumps({"command_id": log}), {})
    assert status == (200 if bring else 422)
    as_one([first, second])
    assert titles(first) == ["essay"]


def test_a_third_computer_joins_too(around: Around) -> None:  # noqa: F811
    three = [computer(around) for _ in range(3)]
    for n, d in enumerate(three):
        d.do("add", text=f"thing {n} ~1h")
        d.do("add", **SAME["a to-do"])
    join(*three)
    as_one(three)
    assert titles(three[0]) == ["essay", "thing 0", "thing 1", "thing 2"]


def test_what_a_repeat_made_ahead_keeps_its_days(pair: tuple[Device, Device]) -> None:
    """Both have a repeat numbered 1, of two different things."""
    first, second = pair
    for d in pair:  # having asked for words of its own, which nobody typed: its times are numbered by their day
        numbers.begin(d.conn)
    assert among.get(second.conn, among.NUMBER) != among.get(first.conn, among.NUMBER)
    for d, title in zip(pair, ("Gym", "Choir"), strict=True):
        d.conn.execute("UPDATE among SET value = value")
        d.do("series_add", title=title, duration_min=60, every="day")
        d.conn.execute("PRAGMA foreign_keys = OFF")
        of_it = d.app.table("series")[0]["id"]
        d.conn.execute("UPDATE items SET series_id = 1 WHERE series_id = ?", [of_it])
        d.conn.execute("UPDATE series SET id = 1")
        for i in d.app.table("items"):
            d.conn.execute("UPDATE items SET id = ? WHERE id = ?",
                           [numbers.alike("items", [1, i["occurrence_date"], i["occurrence_n"]]), i["id"]])  # fmt: skip
        d.conn.execute("PRAGMA foreign_keys = ON")
    days: Callable[[Device, str], list[str]] = lambda d, t: sorted(  # noqa: E731
        i["occurrence_date"] for i in d.app.table("items") if i["title"] == t)  # fmt: skip
    were = days(first, "Gym")
    assert were == days(second, "Choir") != []
    join(first, second)
    as_one([first, second])
    for title in ("Gym", "Choir"):
        assert [day for day in days(first, title) if day in were] == were


# ---- whatever each did before, and does after ----


class OnBoth(Pressed):
    """Random presses on two computers with one Google account. Each reads it and sends to it when it's awake; they
    hear of each other from when the second joins."""

    joined = False

    def meanwhile(self) -> None:
        if self.there_too and self.rng.random() < 0.15:
            self.in_google()
        d = self.rng.choice([self.b.laptop, self.b.phone])
        what = self.rng.choice(["says", "hears", "sends", "sends", "reads", "reads", "time"])
        self.log.append(f"  {'laptop' if d is self.b.laptop else 'phone'} {what}")
        if what == "says" and self.joined:
            d.post.send()
        elif what == "hears" and self.joined:
            d.post.hear(0)
        elif what == "sends":
            write_events(d.conn, d.app.now_utc, google=self.b.google)
        elif what == "reads":
            read_now(d, self.b.google)
        elif what == "time":
            self.later()


def for_a_while(pressed: OnBoth, presses: int) -> None:
    for _ in range(presses):
        pressed.press()
        for _ in range(pressed.rng.randint(0, 3)):
            pressed.meanwhile()


@pytest.mark.parametrize("bring", [True, False])
@pytest.mark.parametrize("seed", range(int(os.environ.get("FRIDAY_MANY_DEVICES", "12"))))
@pytest.mark.parametrize("there_too", [False, True], ids=["in Friday", "in Google too"])
def test_whatever_each_did_before_google_and_both_have_the_same(
    pair: tuple[Device, Device], monkeypatch: pytest.MonkeyPatch, seed: int, bring: bool, there_too: bool
) -> None:
    first, second = pair
    monkeypatch.setattr(numbers, "secrets", SimpleNamespace(randbelow=Random(seed).randrange))  # the same each time
    google = FakeGoogle({CLASSES: [lecture()], WORK: []})
    for d in pair:
        d.do("settings_set", key="gcal", value={"read": ["Classes", "Work"], "trusted": ["Classes", "Work"],
                                                "new_events_to": WORK})  # fmt: skip
    pressed = OnBoth(SimpleNamespace(laptop=first, phone=second, google=google), seed, there_too)
    for_a_while(pressed, 15)
    join(first, second, bring=bring)
    pressed.joined = True
    pressed.log.append("---- joined")
    for_a_while(pressed, 15)
    first.app.now_utc = second.app.now_utc = max(d.app.now_utc for d in pair)
    for _ in range(4):
        for d in pair:
            d.app.now_utc += 5
            write_events(d.conn, d.app.now_utc, google=google)
            read_now(d, google)
            for _ in range(3):
                for each in pair:
                    each.post.send()
                for each in pair:
                    each.post.hear(0)
    no = turned_down(pair)
    on = {name: sorted(as_listed([e for e in google.calendars_by_id[cid] if e["id"] not in no]), key=str)
          for name, cid in (("Classes", CLASSES), ("Work", WORK))}  # fmt: skip
    for d in pair:
        here: dict[str, list[Any]] = {"Classes": [], "Work": []}
        for i in d.app.table("items"):
            if i["when_kind"] == "fixed" and i["status"] == "todo":
                item = d.app.do("item", id=i["id"])["item"]
                here.setdefault(item["calendar"] or "", []).append((item["title"], item["start"], item["location"]))
        here.pop("", None)
        assert {k: sorted(v, key=str) for k, v in here.items()} == on, "\n".join(pressed.log)
    if bring:  # else what the second had is let go as it joins
        all_kept(pressed, pair)
    as_one(list(pair))
