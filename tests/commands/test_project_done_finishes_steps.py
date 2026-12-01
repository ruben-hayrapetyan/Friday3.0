"""Done on a project finishes the steps under it still to do (1 Dec, the user's choice, "Finish its steps too": they
stayed open and planned under a project gone from the Projects page). One Undo opens them all again; they're done, not
timed, so Friday learns no length from them. Whole system, a scratch Friday, Monday 19 October 2026 9am."""

import random
from pathlib import Path

import pytest

from friday.planner.service import replan
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def statuses(app: App) -> dict[int, str]:
    return {r["id"]: r["status"] for r in app.table("items")}


def essay(app: App) -> dict[str, int]:
    pid = app.do("add", title="Essay", preset="Project", due="2026-10-30T17:00", duration_min=60)["item"]["id"]
    ids = {"project": pid}
    for name in ("Outline", "Draft", "Revise"):
        ids[name] = app.do("add", title=name, parent_id=pid, duration_min=60)["item"]["id"]
    app.do("done", id=ids["Outline"])
    return ids


def test_done_on_a_project_finishes_its_open_steps(app: App) -> None:
    ids = essay(app)
    app.do("done", id=ids["project"])
    now = statuses(app)
    assert {now[ids[k]] for k in ("project", "Outline", "Draft", "Revise")} == {"done"}
    assert ids["project"] not in {p["item"]["id"] for p in app.do("projects")}
    replan(app.conn, app.now_utc)
    plan = app.table("plans")[-1]["id"]
    assert not [
        b for b in app.table("blocks") if b["plan_id"] == plan and b["item_id"] in (ids["Draft"], ids["Revise"])
    ]


def test_one_undo_opens_them_again_and_only_them(app: App) -> None:
    ids = essay(app)
    before = statuses(app)
    app.do("done", id=ids["project"])
    app.do("undo", command_id=app.results[-1].command_id)
    assert statuses(app) == before  # Outline, done before, stays done


def test_steps_of_steps_finish_too(app: App) -> None:
    pid = app.do("add", title="Thesis", preset="Project", due="2026-10-30T17:00", duration_min=60)["item"]["id"]
    chapter = app.do("add", title="Chapter 1", parent_id=pid, duration_min=60)["item"]["id"]
    figures = app.do("add", title="Figures", parent_id=chapter, duration_min=30)["item"]["id"]
    app.do("done", id=pid)
    assert statuses(app)[chapter] == "done" and statuses(app)[figures] == "done"


def test_no_length_learned_from_the_steps(app: App) -> None:
    ids = essay(app)
    finished_before = {r["item_id"] for r in app.table("completions")}
    app.do("done", id=ids["project"])
    finished = {r["item_id"] for r in app.table("completions")} - finished_before
    assert finished == {ids["project"]}


def test_a_timer_on_a_step_stops_with_its_time_kept(app: App) -> None:
    ids = essay(app)
    app.do("start", id=ids["Draft"])
    app.now_utc += 40
    app.do("done", id=ids["project"])
    assert not app.table("timer")
    assert sum(r["minutes"] for r in app.table("progress") if r["item_id"] == ids["Draft"]) >= 40


def test_a_step_ticked_off_alone_leaves_the_others(app: App) -> None:
    ids = essay(app)
    app.do("done", id=ids["Draft"])
    assert statuses(app)[ids["Revise"]] == "todo" and statuses(app)[ids["project"]] == "todo"


@pytest.mark.parametrize("seed", range(10))
def test_random_trees_nothing_open_under_something_done(app: App, seed: int) -> None:
    """Random projects with steps and steps of steps, random ticks, opening again and undos: nothing still to do under
    something done, and an undo of a tick puts every status back as it was."""
    rng = random.Random(seed)
    nodes = [app.do("add", title=f"P{n}", preset="Project", due="2026-10-30T17:00", duration_min=60)["item"]["id"]
             for n in range(2)]  # fmt: skip
    for n in range(10):
        nodes.append(app.do("add", title=f"S{n}", parent_id=rng.choice(nodes), duration_min=30)["item"]["id"])
    for n in range(15):
        move = rng.choice(["done", "done", "reopen"])
        node = rng.choice(nodes)
        before = statuses(app)
        try:
            app.do(move, id=node)
        except Exception:  # noqa: BLE001, S112 (refused: done already, open already)
            continue
        if move == "done":  # an undo of a tick puts every status back as it was; then tick it again
            app.do("undo", command_id=app.results[-1].command_id)
            assert statuses(app) == before, f"undo of done at {n}"
            app.do("done", id=node)
        rows = {r["id"]: r for r in app.table("items")}
        for r in rows.values():
            parent = rows.get(r["parent_id"]) if r["parent_id"] else None
            if r["status"] == "todo" and parent is not None:
                assert parent["status"] != "done", f"{move} at {n}: {parent['title']} done, {r['title']} to do"
