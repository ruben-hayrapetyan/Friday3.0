"""Projects, templates and the load ahead (DESIGN §6.4, §13.3)."""

from pathlib import Path

import pytest

from friday.core.items import FieldError
from friday.core.time import parse_utc
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def test_a_template_makes_a_project_whose_steps_follow_each_other_each_aiming_at_its_share_of_the_time(
    app: App,
) -> None:
    project = app.do("template_apply", template="Essay", title="History essay", hours=10, due="2026-11-20T17:00")[
        "item"
    ]
    assert project["duration_min"] == 600
    kids = [i for i in app.do("items") if i["parent_id"] == project["id"]]
    assert [(k["title"], k["duration_min"], k["due"], k["firmness"]) for k in kids] == [
        ("Outline", 90, "2026-10-24T23:59", "soft"),  # 15% of the 32 days from now
        ("Draft", 300, "2026-11-09T23:59", "soft"),  # 65%
        ("Revise", 210, "2026-11-20T17:00", "hard"),
    ]
    depends = app.table("dependencies")
    assert [(d["item_id"], d["depends_on_id"]) for d in depends] == [
        (kids[1]["id"], kids[0]["id"]),
        (kids[2]["id"], kids[1]["id"]),
    ]


def test_a_project_rolls_up_its_children_and_is_on_track_once_planned(app: App) -> None:
    app.do("template_apply", template="Presentation", title="Talk", hours=5, due="2026-10-30T17:00")
    before = app.do("projects")[0]
    assert (before["remaining_min"], before["status"], len(before["children"])) == (300, "unplanned", 3)
    app.do("replan")
    after = app.do("projects")[0]
    assert after["status"] == "on_track" and after["planned_finish"] <= "2026-10-30T17:00"


def test_a_project_past_the_horizon_finishes_by_the_allocator(app: App) -> None:
    app.do("template_apply", template="Essay", title="Thesis", hours=40, due="2026-12-18T17:00")
    app.do("replan")
    project = app.do("projects")[0]
    assert project["status"] == "on_track" and project["planned_finish"] > "2026-10-26"


def test_a_template_can_be_saved_from_a_project(app: App) -> None:
    project = app.do("template_apply", template="Essay", title="Essay", hours=4, due="2026-11-02T17:00")["item"]
    app.do("template_save", name="Mine", project_id=project["id"])
    steps = app.do("settings")["templates"]["Mine"]
    assert [s["title"] for s in steps] == ["Outline", "Draft", "Revise"]
    assert sum(s["share"] for s in steps) == pytest.approx(1, abs=0.01)


def test_a_parent_must_exist_not_be_fixed_and_not_make_a_loop(app: App) -> None:
    outer = app.do("add", title="Outer", preset="Project", due="2026-11-20T17:00")["item"]
    inner = app.do("add", title="Inner", due="2026-11-20T17:00", parent_id=outer["id"], duration_min=60)["item"]
    with pytest.raises(FieldError, match="inside itself"):
        app.do("edit", id=outer["id"], parent_id=inner["id"])
    with pytest.raises(FieldError, match="isn't there any more"):
        app.do("add", title="Lost", parent_id=999)
    lecture = app.do("add", text="lecture at tue 10:00 for 1h")["item"]
    with pytest.raises(FieldError, match="set time"):
        app.do("add", title="Notes", parent_id=lecture["id"])


def test_load_counts_the_plan_then_the_forecast_week_by_week(app: App) -> None:
    app.do("add", text="essay due wed 17:00 ~2h")
    app.do("template_apply", template="Essay", title="Thesis", hours=40, due="2026-12-18T17:00")
    app.do("replan")
    weeks = app.do("load", weeks=12)
    assert weeks[0]["start"] == "2026-10-19" and not weeks[0]["forecast"] and weeks[-1]["forecast"]
    assert sum(w["hours"] for w in weeks) == pytest.approx(42, abs=1)
    assert all(w["capacity"] > 0 for w in weeks)
    assert [d["title"] for d in weeks[0]["due"]] == ["essay"]


def test_work_due_past_the_horizon_isnt_reported_late(app: App) -> None:
    app.do("template_apply", template="Essay", title="Thesis", hours=40, due="2026-12-18T17:00")
    app.do("replan")
    assert app.do("changes")["late_hours"] == {}


def test_a_project_whose_steps_are_all_done_is_done(app: App) -> None:
    project = app.do("template_apply", template="Essay", title="History essay", hours=3, due="2026-11-20T17:00")["item"]
    for kid in [i for i in app.do("items") if i["parent_id"] == project["id"]]:
        app.do("done", id=kid["id"])
    # done with its last step (17 Nov, proposal (h)), it leaves the open projects
    assert app.conn.execute("SELECT status FROM items WHERE id = ?", [project["id"]]).fetchone()[0] == "done"
    assert app.do("projects") == []


def test_the_load_ahead_needs_a_plan(app: App) -> None:
    with pytest.raises(FieldError, match="there's no plan yet"):
        app.do("load")


def test_a_template_that_isnt_saved_is_refused_with_those_that_are(app: App) -> None:
    with pytest.raises(FieldError, match="no template called Thesis; saved: .*Essay"):
        app.do("template_apply", template="Thesis", title="My thesis", hours=40)


def test_a_project_with_nothing_inside_cant_be_saved_as_a_template(app: App) -> None:
    project = app.do("add", title="Move house", preset="Project", duration_min=60)["item"]["id"]
    with pytest.raises(FieldError, match=f"T{project} has no items inside it"):
        app.do("template_save", name="Move", project_id=project)


