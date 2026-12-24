"""What the morning brief's top line counts (30 Nov, a tester's notes: on a break day the brief said "8.2 h planned"
when "only a few hours of work were actually scheduled according to the times, which can be offputting/misleading").
A break day is its list of things, never minutes (18 Nov: "users focus on task completion, not the minutes Friday
says"): "3 things to do". Any other day counts the work planned, not lunch and dinner."""

from pathlib import Path

import pytest

from friday.planner.service import replan
from tests.commands.helpers import App, new_app
from tests.commands.test_brief_on_a_break import FRI, MON, THU, add_break, morning, task


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, now=f"{MON}T08:05", horizon_days=7)


@pytest.mark.parametrize("mode", ["light", "off"])
def test_a_break_day_counts_things_not_hours(app: App, mode: str) -> None:
    task(app, "essay", 120, f"{FRI}T23:00")
    task(app, "reading", 60, f"{FRI}T23:00")
    add_break(app, mode=mode)
    brief = morning(app, f"{THU}T08:05")
    assert " h planned" not in brief["summary"]
    n = len(brief["rocks"])
    assert brief["summary"].startswith(f"{n} thing{'' if n == 1 else 's'} to do" if n else "Nothing to do")


def test_another_day_counts_work_not_meals(app: App) -> None:
    app.do("series_add", title="Lunch", preset="Routine", every="every day", duration_min=60, start_date=MON,
           release_offset_min=8 * 60, due_offset_min=10 * 60)  # fmt: skip
    task(app, "essay", 120, f"{THU}T23:00")
    brief = morning(app, f"{MON}T08:05")
    work = sum(r["planned_min"] for r in brief["rocks"])
    assert brief["summary"].startswith(f"{round(work / 60, 1):g} h of work planned")


def test_work_marked_not_done_and_planned_again_is_counted_once(app: App) -> None:
    """24 Dec, the audit: an hour missed at 9 and planned again at 11 read "2h today" beside the Plan's one."""
    essay = app.do("add", title="essay", duration_min=60, due=f"{MON}T23:00")["item"]["id"]
    app.do("pin", id=essay, start=f"{MON}T09:00", end=f"{MON}T10:00", kind="locked")
    replan(app.conn, app.now_utc)
    app.at(f"{MON}T10:05").do("settle", block_key=f"T{essay}@{MON}T09:00", status="not_done")
    brief = morning(app, f"{MON}T10:05")
    [rock] = brief["rocks"]
    assert rock["planned_min"] == 60
    assert brief["summary"].startswith("1 h of work planned")
