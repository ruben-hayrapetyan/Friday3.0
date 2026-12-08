"""A tester's notes on 0.7.10 (8 Dec): "If this isn't planned, idk what is": an exam's popup said "35h 4m of prep isn't
planned yet" over a week with its prep's sessions all through it.

The plan holds all it means to do of a prep, and the exam says so: an item's planned finish is its last block once the
plan holds all it means to do of it (commands/horizon.finishes), which is what's left, less what your rule cut (exam
prep cut evenly when not all of it fits: planner/even_cut.py), and for work never planned after its due, all it has
room for. Measured against all that's left, a cut prep was never wholly planned and fell to the allocator's day, which
work with no room has none of (so "unplanned", the notes' popup, and the user's own Chem final on 8 Dec), and which can
be after the exam (so "Prep runs past the exam", the user's CS final). What "isn't planned yet" counts is only what has
nothing planned. A project's step with no room is planned as far as it goes, and behind. Whole system, a scratch
Friday."""

from pathlib import Path

from friday.planner.service import replan
from friday.planner.store import current_plan
from tests.commands.helpers import App, new_app
from tests.commands.test_even_cut import FINALS, RULE

EXAM = "2026-10-19T19:00"


def report(app: App) -> dict:
    import json

    return json.loads(current_plan(app.conn, 1)["report"])


def last_block(app: App, item: int) -> str:
    return max(b["end"] for b in app.do("item", id=item)["blocks"])


def exam_of(app: App, title: str) -> dict:
    return next(e for e in app.do("exams") if e["item"]["title"] == title)


def short_of_room(tmp_path: Path) -> tuple[App, int]:
    """An exam tonight with 5 hours of prep and about 3 hours of room before it: the rest has no room, and exam prep is
    never planned after its exam."""
    app = new_app(tmp_path, now="2026-10-19T12:00")
    exam = app.do("add", title="CHEM 2090 Final", preset="Exam", start=EXAM, end="2026-10-19T21:30")["item"]["id"]
    app.do("add", title="Lab", start="2026-10-19T12:00", end="2026-10-19T16:00")
    prep = app.do("add", title="finals prep: CHEM 2090 Final", preset="Exam prep", due=EXAM, duration_min=300,
                  before=[exam])["item"]["id"]  # fmt: skip
    replan(app.conn, app.now_utc)
    return app, prep


def test_the_notes_prep_partly_planned_with_no_room_for_the_rest_is_planned_and_late_not_unplanned(
    tmp_path: Path,
) -> None:
    app, prep = short_of_room(tmp_path)
    assert prep in report(app)["no_room"] and app.do("item", id=prep)["blocks"]  # the notes' case: some, not all
    found = exam_of(app, "CHEM 2090 Final")
    assert found["status"] == "late"  # it said "unplanned": "35h 4m of prep isn't planned yet"
    assert found["planned_finish"] == last_block(app, prep) and found["planned_finish"] <= EXAM
    assert found["unfit_min"] > 0 and found["unplanned_min"] == 0
    [p] = found["prep"]
    assert p["planned_finish"] == found["planned_finish"]


def test_prep_your_rule_cut_is_planned_as_cut_and_finishes_at_its_last_session_never_past_the_exam(
    tmp_path: Path,
) -> None:
    """The user's own week (8 Dec): three finals' 60 hours of prep each, your rule cutting them all to 53%."""
    app = new_app(tmp_path, horizon_days=7)
    ids = {}
    for title, day in FINALS:
        exam = app.do("add", title=title, preset="Exam", start=f"{day}T09:00", end=f"{day}T11:00")["item"]["id"]
        ids[title] = app.do("add", title=f"Prep: {title}", preset="Exam prep", due=f"{day}T09:00", duration_min=3600,
                            before=[exam])["item"]["id"]  # fmt: skip
    app.do("rule_add", text=RULE)
    replan(app.conn, app.now_utc)
    cut = report(app)["even_cut"]
    assert cut["share"] < 1
    for title, day in FINALS[:2]:  # both in the plan's week
        found = exam_of(app, title)
        assert [p["item"]["id"] for p in found["prep"]] == [ids[title]]
        assert found["status"] != "unplanned" and found["unplanned_min"] == 0, found
        was, now = cut["hours"][str(ids[title])]
        assert (found["cut_share"], found["cut_from_min"], found["cut_to_min"]) == (
            cut["share"], round(was * 60), round(now * 60))  # fmt: skip
        # its last session, not a later day of the allocator's, which could be after the exam
        assert found["planned_finish"] == last_block(app, ids[title]) <= f"{day}T09:00", found
        assert found["status"] == ("late" if found["unfit_min"] else "on_track")


