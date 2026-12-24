"""23 Dec, the audit: work due after the plan's two weeks, and weekly goals, through real plans. A paper due in four
weeks dragged onto the calendar, or timed, vanished at the next plan; a project's one-hour calls came out as a quarter
hour each, and read as late work; a weekly goal's missed hours were never planned."""

import json
from pathlib import Path

import pytest

from friday.core.time import format_local, parse_utc, to_local
from friday.planner.service import replan
from friday.planner.snapshot import take_snapshot
from friday.planner.solve import prepared_problem
from friday.planner.store import current_plan
from tests.commands.helpers import TZ, App, new_app


def planned(app: App, item_id: int) -> list[tuple[str, int]]:
    """An item's blocks in the plan now: local start and minutes."""
    replan(app.conn, app.now_utc)
    plan = current_plan(app.conn)["id"]
    rows = app.conn.execute(
        "SELECT start_utc, end_utc FROM blocks WHERE plan_id = ? AND item_id = ? ORDER BY start_utc", [plan, item_id]
    ).fetchall()
    return [(format_local(to_local(parse_utc(a), TZ))[:16], parse_utc(b) - parse_utc(a))
            for a, b in rows]  # fmt: skip


@pytest.fixture
def paper(tmp_path: Path) -> tuple[App, int]:
    app = new_app(tmp_path, horizon_days=14)
    item = app.do("add", title="Term paper", preset="Assignment", duration_min=600, due="2026-11-16T17:00")["item"]
    app.do("add", title="Essay", preset="Assignment", duration_min=240, due="2026-10-20T17:00")
    return app, item["id"]


def test_work_due_after_the_plans_weeks_stays_where_you_drag_it(paper: tuple[App, int]) -> None:
    app, item = paper
    assert planned(app, item) == []
    app.do("pin", id=item, start="2026-10-19T15:00", end="2026-10-19T17:00", kind="preferred")
    assert planned(app, item) == [("2026-10-19T15:00", 120)]


def test_work_due_after_the_plans_weeks_keeps_the_time_youre_timing_it_in(paper: tuple[App, int]) -> None:
    app, item = paper
    app.do("start", id=item)
    [(start, _)] = planned(app, item)
    assert start == "2026-10-19T09:00"


@pytest.fixture
def fair(tmp_path: Path) -> tuple[App, list[int]]:
    """A project due in four weeks, of ten one-hour calls each in one sitting."""
    app = new_app(tmp_path, now="2026-10-21T10:00", horizon_days=14)
    made = app.do("add", title="Organize the fair", preset="Project", due="2026-11-16T17:00")["item"]["id"]
    return app, [
        app.do("add", title=f"Call vendor {k}", preset="Task", duration_min=60, parent_id=made)["item"]["id"]
        for k in range(10)
    ]


def test_a_projects_one_sitting_steps_are_planned_whole_and_nothing_reads_late(fair: tuple[App, list[int]]) -> None:
    app, calls = fair
    replan(app.conn, app.now_utc)
    plan = current_plan(app.conn)
    blocks = app.conn.execute(
        "SELECT item_id, start_utc, end_utc FROM blocks WHERE plan_id = ?", [plan["id"]]
    ).fetchall()
    assert blocks and {(i in calls, parse_utc(b) - parse_utc(a)) for i, a, b in blocks} == {(True, 60)}
    assert json.loads(plan["stage_values"])["deadlines"] == 0
    for shares in json.loads(plan["report"])["quotas"].values():
        assert list(shares.values()) == [4]


@pytest.mark.parametrize("due", ["2026-12-01T17:00", "2026-11-20T17:00", "2026-11-04T17:00"])
@pytest.mark.parametrize("before, minutes", [("Errand", 60), ("Assignment", 300)])
def test_a_paper_that_waits_for_something_due_weeks_away_is_still_planned(
    tmp_path: Path, due: str, before: str, minutes: int
) -> None:
    """24 Dec, the audit: a 20-hour paper due in six and a half weeks had 6 hours in the plan; once it waited for an
    hour's interview, due about when it was, nothing was planned at all, and the plan read as late."""
    app = new_app(tmp_path, horizon_days=14)
    first = app.do("add", title="Interview Dr. Lee", preset=before, duration_min=minutes, due=due, firmness="hard")
    first = first["item"]["id"]
    paper = app.do("add", title="Term paper", preset="Project", duration_min=1200, due="2026-12-04T17:00")["item"]["id"]
    alone = sum(m for _, m in planned(app, paper))
    assert alone >= 300
    app.do("depend", item_id=paper, depends_on_id=first)
    after, met = planned(app, paper), planned(app, first)
    assert sum(m for _, m in met) == minutes and max(met) < min(after)  # it comes first
    assert sum(m for _, m in after) >= alone - minutes - 30  # and the paper has what's left of the time
    assert json.loads(current_plan(app.conn)["stage_values"])["deadlines"] == 0


def test_a_weekly_goals_missed_hours_are_planned_in_the_days_left(tmp_path: Path) -> None:
    # Guitar, 10 hours a week, added weeks ago; 5 hours done by Thursday, and nothing else on the calendar.
    app = new_app(tmp_path, now="2026-11-02T09:00", horizon_days=14)
    app.do("ongoing_add", title="Guitar", hours_per_week=10)
    app.at("2026-11-12T09:00")
    week = app.do("ongoing_projects")[0]["week"]["item_id"]
    for day in (9, 10):
        app.do("log", id=week, start=f"2026-11-{day:02}T14:00", end=f"2026-11-{day:02}T16:30")
    planned_min = sum(minutes for _, minutes in planned(app, week))
    assert planned_min >= 270  # the 5 hours still missing, or near: 30 minutes before


@pytest.mark.parametrize("done, aside", [(False, 40), (True, 0)])
def test_a_goal_already_met_leaves_its_room_to_other_work(tmp_path: Path, done: bool, aside: int) -> None:
    app = new_app(tmp_path, horizon_days=14)
    app.do("ongoing_add", title="Piano", hours_per_week=10)
    week = app.do("ongoing_projects")[0]["week"]["item_id"]
    app.at("2026-10-24T10:00")  # Saturday morning
    for day in range(20, 24) if done else ():
        app.do("log", id=week, start=f"2026-10-{day}T17:00", end=f"2026-10-{day}T19:30")
    _, _, allocation = prepared_problem(take_snapshot(app.conn, app.now_utc, 1))
    assert sum(allocation.claimed()[:2]) == aside
