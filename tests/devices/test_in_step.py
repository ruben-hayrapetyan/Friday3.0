"""Two or three devices of one person, each changed on its own: they end with the same week (devices/changes.py)."""

import os
import random
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import date
from pathlib import Path

import pytest

from friday.commands.backups import backup
from friday.core.items import FieldError, validate, would_create_cycle
from friday.core.numbers import EACH
from friday.core.rows import item_from_row
from friday.core.time import parse_utc, to_local
from friday.devices.changes import CHOSEN
from tests.commands.helpers import TZ
from tests.devices.devices import Device, as_it_says, as_sent, share, together, week
from tests.stress.random_worlds import build, change


@pytest.fixture
def two(tmp_path: Path) -> list[Device]:
    return together(tmp_path)


def add(device: Device, title: str, **more: object) -> int:
    return device.do("add", title=title, **{"duration_min": 60} | more)["item"]["id"]


def item(device: Device, item_id: int) -> dict:
    return dict(device.conn.execute("SELECT * FROM items WHERE id = ?", [item_id]).fetchone() or {})


def same(devices: list[Device]) -> None:
    first = week(devices[0])
    for d in devices:
        as_it_says(d)
        assert week(d) == first


def can_be(device: Device) -> None:
    """Every to-do is one Friday could have made: whole, and in no loop of waits or of projects."""
    waits: dict[int, set[int]] = defaultdict(set)
    inside: dict[int, set[int]] = defaultdict(set)
    for r in device.conn.execute("SELECT item_id, depends_on_id FROM dependencies"):
        waits[r[0]].add(r[1])
    for r in device.conn.execute("SELECT * FROM items WHERE user_id = 1"):
        if not r["series_id"]:  # random_worlds makes lunches due before they begin, by themselves too
            validate(item_from_row(dict(r)))
        if r["parent_id"]:
            inside[r["id"]].add(r["parent_id"])
    for edges in (waits, inside):
        for a, tos in edges.items():
            assert not any(would_create_cycle(edges, a, b) for b in tos)


def test_what_you_add_on_one_is_on_the_other(two: list[Device]) -> None:
    laptop, phone = two
    essay = add(laptop, "Essay", due="2026-10-23T17:00")
    milk = add(phone, "Milk")
    share(two)
    assert essay // EACH == 7 and milk // EACH == 8
    assert item(phone, essay)["title"] == "Essay" and item(laptop, milk)["title"] == "Milk"
    same(two)


def test_nothing_to_say_when_nothing_changed(two: list[Device]) -> None:
    add(two[0], "Essay")
    share(two)
    assert [d.tells() for d in two] == [[], []]  # what it heard isn't told on as its own


def test_two_parts_of_one_to_do_changed_apart_both_stay(two: list[Device]) -> None:
    laptop, phone = two
    essay = add(laptop, "Essay", due="2026-10-23T17:00")
    share(two)
    laptop.do("edit", id=essay, title="History essay")
    phone.do("edit", id=essay, duration_min=120)
    share(two)
    for d in two:
        assert (item(d, essay)["title"], item(d, essay)["duration_units"]) == ("History essay", 8)
        assert d.step.apart() == []
    same(two)


def test_the_same_part_changed_apart_the_later_stands_and_its_asked_about(two: list[Device]) -> None:
    """As drawn: "Your laptop said Friday, 5pm. Your phone, later, said Thursday, 11:59pm." """
    laptop, phone = two
    essay = add(laptop, "Essay", due="2026-10-26T17:00")
    share(two)
    laptop.do("edit", id=essay, due="2026-10-23T17:00")
    phone.later(10)
    phone.do("edit", id=essay, due="2026-10-22T23:59")
    share(two)
    for d in two:
        assert item(d, essay)["due_utc"] == "2026-10-23T03:59Z"
        (asked,) = d.step.apart()
        assert (asked.tbl, asked.part) == ("items", "when")
        assert (asked.stands.device, [o.device for o in asked.others]) == (8, [7])
    same(two)


