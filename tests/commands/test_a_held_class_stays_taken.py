"""24 Dec, the audit: a class whose time is for one of your to-dos ("Work through it") is that to-do's and nobody
else's. MATH 2940, 9:05 to 9:55, held a problem set: other readings were planned to 9:15 and from 9:45, over the class's
first and last ten minutes, and nine days out, where the grid is half hours and none lies inside the class, a reading
was planned over all of it. An early class that held a to-do no longer woke you either, so the night was counted as if
you slept through it."""

from datetime import date
from pathlib import Path

import pytest

from friday.core.time import format_local, parse_local, parse_utc, to_local, to_utc
from friday.engine.compile import compile_problem
from friday.engine.explain import slot_reason
from friday.engine.problem import Problem
from friday.planner.build import key_of
from friday.planner.inputs import allocator_input
from friday.planner.prepare import build_input
from friday.planner.service import replan
from friday.planner.snapshot import take_snapshot
from friday.planner.solve import prepared_problem
from friday.planner.store import current_plan
from tests.commands.helpers import TZ, App, new_app


def add(app: App, title: str, minutes: int = 60, **fields: object) -> int:
    return app.do("add", title=title, duration_min=minutes, **fields)["item"]["id"]


def class_holding(app: App, day: str, start: str = "09:05", end: str = "09:55", minutes: int = 60) -> tuple[int, int]:
    """A class on `day` that holds a problem set due that night, and the problem set."""
    task = add(app, "Problem set", minutes, due=f"{day}T23:00", firmness="hard")
    made = app.do("add", title="MATH 2940", preset="Class", start=f"{day}T{start}", end=f"{day}T{end}")["item"]["id"]
    app.do("event_hold", id=made, task_id=task)
    return made, task


def that_day(app: App, day: str) -> list[tuple[str, str, str]]:
    """The plan of `day`: each block's title, start and end."""
    replan(app.conn, app.now_utc)
    found = app.conn.execute(
        "SELECT i.title, b.start_utc, b.end_utc FROM blocks b JOIN items i ON i.id = b.item_id WHERE b.plan_id = ? "
        "ORDER BY b.start_utc", [current_plan(app.conn)["id"]]
    ).fetchall()  # fmt: skip
    local = lambda t: format_local(to_local(parse_utc(t), TZ))  # noqa: E731
    return [(t, local(a)[11:16], local(b)[11:16]) for t, a, b in found if local(a).startswith(day)]


def problem_of(app: App) -> Problem:
    return prepared_problem(take_snapshot(app.conn, app.now_utc))[1]


@pytest.mark.parametrize("day", ["2026-10-20", "2026-10-28"], ids=["tomorrow", "nine days out"])
def test_nothing_else_is_planned_over_any_of_it(tmp_path: Path, day: str) -> None:
    app = new_app(tmp_path, horizon_days=14)
    class_holding(app, day)
    for k in range(4 if day == "2026-10-20" else 8):  # more than there's room for before noon
        add(app, f"Reading {k}", 540, due=f"{day}T12:00", firmness="hard")
    blocks = that_day(app, day)
    assert any(t != "Problem set" for t, _, _ in blocks)
    assert [b for b in blocks if b[0] != "Problem set" and b[1] < "09:55" and b[2] > "09:05"] == []
    # nor in the walk from it, kept as after any class (it had been given to work as soon as the class held some)
    assert [b for b in blocks if b[0] != "Problem set" and "09:55" <= b[1] < "10:05"] == []


def test_once_you_let_it_move_only_the_time_it_asked_for_is_any_works(tmp_path: Path) -> None:
    """Let go of because it made work late ("Let it move"): that work may have the to-do's part of the class, 10 to 11,
    and the rest of the class and the walk from it stay the class's, or the to-do's it's for."""
    app = new_app(tmp_path, horizon_days=7)
    made, _ = class_holding(app, "2026-10-20", "10:00", "13:00", minutes=60)
    app.conn.execute("REPLACE INTO kv (user_id, key, value) VALUES (1, 'event_holds_loose', ?)", [f"[{made}]"])
    for k in range(4):
        add(app, f"Reading {k}", 540, due="2026-10-20T14:00", firmness="hard")
    blocks = that_day(app, "2026-10-20")
    others = [b for b in blocks if b[0] != "Problem set"]
    assert [b for b in others if b[1] < "11:00" and b[2] > "10:00"] != []
    assert [b for b in others if b[1] < "13:10" and b[2] > "11:00"] == []


