"""A project's "More on" step, the length it has beyond its other steps, stays true to the project (24 Dec, found while
fixing the audit's): renamed with it, and as long as what's left once a step you dropped is opened again."""

from pathlib import Path

import pytest

from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def thesis(app: App) -> tuple[int, int]:
    """Ten hours, a two-hour step of them: eight more on it."""
    project = app.do("add", title="Thesis", preset="Project", due="2026-11-20T17:00", duration_min=600)["item"]["id"]
    outline = app.do("add", title="Outline", parent_id=project, duration_min=120)["item"]["id"]
    assert more(app) == {"More on Thesis": 480}
    return project, outline


def more(app: App) -> dict[str, int]:
    """The open steps Friday keeps for the rest of a project, and their lengths."""
    return {
        i["title"]: i["duration_units"] * 15
        for i in app.table("items")
        if i["status"] == "todo" and i["parent_id"] and i["title"] != "Outline"
    }


def test_renamed_with_its_project_and_back_with_one_undo(app: App) -> None:
    project, _ = thesis(app)
    renaming = app.full("edit", payload={"id": project, "title": "Dissertation"})
    assert more(app) == {"More on Dissertation": 480}
    app.do("undo", command_id=renaming.command_id)
    assert more(app) == {"More on Thesis": 480}


def test_a_name_you_gave_it_is_yours(app: App) -> None:
    project, _ = thesis(app)
    rest = next(i["id"] for i in app.table("items") if i["title"] == "More on Thesis")
    app.do("edit", id=rest, title="Write it up")
    app.do("edit", id=project, title="Dissertation")
    assert more(app) == {"Write it up": 480}


def test_a_step_dropped_and_opened_again_takes_its_time_back_from_the_rest(app: App) -> None:
    _, outline = thesis(app)
    app.do("add", title="Read sources", parent_id=thesis_id(app), duration_min=60)
    app.do("drop", id=outline)
    assert more(app) == {"More on Thesis": 540, "Read sources": 60}
    app.do("reopen", id=outline)
    assert more(app) == {"More on Thesis": 420, "Read sources": 60}


def thesis_id(app: App) -> int:
    return next(i["id"] for i in app.table("items") if i["title"] == "Thesis")


def test_a_step_ticked_off_and_opened_again_changes_nothing(app: App) -> None:
    _, outline = thesis(app)
    app.do("done", id=outline)
    app.do("reopen", id=outline)
    assert more(app) == {"More on Thesis": 480}


def test_the_rest_you_deleted_isnt_made_again(app: App) -> None:
    _, outline = thesis(app)
    rest = next(i["id"] for i in app.table("items") if i["title"] == "More on Thesis")
    app.do("drop", id=rest)
    app.do("drop", id=outline)
    app.do("reopen", id=outline)
    assert more(app) == {}


def test_a_steps_kind_deleted_leaves_the_steps_adding_up_to_the_project(app: App) -> None:
    """24 Dec, the audit: a 30-minute chore became a 60-minute errand and the rest stayed, so ten and a half hours were
    planned of a ten-hour project."""
    project, _ = thesis(app)
    app.do("add", title="Tidy desk", parent_id=project, preset="Chore")
    app.do("add", title="Sweep", parent_id=project, preset="Chore")
    before = more(app)
    app.do("kind_remove", name="Chore", move_to="Errand")
    after = more(app)
    assert after["Tidy desk"] > before["Tidy desk"]  # the new kind's length
    assert sum(before.values()) == sum(after.values()) == 480


def test_the_rests_own_kind_deleted_too(app: App) -> None:
    project, _ = thesis(app)
    app.do("add", title="Tidy desk", parent_id=project, preset="Chore")
    rest = next(i["id"] for i in app.table("items") if i["title"] == "More on Thesis")
    app.do("edit", id=rest, preset="Chore")
    app.do("kind_remove", name="Chore", move_to="Errand")
    assert sum(more(app).values()) == 480
