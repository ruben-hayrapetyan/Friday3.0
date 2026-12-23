"""Undoing the add of a repeat days later (23 Dec): each night Friday adds its next times, which weren't part of the
add, and undoing it broke in the database. They go with it, unless you've done something with one."""

from pathlib import Path

import pytest

from friday.core.items import FieldError
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def a_lab_with_later_times(app: App) -> tuple[int, int]:
    """The command that added it, and the newest of its times, made since."""
    app.do("series_add", title="Lab", every="day", duration_min=30)
    first, before = app.results[-1].command_id or 0, len(app.table("items"))
    app.at("2026-10-26T09:00")
    app.do("materialize")
    assert len(app.table("items")) > before
    return first, app.table("items")[-1]["id"]


def test_its_later_times_go_with_it(app: App) -> None:
    first, _ = a_lab_with_later_times(app)
    app.do("undo", command_id=first)
    assert not app.table("items") and not app.table("series")


def test_undoing_that_undo_brings_them_all_back(app: App) -> None:
    first, _ = a_lab_with_later_times(app)
    was = app.table("items"), app.table("series")
    app.do("undo", command_id=first)
    app.do("undo", command_id=app.results[-1].command_id)
    assert (app.table("items"), app.table("series")) == was


@pytest.mark.parametrize("did", ["done", "drop", "log", "start", "edit", "pin"])
def test_one_you_did_something_with_is_kept_and_said(app: App, did: str) -> None:
    first, newest = a_lab_with_later_times(app)
    more = {
        "log": {"start": "2026-10-26T08:00", "end": "2026-10-26T08:30"},
        "edit": {"title": "Lab, room 4"},
        "pin": {"start": "2026-10-28T10:00", "end": "2026-10-28T10:30"},
    }
    app.do(did, id=newest, **more.get(did, {}))
    was = app.table("items"), app.table("series"), app.table("progress"), app.table("timer"), app.table("pins")
    with pytest.raises(FieldError, match="Lab|worked"):
        app.do("undo", command_id=first)
    assert (
        app.table("items"),
        app.table("series"),
        app.table("progress"),
        app.table("timer"),
        app.table("pins"),
    ) == was


def test_a_change_from_a_day_on_is_undone_with_the_times_made_since(app: App) -> None:
    lab = app.do("series_add", title="Lab", every="day", duration_min=30)["id"]
    titles = {i["occurrence_date"]: i["title"] for i in app.table("items")}
    app.do("series_edit", id=lab, from_date="2026-10-21", title="Workshop")
    change = app.results[-1].command_id
    app.at("2026-10-26T09:00")
    app.do("materialize")
    app.do("undo", command_id=change)
    assert len(app.table("series")) == 1
    assert {i["occurrence_date"]: i["title"] for i in app.table("items")} == titles