def test_the_later_stands_however_late_its_heard(two: list[Device]) -> None:
    laptop, phone = two
    essay = add(laptop, "Essay")
    share(two)
    laptop.later(60)
    laptop.do("edit", id=essay, title="Later")
    phone.do("edit", id=essay, title="Earlier")
    phone.later(600)
    share(two)
    assert [item(d, essay)["title"] for d in two] == ["Later", "Later"]
    same(two)


@pytest.mark.parametrize("answerer", [0, 1])
def test_once_you_say_which_nothing_is_asked_on_either(two: list[Device], answerer: int) -> None:
    laptop, phone = two
    essay = add(laptop, "Essay", due="2026-10-26T17:00")
    share(two)
    laptop.do("edit", id=essay, due="2026-10-23T17:00")
    phone.do("edit", id=essay, due="2026-10-22T23:59")
    share(two)
    (asked,) = two[answerer].step.apart()
    two[answerer].step.decide(asked.tbl, asked.key, asked.part, asked.others[0].said, two[answerer].ms)
    share(two)
    assert [d.step.apart() for d in two] == [[], []]
    assert {item(d, essay)["due_utc"] for d in two} == {"2026-10-23T21:00Z" if asked.stands.device == 8 else
                                                        "2026-10-23T03:59Z"}  # fmt: skip
    same(two)


def test_saying_it_stands_as_it_is_ends_it_too(two: list[Device]) -> None:
    essay = add(two[0], "Essay")
    share(two)
    two[0].do("edit", id=essay, title="A")
    two[1].do("edit", id=essay, title="B")
    share(two)
    (asked,) = two[0].step.apart()
    two[0].step.decide(asked.tbl, asked.key, asked.part, asked.stands.said, two[0].ms)
    share(two)
    assert [d.step.apart() for d in two] == [[], []]
    same(two)


def test_changed_again_by_the_way_ends_it_too(two: list[Device]) -> None:
    essay = add(two[0], "Essay")
    share(two)
    two[0].do("edit", id=essay, title="A")
    two[1].do("edit", id=essay, title="B")
    share(two)
    two[1].do("edit", id=essay, title="C")
    share(two)
    assert [d.step.apart() for d in two] == [[], []]
    assert [item(d, essay)["title"] for d in two] == ["C", "C"]


def test_the_same_said_on_both_is_no_question(two: list[Device]) -> None:
    essay = add(two[0], "Essay")
    share(two)
    for d in two:
        d.do("done", id=essay)
    share(two)
    assert [d.step.apart() for d in two] == [[], []]
    assert item(two[0], essay)["status"] == "done"
    same(two)


def test_a_clock_thats_behind_still_has_the_last_word_when_its_last(two: list[Device]) -> None:
    laptop, phone = two
    phone.fast_min = -600
    essay = add(laptop, "Essay")
    share(two)
    laptop.do("edit", id=essay, title="First")
    share(two)
    phone.do("edit", id=essay, title="Second")
    share(two)
    assert [item(d, essay)["title"] for d in two] == ["Second", "Second"]
    assert [d.step.apart() for d in two] == [[], []]


def test_a_to_do_that_goes_takes_what_hangs_on_it(two: list[Device]) -> None:
    laptop, phone = two
    first = add(laptop, "Essay")
    made = laptop.app.results[-1].command_id
    share(two)
    phone.do("pin", id=first, start="2026-10-20T10:00")
    phone.do("start", id=first)
    laptop.do("undo", command_id=made)
    share(two)
    assert item(laptop, first) == item(phone, first) == {}
    assert [d.conn.execute("SELECT count(*) FROM pins").fetchone()[0] for d in two] == [0, 0]
    same(two)


