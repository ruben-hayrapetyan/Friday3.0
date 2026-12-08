"""The cutoff (8 Dec, the user: "do the cutoff"): the planner's day-by-day share-out (engine/allocator.py) stops work
that's pointless once late, like an exam's prep, at its due, as the scheduler always has, instead of only pricing the
days after it. What doesn't fit before the due is no room, one count of it wherever the due is: the scheduler's inside
the plan's days, the allocator's past them.

Reproduced on a scratch Friday: a final nine days out, past the plan's week, with 150 hours of prep and about 92 hours
of room before it. The allocator put the other 58 hours on the days after the exam: the prep read "planned to finish
Mon Nov 2", the exam "Prep runs past the exam", the week after it 40 hours of load, and nothing said how much didn't
fit. A project step never planned after its due, likewise, read as planned days past its due, and the step waiting for
it after that. Whole system, a scratch Friday."""

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from friday.planner.service import replan
from friday.planner.store import current_plan
from tests.commands.helpers import App, new_app
from tests.commands.test_even_cut import FINALS, RULE
from tests.commands.test_exam_notes_8dec import exam_of, last_block, short_of_room

EXAM = "2026-10-28T09:00"  # a Wednesday, nine days after the scratch Friday's Monday: past its week


def report(app: App) -> dict:
    return json.loads(current_plan(app.conn, 1)["report"])


def allocator_day(app: App, item: int) -> str:
    """The allocator's last day for an item, as the pages read it."""
    found = report(app)
    first = date.fromisoformat(found["allocation_start"])
    return (first + timedelta(days=found["allocation_finish"][str(item)])).isoformat()


def final_past_the_plan(tmp_path: Path, prep_hours: int = 150) -> tuple[App, int, int, int]:
    app = new_app(tmp_path, horizon_days=7)  # Mon 19 Oct, 9am
    exam = app.do("add", title="CS 2112 Final", preset="Exam", start=EXAM, end="2026-10-28T11:00")["item"]["id"]
    prep = app.do("add", title="Prep: CS 2112 Final", preset="Exam prep", due=EXAM, duration_min=prep_hours * 60,
                  before=[exam])["item"]["id"]  # fmt: skip
    essay = app.do("add", title="History essay", preset="Assignment", due="2026-11-06T23:00",
                   duration_min=30 * 60)["item"]["id"]  # fmt: skip
    replan(app.conn, app.now_utc)
    return app, exam, prep, essay


# black box: the exam, its prep, the load ahead


def test_prep_that_doesnt_fit_before_an_exam_past_the_plan_is_never_planned_after_it(tmp_path: Path) -> None:
    app, _, prep, _ = final_past_the_plan(tmp_path)
    found = exam_of(app, "CS 2112 Final")
    assert found["planned_finish"] is not None and found["planned_finish"] <= EXAM[:10]  # it said Nov 2
    [p] = found["prep"]
    assert p["planned_finish"] == found["planned_finish"]
    # the allocator's day, past the plan's blocks: those are only the plan's week's share of it
    assert found["planned_finish"] > last_block(app, prep)[:10]


def test_the_exam_says_how_much_doesnt_fit_and_is_late_not_running_past_it(tmp_path: Path) -> None:
    app, _, prep, _ = final_past_the_plan(tmp_path)
    found = exam_of(app, "CS 2112 Final")
    short = report(app)["no_room_hours"][str(prep)]
    assert found["status"] == "late" and found["unplanned_min"] == 0
    assert found["unfit_min"] == round(short * 60) > 0
    assert prep in report(app)["no_room"]


def test_the_weeks_after_the_exam_count_none_of_its_prep(tmp_path: Path) -> None:
    app, _, _, _ = final_past_the_plan(tmp_path)
    weeks = {w["start"]: w["hours"] for w in app.do("load", weeks=4)}
    assert weeks["2026-11-02"] == pytest.approx(30)  # the essay alone: it counted 10 hours of prep too
    assert weeks["2026-11-09"] == 0


def test_nothing_due_past_the_plan_is_late_yet(tmp_path: Path) -> None:
    """No room is said, on the exam and its prep; late is for the plan's days (assemble.late_hours), as before."""
    app, _, prep, _ = final_past_the_plan(tmp_path)
    assert str(prep) not in report(app)["late_hours"]
    assert app.do("status")["decisions"] == []


def test_prep_that_fits_before_an_exam_past_the_plan_is_on_track(tmp_path: Path) -> None:
    app, _, prep, _ = final_past_the_plan(tmp_path, prep_hours=40)
    found = exam_of(app, "CS 2112 Final")
    assert found["status"] == "on_track" and found["unfit_min"] == 0
    assert prep not in report(app)["no_room"] and str(prep) not in report(app)["no_room_hours"]
    assert found["planned_finish"] == allocator_day(app, prep) <= EXAM[:10]


