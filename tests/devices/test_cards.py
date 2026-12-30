"""What waits in the Inbox waits on every device (change 1): your laptop reads your mail, calendars and classes, and the
phone, a page, can't. What they suggest is shown and answered on the phone all the same, and the laptop writes down what
you said, so nothing is asked twice and nothing is made twice."""

import json
import os
import random
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from friday.commands.duplicates import set_aside_waiting
from friday.commands.suggesting import propose, write_raw
from friday.core.items import FieldError
from friday.planner.store import load_settings
from tests.devices.devices import as_it_says, week
from tests.devices.test_link import Around, Device, around, join, settled, share, two  # noqa: F401 (fixtures)

PS5 = {"title": "PS5", "preset": "Assignment", "due": "2026-10-23T17:00", "duration_min": 120}
FAIR = {"title": "Career fair", "preset": "Event", "start": "2026-10-20T15:00", "end": "2026-10-20T17:00"}


def read(device: Device, fields: dict[str, Any], command: str = "add", kind: str = "gmail", letter: str = "",
         content: str = "PS5 is due Friday at 5pm.", counted: str | None = None, **more: Any) -> int:  # fmt: skip
    """Something this device read, waiting in its Inbox. Another reading of one `letter` is of the same thing."""
    conn, name = device.conn, {"gmail": "Gmail", "ics": "Canvas", "gcal": "Work", "todoist": "Todoist"}[kind]
    found = conn.execute("SELECT id FROM sources WHERE kind = ?", [kind]).fetchone()
    source = found[0] if found else conn.execute(
        "INSERT INTO sources (kind, name, config) VALUES (?, ?, '{}')", [kind, name]).lastrowid  # fmt: skip
    conn.execute(
        "INSERT INTO raw_inputs (source_id, external_id, received_utc, content_hash, title, content, status, counted) "
        "VALUES (?, ?, '2026-10-19T12:00Z', 'h', ?, ?, 'extracted', ?) ON CONFLICT DO NOTHING",
        [source, letter or str(fields.get("title")), f"About {fields.get('title')}", content, counted],
    )
    (raw,) = conn.execute("SELECT id FROM raw_inputs WHERE source_id = ? AND external_id = ?",
                          [source, letter or str(fields.get("title"))]).fetchone()  # fmt: skip
    return propose(conn, 1, device.app.now_utc, raw, command, fields, **more)


def asked(device: Device) -> dict[str, dict[str, Any]]:
    return {s["input"]["title"]: s for s in device.ask("inbox")["suggestions"]}


def items(device: Device) -> dict[str, dict[str, Any]]:
    """Everything it has, by name: without numbers, which each device gives its own."""
    found = device.app.table("items")
    names = {r["id"]: r["title"] for r in found}
    out = {}
    for r in found:
        own = {k: v for k, v in r.items() if k not in ("id", "series_id", "created_utc", "updated_utc", "area_id")}
        tags = {a["id"]: a["name"] for a in device.app.table("areas")}
        waits = sorted(names[d["depends_on_id"]] for d in device.app.table("dependencies") if d["item_id"] == r["id"])
        row = own | {"parent_id": names.get(r["parent_id"]), "tag": tags.get(r["area_id"]), "waits": waits}
        out[f"{r['title']} {r['occurrence_date'] or ''}"] = row | {"repeats": r["series_id"] is not None}
    return out


def decided(device: Device) -> list[tuple[str, str]]:
    return sorted((r["status"], json.loads(r["input"]).get("title")) for r in device.app.table("suggestions"))


def as_one(devices: list[Device]) -> None:
    """Nothing is left to say, and every device has the same week and asks the same."""
    settled(devices)
    for d in devices[1:]:
        assert week(devices[0]) == week(d)
        assert set(asked(devices[0])) == set(asked(d))
    for d in devices:
        as_it_says(d)
        assert d.app.do("status")["suggestions"] == len(asked(d))


def test_a_change_that_names_nothing_is_weighed_too(two: list[Device]) -> None:  # noqa: F811
    """A change asked about, with no name in it, stopped the phone from reading the letter it came in (26 Dec)."""
    laptop, phone = two
    laptop.do("add", title="Career fair", when="fixed", start="2026-10-20T15:00", end="2026-10-20T17:00")
    settled(two)
    (fair,) = [i["id"] for i in laptop.app.table("items")]
    read(laptop, {"id": fair, "start": "2026-10-21T15:00", "end": "2026-10-21T17:00"}, "edit", "gcal", "fair")
    laptop.do("add", text="buy strings due fri ~1h")
    settled(two)
    for d in two:
        assert [s["input"]["id"] for s in d.ask("inbox")["suggestions"]] == [fair]
        assert "buy strings" in [i["title"] for i in d.app.table("items")]


