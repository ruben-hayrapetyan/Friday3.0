"""Rows numbered by the device that makes them, so no two devices give one number to different things."""

from datetime import date
from pathlib import Path

import pytest

from friday.commands.backups import backup
from friday.commands.places import queue
from friday.commands.writer import Writer
from friday.core import numbers
from friday.core.db import connect
from friday.core.numbers import ALIKE, EACH, MOST_DEVICES, alike, begin, device, in_order, place_of
from friday.core.time import format_utc
from friday.devices.changes import TABLES
from tests.commands.helpers import App, new_app

TOO_BIG_FOR_A_PAGE = 2**53


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


@pytest.fixture
def two(tmp_path: Path) -> tuple[App, App]:
    for name in ("one", "other"):
        (tmp_path / name).mkdir()
    return new_app(tmp_path / "one"), new_app(tmp_path / "other")


def ids(app: App, table: str = "items") -> list[int]:
    return [r[0] for r in app.conn.execute(f"SELECT id FROM {table} WHERE user_id = 1 ORDER BY id")]


def add(app: App, title: str) -> int:
    return app.do("add", title=title, duration_min=30)["item"]["id"]


def test_a_friday_on_its_own_numbers_as_it_always_did(app: App) -> None:
    assert device(app.conn) is None
    assert [add(app, "one"), add(app, "two")] == [1, 2]
    assert app.table("numbered") == []


def test_a_device_with_a_number_starts_each_table_at_its_own(app: App) -> None:
    before = add(app, "from before")
    begin(app.conn, 7)
    assert device(app.conn) == 7
    assert [before, add(app, "one"), add(app, "two")] == [1, 7 * EACH + 1, 7 * EACH + 2]
    assert max(ids(app, "command_log")) < EACH  # its own list, not kept in step


def test_a_number_is_never_given_twice(app: App) -> None:
    begin(app.conn, 7)
    gone = add(app, "one")
    app.do("undo", command_id=app.results[-1].command_id)
    assert ids(app) == []
    assert add(app, "two") == gone + 1


def test_it_keeps_its_number(app: App) -> None:
    begin(app.conn, 7)
    with pytest.raises(ValueError, match="device 7"):
        begin(app.conn, 8)
    begin(app.conn, 7)
    assert device(app.conn) == 7


@pytest.mark.parametrize("number", [0, -1, MOST_DEVICES + 1])
def test_only_numbers_a_page_can_hold(app: App, number: int) -> None:
    with pytest.raises(ValueError, match="number"):
        begin(app.conn, number)


def test_the_highest_numbers_are_whole_in_a_page() -> None:
    last = alike("items", (2**40, "2179-06-05", 63))
    assert last is not None and (MOST_DEVICES + 1) * EACH <= ALIKE < last < TOO_BIG_FOR_A_PAGE
    assert alike("items", (1, "2199-12-31", 1)) is None  # numbered as anything else is
    assert all(ALIKE <= (alike("areas", (f"Tag {n}",)) or 0) < TOO_BIG_FOR_A_PAGE for n in range(500))


def test_a_repeats_times_are_numbered_the_same_on_every_device(two: tuple[App, App]) -> None:
    """Each device makes the days ahead by itself, so one day made on two devices has to be one."""
    for app, number in zip(two, (7, 8), strict=True):
        begin(app.conn, 5)  # the repeat itself comes from one device
        app.do("series_add", title="Gym", duration_min=60, every="day")
        app.conn.execute("DELETE FROM items")
        app.conn.execute("UPDATE kv SET value = ? WHERE key = 'device'", [str(number)])
        app.do("materialize")
    one, other = two
    assert ids(one, "series") == [5 * EACH + 1]
    assert len(ids(one)) > 3
    assert ids(one) == ids(other)
    assert min(ids(one)) >= ALIKE
    days = [r["occurrence_date"] for r in one.conn.execute("SELECT occurrence_date FROM items ORDER BY id")]
    assert days == sorted(days)  # what goes by number still goes by day