def test_inside_the_plans_days_no_room_is_the_schedulers_count_and_the_exam_says_the_same(tmp_path: Path) -> None:
    app, prep = short_of_room(tmp_path)  # tonight's exam, 5 hours of prep, about 3 of room
    said = report(app)
    hours = said["no_room_hours"][str(prep)]
    assert hours == pytest.approx(said["late_hours"][str(prep)]) == pytest.approx(said["overflow_hours"][str(prep)])
    found = exam_of(app, "CHEM 2090 Final")
    assert found["unfit_min"] == round(hours * 60)
    assert found["planned_finish"] == last_block(app, prep)  # its blocks are all it has room for


def test_your_even_cut_fits_where_the_allocator_puts_it_past_the_plan(tmp_path: Path) -> None:
    """The rule's share counts the exam's own day as the allocator does (even_cut.room_before uses its part_before):
    the CS final past the plan's week, cut to the share, has nothing short of room, so it isn't late."""
    app = new_app(tmp_path, horizon_days=7)
    ids = {}
    for title, day in FINALS:
        exam = app.do("add", title=title, preset="Exam", start=f"{day}T09:00", end=f"{day}T11:00")["item"]["id"]
        ids[title] = app.do("add", title=f"Prep: {title}", preset="Exam prep", due=f"{day}T09:00", duration_min=3600,
                            before=[exam])["item"]["id"]  # fmt: skip
    app.do("rule_add", text=RULE)
    replan(app.conn, app.now_utc)
    said = report(app)
    assert said["even_cut"]["share"] < 1
    title, day = FINALS[2]  # CS Final, past the plan's week
    assert ids[title] not in said["no_room"]
    found = exam_of(app, title)
    assert found["status"] == "on_track" and found["planned_finish"] <= day, found


# a project's step never planned after its due, past the plan's days


def thesis(tmp_path: Path, due: str = EXAM, hours: int = 150) -> tuple[App, int, int, int]:
    app = new_app(tmp_path, horizon_days=7)
    project = app.do("add", title="Thesis", preset="Project", due="2026-11-06T23:00")["item"]["id"]
    draft = app.do("add", title="Draft for advisor", parent_id=project, due=due, duration_min=hours * 60)["item"]["id"]
    app.do("edit", id=draft, expires=True)  # pointless late: the advisor reads it at the meeting or not at all
    revise = app.do("add", title="Revise", parent_id=project, due="2026-11-06T23:00", duration_min=300)["item"]["id"]
    replan(app.conn, app.now_utc)
    return app, project, draft, revise


def test_a_step_with_no_room_before_its_due_past_the_plan_holds_up_the_step_after_it(tmp_path: Path) -> None:
    app, project, draft, revise = thesis(tmp_path)
    said = report(app)
    assert draft in said["no_room"] and said["waiting"] == {str(revise): draft}
    found = next(p for p in app.do("projects") if p["item"]["id"] == project)
    assert found["step_finish"][str(draft)] <= EXAM[:10]  # it said Nov 2, and Revise Nov 5
    assert str(revise) not in found["step_finish"]
    assert found["step_note"][str(draft)] == "No room before its due"
    assert found["step_note"][str(revise)] == "Waits for “Draft for advisor”, which has no room before its due"


def test_the_inbox_asks_about_it_once_its_due_is_in_the_plans_days(tmp_path: Path) -> None:
    """Past the plan's days the Projects page says it; the Inbox asks as it does of late work, within them."""
    app, _, _, _ = thesis(tmp_path)
    assert app.do("status")["decisions"] == []
    (tmp_path / "near").mkdir()
    near, _, draft, revise = thesis(tmp_path / "near", due="2026-10-23T09:00", hours=60)
    [asked] = near.do("status")["decisions"]
    [item] = asked["items"]
    assert item["item_id"] == draft and [w["id"] for w in item["waiting"]] == [revise]


# a plan saved before it counted no room in hours


def test_a_plan_saved_before_no_room_hours_reads_as_it_did(tmp_path: Path) -> None:
    app, prep = short_of_room(tmp_path)
    saved = current_plan(app.conn, 1)
    old = {k: v for k, v in json.loads(saved["report"]).items() if k != "no_room_hours"}
    app.conn.execute("UPDATE plans SET report = ? WHERE id = ?", [json.dumps(old), saved["id"]])
    app.conn.commit()
    found = exam_of(app, "CHEM 2090 Final")
    assert found["status"] == "late" and found["planned_finish"] == last_block(app, prep)
    assert found["unfit_min"] > 0 and found["unplanned_min"] == 0