# ---- what it shows ----


@pytest.mark.parametrize("kind", ["gmail", "ics", "gcal", "todoist"])
def test_the_phone_asks_what_the_laptop_does(two: list[Device], kind: str) -> None:  # noqa: F811
    laptop, phone = two
    event = json.dumps({"summary": "Career fair", "start": {"dateTime": "2026-10-20T15:00:00-04:00"},
                        "end": {"dateTime": "2026-10-20T17:00:00-04:00"}, "location": "Barton Hall"})  # fmt: skip
    read(laptop, FAIR, kind=kind, content=event if kind == "gcal" else "The fair is Tuesday at 3.",
         quotes={"start": "Tuesday at 3"}, confidence=0.8)  # fmt: skip
    read(laptop, PS5, kind=kind, batch="syllabus 1")
    settled(two)
    here, there = (d.ask("inbox") for d in two[::-1])
    assert here["suggestions"] == there["suggestions"] and len(here["suggestions"]) == 2
    (fair,) = [s for s in here["suggestions"] if s["input"]["title"] == "Career fair"]
    assert fair["source_kind"] == kind and fair["origin"] == "About Career fair" and fair["confidence"] == 0.8
    for d in two:
        assert d.app.do("status")["suggestions"] == 2
        assert [w["title"] for w in d.app.do("notifications")["waiting"]] == ["Career fair", "PS5"]


@pytest.mark.parametrize("kind", ["gmail", "gcal"])
@pytest.mark.parametrize("counts", [True, False])
def test_the_phone_says_what_accepting_would_change_too(
    two: list[Device], kind: str, counts: bool  # noqa: F811
) -> None:  # fmt: skip
    """The card on the phone couldn't say (26 Dec): it looked for it among what it read itself. An event of a calendar
    whose events you said take no time changes nothing there either."""
    laptop, phone = two
    if not counts:
        laptop.do("settings_set", key="busy", value={"calendars": {"Work": False}})
    laptop.do("add", title="Chess", when="fixed", start="2026-10-20T16:00", end="2026-10-20T18:00")
    laptop.do("add", title="Essay", due="2026-10-20T23:00", duration_min=600, preset="Assignment")
    fair = read(laptop, FAIR, kind=kind)
    settled(two)
    laptop.makes_its_plan()
    settled(two)
    here, there = (d.app.do("suggestion_effect", id=fair) for d in two[::-1])
    assert here == there and here["event"] is True
    assert [c["title"] for c in here["clashes"]] == (["Chess"] if counts or kind == "gmail" else [])
    moved = {"start": "2026-10-20T19:00", "end": "2026-10-20T20:00"}
    here, there = (d.app.do("suggestion_effect", id=fair, **moved) for d in two[::-1])
    assert here == there and here["clashes"] == []
    phone.do("suggestion_reject", id=fair)
    with pytest.raises(FieldError, match="no pending suggestion"):
        phone.app.do("suggestion_effect", id=fair)


def test_the_phones_open_page_hears_of_it(two: list[Device]) -> None:  # noqa: F811
    """Something new to answer, and one answered on the laptop, without opening the page again; and no new plan."""
    laptop, phone = two
    card = read(laptop, PS5)
    laptop.post.send()
    phone.told.clear()
    phone.post.hear(0)
    assert ("items.changed", {}) in phone.told and phone.made == 0
    laptop.do("suggestion_reject", id=card)
    laptop.post.send()
    phone.told.clear()
    phone.post.hear(0)
    assert ("items.changed", {}) in phone.told and asked(phone) == {}


def test_whats_not_asked_on_the_laptop_isnt_on_the_phone(two: list[Device]) -> None:  # noqa: F811
    """A repeating event's times wait in Settings, and what you have already is asked about nowhere."""
    laptop, phone = two
    read(laptop, FAIR, kind="gcal", batch="repeat:abc")
    laptop.do("add", title="PS5", preset="Assignment", due="2026-10-23T17:00", duration_min=60)
    read(laptop, PS5)
    set_aside_waiting(laptop.conn, load_settings(laptop.conn, 1), 1, laptop.app.now_utc, write_raw(laptop.conn))
    settled(two)
    assert asked(phone) == {} and phone.app.do("status")["suggestions"] == 0
    aside = [(s["title"], s["why"]) for s in phone.ask("inbox")["set_aside"]]
    assert aside == [("PS5", "You have PS5")] == [(s["title"], s["why"]) for s in laptop.ask("inbox")["set_aside"]]


