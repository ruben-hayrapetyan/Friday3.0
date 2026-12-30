"""Every number of a row moves with it, wherever Friday wrote it down (devices/renumber.py)."""

import contextlib
import json
import re
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from friday.commands.registry import REGISTRY, run
from friday.core import numbers
from friday.core.db import transaction
from friday.core.items import FieldError
from friday.core.numbers import NUMBERED
from friday.devices import renumber
from tests.commands.helpers import App, new_app
from tests.commands.test_registry import SAMPLES

# Each table's numbers begin at a mark of its own, so one that's written down anywhere is known for what it is
FIRST = 911_000_000
MARKED = {table: FIRST + at * 1_000_000 for at, table in enumerate(sorted(NUMBERED))}
MARK = re.compile(r"(?<!\d)(9\d{8})(?!\d)")
NOT_ITS_NUMBERS = {"among", "numbered", "sqlite_sequence", "in_step", "touched"}


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> App:
    was = numbers.number_for

    def marked(conn: sqlite3.Connection, table: str, values: Any, read: int | None = None) -> int | None:
        number = was(conn, table, values, read)
        if number is not None or table not in NUMBERED or values.get("id") is not None:
            return number
        given = conn.execute("SELECT last FROM numbered WHERE tbl = ?", [table]).fetchone()
        last = given[0] if given else MARKED[table]
        numbers.keep_last(conn, table, last + 1)
        return last + 1

    for module in ("friday.core.numbers", "friday.commands.writer", "friday.commands.suggesting"):
        monkeypatch.setattr(f"{module}.number_for", marked)
    return new_app(tmp_path)