def test_the_same_tag_made_on_two_devices_is_one(two: tuple[App, App]) -> None:
    for app, number in zip(two, (7, 8), strict=True):
        begin(app.conn, number)
        app.do("area_add", name="School")
    assert ids(two[0], "areas") == ids(two[1], "areas")


def test_a_number_thats_taken_by_something_else_isnt_given(app: App) -> None:
    """School renamed to Work keeps its number; a new School gets another."""
    begin(app.conn, 7)
    school = app.do("area_add", name="School")["id"]
    app.do("area_edit", id=school, name="Work")
    again = app.do("area_add", name="School")["id"]
    assert again == 7 * EACH + 1 != school


def test_everything_your_devices_share_is_numbered(app: App) -> None:
    """A table with an `id` that devices keep in step has to be here, or two devices' rows would take one number."""
    keyed = {t for t in TABLES if "id" in {r[1] for r in app.conn.execute(f"PRAGMA table_info({t})")}}
    assert "cards" in keyed  # each is a suggestion's, by its number
    assert keyed - {"cards"} | {"suggestions"} == numbers.NUMBERED


def test_the_numbers_are_kept_when_friday_starts_again(app: App, tmp_path: Path) -> None:
    begin(app.conn, 7)
    first = add(app, "one")
    app.conn.close()
    app.conn = connect(tmp_path / "friday.db")
    assert add(app, "two") == first + 1


def test_going_back_to_a_backup_leaves_the_number_and_what_was_given(app: App, tmp_path: Path) -> None:
    begin(app.conn, 7)
    made = backup(app.conn, tmp_path / "backups", 9, date(2026, 10, 19))
    first = add(app, "one")
    app.do("backup_restore", file=made.name)
    assert device(app.conn) == 7
    assert ids(app) == []
    assert add(app, "two") == first + 1


# ---- which change to a calendar came later ----


@pytest.mark.parametrize("clocks", [(0, 0), (0, -7), (-7, 0), (0, 90)])
def test_a_change_to_a_calendar_comes_after_those_known_when_it_was_made(
    two: tuple[App, App], clocks: tuple[int, int]
) -> None:
    """Made in one minute, or by a device whose clock is behind: whichever device's number is higher (25 Dec: an event
    the phone wanted back after the laptop had deleted it from Google stayed deleted there)."""
    for app, number in zip(two, (7, 8), strict=True):
        begin(app.conn, number)
        app.do("add", title="Chess", when="fixed", start="2026-10-21T19:00", end="2026-10-21T20:00")
    made, now = [], two[0].now_utc
    for turn in (1, 0, 0, 1, 0, 1, 1):
        app = two[turn]
        item = ids(app)[0]
        queue(Writer(app.conn, 1), item, "save", format_utc(now + clocks[turn]))
        (row,) = (r for r in app.table("event_writes") if r["id"] not in made)
        made.append(row["id"])
        other = two[1 - turn]
        kept = row | {"item_id": ids(other)[0]}
        other.conn.execute(f"INSERT INTO event_writes ({', '.join(kept)}) VALUES ({', '.join('?' * len(kept))})",
                           [*kept.values()])  # fmt: skip
    for app in two:
        found = app.conn.execute(f"SELECT id FROM event_writes w ORDER BY {in_order('w')}")
        assert [r[0] for r in found] == made
        assert sorted(app.table("event_writes"), key=place_of) == [
            next(r for r in app.table("event_writes") if r["id"] == n) for n in made]  # fmt: skip


def test_changes_numbered_before_there_were_devices_come_before_the_others(two: tuple[App, App]) -> None:
    app, _ = two
    app.do("add", title="Chess", when="fixed", start="2026-10-21T19:00", end="2026-10-21T20:00")
    now = format_utc(app.now_utc)
    for _ in range(3):
        queue(Writer(app.conn, 1), 1, "save", now)
    begin(app.conn, 7)
    queue(Writer(app.conn, 1), 1, "save", now)
    found = [r[0] for r in app.conn.execute(f"SELECT id FROM event_writes w ORDER BY {in_order('w')}")]
    assert found == [1, 2, 3, 7 * EACH + 4]