def test_one_read_again_is_asked_as_its_said_now(two: list[Device]) -> None:  # noqa: F811
    laptop, phone = two
    first = read(laptop, PS5, letter="m1")
    settled(two)
    laptop.conn.execute("UPDATE suggestions SET status = 'superseded' WHERE id = ?", [first])
    read(laptop, PS5 | {"due": "2026-10-26T17:00"}, letter="m1")
    settled(two)
    assert asked(phone)["PS5"]["input"]["due"] == "2026-10-26T17:00"
    laptop.conn.execute("DELETE FROM sources")  # you disconnected it
    settled(two)
    assert asked(phone) == {} == asked(laptop)
    as_one(two)


# ---- accepted there, it's what it would be here ----


def nothing(d: Device) -> None:
    pass


def with_a_tag(d: Device) -> None:
    d.do("area_add", name="CHEM 2090")


def named_yours(d: Device) -> None:
    d.do("add", title="Chem PS5", preset="Assignment", due="2026-10-22T17:00", duration_min=60, notes="ask Ana")


def its_own(d: Device, **more: Any) -> None:
    """One you have that its source brought."""
    d.do("suggestion_accept", id=read(d, PS5 | more.pop("said", {}), letter="m1", **more))


def renamed_since(d: Device) -> None:
    its_own(d)
    d.do("edit", id=id_of(d, "PS5"), title="Problem set", notes="mine")


def from_todoist(d: Device) -> None:
    its_own(d, kind="todoist", said={"notes": "see the wiki"})


def from_todoist_with_notes(d: Device) -> None:
    from_todoist(d)
    d.do("edit", id=id_of(d, "PS5"), notes="see the wiki, and ask Ana")


def fair(d: Device) -> None:
    d.do("suggestion_accept", id=read(d, FAIR, kind="ics", letter="f"))


def fair_that_left(d: Device) -> None:
    d.do("suggestion_accept", id=read(d, FAIR, kind="gcal", letter="f"))
    d.do("add", title="Print resumes", duration_min=30, due="2026-10-20T15:00", preset="Exam prep")
    d.do("depend", item_id=id_of(d, "Career fair"), depends_on_id=id_of(d, "Print resumes"))
    gone = read(d, {"id": id_of(d, "Career fair"), "title": "Career fair"}, command="drop", kind="gcal", letter="f")
    d.do("suggestion_accept", id=gone)
    d.conn.execute("UPDATE items SET updated_utc = (SELECT updated_utc FROM items WHERE title = 'Career fair'), "
                   "status = 'dropped' WHERE title = 'Print resumes'")  # fmt: skip


def salsa(d: Device) -> None:
    d.do("suggestion_accept", id=read(d, SALSA, kind="ics", letter="s"))


def id_of(d: Device, title: str) -> int:
    return min(i["id"] for i in d.app.table("items") if i["title"] == title)


