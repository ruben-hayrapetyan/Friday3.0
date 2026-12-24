"""A class that holds a project's step doesn't hurry the steps before it: only a lock you made does (24 Dec, the user's
answer. Since 23 Dec what waits before a locked step is due by the lock, and a class's hold counted as one: five hours
of the first step were planned from 8pm to 1am, the night before the class). Whole system, a scratch Friday; Sunday 29
Nov 2026, 8pm."""

from pathlib import Path

import pytest

from friday.core.time import format_local, to_local
from friday.planner.build import build_problem, key_of
from friday.planner.prepare import build_input
from friday.planner.service import replan
from friday.planner.snapshot import take_snapshot
from tests.commands.helpers import TZ, App, new_app

DUE = "2026-12-04T17:00"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, now="2026-11-29T20:00", horizon_days=14)


def portfolio(app: App, *steps: tuple[str, int]) -> list[int]:
    """A project whose steps go in order, each due Friday at 5pm."""
    pid = app.do("add", title="Portfolio", preset="Project", due="2026-12-11T17:00", duration_min=60)["item"]["id"]
    return [
        app.do("add", title=title, parent_id=pid, duration_min=minutes, due=DUE, firmness="hard")["item"]["id"]
        for title, minutes in steps
    ]


def class_holding(app: App, step: int, day: str = "2026-11-30") -> int:
    held = app.do("add", title="PSYCH 1130", when="fixed", start=f"{day}T08:00", end=f"{day}T08:50")["item"]["id"]
    app.do("event_choice", id=held, choice="through")
    app.do("event_hold", id=held, task_id=step)
    return held


def due_by(app: App, item: int) -> str:
    """When the plan has it due, as your clock says it."""
    problem = build_problem(build_input(take_snapshot(app.conn, app.now_utc)))
    due = problem.items[key_of(item)].due_utc
    assert due is not None
    return format_local(to_local(due, TZ))


def test_the_step_before_a_held_one_keeps_its_own_due_and_the_night(app: App) -> None:
    first, second = portfolio(app, ("Revise A", 300), ("Sign off", 30))
    class_holding(app, second)
    assert due_by(app, first) == DUE
    replan(app.conn, app.now_utc)
    plan = app.do("plan", start="2026-11-29T00:00", end="2026-12-12T00:00")["blocks"]
    times = [(b["start"], b["end"]) for b in plan if b["item_id"] == first]
    assert times and not [t for t in times if t[1] > "2026-11-30T00:00" and t[0] < "2026-11-30T08:00"], times
    # the class keeps its step
    assert "2026-11-30T08:00" in [b["start"] for b in plan if b["item_id"] == second]


def test_nor_any_step_further_back_or_one_you_made_it_wait_for(app: App) -> None:
    first, second, third = portfolio(app, ("Read", 60), ("Outline", 60), ("Draft", 45))
    notes = app.do("add", title="Find the notes", duration_min=60, due=DUE, firmness="hard")["item"]["id"]
    app.do("depend", item_id=third, depends_on_id=notes)
    class_holding(app, third, "2026-12-02")
    assert {due_by(app, i) for i in (first, second, notes)} == {DUE}


@pytest.mark.parametrize("held_too", [True, False])
def test_your_own_lock_still_does_with_a_class_holding_it_or_not(app: App, held_too: bool) -> None:
    first, second = portfolio(app, ("Revise A", 60), ("Sign off", 90))
    if held_too:
        class_holding(app, second, "2026-12-02")
    app.do("pin", id=second, start="2026-12-03T10:00", end="2026-12-03T10:45", kind="locked")
    assert due_by(app, first) == "2026-12-03T10:00"  # the lock's, not the class's the day before


def test_a_lock_further_on_goes_back_through_a_held_step(app: App) -> None:
    """The last step locked on Thursday: what comes before it is due by then, the one a class holds too, and none by
    the class."""
    first, second, third = portfolio(app, ("Read", 60), ("Outline", 45), ("Draft", 45))
    class_holding(app, second, "2026-12-01")
    app.do("pin", id=third, start="2026-12-03T10:00", end="2026-12-03T10:45", kind="locked")
    assert due_by(app, second) == "2026-12-03T10:00"
    assert due_by(app, first) == "2026-12-03T09:15"