def test_changed_later_than_it_went_its_back_whole(two: list[Device]) -> None:
    """Gone from the laptop, then given another day on the phone: nothing of yours is lost quietly."""
    laptop, phone = two
    essay = add(laptop, "Essay", notes="ch. 4", due="2026-10-26T17:00")
    made = laptop.app.results[-1].command_id
    share(two)
    laptop.do("undo", command_id=made)
    phone.later(5)
    phone.do("edit", id=essay, due="2026-10-23T17:00")
    phone.do("pin", id=essay, start="2026-10-20T10:00")
    share(two)
    for d in two:
        assert (item(d, essay)["notes"], item(d, essay)["due_utc"]) == ("ch. 4", "2026-10-23T21:00Z")
        assert d.conn.execute("SELECT count(*) FROM pins").fetchone()[0] == 1
        assert [a.part for a in d.step.apart()] == ["there"]
    same(two)


def test_a_settings_entries_changed_apart_both_stay(two: list[Device]) -> None:
    laptop, phone = two
    laptop.do("rule_add", text="No work after 9pm")
    phone.do("rule_add", text="No work on Sunday")
    share(two)
    names = [[r["name"] for r in d.app.do("settings")["rules"]] for d in two]
    assert names[0] == names[1] and len(names[0]) == len(set(names[0]))
    texts = " ".join(str(r) for r in two[0].app.do("rules"))
    assert "9pm" in texts and "Sunday" in texts
    same(two)


def test_a_setting_made_anew_after_it_went_has_only_whats_in_it_now(two: list[Device]) -> None:
    """A rule taken back with Undo, where it was the first you ever changed, takes the whole setting with it (25 Dec:
    the next rule brought it back)."""
    laptop, phone = two
    laptop.do("rule_add", text="no work after 10pm")
    share(two)
    laptop.do("undo", command_id=laptop.app.results[-1].command_id)
    share(two)
    assert phone.conn.execute("SELECT count(*) FROM settings WHERE key = 'rules'").fetchone()[0] == 0
    laptop.do("rule_add", text="no work on Saturdays")
    share(two)
    for d in two:
        yours = [r["name"] for r in d.app.do("settings")["rules"] if r["name"].startswith("you:")]
        assert yours == ["you:no-work-on-sat"]
    same(two)


def test_a_devices_own_settings_stay_its_own(two: list[Device]) -> None:
    laptop, phone = two
    laptop.do("settings_set", key="llm", value={"provider": "claude"})
    laptop.do("settings_set", key="clock", value="24h")
    share(two)
    settings = phone.app.do("settings")
    assert (settings["llm"]["provider"], settings["clock"]) == ("none", "24h")


# What one device finds out or is told by itself, or keeps of its own calendars, services and version
HERE = {
    "agent_tokens", "ai_command", "calendar_ahead", "client_reports", "config_keys", "config_stamp", "config_zone",
    "demo", "device_zone", "event_ratings", "event_ratings_retried", "gcal_publish", "generation",
    "google_calendars", "integrations_now", "iphone_link", "learned_energy", "learned_weights_since", "llm_usage",
    "local_models", "mac_calendars", "mac_events", "mac_plan_problem", "mac_reminders", "mac_sync_now", "mac_window",
    "meals_decided", "next_cold", "next_stability", "other_way", "phones", "planned_late", "problems", "provisional",
    "publish_failing", "repeats_day_start_from", "restored", "rule_clashes", "series_calendars", "server_problems",
    "set_aside_twins", "shortcuts_taken", "suggestions_restored", "sync_now", "tips_shown", "to_review",
    "update_checked", "update_later", "update_newer", "update_notes", "update_refused", "update_seen",
    "update_test_user",
}  # fmt: skip