SALSA = {"title": "Salsa", "preset": "Event", "start": "2026-10-20T19:00", "end": "2026-10-20T21:00", "every": "week"}
SIZE = json.dumps({"size": {"pages": 6}})
CARDS: dict[str, tuple[Callable[[Device], None], Callable[[Device], dict[str, Any]], dict[str, Any]]] = {
    "a to-do": (nothing, lambda d: {"fields": PS5}, {}),
    "a to-do, with your edits": (nothing, lambda d: {"fields": PS5}, {"title": "PS 5", "due": "2026-10-24T12:00"}),
    "one of a course you have": (with_a_tag, lambda d: {"fields": PS5 | {"title": "CHEM 2090 PS5"}}, {}),
    "one whose instructions say its size": (
        nothing, lambda d: {"fields": {**PS5, "title": "Essay", "duration_min": None}, "counted": SIZE}, {}),
    "an event with no end": (nothing, lambda d: {"fields": FAIR | {"end": None}}, {}),
    "a calendar's event": (nothing, lambda d: {"fields": FAIR, "kind": "gcal"}, {}),
    "a link's repeat, under way": (
        nothing, lambda d: {"fields": SALSA | {"start": "2026-10-06T19:00", "end": "2026-10-06T21:00"}, "kind": "ics"},
        {}),
    "one that moves yours": (
        named_yours, lambda d: {"fields": PS5, "duplicate": id_of(d, "Chem PS5")}, {}),
    "a change to one it named": (
        its_own, lambda d: {"fields": {"id": id_of(d, "PS5"), "title": "PS5 (short)", "due": "2026-10-26T17:00"},
                            "command": "edit", "letter": "m1"}, {}),
    "a change to one you named": (
        renamed_since, lambda d: {"fields": {"id": id_of(d, "Problem set"), "title": "PS5 (short)",
                                             "due": "2026-10-26T17:00"}, "command": "edit", "letter": "m1"}, {}),
    "a to-do app's notes": (
        from_todoist, lambda d: {"fields": {"id": id_of(d, "PS5"), "title": "PS5", "notes": "see the site"},
                                 "command": "edit", "letter": "m1", "kind": "todoist"}, {}),
    "a to-do app's notes you added to": (
        from_todoist_with_notes, lambda d: {"fields": {"id": id_of(d, "PS5"), "title": "PS5", "notes": "see the site"},
                                            "command": "edit", "letter": "m1", "kind": "todoist"}, {}),
    "an event made all day there": (
        fair, lambda d: {"fields": {"id": id_of(d, "Career fair"), "title": "Career fair", "start": "2026-10-20T00:00",
                                    "end": "2026-10-21T00:00", "blocks_time": False, "free": False},
                         "command": "edit", "letter": "f", "kind": "ics"}, {}),
    "an event with another room": (
        fair, lambda d: {"fields": {"id": id_of(d, "Career fair"), "title": "Career fair", "location": "Barton Hall",
                                    "start": "2026-10-20T15:00", "end": "2026-10-20T17:00", "blocks_time": True},
                         "command": "edit", "letter": "f", "kind": "ics"}, {}),
    "an event canceled": (
        fair, lambda d: {"fields": {"id": id_of(d, "Career fair"), "title": "Career fair"}, "command": "drop",
                         "letter": "f", "kind": "ics"}, {}),
    "a link's repeat, canceled": (
        salsa, lambda d: {"fields": {"id": id_of(d, "Salsa"), "title": "Salsa"}, "command": "drop", "letter": "s",
                          "kind": "ics"}, {}),
    "a link's repeat, on other days": (
        salsa, lambda d: {"fields": SALSA | {"id": id_of(d, "Salsa"), "every": "tue,thu"}, "command": "edit",
                          "letter": "s", "kind": "ics"}, {}),
    "an event that left with its calendar": (
        fair_that_left, lambda d: {"fields": FAIR, "kind": "gcal", "letter": "f"}, {}),
}  # fmt: skip


@pytest.mark.parametrize("card", CARDS)
@pytest.mark.parametrize("bulk", [False, True])
def test_accepted_on_the_phone_its_what_it_would_be_on_the_laptop(
    around: Around,  # noqa: F811
    two: list[Device],  # noqa: F811
    card: str,
    bulk: bool,
) -> None:
    before, says, edits = CARDS[card]
    laptop, phone = two
    alone = around.device()  # a Friday that's the only one, which accepts it itself
    more = {"batch": "one 1"} if bulk else {}
    number = {}
    for d in (alone, laptop):
        before(d)
        said = says(d)
        number[d.step.device] = read(d, said.pop("fields"), **said, **more)
    settled(two)
    (shown,) = phone.ask("inbox")["suggestions"]
    if bulk:
        alone.do("batch_accept", batch="one 1", edits=edits)
        phone.do("batch_accept", batch="one 1", edits=edits)
    else:
        alone.do("suggestion_accept", id=number[alone.step.device], edits=edits)
        phone.do("suggestion_accept", id=shown["id"], edits=edits)
    assert items(phone) == items(alone)  # at once, with the laptop asleep
    assert asked(phone) == {}
    settled(two)
    assert items(laptop) == items(alone) and decided(laptop) == decided(alone)
    as_one(two)


# ---- the other answers ----


def test_turned_down_on_the_phone(two: list[Device]) -> None:  # noqa: F811
    """With its copies from elsewhere, and never asked again."""
    laptop, phone = two
    read(laptop, PS5)
    read(laptop, PS5, kind="todoist")
    settled(two)
    phone.do("suggestion_reject", id=asked(phone)["PS5"]["id"])
    assert asked(phone) == {}
    settled(two)
    assert asked(laptop) == {} and decided(laptop) == [("rejected", "PS5")] * 2
    read(laptop, PS5, letter="another")
    set_aside_waiting(laptop.conn, load_settings(laptop.conn, 1), 1, laptop.app.now_utc, write_raw(laptop.conn))
    as_one(two)
    assert asked(phone) == {}


def test_accepted_on_the_phone_its_copies_go(two: list[Device]) -> None:  # noqa: F811
    laptop, phone = two
    read(laptop, PS5)
    read(laptop, PS5, kind="todoist")
    settled(two)
    phone.do("suggestion_accept", id=phone.ask("inbox")["suggestions"][0]["id"])
    assert asked(phone) == {}
    as_one(two)
    assert sorted(s for s, _ in decided(laptop)) == ["accepted", "superseded"]


