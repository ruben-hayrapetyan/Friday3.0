"""Undoing the add that made a category, once something else is in it (the proposed changes, 22 Dec: add "One" in a new
category, add "Two" in it, undo the first: a database error, and nothing was undone). The category stays while anything
is in it or you've changed it; undone and redone, all is as it was."""

from pathlib import Path

import pytest

from friday.core.items import FieldError
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def added(app: App, title: str, **more: object) -> int:
    """The command that added it."""
    app.do("add", title=title, duration_min=30, **more)
    return app.results[-1].command_id or 0


def there(app: App) -> dict[str, str | None]:
    names = {a["id"]: a["name"] for a in app.table("areas")}
    return {i["title"]: names.get(i["area_id"]) for i in app.table("items")}


def test_the_first_is_undone_and_the_category_stays_for_the_second(app: App) -> None:
    first = added(app, "One", area="Physics")
    added(app, "Two", area="Physics")
    app.do("undo", command_id=first)
    assert there(app) == {"Two": "Physics"}


def test_undoing_the_undo_brings_it_back_in_its_category(app: App) -> None:
    first = added(app, "One", area="Physics")
    added(app, "Two", area="Physics")
    app.do("undo", command_id=first)
    app.do("undo", command_id=app.results[-1].command_id)
    assert there(app) == {"One": "Physics", "Two": "Physics"}


def test_with_nothing_else_in_it_the_category_goes_too(app: App) -> None:
    first = added(app, "One", area="Physics")
    app.do("undo", command_id=first)
    assert there(app) == {} and not app.table("areas")
    app.do("undo", command_id=app.results[-1].command_id)
    assert there(app) == {"One": "Physics"}


def test_both_undone_the_first_last_leaves_no_category(app: App) -> None:
    first, second = added(app, "One", area="Physics"), added(app, "Two", area="Physics")
    app.do("undo", command_id=second)
    app.do("undo", command_id=first)
    assert there(app) == {} and not app.table("areas")


def test_a_repeat_in_it_keeps_the_category(app: App) -> None:
    """A repeat keeps its category in its template, where the database can't see it: its next times would have had a
    category that isn't there."""
    first = added(app, "One", area="Physics")
    app.do("series_add", title="Lab", every="week", duration_min=30, area="Physics")
    app.do("undo", command_id=first)
    assert [a["name"] for a in app.table("areas")] == ["Physics"]
    app.at("2026-12-01T09:00")
    app.do("materialize")
    assert set(there(app).values()) == {"Physics"}


def test_a_category_you_have_changed_since_stays_as_you_made_it(app: App) -> None:
    first = added(app, "One", area="Physics")
    app.do("area_edit", id=app.table("areas")[0]["id"], color="#112233")
    app.do("undo", command_id=first)
    assert there(app) == {} and [a["color"] for a in app.table("areas")] == ["#112233"]


def test_a_project_with_steps_added_since_says_what_to_do(app: App) -> None:
    """The same trap: the steps are in the project whose adding would be undone. It isn't a category to leave behind,
    so Friday says why not, in words, and changes nothing."""
    app.do("add", title="Thesis", preset="Project", due="2026-11-20T17:00")
    first, project = app.results[-1].command_id, app.results[-1].result["item"]["id"]
    app.do("add", title="Outline", duration_min=30, parent_id=project)
    was = app.table("items")
    with pytest.raises(FieldError, match="Thesis.*since"):
        app.do("undo", command_id=first)
    assert app.table("items") == was
    app.do("undo", command_id=app.results[-1].command_id)  # the step first, then the project
    app.do("undo", command_id=first)
    assert not app.table("items")


def test_a_project_with_a_repeat_added_since_says_so_too(app: App) -> None:
    app.do("add", title="Thesis", preset="Project", due="2026-11-20T17:00")
    first, project = app.results[-1].command_id, app.results[-1].result["item"]["id"]
    app.do("series_add", title="Write", every="week", duration_min=30, parent_id=project)
    with pytest.raises(FieldError, match="Thesis.*since"):
        app.do("undo", command_id=first)
    app.at("2026-12-01T09:00")
    app.do("materialize")