def test_whatever_friday_keeps_is_said_to_travel_or_to_stay() -> None:
    """A new key that's neither would be a choice of yours one device never hears of."""
    code = "\n".join(p.read_text() for p in (Path(__file__).parents[2] / "src/friday").rglob("*.py"))
    named = r'kv_(?:get|set)\([^,()]+, *"([a-z_]+)"|"kv", *\{[^}]*"key": "([a-z_]+)"|^[A-Z_]+ = "([a-z_]+)"  # kv'
    found = {next(filter(None, m)) for m in re.findall(named, code, re.MULTILINE)}
    assert len(found) > 60
    assert found - CHOSEN - HERE == set()
    assert set() == CHOSEN & HERE


def test_a_repeat_is_one_repeat_made_ahead_by_each(two: list[Device]) -> None:
    laptop, phone = two
    laptop.do("series_add", title="Gym", duration_min=60, every="day")
    share(two)
    for d in two:
        d.later(3 * 1440)
        d.do("materialize")
    share(two)
    days = [r[0] for r in phone.conn.execute("SELECT occurrence_date FROM items WHERE title = 'Gym'")]
    assert len(days) == len(set(days)) > 7
    assert [d.step.apart() for d in two] == [[], []]
    same(two)


DID = {
    "done": lambda d, gym: d.do("done", id=gym),
    "skipped": lambda d, gym: d.do("skip", id=gym),
    "made longer": lambda d, gym: d.do("edit", id=gym, duration_min=90),
    "worked on": lambda d, gym: d.do("progress", id=gym, share=0.5),
    "locked": lambda d, gym: d.do("pin", id=gym, start="2026-10-30T10:00"),
    "timed": lambda d, gym: d.do("start", id=gym),
}


@pytest.mark.parametrize("did", DID)
@pytest.mark.parametrize("on", [0, 1])
def test_what_you_did_with_a_time_both_made_ahead_stays(two: list[Device], on: int, did: str) -> None:
    """Each makes a repeat's coming times by itself, so while apart both make the same one, of one number."""
    two[0].do("series_add", title="Gym", duration_min=60, every="day")
    share(two)
    for d in two:
        d.later(3 * 1440)
        d.do("materialize")
    day = two[on].conn.execute("SELECT max(occurrence_date) FROM items WHERE title = 'Gym'").fetchone()[0]
    of_the_day = "SELECT * FROM items WHERE title = 'Gym' AND occurrence_date = ?"
    mine = dict(two[on].conn.execute(of_the_day, [day]).fetchone())
    DID[did](two[on], mine["id"])
    mine = item(two[on], mine["id"])
    share(two)
    for d in two:
        assert [dict(r) for r in d.conn.execute(of_the_day, [day])] == [mine]
    hangs = {"worked on": "progress", "locked": "pins", "timed": "timer"}.get(did)
    if hangs:
        assert [d.conn.execute(f"SELECT count(*) FROM {hangs}").fetchone()[0] for d in two] == [1, 1]
    same(two)


@pytest.mark.parametrize("later", [0, 1])
def test_a_repeat_yet_to_begin_changed_on_both_has_its_times_as_it_stands(two: list[Device], later: int) -> None:
    two[0].do("series_add", title="Gym", start="2026-10-26T17:00", end="2026-10-26T18:00", every="day")
    share(two)
    first = item_of(two[0], "Gym")
    for d, at in ((two[1 - later], "18:00"), (two[later], "19:00")):
        d.later(5)
        two[later].later(5)
        d.do("series_edit", id=first["series_id"], from_date="2026-10-26", start=f"2026-10-26T{at}",
             end=f"2026-10-26T{int(at[:2]) + 1}:00")  # fmt: skip
    share(two)
    for d in two:
        found = d.conn.execute("SELECT occurrence_date, start_utc FROM items WHERE title = 'Gym'").fetchall()
        assert len({day for day, _ in found}) == len(found) > 5
        assert {f"{to_local(parse_utc(start), TZ):%H:%M}" for _, start in found} == {"19:00"}  # as said last
    same(two)