def test_asked_after_all_on_the_phone(two: list[Device]) -> None:  # noqa: F811
    """ "Add anyway": it isn't set aside again, on either."""
    laptop, phone = two
    laptop.do("add", title="PS5", preset="Assignment", due="2026-10-23T17:00", duration_min=60)
    read(laptop, PS5)
    aside = lambda d: set_aside_waiting(d.conn, load_settings(d.conn, 1), 1, d.app.now_utc, write_raw(d.conn))  # noqa: E731
    aside(laptop)
    settled(two)
    phone.do("suggestion_restore", id=phone.ask("inbox")["set_aside"][0]["id"])
    assert set(asked(phone)) == {"PS5"}
    settled(two)
    aside(laptop)
    aside(phone)
    as_one(two)
    assert set(asked(laptop)) == {"PS5"}
    phone.do("suggestion_accept", id=asked(phone)["PS5"]["id"])
    as_one(two)
    assert [i["title"] for i in laptop.app.table("items")] == ["PS5", "PS5"]


def test_what_cant_be_added_waits_on(two: list[Device]) -> None:  # noqa: F811
    laptop, phone = two
    read(laptop, PS5, batch="syllabus 1")
    read(laptop, PS5 | {"title": "PS6", "due": "2026-10-30T17:00"}, batch="syllabus 1",
         quotes={"doubt": "it doesn't say which Friday"})  # fmt: skip
    settled(two)
    out = phone.do("batch_accept", batch="syllabus 1")["result"]
    assert "PS6 waits for you" in out["message"] and out["waiting"] == [asked(phone)["PS6"]["id"]]
    as_one(two)
    assert set(asked(laptop)) == {"PS6"}


@pytest.mark.parametrize("answer", ["suggestion_accept", "suggestion_reject"])
@pytest.mark.parametrize("heard", [False, True])
def test_undone_its_asked_again(two: list[Device], answer: str, heard: bool) -> None:  # noqa: F811
    laptop, phone = two
    read(laptop, PS5)
    settled(two)
    log = phone.do(answer, id=asked(phone)["PS5"]["id"])["command_id"]
    if heard:
        settled(two)
        assert asked(laptop) == {}
    phone.do("undo", command_id=log)
    assert set(asked(phone)) == {"PS5"} and phone.app.table("items") == []
    as_one(two)
    assert set(asked(laptop)) == {"PS5"} and laptop.app.table("items") == []
    laptop.do("suggestion_accept", id=asked(laptop)["PS5"]["id"])
    as_one(two)
    assert [i["title"] for i in phone.app.table("items")] == ["PS5"]


# ---- answered on both, apart ----


@pytest.mark.parametrize("hears_first", [False, True])
@pytest.mark.parametrize("first", [0, 1])
@pytest.mark.parametrize("said", [("accept", "accept"), ("accept", "reject"), ("reject", "accept"),
                                  ("reject", "reject")])  # fmt: skip
@pytest.mark.parametrize("fields", [PS5, SALSA], ids=["to-do", "repeat"])
def test_answered_on_both_the_later_stands_and_its_there_once(
    two: list[Device],  # noqa: F811
    first: int,
    hears_first: bool,
    said: tuple[str, str],
    fields: dict[str, Any],
) -> None:
    read(two[0], fields)
    settled(two)
    title = fields["title"]
    for n, (d, answer) in enumerate(zip([two[first], two[1 - first]], said, strict=True)):
        d.app.now_utc += 5 * (n + 1)
        d.do(f"suggestion_{answer}", id=asked(d)[title]["id"])
    if hears_first:  # the laptop, woken, before it has said what it did itself
        two[1].post.send()
        two[0].post.hear(0)
    as_one(two)
    for d in two:
        there = [i for i in d.app.table("items") if i["title"] == title and i["status"] == "todo"]
        days = [i["occurrence_date"] for i in there]
        assert bool(there) == (said[1] == "accept") and len(set(days)) == len(days)
        assert fields is SALSA or len(there) == int(said[1] == "accept")
    assert decided(two[0]) == [(f"{said[1]}ed", title)]


@pytest.mark.parametrize("hears_first", [False, True])
@pytest.mark.parametrize("first", [0, 1])
@pytest.mark.parametrize("said", [("accept", "reject"), ("reject", "accept")])
def test_the_later_is_the_one_given_later_not_the_one_heard_of_later(
    two: list[Device],  # noqa: F811
    first: int,
    hears_first: bool,
    said: tuple[str, str],
) -> None:
    """Both asleep for an hour after you answered on them."""
    read(two[0], PS5)
    settled(two)
    for n, (d, answer) in enumerate(zip([two[first], two[1 - first]], said, strict=True)):
        d.app.now_utc += 5 * (n + 1)
        d.do(f"suggestion_{answer}", id=asked(d)["PS5"]["id"])
    for d in two:
        d.app.now_utc += 60
    if hears_first:
        two[1].post.send()
        two[0].post.hear(0)
    as_one(two)
    assert decided(two[0]) == [(f"{said[1]}ed", "PS5")]


