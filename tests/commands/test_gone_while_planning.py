"""What's gone by the time its plan is ready isn't in the plan (23 Dec, found twice over: the audit, and a simulated
person who added a to-do and undid it while Friday was planning). The plan was made from how things were when Friday
began; saving it broke in the database, so that plan was lost and whoever waited for it waited in vain."""

from pathlib import Path

import pytest

from friday.planner.service import plan_snapshot, save_plan
from friday.planner.snapshot import take_snapshot
from friday.planner.store import current_plan
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def saved_after(app: App, *changes: tuple[str, dict]) -> set[str]:
    """The titles in the plan Friday saves when these are done while it plans."""
    snapshot = take_snapshot(app.conn, app.now_utc)
    made = plan_snapshot(snapshot, warm=False)
    for name, given in changes:
        app.do(name, **given)
    plan_id = save_plan(app.conn, snapshot, made, "test")
    saved = current_plan(app.conn)
    assert plan_id is not None and saved is not None and saved["id"] == plan_id
    titles = {i["id"]: i["title"] for i in app.table("items")}
    return {titles[b["item_id"]] for b in app.table("blocks") if b["plan_id"] == plan_id}


def test_an_add_undone_while_friday_plans_leaves_the_rest_planned(app: App) -> None:
    app.do("add", title="Essay", duration_min=60, due="2026-10-21T17:00")
    app.do("add", title="Quiz", duration_min=30, due="2026-10-21T17:00")
    undo = ("undo", {"command_id": app.results[-1].command_id})
    assert saved_after(app, undo) == {"Essay"}


def test_the_only_one_undone_leaves_an_empty_plan(app: App) -> None:
    app.do("add", title="Quiz", duration_min=30, due="2026-10-21T17:00")
    assert saved_after(app, ("undo", {"command_id": app.results[-1].command_id})) == set()


def test_a_repeat_deleted_or_changed_while_friday_plans(app: App) -> None:
    app.do("add", title="Essay", duration_min=60, due="2026-10-21T17:00")
    lab = app.do("series_add", title="Lab", every="day", duration_min=30)["id"]
    changed = ("series_edit", {"id": lab, "duration_min": 45})  # its open times are made again
    assert "Essay" in saved_after(app, changed)
    assert saved_after(app, ("series_delete", {"id": app.table("series")[-1]["id"]})) == {"Essay"}


def test_the_past_of_what_is_gone_goes_too(app: App) -> None:
    """The day's earlier blocks are carried from the last plan: those of something undone since, no more."""
    app.do("add", title="Quiz", duration_min=30, due="2026-10-19T12:00")
    undo = ("undo", {"command_id": app.results[-1].command_id})
    assert saved_after(app) == {"Quiz"}
    app.at("2026-10-19T11:00")
    assert saved_after(app, undo) == set()