@pytest.mark.parametrize("to", ["2026-10-27", "2026-10-28"])
@pytest.mark.parametrize("back", [False, True])
def test_a_repeat_moved_by_a_day_moves_on_the_other(two: list[Device], to: str, back: bool) -> None:
    """Each time takes the day the next one has: written one at a time, two of them are on one day for a moment (25
    Dec: the other device could read none of it)."""
    laptop, phone = two
    day = "2026-10-26" if not back else to
    laptop.do("series_add", title="Gym", start=f"{day}T17:00", end=f"{day}T18:00", every="day")
    share(two)
    to = to if not back else "2026-10-26"
    laptop.do("edit", id=item_of(laptop, "Gym")["id"], start=f"{to}T17:00", end=f"{to}T18:00", from_date=day)
    share(two)
    days = [r[0] for r in phone.conn.execute("SELECT occurrence_date FROM items WHERE title = 'Gym' ORDER BY 1")]
    assert days[0] == to and len(set(days)) == len(days) > 5
    same(two)


def test_two_repeats_times_and_two_waits_trade_places(two: list[Device]) -> None:
    """Whatever can be there once only: each has taken what the other had."""
    laptop, phone = two
    laptop.do("series_add", title="Gym", start="2026-10-26T17:00", end="2026-10-26T18:00", every="day")
    a, b, c = (add(laptop, t) for t in "abc")
    laptop.do("depend", item_id=a, depends_on_id=b)
    laptop.do("depend", item_id=a, depends_on_id=c)
    share(two)
    gyms = [r["id"] for r in laptop.conn.execute("SELECT id FROM items WHERE title = 'Gym' ORDER BY id LIMIT 2")]
    waits = [r["id"] for r in laptop.conn.execute("SELECT id FROM dependencies ORDER BY id")]
    for tbl, column, (one, other) in (("items", "occurrence_date", gyms), ("dependencies", "depends_on_id", waits)):
        was = {r["id"]: r[column] for r in laptop.conn.execute(f"SELECT * FROM {tbl} WHERE id IN (?, ?)", [one, other])}
        kept = dict(laptop.conn.execute(f"SELECT * FROM {tbl} WHERE id = ?", [one]).fetchone())
        laptop.conn.execute("PRAGMA foreign_keys = OFF")
        laptop.conn.execute(f"DELETE FROM {tbl} WHERE id = ?", [one])
        laptop.conn.execute(f"UPDATE {tbl} SET {column} = ? WHERE id = ?", [was[one], other])
        kept[column] = was[other]
        laptop.conn.execute(f"INSERT INTO {tbl} ({', '.join(kept)}) VALUES ({', '.join('?' * len(kept))})",
                            [*kept.values()])  # fmt: skip
        laptop.conn.execute("PRAGMA foreign_keys = ON")
    laptop.step.say(laptop.ms)
    share(two)
    same(two)


def item_of(device: Device, title: str) -> dict:
    return dict(device.conn.execute("SELECT * FROM items WHERE title = ? ORDER BY id", [title]).fetchone())


def test_two_tags_given_one_name_apart_both_stay(two: list[Device]) -> None:
    laptop, phone = two
    a, b = (laptop.do("area_add", name=n)["id"] for n in ("Band", "Choir"))
    share(two)
    laptop.do("area_edit", id=a, name="Music")
    phone.do("area_edit", id=b, name="Music")
    share(two)
    assert sorted(r[0] for r in laptop.conn.execute("SELECT name FROM areas")) == ["Music", "Music 2"]
    same(two)
    share(two)
    assert [d.tells() for d in two] == [[], []]  # the name it's shown by isn't taken for a change


def test_two_tags_that_swap_names(two: list[Device]) -> None:
    laptop, phone = two
    a, b = (laptop.do("area_add", name=n)["id"] for n in ("Band", "Choir"))
    share(two)
    for at, name in ((a, "x"), (b, "Band"), (a, "Choir")):
        laptop.do("area_edit", id=at, name=name)
    share(two)
    assert dict(phone.conn.execute("SELECT id, name FROM areas").fetchall()) == {a: "Choir", b: "Band"}
    same(two)