@pytest.mark.parametrize("did", ["drop", "done", "edit", "all"])
@pytest.mark.parametrize("first", [0, 1])
def test_a_repeat_accepted_on_both_is_there_once_whatever_you_did_with_it_meanwhile(
    two: list[Device],  # noqa: F811
    first: int,
    did: str,
) -> None:
    """25 Dec: accepted on both apart, and its first time dropped on one of them, the repeat was there twice."""
    read(two[0], SALSA)
    settled(two)
    here = two[first]
    here.do("suggestion_accept", id=asked(here)["Salsa"]["id"])
    times = sorted((i["occurrence_date"], i["id"]) for i in here.app.table("items"))
    for _, of in times if did == "all" else times[:1]:
        here.do(*(("edit",) if did == "edit" else ("done",) if did == "done" else ("drop",)), id=of,
                **({"title": "Salsa, the first"} if did == "edit" else {}))  # fmt: skip
    there = two[1 - first]
    there.app.now_utc = here.app.now_utc = here.app.now_utc + 5
    there.do("suggestion_accept", id=asked(there)["Salsa"]["id"])
    as_one(two)
    for d in two:
        days = [i["occurrence_date"] for i in d.app.table("items") if i["status"] == "todo"]
        assert days and len(set(days)) == len(days)
        assert len([s for s in d.app.table("series") if s["active"]]) == 1


@pytest.mark.parametrize("on", [0, 1])
def test_accepted_on_one_and_undone_on_the_other_its_accepted(two: list[Device], on: int) -> None:  # noqa: F811
    """An Undo takes back what you did there, not what you did here."""
    read(two[0], PS5)
    settled(two)
    here, there = two[on], two[1 - on]
    here.do("suggestion_accept", id=asked(here)["PS5"]["id"])
    there.app.now_utc += 5
    log = there.do("suggestion_accept", id=asked(there)["PS5"]["id"])["command_id"]
    there.do("undo", command_id=log)
    as_one(two)
    assert asked(here) == {} and decided(two[0]) == [("accepted", "PS5")]
    assert [i["title"] for i in there.app.table("items") if i["status"] == "todo"] == ["PS5"]


def test_one_accepted_as_the_laptop_reads_it_again_is_there_once(two: list[Device]) -> None:  # noqa: F811
    """The due date moved meanwhile: what you accepted stays, and what's new of it is asked as a change to it."""
    laptop, phone = two
    first = read(laptop, PS5, letter="m1")
    settled(two)
    phone.do("suggestion_accept", id=asked(phone)["PS5"]["id"])
    laptop.app.now_utc += 5
    laptop.conn.execute("UPDATE suggestions SET status = 'superseded' WHERE id = ?", [first])
    read(laptop, PS5 | {"due": "2026-10-26T17:00"}, letter="m1")
    as_one(two)
    (item,) = [i for i in phone.app.table("items") if i["status"] == "todo"]
    assert asked(phone)["PS5"]["duplicate_of"] == item["id"]
    assert ("accepted", "PS5") in decided(laptop)  # your answer, not the laptop's setting it aside since
    phone.do("suggestion_accept", id=asked(phone)["PS5"]["id"])
    as_one(two)
    (item,) = [i for i in laptop.app.table("items") if i["status"] == "todo"]
    assert item["due_utc"] == "2026-10-26T21:00Z"


@pytest.mark.parametrize("fields", [PS5, SALSA, FAIR], ids=["to-do", "repeat", "event"])
def test_what_you_just_accepted_isnt_asked_again_by_a_reading_from_before(two: list[Device], fields: Any) -> None:  # noqa: F811
    """25 Dec: accepted on the phone as the laptop read its letter again, a repeat was asked about again on the phone
    until the laptop had heard, and accepted there it was there twice."""
    laptop, phone = two
    title = fields["title"]
    first = read(laptop, fields, letter="m1")
    settled(two)
    phone.do("suggestion_accept", id=asked(phone)[title]["id"])
    laptop.conn.execute("UPDATE suggestions SET status = 'superseded' WHERE id = ?", [first])
    read(laptop, fields | {"notes": "Bring a pen"}, letter="m1")
    laptop.post.send()
    phone.post.hear(0)
    assert asked(phone) == {}
    as_one(two)
    days = [i["occurrence_date"] for i in phone.app.table("items")]
    assert days and len(set(days)) == len(days)