def test_without_the_rule_nothing_says_cut(tmp_path: Path) -> None:
    app, _ = short_of_room(tmp_path)
    found = exam_of(app, "CHEM 2090 Final")
    assert (found["cut_share"], found["cut_from_min"], found["cut_to_min"]) == (None, 0, 0)


def test_isnt_planned_yet_counts_only_prep_with_nothing_planned(tmp_path: Path) -> None:
    app = new_app(tmp_path, now="2026-10-19T09:00")
    exam = app.do("add", title="MATH 1920 Final", preset="Exam", start="2026-10-23T09:00",
                  end="2026-10-23T11:30")["item"]["id"]  # fmt: skip
    app.do("add", title="Practice final", preset="Exam prep", due="2026-10-23T09:00", duration_min=120, before=[exam])
    replan(app.conn, app.now_utc)
    # added since the plan was made: nothing of it planned yet
    app.do("add", title="Study guide", preset="Exam prep", due="2026-10-23T09:00", duration_min=90, before=[exam])
    found = exam_of(app, "MATH 1920 Final")
    assert found["status"] == "unplanned" and found["remaining_min"] == 210
    assert found["unplanned_min"] == 90  # the study guide: the practice final is planned


def test_prep_with_no_room_at_all_is_late_not_unplanned(tmp_path: Path) -> None:
    app = new_app(tmp_path, now="2026-10-19T12:00")
    exam = app.do("add", title="CHEM 2090 Final", preset="Exam", start=EXAM, end="2026-10-19T21:30")["item"]["id"]
    app.do("add", title="Lab", start="2026-10-19T12:00", end=EXAM)  # every minute before it taken
    prep = app.do("add", title="Practice final", preset="Exam prep", due=EXAM, duration_min=120,
                  before=[exam])["item"]["id"]  # fmt: skip
    replan(app.conn, app.now_utc)
    assert prep in report(app)["no_room"] and not app.do("item", id=prep)["blocks"]
    found = exam_of(app, "CHEM 2090 Final")
    assert (found["status"], found["planned_finish"], found["unplanned_min"]) == ("late", None, 0)
    assert found["unfit_min"] == 120


def project_with_a_step(tmp_path: Path, shape: str) -> tuple[App, int, int]:
    """A project due tonight, its one 5-hour step never planned after it, and about 3 hours of room before then."""
    app = new_app(tmp_path, now="2026-10-19T12:00")
    project = app.do("add", title="Lab report", preset="Project", due=EXAM)["item"]["id"]
    step = app.do("add", title="Write it up", parent_id=project, due=EXAM, duration_min=300, shape=shape)["item"]["id"]
    app.do("edit", id=step, expires=True)  # pointless late: never planned after its due
    app.do("add", title="Lab", start="2026-10-19T12:00", end="2026-10-19T16:00")
    replan(app.conn, app.now_utc)
    assert step in report(app)["no_room"]
    return app, project, step


def test_a_projects_step_with_no_room_for_all_of_it_is_planned_as_far_as_it_goes_and_behind(tmp_path: Path) -> None:
    app, project, step = project_with_a_step(tmp_path, "split")
    assert app.do("item", id=step)["blocks"]
    found = next(p for p in app.do("projects") if p["item"]["id"] == project)
    assert found["status"] == "late"  # it said "unplanned": Not planned yet
    assert found["step_finish"][str(step)] == last_block(app, step)


def test_a_projects_step_with_no_room_at_all_is_behind_not_unplanned(tmp_path: Path) -> None:
    app, project, step = project_with_a_step(tmp_path, "one_sitting")  # 5 hours at once: none of it fits
    assert not app.do("item", id=step)["blocks"]
    found = next(p for p in app.do("projects") if p["item"]["id"] == project)
    assert found["status"] == "late" and str(step) not in found["step_finish"]