def test_a_pin_heard_before_its_to_do_waits_for_it(tmp_path: Path) -> None:
    laptop, phone, tablet = devices = together(tmp_path, 3)
    essay = add(laptop, "Essay")
    made = laptop.tells()
    phone.hears(made)
    phone.do("pin", id=essay, start="2026-10-20T10:00")
    pinned = phone.tells()
    laptop.hears(pinned)
    tablet.hears(pinned)
    assert tablet.conn.execute("SELECT count(*) FROM pins").fetchone()[0] == 0
    tablet.hears(made)
    assert tablet.conn.execute("SELECT count(*) FROM pins").fetchone()[0] == 1
    share(devices)
    same(devices)


def test_a_backup_put_back_is_a_change_like_any(two: list[Device], tmp_path: Path) -> None:
    laptop, phone = two
    essay = add(laptop, "Essay")
    share(two)
    kept = backup(laptop.conn, tmp_path / "0" / "backups", 9, date(2026, 10, 19))
    laptop.do("edit", id=essay, title="Changed")
    milk = add(phone, "Milk")
    share(two)
    laptop.later(5)
    laptop.do("backup_restore", file=kept.name)
    share(two)
    assert [item(d, essay)["title"] for d in two] == ["Essay", "Essay"]
    assert [item(d, milk) for d in two] == [{}, {}]
    same(two)


@pytest.mark.parametrize("name", ["another", "touched_items_insert"])
def test_a_backup_with_a_trigger_that_isnt_fridays_is_refused(two: list[Device], tmp_path: Path, name: str) -> None:
    kept = backup(two[0].conn, tmp_path / "0" / "backups", 9, date(2026, 10, 19))
    with closing(sqlite3.connect(kept)) as conn:
        conn.execute(f"DROP TRIGGER IF EXISTS {name}")
        conn.execute(f"CREATE TRIGGER {name} AFTER INSERT ON items BEGIN DELETE FROM kv; END")
    with pytest.raises(FieldError, match="isn't a backup"):
        two[0].do("backup_restore", file=kept.name)


def test_a_table_made_anew_is_looked_over_and_watched_again(two: list[Device]) -> None:
    """A migration that rebuilds a table drops its triggers with it."""
    laptop, phone = two
    essay = add(laptop, "Essay")
    share(two)
    for what in ("insert", "update", "delete"):
        laptop.conn.execute(f"DROP TRIGGER touched_items_{what}")
    laptop.conn.execute("UPDATE items SET title = 'By the migration'")
    laptop.step.watch()
    laptop.step.say(laptop.ms)
    share(two)
    assert item(phone, essay)["title"] == "By the migration"
    laptop.do("edit", id=essay, title="By you")
    share(two)
    assert item(phone, essay)["title"] == "By you"


def test_two_that_wait_for_each_other_dont(two: list[Device]) -> None:
    """Each wait was fine on the device it was made on; together they'd be a loop, which no plan can keep."""
    laptop, phone = two
    essay, notes = add(laptop, "Essay"), add(laptop, "Notes")
    share(two)
    laptop.do("depend", item_id=essay, depends_on_id=notes)
    phone.later(5)
    phone.do("depend", item_id=notes, depends_on_id=essay)
    share(two)
    share(two)
    for d in two:
        assert [tuple(r) for r in d.conn.execute("SELECT item_id, depends_on_id FROM dependencies")] == [(notes, essay)]
    assert [d.tells() for d in two] == [[], []]
    same(two)