def test_answered_as_its_source_went(two: list[Device]) -> None:  # noqa: F811
    laptop, phone = two
    read(laptop, PS5)
    settled(two)
    phone.do("suggestion_accept", id=asked(phone)["PS5"]["id"])
    laptop.conn.execute("DELETE FROM sources")
    as_one(two)
    assert [i["title"] for i in laptop.app.table("items")] == ["PS5"]


# ---- what it says, as you change things ----


@pytest.mark.parametrize("on", [0, 1])
def test_a_tag_renamed_or_a_kind_removed_is_in_what_waits(two: list[Device], on: int) -> None:  # noqa: F811
    laptop, phone = two
    laptop.do("area_add", name="Chem")
    laptop.do("kind_add", name="Checkup", like="Errand")
    read(laptop, PS5 | {"area": "Chem"})
    read(laptop, {"title": "Teeth", "preset": "Checkup", "due": "2026-10-23T17:00", "duration_min": 30})
    settled(two)
    two[on].do("area_edit", id=laptop.app.table("areas")[0]["id"], name="CHEM 2090")
    two[on].do("kind_remove", name="Checkup", move_to="Errand")
    for d in (two[on], *two):
        assert asked(d)["PS5"]["input"]["area"] == "CHEM 2090" and asked(d)["Teeth"]["input"]["preset"] == "Errand"
        settled(two)
    phone.do("suggestion_accept", id=asked(phone)["PS5"]["id"])
    as_one(two)
    assert [a["name"] for a in laptop.app.table("areas")] == ["CHEM 2090"]


@pytest.mark.parametrize("on", [0, 1])
def test_a_tag_renamed_is_in_what_waits_in_settings_too(two: list[Device], on: int) -> None:  # noqa: F811
    """A repeating event's times aren't in the Inbox, so your other devices have no card of them."""
    laptop = two[0]
    laptop.do("area_add", name="Chem")
    read(laptop, FAIR | {"area": "Chem"}, kind="gcal", batch="repeat:abc")
    settled(two)
    two[on].do("area_edit", id=laptop.app.table("areas")[0]["id"], name="CHEM 2090")
    settled(two)
    (waits,) = laptop.app.table("suggestions")
    assert json.loads(waits["input"])["area"] == "CHEM 2090"


@pytest.mark.parametrize("on", [0, 1])
@pytest.mark.parametrize("answer", ["suggestion_accept", "suggestion_reject"])
def test_gone_back_to_before_you_answered_its_asked_again(two: list[Device], on: int, answer: str) -> None:  # noqa: F811
    """On whichever device you go back, as on a Friday that's the only one."""
    laptop, there = two[0], two[on]
    read(laptop, PS5)
    settled(two)
    kept = Path(there.page.chosen())
    kept.write_bytes(Path(there.page.to_save()).read_bytes())
    two[1 - on].do(answer, id=asked(two[1 - on])["PS5"]["id"])
    read(laptop, FAIR)
    settled(two)
    there.app.now_utc += 5
    there.do("backup_restore", file=kept.name)
    as_one(two)
    assert "PS5" in asked(laptop) and [i["title"] for i in laptop.app.table("items")] == []
    assert ("Career fair" in asked(laptop)) == (there is not laptop)  # the laptop reads it again at its next reading
    two[1].do("suggestion_accept", id=asked(two[1])["PS5"]["id"])
    as_one(two)
    assert [i["title"] for i in laptop.app.table("items") if i["status"] == "todo"] == ["PS5"]


def test_what_you_answered_long_ago_isnt_kept_twice(two: list[Device]) -> None:  # noqa: F811
    laptop, phone = two
    read(laptop, PS5)
    settled(two)
    phone.do("suggestion_accept", id=asked(phone)["PS5"]["id"])
    settled(two)
    assert len(phone.app.table("cards")) == 1  # an Undo puts it back
    for d in two:
        d.app.now_utc += 31 * 1440
    laptop.do("add", title="Milk", duration_min=15)
    settled(two)
    assert phone.app.table("cards") == laptop.app.table("cards") == []
    assert decided(laptop) == [("accepted", "PS5")]


def test_a_friday_on_its_own_tells_nobody(around: Around) -> None:  # noqa: F811
    alone = around.device()
    read(alone, PS5)
    alone.do("suggestion_accept", id=asked(alone)["PS5"]["id"])
    alone.makes_its_plan()
    assert alone.app.table("cards") == []


