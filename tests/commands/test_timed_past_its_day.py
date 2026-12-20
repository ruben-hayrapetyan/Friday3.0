"""An open-ended task timed past its hour today still lets Friday plan (20 Dec, a client's Friday: "Planning: Friday
couldn't make a new plan" all morning, every replan refused by its own check, EngineBug "the plan breaks walls: W4
over_ceiling[item:1019] day 0: 0 > -2"). A side project, or a task with no length, gets about an hour a day; timed
past it, today has nothing more for it, never less than nothing (engine/problem.py EngineItem.room_on).

Black box: Monday 19 Oct 2026 in New York, a side project timed 9 to 10:30am, then the plan made again.
"""

from pathlib import Path

import pytest

from friday.core.time import parse_utc, to_local
from friday.planner.service import replan
from tests.commands.helpers import TZ, App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)  # Monday 9am New York


def planned(app: App, item_id: int) -> list[str]:
    """Where the newest plan has `item_id`, as local times."""
    newest = app.table("plans")[-1]["id"]
    return sorted(to_local(parse_utc(b["start_utc"]), TZ).strftime("%a %H:%M") for b in app.table("blocks")
                  if b["plan_id"] == newest and b["item_id"] == item_id)  # fmt: skip


def test_friday_still_plans_after_an_open_task_is_timed_past_its_hour(app: App) -> None:
    novel = app.do("add", title="Novel", preset="Side project")["item"]["id"]
    essay = app.do("add", title="Essay", preset="Assignment", duration_min=120, due="2026-10-21T17:00")["item"]["id"]
    app.do("start", id=novel)
    app.at("2026-10-19T10:30")
    app.do("stop", id=novel)
    plans = len(app.table("plans"))
    replan(app.conn, app.now_utc)
    assert len(app.table("plans")) == plans + 1, "a new plan was made"
    assert planned(app, essay), "the essay has its time"
    assert not [t for t in planned(app, novel) if t.startswith("Mon")], "nothing more for the novel today"


def test_and_the_next_day_it_has_its_hour_again(app: App) -> None:
    novel = app.do("add", title="Novel", preset="Side project")["item"]["id"]
    app.do("start", id=novel)
    app.at("2026-10-19T10:30")
    app.do("stop", id=novel)
    replan(app.conn, app.now_utc)
    assert [t for t in planned(app, novel) if t.startswith("Tue")], "Tuesday: its time again"