def test_two_projects_each_put_in_the_other_arent(two: list[Device]) -> None:
    laptop, phone = two
    a, b = add(laptop, "Move", preset="Project"), add(laptop, "Pack", preset="Project")
    share(two)
    laptop.do("edit", id=a, parent_id=b)
    phone.later(5)
    phone.do("edit", id=b, parent_id=a)
    share(two)
    share(two)
    for d in two:
        assert (item(d, a)["parent_id"], item(d, b)["parent_id"]) == (None, a)
    same(two)


@pytest.mark.parametrize("open_last", [False, True])
def test_a_due_date_and_no_end_said_apart_still_make_a_to_do(two: list[Device], open_last: bool) -> None:
    """A side project has no due date: what no to-do can be, none becomes by joining two that are fine."""
    laptop, phone = two
    song = add(laptop, "Song")
    share(two)
    (phone if open_last else laptop).later(5)
    laptop.do("edit", id=song, due="2026-10-23T17:00", firmness="hard")
    phone.do("edit", id=song, amount="open", duration_min=None, shape="split")
    share(two)
    for d in two:
        validate(item_from_row(item(d, song)))
        assert item(d, song)["amount"] == "open"
    same(two)


def test_a_newer_fridays_column_is_kept_for_it(two: list[Device]) -> None:
    laptop, phone = two
    essay = add(laptop, "Essay")
    told = [s._replace(said=s.said[:-1] + ',"mood":"good"}') if s.part == "title" else s for s in laptop.tells()]
    phone.hears(told)
    phone.do("edit", id=essay, title="History essay")
    (said,) = [s for s in phone.tells() if s.part == "title"]
    assert said.said == '{"mood":"good","title":"History essay"}'


# FRIDAY_MANY_DEVICES=300 tries that many: before a release, on debian
@pytest.mark.parametrize("seed", range(int(os.environ.get("FRIDAY_MANY_DEVICES", "12"))))
def test_any_changes_in_any_order_end_the_same(tmp_path: Path, seed: int) -> None:
    """Three devices, changed at random, their messages late, twice and in any order: one week in the end."""
    rng = random.Random(seed)
    devices = together(tmp_path, 3)
    monday = date(2026, 10, 19)
    build(devices[0], rng, monday, rng.choice(["light", "usual"]))
    share(devices)
    same(devices)
    devices[1].fast_min = rng.choice([0, -90, 45])
    on_the_way: list[tuple[Device, list]] = []
    for _ in range(45):
        d = rng.choice(devices)
        change(d, rng, monday)
        d.step.say(d.ms)
        if rng.random() < 0.5:
            told = d.tells()
            on_the_way += [(other, told) for other in devices if other is not d]
        if on_the_way and rng.random() < 0.6:
            to, told = on_the_way.pop(rng.randrange(len(on_the_way))) if rng.random() < 0.8 else rng.choice(on_the_way)
            to.hears(told)
            as_it_says(to)
            can_be(to)
        for other in devices:  # nobody's clock stands still
            other.app.now_utc = max(other.now, d.now - rng.choice([0, 0, 30]))
    rng.shuffle(on_the_way)
    for to, told in on_the_way:
        to.hears(told)
    share(devices)
    share(devices)
    same(devices)
    assert len({str(d.step.apart()) for d in devices}) == 1
    can_be(devices[0])
    for asked in devices[2].step.apart():
        devices[2].step.decide(asked.tbl, asked.key, asked.part, asked.others[0].said, devices[2].ms)
    share(devices)
    assert [d.step.apart() for d in devices] == [[], [], []]
    same(devices)
    assert to_local(devices[0].now, TZ).date() >= monday


def test_one_that_joins_late_has_it_all(tmp_path: Path) -> None:
    rng = random.Random(3)
    laptop, phone, tablet = together(tmp_path, 3)
    build(laptop, rng, date(2026, 10, 19), "light")
    share([laptop, phone])
    phone.do("add", title="Milk", duration_min=15)
    share([laptop, phone])
    tablet.hears(as_sent(phone.step.everything()))
    same([laptop, phone, tablet])