def test_a_projects_steps_say_what_they_wait_on(app: App) -> None:
    project = app.do("add", title="Robot", preset="Project")["item"]["id"]
    design = app.do("add", title="design", parent_id=project, duration_min=60)["item"]["id"]
    build = app.do("add", title="build", parent_id=project, duration_min=60)["item"]["id"]
    app.do("depend", item_id=build, depends_on_id=design)
    (robot,) = [p for p in app.do("projects") if p["item"]["id"] == project]
    steps = {s["title"]: s["waiting_on"] for s in robot["children"]}
    assert steps == {"design": [], "build": [design]}


def test_a_goals_hours_count_once_in_the_load_ahead_among_the_planned_not_off_the_room_as_well(app: App) -> None:
    # 15 Nov: a client's week read 1 h over with nothing late: their goals' and meals' blocks counted in its hours and
    # were taken off its room too. Each day here has 10 h of room (the daily cap, under 0.8 × free time).
    app.do("series_add", title="guitar", preset="Goal", every="week", target_min=600)
    app.do("replan")
    planned, forecast = app.do("load", weeks=2)
    assert not planned["forecast"] and forecast["forecast"]
    # counted once: about the goal's 10 h (its week was asked for only in part until 23 Dec, so it was always under)
    assert planned["capacity"] == pytest.approx(70) and planned["hours"] == pytest.approx(10, abs=0.5)
    # past the horizon the forecast holds the goal's 10 h too, as the plan's blocks would
    assert forecast["capacity"] == pytest.approx(70) and forecast["hours"] == pytest.approx(10, abs=0.5)


def test_the_load_ahead_counts_the_blocks_from_when_the_plan_was_made_as_its_room(app: App) -> None:
    # 15 Nov: the room starts when the plan is made, so this morning's blocks, kept in the plan for the review,
    # made the week look fuller than it is
    app.do("add", text="essay due wed 17:00 ~8h")
    app.do("replan")
    app.at("2026-10-19T15:00").do("replan")
    afternoon = app.now_utc
    blocks = app.table("blocks")
    plan_id = max(b["plan_id"] for b in blocks)
    ahead = [
        (max(parse_utc(b["start_utc"]), afternoon), parse_utc(b["end_utc"])) for b in blocks if b["plan_id"] == plan_id
    ]
    assert any(parse_utc(b["start_utc"]) < afternoon for b in blocks if b["plan_id"] == plan_id)
    (week,) = app.do("load", weeks=1)
    assert week["hours"] == pytest.approx(sum(max(0, e - s) for s, e in ahead) / 60, abs=0.1)


# 24 Nov, the agreement check: Load ahead and the day totals every other page shows count a task that runs by itself
# (laundry) the same way, as the quarter hour it needs you, not its whole run (its block is saved as that quarter hour).
def test_the_load_ahead_counts_what_runs_by_itself_as_the_quarter_hour_it_needs_you(app: App) -> None:
    app.do("add", text="laundry ~2h runs by itself due wed 17:00")
    app.do("replan")
    (week,) = app.do("load", weeks=1)
    plan = app.do("plan", start="2026-10-19T00:00", end="2026-10-26T00:00")
    assert any(b["background"] for b in plan["blocks"])
    assert week["hours"] == pytest.approx(sum(plan["day_hours"].values()), abs=0.05)


# 23 Dec, the audit: a step timed past its estimate and not ticked off left its project "Done", beside "1 of 2 steps
# done". Only you finish a step; its time used up, it's open, and late once its due has gone by.
@pytest.mark.parametrize(("due", "then", "status"), [
    ("2026-11-20T17:00", "2026-10-19T11:00", "on_track"),
    ("2026-10-19T17:00", "2026-10-19T18:00", "late"),
    (None, "2026-10-19T11:00", "on_track"),
])  # fmt: skip
def test_a_project_with_a_step_not_ticked_off_isnt_done(app: App, due: str | None, then: str, status: str) -> None:
    project = app.do("add", title="Talk", preset="Project", due=due)["item"]["id"]
    outline = app.do("add", title="Outline", parent_id=project, duration_min=60)["item"]["id"]
    slides = app.do("add", title="Slides", parent_id=project, duration_min=60)["item"]["id"]
    app.do("done", id=outline)
    app.do("start", id=slides)
    app.at("2026-10-19T10:30").do("stop")
    app.do("replan")
    (talk,) = app.at(then).do("projects")
    assert (talk["status"], talk["remaining_min"]) == (status, 0)
    app.do("done", id=slides)
    assert app.do("projects") == []


def test_a_project_with_time_used_up_on_one_step_goes_by_the_rest(app: App) -> None:
    project = app.do("add", title="Talk", preset="Project", due="2026-10-23T17:00")["item"]["id"]
    slides = app.do("add", title="Slides", parent_id=project, duration_min=30)["item"]["id"]
    app.do("add", title="Rehearse", parent_id=project, duration_min=60)
    app.do("start", id=slides)
    app.at("2026-10-19T10:00").do("stop")
    assert app.do("projects")[0]["status"] == "unplanned"
    app.do("replan")
    (talk,) = app.do("projects")
    assert talk["status"] == "on_track" and talk["planned_finish"] is not None


def test_one_task_projects_of_their_own_time_used_up_arent_done_either(app: App) -> None:
    project = app.do("add", title="Shelf", preset="Project", duration_min=60, due="2026-10-23T17:00")["item"]["id"]
    app.do("start", id=project)
    app.at("2026-10-19T10:30").do("stop")
    app.do("replan")
    assert app.do("projects")[0]["status"] == "on_track"
