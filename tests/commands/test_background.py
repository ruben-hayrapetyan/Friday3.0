"""Tasks that run by themselves (a task's "Runs by itself" switch): laundry, a long simulation, a download. The plan
holds only the first quarter hour, early enough to finish by the due, plans other work on top of the rest, and draws
the whole run on the calendar; once started, nothing more is planned for it."""

from pathlib import Path

import pytest

from friday.planner.service import replan
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:  # Monday 2026-10-19, 9am
    return new_app(tmp_path)


def afternoon_only(app: App) -> None:
    """Only 2 to 5pm is free today; tomorrow is free again."""
    for start, end in (("2026-10-19T09:00", "2026-10-19T14:00"), ("2026-10-19T17:00", "2026-10-19T23:30")):
        app.do("add", title="Lab", when="fixed", start=start, end=end)


def blocks(app: App, title: str) -> list[dict]:
    plan = app.do("plan", start="2026-10-19T00:00", end="2026-10-21T00:00")
    return [b for b in plan["blocks"] if b["title"] == title]


def test_work_goes_on_top_of_a_task_that_runs_by_itself(app: App) -> None:
    afternoon_only(app)
    laundry = app.do("add", title="Laundry", duration_min=120, due="2026-10-19T17:00")["item"]["id"]
    app.do("add", title="Essay", duration_min=150, due="2026-10-19T17:00")
    replan(app.conn, app.now_utc)
    assert app.do("status")["late"]  # 4.5 hours of work in 3 free hours
    assert app.do("edit", id=laundry, background=True)["item"]["background"]
    replan(app.conn, app.now_utc)
    assert not app.do("status")["late"]  # a quarter hour to start the laundry, then the essay while it runs
    (run,) = blocks(app, "Laundry")
    assert run["background"] and run["start"] <= "2026-10-19T15:00"  # started early enough to finish by 5pm
    assert run["end"] == f"{run['start'][:11]}{int(run['start'][11:13]) + 2:02d}{run['start'][13:]}"  # all two hours
    day = app.do("plan", start="2026-10-19T00:00", end="2026-10-20T00:00")
    essay = sum(1 for b in day["blocks"] if b["title"] == "Essay")
    assert essay and day["day_hours"]["2026-10-19"] == 2.5 + 0.25  # the essay, and the laundry's quarter hour
    held = app.table("blocks")
    mine = [b for b in held if b["item_id"] == laundry and b["plan_id"] == max(r["plan_id"] for r in held)]
    assert len(mine) == 1  # the plan holds only the start


def test_once_started_it_is_not_planned_again(app: App) -> None:
    laundry = app.do("add", title="Laundry", duration_min=90, due="2026-10-20T20:00", background=True)["item"]["id"]
    replan(app.conn, app.now_utc)
    assert blocks(app, "Laundry")
    app.do("log", id=laundry, start="2026-10-19T08:30", end="2026-10-19T08:45")
    replan(app.conn, app.now_utc)
    assert blocks(app, "Laundry") == []


def test_a_start_gone_by_is_one_laundry_planned_again_not_two_hours_of_it(app: App) -> None:
    # 1 Nov: "why are there three events named laundry": each start gone by unstarted was drawn as the whole two
    # hours, cut in two at now, beside the start planned again.
    from friday.core.time import parse_utc

    planner = app.do("settings")["planner"]
    app.do("settings_set", key="planner", value=planner | {"assume_unreviewed": "not_done"})  # yours: missed
    app.do("add", title="Laundry", duration_min=120, due="2026-10-20T23:00", background=True)
    replan(app.conn, app.now_utc)
    (first,) = blocks(app, "Laundry")
    app.now_utc = parse_utc(first["start"] + "Z") + 4 * 60 + 45  # gone by, unstarted (New York is UTC-4)
    replan(app.conn, app.now_utc)
    shown = blocks(app, "Laundry")
    assert len(shown) == 1 and shown[0]["state"] is None and shown[0]["background"]
    assert shown[0]["start"] > first["start"]


# 24 Dec, the audit: a project with a step that runs by itself. Started, the step leaves the plan on purpose, and its
# project read "Not planned yet" ("Some steps don't fit before the due") until the laundry was ticked off; before that,
# the project's planned finish was the week's last day, because the plan holds only the step's first quarter hour.


def moving_house(app: App) -> tuple[int, int, int]:
    project = app.do("add", title="Move house", preset="Project", due="2026-10-22T17:00")["item"]["id"]
    laundry = app.do("add", title="Laundry", parent_id=project, duration_min=120, background=True)["item"]["id"]
    pack = app.do("add", title="Pack", parent_id=project, duration_min=60)["item"]["id"]
    app.do("step_any_time", id=pack, any_time=True)
    replan(app.conn, app.now_utc)
    return project, laundry, pack


def the_project(app: App) -> dict:
    replan(app.conn, app.now_utc)
    return app.do("projects")[0]


def test_a_project_is_finished_when_its_run_ends_not_on_the_weeks_last_day(app: App) -> None:
    _, laundry, pack = moving_house(app)
    ends = {b["item_id"]: b["end"] for b in app.do("plan")["blocks"]}
    shown = the_project(app)
    assert shown["status"] == "on_track"
    assert shown["step_finish"] == {str(laundry): ends[laundry], str(pack): ends[pack]}
    assert shown["planned_finish"] == max(ends.values())


def test_starting_the_run_keeps_its_project_on_track(app: App) -> None:
    _, laundry, pack = moving_house(app)
    pack_ends = next(b["end"] for b in app.do("plan")["blocks"] if b["item_id"] == pack)
    app.do("start", id=laundry)
    for at in ("09:20", "10:40"):
        shown = the_project(app.at(f"2026-10-19T{at}"))
        assert shown["status"] == "on_track", at
        assert shown["step_finish"][str(laundry)] == "2026-10-19T11:00"
        assert shown["planned_finish"] == max("2026-10-19T11:00", pack_ends)
    app.at("2026-10-19T11:30")  # its two hours are over, and it isn't ticked off yet
    assert the_project(app)["status"] == "on_track"


def test_a_run_stopped_early_leaves_its_project_on_track_too(app: App) -> None:
    _, laundry, pack = moving_house(app)
    app.do("start", id=laundry)
    app.at("2026-10-19T09:20").do("stop")
    shown = the_project(app)  # begun at 9 for two hours, it goes on by itself
    assert (shown["status"], shown["planned_finish"]) == ("on_track", "2026-10-19T11:00")
    app.do("done", id=pack)
    shown = the_project(app)
    assert (shown["status"], shown["planned_finish"]) == ("on_track", "2026-10-19T11:00")


def test_a_run_not_started_that_has_no_place_is_still_not_planned(app: App) -> None:
    project, laundry, _ = moving_house(app)
    app.conn.execute("DELETE FROM blocks WHERE item_id = ?", [laundry])
    app.conn.execute("UPDATE plans SET report = json_remove(report, ?)", [f"$.allocation_finish.{laundry}"])
    assert app.do("projects")[0]["status"] == "unplanned"
