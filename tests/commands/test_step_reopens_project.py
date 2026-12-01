"""A step to do in a finished project opens the project again (1 Dec, the random worlds: a project's last step ticked
off finished the project; a step added to it afterwards was planned, while the project stayed done and left the
Projects page, so nothing there said what the step waited for). As a step reopened already did. Whole system, a
scratch Friday, Monday 19 October 2026 9am."""

import random
from pathlib import Path

import pytest

from friday.planner.service import replan
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def status(app: App, item: int) -> str:
    return next(r["status"] for r in app.table("items") if r["id"] == item)


def finished_project(app: App) -> tuple[int, int]:
    project = app.do("add", title="Essay", preset="Project", due="2026-10-30T17:00", duration_min=60)["item"]["id"]
    outline = app.do("add", title="Outline", parent_id=project, duration_min=60)["item"]["id"]
    app.do("done", id=outline)
    assert status(app, project) == "done"
    return project, outline


def on_projects_page(app: App) -> set[int]:
    return {p["item"]["id"] for p in app.do("projects")}


def last_command(app: App) -> int:
    return app.results[-1].command_id


def test_a_step_added_to_a_finished_project_opens_it(app: App) -> None:
    project, _ = finished_project(app)
    draft = app.do("add", title="Draft", parent_id=project, duration_min=120)["item"]["id"]
    assert status(app, project) == "todo"
    assert project in on_projects_page(app)
    replan(app.conn, app.now_utc)
    plan = app.table("plans")[-1]["id"]
    assert any(b["item_id"] == draft for b in app.table("blocks") if b["plan_id"] == plan)


def test_undo_takes_the_step_and_the_opening_back(app: App) -> None:
    project, _ = finished_project(app)
    app.do("add", title="Draft", parent_id=project, duration_min=120)
    app.do("undo", command_id=last_command(app))
    assert status(app, project) == "done"
    assert [r["title"] for r in app.table("items") if r["title"] == "Draft" and r["status"] == "todo"] == []


def test_a_to_do_moved_into_a_finished_project_opens_it_and_undo_closes_it(app: App) -> None:
    project, _ = finished_project(app)
    loose = app.do("add", title="Cite sources", duration_min=30)["item"]["id"]
    app.do("edit", id=loose, parent_id=project)
    assert status(app, project) == "todo"
    app.do("undo", command_id=last_command(app))
    assert status(app, project) == "done"


def test_a_done_step_moved_in_leaves_it_finished(app: App) -> None:
    project, _ = finished_project(app)
    other = app.do("add", title="Read chapter", duration_min=30)["item"]["id"]
    app.do("done", id=other)
    app.do("edit", id=other, parent_id=project)
    assert status(app, project) == "done"


def test_an_open_project_is_left_as_it_is(app: App) -> None:
    project = app.do("add", title="Essay", preset="Project", due="2026-10-30T17:00", duration_min=60)["item"]["id"]
    app.do("add", title="Outline", parent_id=project, duration_min=60)
    app.do("add", title="Draft", parent_id=project, duration_min=60)
    assert status(app, project) == "todo"


def test_a_step_under_a_finished_step_opens_both(app: App) -> None:
    """Steps of steps: the step a new one goes under, and the project around it, both open again."""
    project = app.do("add", title="Thesis", preset="Project", due="2026-10-30T17:00", duration_min=60)["item"]["id"]
    chapter = app.do("add", title="Chapter 1", parent_id=project, duration_min=60)["item"]["id"]
    app.do("done", id=chapter)
    assert status(app, project) == "done" and status(app, chapter) == "done"
    app.do("add", title="Fix figures", parent_id=chapter, duration_min=30)
    assert status(app, chapter) == "todo" and status(app, project) == "todo"


@pytest.mark.parametrize("seed", range(16))
def test_random_never_a_finished_project_with_a_step_to_do(app: App, seed: int) -> None:
    """Random adds, ticks, moves, reopenings and undos: a project is never done while a step under it is still to do.
    Ticks go to steps with nothing open under them (ticking off a project with steps still open is its own question,
    not this one), and Undo never reaches back past the projects being made."""
    rng = random.Random(seed)
    projects = [app.do("add", title=f"P{n}", preset="Project", due="2026-10-30T17:00", duration_min=60)["item"]["id"]
                for n in range(2)]  # fmt: skip
    steps: list[int] = []
    made_projects = len(app.results)
    for n in range(25):
        move = rng.choice(["add", "add", "done", "move", "undo", "reopen"])
        try:
            if move == "add":
                steps.append(
                    app.do("add", title=f"S{n}", parent_id=rng.choice(projects), duration_min=30)["item"]["id"]
                )
            elif move == "done" and steps:
                step = rng.choice(steps)
                if not [r for r in app.table("items") if r["parent_id"] == step and r["status"] == "todo"]:
                    app.do("done", id=step)
            elif move == "move" and steps:
                app.do("edit", id=rng.choice(steps), parent_id=rng.choice(projects))
            elif move == "reopen" and steps:
                app.do("reopen", id=rng.choice(steps))
            elif move == "undo" and len(app.results) > made_projects:
                app.do("undo", command_id=last_command(app))
        except Exception:  # noqa: BLE001, S110 (a refusal is fine: the invariant is what's checked)
            pass
        items = {r["id"]: r for r in app.table("items")}
        for r in items.values():
            parent = items.get(r["parent_id"]) if r["parent_id"] else None
            if r["status"] == "todo" and parent is not None:
                assert parent["status"] != "done", f"step {n} ({move}): {parent['title']} done with {r['title']} to do"