def marks(value: Any, where: str) -> list[str]:
    """Where in a value a marked number is, by whose it is."""
    if isinstance(value, dict):
        found = [m for k in value for m in marks(str(k), f"{where}.*")]
        return found + [m for k, v in value.items() for m in marks(v, f"{where}.{'*' if MARK.search(str(k)) else k}")]
    if isinstance(value, list):
        return [m for v in value for m in marks(v, f"{where}[]")]
    if isinstance(value, str) and value[:1] in ("{", "["):
        return marks(json.loads(value), where)
    if isinstance(value, bool) or not isinstance(value, int | str):
        return []
    tables = sorted(MARKED, key=lambda t: MARKED[t])
    return [f"{where}: {tables[at]}" for n in MARK.findall(str(value))
            if (at := (int(n) - FIRST) // 1_000_000) < len(tables)]  # fmt: skip


def left(conn: sqlite3.Connection) -> set[str]:
    found = set()
    for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        if table in NOT_ITS_NUMBERS:
            continue
        for row in conn.execute(f"SELECT * FROM {table}").fetchall():
            row = dict(row)
            name = f"{table}[{row['key']}]" if table in ("kv", "settings") else table
            found |= {m for c, v in row.items() for m in marks(v, f"{name}.{c}")}
    return found


def as_one_of_several(app: App) -> dict[tuple[str, int], int]:
    """Its numbers, as those of a device; which became which."""
    conn = app.conn
    conn.execute("DELETE FROM numbered")
    numbers.begin(conn, 7)
    move = renumber.Anew(conn)
    conn.execute("BEGIN")
    renumber.renumber(conn, move)
    move.keep()
    conn.execute("COMMIT")
    assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    return move.now


def all_there_is(conn: sqlite3.Connection) -> dict[str, list[str]]:
    """Every row, as text."""
    out = {}
    for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        if table not in NOT_ITS_NUMBERS:
            found = conn.execute(f"SELECT * FROM {table}").fetchall()
            out[table] = [json.dumps({c: read(v) for c, v in dict(row).items()}) for row in found]
    return out


def read(value: Any) -> Any:
    """A column's value, with the JSON in it, and in that, taken out of its text."""
    if isinstance(value, str) and value[:1] in ("{", "["):
        value = json.loads(value)
    if isinstance(value, dict):
        return {k: read(v) for k, v in value.items()}
    return [read(v) for v in value] if isinstance(value, list) else value


def answers(app: App) -> dict[str, str]:
    """What the pages show, by every question that needs nothing given."""
    out = {}
    for name in QUESTIONS:
        with contextlib.suppress(FieldError, ValidationError, KeyError, ValueError):  # what it needs isn't there
            out[name] = json.dumps(run(app.conn, name, {}, now_utc=app.now_utc).result, default=dumped)
    return out


def dumped(model: Any) -> Any:
    return model.model_dump() if hasattr(model, "model_dump") else str(model)


# But whether an answer is worked out ahead, one drawn by lot (from what the week is, its numbers too), and one that
# cuts the log's lines short
NOT_ALIKE = {"backups", "whatif_ready", "other_ways", "diagnose"}
QUESTIONS = sorted(name for name, spec in REGISTRY.items() if not spec.mutates and name not in NOT_ALIKE)


@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_every_number_moves_and_nothing_else_does(app: App, name: str) -> None:
    given = SAMPLES[name](app)
    app.full(name, payload=given, provisional=name != "learn_module")  # its sample's learned map isn't a whole one
    # a suggestion the sample wrote itself, past the marks
    renumber.renumber(app.conn, lambda table, n: n if n >= FIRST or n < 1 else MARKED[table] + 500_000 + n)
    said, before = answers(app), all_there_is(app.conn)
    now = {str(old): str(new) for (_, old), new in as_one_of_several(app).items()}
    moved = lambda text: MARK.sub(lambda m: now[m[1]], text)  # noqa: E731
    assert left(app.conn) == set()
    for table, there in all_there_is(app.conn).items():
        assert sorted(there) == sorted(map(moved, before[table])), table
    after = answers(app)
    for question in said:
        assert after[question] == moved(said[question]), question


@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_an_undo_after_is_of_the_same_things(app: App, name: str) -> None:
    given = SAMPLES[name](app)
    done = app.full(name, payload=given, provisional=False)
    as_one_of_several(app)
    app.do("undo", command_id=done.command_id)
    assert left(app.conn) == set()
    assert not app.conn.execute("PRAGMA foreign_key_check").fetchall()


# ---- one of each place a number is kept in, by hand: what no command's sample reaches ----

ITEM, SERIES, PIN, AREA, SUGGESTION, PROGRESS = (str(MARKED[t] + 1) for t in (
    "items", "series", "pins", "areas", "suggestions", "progress"))  # fmt: skip
KEPT = {
    "archived_projects": f'{{"{ITEM}": {{"steps": [{ITEM}], "rules": [{{"name": "you:project:{ITEM}:early", '
                         f'"scope": {{"project": ["{ITEM}"]}}}}]}}}}',
    "asks_later": f'{{"length:{ITEM}": "4", "suggestion:{SUGGESTION}": "1", "lock:{PIN}": "1", '
                  f'"decision:lock:{PIN}": "1", '
                  f'"decision:lock:-{ITEM}": "1", "decision:length:{ITEM}": "2", "durations": "8"}}',
    "brought_in": f'{{"7": {{"{ITEM}": {{"from": "Canvas"}}}}}}',
    "conflicts_answered": f'{{"length:{ITEM}": "90", "weight:you:project:{ITEM}:early": "3"}}',
    "event_holds": f'{{"{ITEM}": {ITEM}}}',
    "event_holds_loose": f"[{ITEM}]",
    "events_going": f"[{ITEM}]",
    "events_kept": f"[{ITEM}]",
    "events_skipped": f"[{ITEM}]",
    "events_through": f"[{ITEM}]",
    "friction": f'[{{"item_id": {ITEM}, "why": "stuck"}}]',
    "friday_only_events": f"[{ITEM}]",
    "late_accepted": f'{{"{ITEM}": "2026-10-21"}}',
    "locks_kept": f'{{"{ITEM}@2026-10-19T14:00Z": 1, "{ITEM}@event:{ITEM}": 1}}',
    "not_duplicates": f"[[{ITEM}, {ITEM}]]",
    "ongoing_projects": f'{{"{SERIES}": {{"rhythm_days": 2}}}}',
    "order_choices": f'[{{"chose": {ITEM}, "over": {ITEM}, "at": "2026-10-19T14:00Z"}}]',
    "planned_late": f'{{"{ITEM}": "2026-10-19T14:00Z"}}',
    "pointless_archived": f'{{"{ITEM}": {{"title": "Essay"}}}}',
    "project_options": f'{{"{ITEM}": {{"pacing": "early"}}}}',
    "project_order": f'{{"{ITEM}": [{ITEM}]}}',
    "project_rest": f'{{"{ITEM}": {ITEM}, "0": 0}}',
    "provisional": f'{{"generation": 4, "blocks": [[{ITEM}, 29000000, 29000060, false, 0]]}}',
    "rule_readings": f'{{"you:project:{ITEM}:early": {{"text": "early"}}}}',
    "rules_held": f'["you:project:{ITEM}:early"]',
    "rules_learned_free": f'["you:project:{ITEM}:early"]',
    "series_calendars": f'{{"{SERIES}": "Classes@group"}}',
    "set_aside_twins": f'{{"{SUGGESTION}": {SUGGESTION}}}',
    "step_waits": f'{{"{ITEM}": [{ITEM}]}}',
    "steps_any_time": f"[{ITEM}]",
    "suggestions_restored": f"[{SUGGESTION}]",
    "to_review": f"[{ITEM}]",
}  # fmt: skip
SET = {
    "exam_focus_each": f'{{"{ITEM}": 2}}',
    "rules": f'[{{"name": "you:project:{ITEM}:early", "scope": {{"project": ["{ITEM}"]}}}}, '
    '{"name": "late", "scope": null}]',
}
IN_COLUMNS = {
    ("cards", "input"): f'{{"id": {ITEM}, "title": "Lecture"}}',
    ("cards", "origin"): f'{{"back": {{"items": [{ITEM}], "alert": 10}}}}',
    ("comparisons", "plan_a"): f'{{"blocks": [{{"item_id": {ITEM}}}]}}',
    ("comparisons", "plan_b"): f'{{"blocks": [{{"item_id": {ITEM}}}]}}',
    ("comparisons", "features_a"): f'{{"rules": {{"you:project:{ITEM}:early": 2}}}}',
    ("comparisons", "features_b"): f'{{"rules": {{"you:project:{ITEM}:early": 2}}}}',
    ("completions", "item_id"): int(ITEM),
    ("plans", "report"): f'{{"late_hours": {{"{ITEM}": 1.5}}, "conflicts": [{{"item_id": {ITEM}, "pin_id": -{ITEM}}}, '
                         f'{{"item_id": {ITEM}, "pin_id": {PIN}}}], "waiting": {{"{ITEM}": {ITEM}}}}}',
    ("progress", "block_key"): f"T{ITEM}@2026-10-19T14:00Z",
    ("raw_inputs", "counted"): f'{{"told": [{ITEM}]}}',
    ("series", "template"): f'{{"title": "Gym", "area_id": {AREA}, "parent_id": {ITEM}}}',
    ("series", "stopped_items"): f"[{ITEM}]",
    ("series", "ended_items"): f"[{ITEM}]",
    ("source_writes", "item_id"): int(ITEM),
    ("sources", "config"): f'{{"held": [{ITEM}], "removed": [{ITEM}], '
                           f'"put_away": {{"items": [{ITEM}], "series": [{SERIES}]}}}}',
    ("suggestions", "input"): f'{{"id": {ITEM}, "start": "2026-10-19T14:00"}}',
    ("vacation_ticks", "item_id"): int(ITEM),
    ("vacation_ticks", "progress_id"): int(PROGRESS),
    ("vacations", "pause"): f'{{"tags": ["CS"], "series_kept": [{SERIES}]}}',
}  # fmt: skip


def test_each_place_has_an_example() -> None:
    assert set(KEPT) == set(renumber.KV)
    assert set(SET) == set(renumber.SETTINGS)
    assert set(IN_COLUMNS) == {(table, column) for table, shapes in renumber.COLUMNS.items() for column in shapes}


@pytest.mark.parametrize(
    "place", [("kv", k) for k in KEPT] + [("settings", k) for k in SET] + list(IN_COLUMNS), ids=".".join
)
def test_a_number_kept_there_moves(app: App, place: tuple[str, str]) -> None:
    table, name = place
    said = (KEPT | SET).get(name) if table in ("kv", "settings") else IN_COLUMNS[table, name]
    row = {"key": name, "value": said} if table in ("kv", "settings") else {"command": "edit", name: said}
    now = {t: MARKED[t] + 70_000_000 for t in MARKED}  # each table's own way, so one taken for another's shows
    move = lambda of, n: n - MARKED[of] + now[of] if n > MARKED[of] else n  # noqa: E731
    moved = renumber.Places(app.conn).moved(table, row, move)
    kinds = sorted(MARKED, key=lambda t: MARKED[t])
    assert json.dumps(moved) == MARK.sub(
        lambda m: str(int(m[1]) - FIRST + now[kinds[0]]), json.dumps(row)) != json.dumps(row)  # fmt: skip


def test_both_had_it_and_its_there_once() -> None:
    """A list with both, or two things said of one: what's said of the one that stays, stays."""
    theirs = lambda _, n: {12: 5}.get(n, n)  # noqa: E731
    assert renumber.KV["events_kept"]([12, 5, 7], theirs) == [5, 7]
    assert renumber.KV["events_kept"]([5, 7, 7], theirs) == [5, 7, 7]  # as it was
    assert renumber.KV["late_accepted"]({"12": "ours", "5": "theirs", "7": "x"}, theirs) == {"5": "theirs", "7": "x"}
    assert renumber.KV["late_accepted"]({"5": "theirs", "12": "ours"}, theirs) == {"5": "theirs"}
    assert renumber.KV["late_accepted"]({"9": "a", "12": "ours", "7": "x"}, theirs) == {"9": "a", "5": "ours", "7": "x"}
    rule = lambda n, whose: {"name": f"you:project:{n}:max", "whose": whose}  # noqa: E731
    for has in ([rule(5, "theirs"), rule(12, "ours")], [rule(12, "ours"), rule(5, "theirs")]):
        assert renumber.SETTINGS["rules"]([{"name": "late"}, *has], theirs) == [{"name": "late"}, rule(5, "theirs")]
    assert renumber.SETTINGS["rules"]([rule(12, "ours"), {"name": "late"}], theirs) == [
        rule(5, "ours"),
        {"name": "late"},
    ]


# 26 Dec: 38 seconds with a year of the user's plans: for every to-do, each block of every plan was read.
def test_a_to_do_takes_no_longer_with_a_year_of_plans(tmp_path: Path) -> None:
    def steps(todos: int, blocks: int) -> int:
        path = tmp_path / f"{todos} {blocks}"
        path.mkdir()
        app = new_app(path)
        first = [app.do("add", text=f"essay {n} ~1h")["item"]["id"] for n in range(todos)][0]
        app.conn.execute("DELETE FROM plans")
        plan = app.conn.execute(
            "INSERT INTO plans (created_utc, generation, reason, status, stage_values, solve_seconds, report) "
            "VALUES ('2026-10-01T00:00Z', 0, '', 'replaced', '{}', 0, '{}')"
        ).lastrowid
        app.conn.executemany(
            "INSERT INTO blocks (plan_id, item_id, start_utc, end_utc, cost) VALUES (?, ?, ?, '', '{}')",
            [[plan, first, str(n)] for n in range(blocks)],
        )
        numbers.begin(app.conn, 77)
        taken = [0]
        app.conn.set_progress_handler(lambda: taken.__setitem__(0, taken[0] + 1), 10)
        with transaction(app.conn):
            renumber.anew(app.conn)
        app.conn.set_progress_handler(None, 0)
        return taken[0]

    of_twenty = steps(30, 10) - steps(10, 10)
    assert steps(30, 3000) - steps(10, 3000) < 2 * of_twenty


def test_nothing_of_it_stays_behind(tmp_path: Path) -> None:
    app = new_app(tmp_path)
    schema = "SELECT name, sql FROM sqlite_master ORDER BY name"
    was = [tuple(r) for r in app.conn.execute(schema)]
    numbers.begin(app.conn, 77)
    with transaction(app.conn):
        renumber.anew(app.conn)
    assert [tuple(r) for r in app.conn.execute(schema)] == was
