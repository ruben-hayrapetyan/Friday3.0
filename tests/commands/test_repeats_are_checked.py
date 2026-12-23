"""A repeat needs a title and days that exist, and says so (23 Dec: a simulated person's repeat with no title, or from a
day that isn't one, broke Friday instead: "Something went wrong inside Friday")."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from friday.core.items import FieldError
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


@pytest.mark.parametrize("title", [None, "", "   "])
def test_a_repeat_with_no_title_is_asked_for_one(app: App, title: str | None) -> None:
    for more in ({"duration_min": 30}, {"start": "2026-10-20T09:00", "end": "2026-10-20T10:00"}):
        with pytest.raises(FieldError, match="give it a title"):
            app.do("series_add", title=title, every="day", **more)
    assert not app.table("series") and not app.table("items")


@pytest.mark.parametrize("day", ["soon", "2026-02-30", "2026-10-20T09:00"])
def test_a_day_that_is_not_one_is_said_so(app: App, day: str) -> None:
    lab = app.do("series_add", title="Lab", every="day", duration_min=30)["id"]
    item = app.table("items")[0]["id"]
    for name, given in (("series_add", {"title": "Gym", "every": "day", "duration_min": 30, "start_date": day}),
                        ("series_edit", {"id": lab, "title": "Labs", "from_date": day}),
                        ("edit", {"id": item, "title": "Labs", "from_date": day})):  # fmt: skip
        with pytest.raises((FieldError, ValidationError), match="day"):
            app.do(name, **given)
    assert {s["id"] for s in app.table("series")} == {lab}


def test_a_repeat_can_not_be_part_of_its_own_times_or_of_what_is_gone(app: App) -> None:
    lab = app.do("series_add", title="Lab", every="day", duration_min=30)["id"]
    own = app.table("items")[1]["id"]
    before = app.table("items")
    for parent, why in ((own, "inside itself"), (9999, "isn't there any more")):
        with pytest.raises(FieldError, match=why):
            app.do("series_edit", id=lab, from_date="2026-10-21", parent_id=parent)
    with pytest.raises(FieldError, match="isn't there any more"):
        app.do("series_add", title="Gym", every="day", duration_min=30, parent_id=9999)
    assert app.table("items") == before


def test_a_repeat_can_be_steps_of_a_project(app: App) -> None:
    project = app.do("add", title="Thesis", preset="Project", due="2026-11-20T17:00")["item"]["id"]
    lab = app.do("series_add", title="Write", every="day", duration_min=30, parent_id=project)["id"]
    app.do("series_edit", id=lab, from_date="2026-10-21", duration_min=45, parent_id=project)
    assert {i["parent_id"] for i in app.table("items") if i["title"] == "Write"} == {project}


@pytest.mark.parametrize("day", ["soon", "2026-11-30T14:00", "2026-02-30"])
def test_a_last_day_that_is_not_one_is_said_so(app: App, day: str) -> None:
    lab = app.do("series_add", title="Lab", every="day", duration_min=30)["id"]
    with pytest.raises((FieldError, ValidationError), match="day"):
        app.do("series_end", id=lab, last=day)


@pytest.mark.parametrize(
    "change",
    [
        {"chunk_cost": 8},  # a database error
        {"when": "fixed"},  # a KeyError: no times given
        {"amount": "open"},  # each time was made with a due it can't have, and no page could change it after
        {"amount": "elastic"},
        {"amount": "target"},
        {"max_chunk_min": 5, "min_chunk_min": 30},
        {"shape": "one_sitting", "max_chunk_min": 30},
        {"color": "#d97757"},
        {"title": " "},
    ],
    ids=lambda c: ",".join(c),
)
def test_a_change_a_new_one_could_not_have_is_refused_and_changes_nothing(app: App, change: dict) -> None:
    """23 Dec, simulated people: a repeat's change wasn't checked as a new item's is, so it broke in the database or
    left times that nothing could be changed on."""
    lab = app.do("series_add", title="Lab", every="day", duration_min=30)["id"]
    items, repeats = app.table("items"), app.table("series")
    with pytest.raises((FieldError, ValidationError)):
        app.do("series_edit", id=lab, from_date="2026-10-21", **change)
    with pytest.raises((FieldError, ValidationError)):
        app.do("edit", id=items[3]["id"], from_date=items[3]["occurrence_date"], **change)
    assert (app.table("items"), app.table("series")) == (items, repeats)


@pytest.mark.parametrize(
    "change",
    [{"duration_min": 45}, {"every": "week"}, {"title": "Labs", "color": "red"}, {"shape": "one_sitting"},
     {"amount": "elastic", "min_min": 15, "ideal_min": 30, "max_min": 60}, {"importance": 5, "energy": "deep"},
     {"when": "fixed", "start": "2026-10-21T09:00", "end": "2026-10-21T10:00"}],
    ids=lambda c: ",".join(c),
)  # fmt: skip
def test_a_change_it_can_have_still_works(app: App, change: dict) -> None:
    lab = app.do("series_add", title="Lab", every="day", duration_min=30)["id"]
    app.do("series_edit", id=lab, from_date="2026-10-21", **change)
    assert len(app.table("series")) == 2


def test_a_flexible_repeat_given_a_time_is_at_that_time(app: App) -> None:
    """The time was left out when the pattern stayed the same, and the change broke (a KeyError)."""
    lab = app.do("series_add", title="Lab", every="day", duration_min=30)["id"]
    app.do(
        "series_edit", id=lab, from_date="2026-10-21", when="fixed", start="2026-10-21T09:00", end="2026-10-21T10:15"
    )
    timed = [i for i in app.table("items") if i["start_utc"]]
    assert {(i["start_utc"][11:16], i["end_utc"][11:16]) for i in timed if i["occurrence_date"] < "2026-11-01"} == {
        ("13:00", "14:15")
    }
    assert min(i["occurrence_date"] for i in timed) == "2026-10-21"