@pytest.mark.parametrize("day", ["2026-10-20", "2026-10-28"], ids=["tomorrow", "nine days out"])
def test_the_to_do_it_holds_is_planned_in_it(tmp_path: Path, day: str) -> None:
    app = new_app(tmp_path, horizon_days=14)
    class_holding(app, day)
    mine = [(a, b) for t, a, b in that_day(app, day) if t == "Problem set"]
    assert any(a < "09:55" and b > "09:05" for a, b in mine)
    minutes = lambda t: int(t[:2]) * 60 + int(t[3:])  # noqa: E731
    assert sum(minutes(b) - minutes(a) for a, b in mine) == 60  # and all of it that day
    [item] = [i for i in problem_of(app).items.values() if i.title == "Problem set"]
    assert item.locked


def test_what_the_to_do_doesnt_need_of_it_stays_the_classs(tmp_path: Path) -> None:
    app = new_app(tmp_path, horizon_days=7)
    class_holding(app, "2026-10-20", "10:00", "13:00", minutes=60)
    add(app, "Reading", 540, due="2026-10-20T14:00", firmness="hard")
    blocks = that_day(app, "2026-10-20")
    assert [(a, b) for t, a, b in blocks if t == "Problem set"] == [("10:00", "11:00")]
    assert [b for b in blocks if b[0] == "Reading" and b[1] < "13:00" and b[2] > "10:00"] == []


def test_an_event_beside_it_still_keeps_its_own_time(tmp_path: Path) -> None:
    """Only the class's own wall is down for the to-do: a call over part of it isn't time for work."""
    app = new_app(tmp_path, horizon_days=7)
    class_holding(app, "2026-10-20", "10:00", "12:00", minutes=120)
    app.do("add", title="Call", when="fixed", start="2026-10-20T11:00", end="2026-10-20T11:30")
    mine = [(a, b) for t, a, b in that_day(app, "2026-10-20") if t == "Problem set"]
    assert [m for m in mine if m[0] < "11:30" and m[1] > "11:00"] == []


def test_a_move_into_an_event_over_it_names_that_event(tmp_path: Path) -> None:
    """Not the class itself, which is the to-do's (the plan's notice: tests/commands/test_hold_words.py)."""
    app = new_app(tmp_path, horizon_days=7)
    _, task = class_holding(app, "2026-10-20", "10:00", "12:00", minutes=120)
    app.do("add", title="Call", when="fixed", start="2026-10-20T11:00", end="2026-10-20T11:30")
    reading = add(app, "Reading")
    p = problem_of(app)
    s = p.grid.slot_at(to_utc(parse_local("2026-10-20T11:00"), TZ))
    c, keys = compile_problem(p), list(p.items)
    assert slot_reason(c, keys.index(key_of(task)), s) == "Busy: Call"
    assert slot_reason(c, keys.index(key_of(reading)), s) == "Busy: MATH 2940"  # in the way of any other work


@pytest.mark.parametrize("start, end", [("06:00", "07:00"), ("07:00", "08:00"), ("06:00", "09:00")])
def test_an_early_class_still_wakes_you(tmp_path: Path, start: str, end: str) -> None:
    app = new_app(tmp_path, horizon_days=7)
    class_holding(app, "2026-10-21", start, end, minutes=60)
    night = problem_of(app).nights[date(2026, 10, 20)]
    assert format_local(to_local(night.wake_utc, TZ))[11:16] == start


def test_the_forecasts_room_is_the_same_whether_it_holds_one_or_not(tmp_path: Path) -> None:
    """The to-do's hour in the class is time for it, and the ten minutes to get there; the rest of the class isn't room
    for anything."""
    app = new_app(tmp_path, horizon_days=7)
    made, _ = class_holding(app, "2026-10-20", "10:00", "13:00", minutes=60)

    def free() -> int:
        inp = build_input(take_snapshot(app.conn, app.now_utc))
        return allocator_input(inp, problem_of(app)).days[1].free_units

    holding = free()
    app.do("event_hold", id=made)
    assert holding == free() + 5


def test_a_class_given_to_a_to_do_isnt_offered_to_skip(tmp_path: Path) -> None:
    """Its time is being used already; skipping it would give nothing more."""
    app = new_app(tmp_path, horizon_days=7)
    class_holding(app, "2026-10-19", "13:00", "14:00", minutes=60)
    add(app, "Report", 720, due="2026-10-19T18:00", firmness="hard")
    replan(app.conn, app.now_utc)
    assert not [o for o in app.do("triage")["options"] if "MATH 2940" in o["action"]]