@pytest.mark.parametrize("on", [0, 1])
def test_one_whose_suggestions_had_small_numbers(around: Around, on: int) -> None:  # noqa: F811
    """What waited before your laptop had other devices."""
    laptop, phone = around.device(), around.device()
    read(laptop, PS5)
    laptop.conn.execute("UPDATE suggestions SET id = 1")
    for d in (laptop, phone):
        d.makes_its_plan()
    join(laptop, phone)
    settled([laptop, phone])
    assert asked(phone)["PS5"]["id"] == 1
    [laptop, phone][on].do("suggestion_accept", id=1)
    as_one([laptop, phone])
    assert [i["title"] for i in phone.app.table("items")] == ["PS5"]


def test_a_third_device_answers_too(around: Around) -> None:  # noqa: F811
    laptop, phone, tablet = devices = [around.device() for _ in range(3)]
    for d in devices:
        d.makes_its_plan()
    join(laptop, phone, tablet)
    read(laptop, PS5)
    read(laptop, FAIR)
    as_one(devices)
    tablet.do("suggestion_accept", id=asked(tablet)["PS5"]["id"])
    phone.do("suggestion_reject", id=asked(phone)["Career fair"]["id"])
    as_one(devices)
    assert asked(laptop) == {} and [i["title"] for i in phone.app.table("items")] == ["PS5"]


def test_two_computers_that_read_one_mailbox_ask_once(two: list[Device]) -> None:  # noqa: F811
    laptop, desktop = two
    for d in two:
        read(d, PS5)
    settled(two)
    for d in two:
        set_aside_waiting(d.conn, load_settings(d.conn, 1), 1, d.app.now_utc, write_raw(d.conn))
    as_one(two)
    assert len(laptop.ask("inbox")["suggestions"]) == 1
    desktop.do("suggestion_accept", id=asked(desktop)["PS5"]["id"])
    as_one(two)
    assert len([i for i in laptop.app.table("items") if i["status"] == "todo"]) == 1
    assert [d.ask("inbox")["suggestions"] for d in two] == [[], []]


# ---- whatever you press ----


SEEDS = range(int(os.environ.get("FRIDAY_MANY_DEVICES", "20")))


@pytest.mark.parametrize("seed", SEEDS)
def test_whatever_you_answer_wherever_its_asked_and_made_once(two: list[Device], seed: int) -> None:  # noqa: F811
    r, laptop, count = random.Random(seed), two[0], 0
    for _ in range(14):
        d = r.choice(two)
        d.app.now_utc += r.randrange(0, 4)
        waiting = d.ask("inbox")["suggestions"]
        did = r.choice(["read", "again", "accept", "accept", "reject", "undo", "share", "hears", "aside", "drop"])
        if did == "read":
            count += 1
            title = f"Reading {'abcdefghijklmnop'[count]}"  # by letters: work of one name and another number is another
            read(laptop, r.choice([PS5, FAIR, SALSA]) | {"title": title}, kind=r.choice(["gmail", "ics"]))
        elif did == "again" and (own := asked(laptop)):
            one = r.choice(sorted(own.values(), key=lambda s: s["id"]))
            laptop.conn.execute("UPDATE suggestions SET status = 'superseded' WHERE id = ?", [one["id"]])
            read(laptop, one["input"] | {"notes": f"as of {count}"}, letter=one["input"]["title"],
                 kind=one["source_kind"], command=one["command"], duplicate=one["duplicate_of"])  # fmt: skip
        elif did in ("accept", "reject") and waiting:
            press(d, f"suggestion_{did}", id=r.choice(waiting)["id"])
        elif did == "drop" and (there := [i for i in d.app.table("items") if i["status"] == "todo"]):
            press(d, "drop", id=r.choice(there)["id"])
        elif did == "undo":
            press(d, "undo")
        elif did == "aside":
            set_aside_waiting(d.conn, load_settings(d.conn, 1), 1, d.app.now_utc, write_raw(d.conn))
        elif did == "share":
            share(two)
        elif did == "hears":  # one that hears before it has said what was done on it
            other = two[1 - two.index(d)]
            other.post.send()
            d.post.hear(0)
    latest = max(d.app.now_utc for d in two)
    for d in two:
        d.app.now_utc = latest
    as_one(two)
    there = [(i["title"], i["occurrence_date"]) for i in laptop.app.table("items") if i["status"] == "todo"]
    assert len(there) == len(set(there)), there  # nothing is made twice
    made = {t for t, _ in there}
    assert not made & {t for t, s in asked(laptop).items() if s["duplicate_of"] is None and s["command"] == "add"}


def press(device: Device, command: str, **payload: Any) -> None:
    status, said = device.page.answer("POST", f"/api/c/{command}", json.dumps(payload), {})
    assert status in (200, 409, 422), (command, status, said)


def test_a_card_thats_gone_says_so(two: list[Device]) -> None:  # noqa: F811
    with pytest.raises(FieldError):
        two[1].app.do("suggestion_accept", id=12345)
