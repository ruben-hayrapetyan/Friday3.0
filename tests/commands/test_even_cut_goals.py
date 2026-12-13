"""Your even cut and your weekly goals (8 Dec, found with the cutoff; the user: "fix the stuff that is not found"): the
rule's share is what fits once meals and weekly goals have the time they take first, as the planner gives it. Counted
before them, three finals and Piano, 10 hours a week, were cut to 49% each and the final past the plan's week still had
5h 30m of its cut prep with no room before it: "late", the rule promising it fit. Whole system, a scratch Friday."""

import json
from pathlib import Path

import pytest

from friday.planner.service import replan
from friday.planner.store import current_plan
from tests.commands.helpers import App, new_app
from tests.commands.test_even_cut import FINALS, RULE


def finals(tmp_path: Path, piano_hours: float | None) -> tuple[App, dict]:
    app = new_app(tmp_path, horizon_days=7)
    for title, day in FINALS:
        exam = app.do("add", title=title, preset="Exam", start=f"{day}T09:00", end=f"{day}T11:00")["item"]["id"]
        app.do("add", title=f"Prep: {title}", preset="Exam prep", due=f"{day}T09:00", duration_min=3600, before=[exam])
    if piano_hours:
        app.do("ongoing_add", title="Piano", hours_per_week=piano_hours)
    app.do("rule_add", text=RULE)
    replan(app.conn, app.now_utc)
    return app, json.loads(current_plan(app.conn, 1)["report"])


def test_with_a_weekly_goal_every_cut_prep_fits_before_its_exam(tmp_path: Path) -> None:
    app, report = finals(tmp_path, 10)
    assert report["even_cut"]["share"] < 1
    assert report["no_room_hours"] == {} and report["no_room"] == []  # the CS final had 5.5 hours with no room
    for e in app.do("exams"):
        assert e["status"] == "on_track" and e["unfit_min"] == 0, e
        # the popup's share is this exam's own, the rule's where exams share their days (to a unit's rounding)
        assert e["cut_share"] == pytest.approx(report["even_cut"]["share"], abs=0.01)


def test_the_goals_time_comes_off_the_share_not_off_one_exam(tmp_path: Path) -> None:
    (tmp_path / "goal").mkdir()
    (tmp_path / "none").mkdir()
    _, with_goal = finals(tmp_path / "goal", 10)
    _, without = finals(tmp_path / "none", None)
    assert with_goal["even_cut"]["share"] < without["even_cut"]["share"]
    hours = {round(now, 2) for _, now in with_goal["even_cut"]["hours"].values()}
    assert len(hours) == 1  # every exam the same share of the same 60 hours
