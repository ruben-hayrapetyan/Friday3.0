"""Adding things once you've deleted a kind Friday guesses (the audit, 23 Dec: with Errand deleted, every undated to-do
ended in an error, "no preset named 'Errand'"). Whatever kinds are gone, what you add goes under one you have."""

from pathlib import Path

import pytest

from friday.commands.kinds import MADE_AS, READ_INTO
from friday.core.presets import DEFAULT_PRESETS
from tests.commands.helpers import App, new_app

DELETABLE = sorted(set(DEFAULT_PRESETS) - set(READ_INTO) - set(MADE_AS))
LINES = [
    "call mom again",
    "buy milk due fri",
    "groceries every week due sunday",
    "groceries 10am-2pm 45m",
    "lunch every day 11:30am-2pm 30m",
    "maybe go to the gym",
    "guitar ~1h/day",
    "meeting tomorrow 3-4pm",
    "read chapter 4 due fri",
    "essay project due fri 6h",
    "clean the kitchen",
]
FIELDS = [
    {"title": "buy milk"},
    {"title": "Guitar", "amount": "open"},
    {"title": "Movie night", "certainty": "tentative"},
    {"title": "Lunch"},
    {"title": "Meeting", "when": "fixed", "start": "2026-10-20T15:00", "end": "2026-10-20T16:00"},
    {"title": "Water plants", "every": "day"},
]


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def add_everything(app: App, gone: set[str]) -> None:
    for more in [{"text": line} for line in LINES] + FIELDS:
        app.do("add", **more)
    kinds = {i["preset"] for i in app.table("items")}
    assert kinds and not kinds & gone


@pytest.mark.parametrize("kind", DELETABLE)
def test_one_deleted(app: App, kind: str) -> None:
    app.do("kind_remove", name=kind, move_to="Assignment")
    add_everything(app, {kind})


def test_every_one_you_can_delete_deleted(app: App) -> None:
    for kind in DELETABLE:
        app.do("kind_remove", name=kind, move_to="Assignment")
    add_everything(app, set(DELETABLE))


def test_a_loose_to_do_is_a_task_once_errand_is_gone(app: App) -> None:
    app.do("kind_remove", name="Errand", move_to="Chore")
    assert app.do("add", title="buy milk")["item"]["preset"] == "Task"


def test_a_step_without_a_kind_is_still_its_projects_kind(app: App) -> None:
    app.do("kind_remove", name="Errand", move_to="Chore")
    project = app.do("add", title="Thesis", preset="Project", due="2026-11-20T17:00")["item"]["id"]
    app.do("add", title="Outline", parent_id=project, preset="Assignment")
    assert app.do("add", text="polish it", parent_id=project)["item"]["preset"] == "Assignment"


def test_with_every_kind_there_nothing_changes(app: App) -> None:
    assert app.do("add", title="buy milk")["item"]["preset"] == "Errand"
    assert app.do("add", text="groceries 10am-2pm 45m")["item"]["preset"] == "Errand"
