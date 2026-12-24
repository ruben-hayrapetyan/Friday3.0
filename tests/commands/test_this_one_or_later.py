"""How far a change to a repeating to-do goes (24 Dec, the user's answer: "Changing a repeating to-do: your change
shows at once, for this one. The row under it asks how far it goes; choose the second and every later one changes too.
Undo takes back either."). The page sends the change for this one, then the same again with `from_date`, the day its
repeat has it on: whatever was changed, the later ones end up as this one did, and so do those made later."""

from pathlib import Path
from typing import Any

import pytest

from tests.commands.helpers import App, new_app

DAY = "2026-10-20"  # a Tuesday


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path, now=f"{DAY}T09:00")
    app.do("area_add", name="Home")
    return app


def laundry(app: App, **more: Any) -> list[dict[str, Any]]:
    given = {"title": "Laundry", "preset": "Errand", "every": "week", "duration_min": 60} | more
    app.do("add", **given)
    return times(app)


def times(app: App) -> list[dict[str, Any]]:
    """Its open times in order, as their details say them, with the day its repeat has each on."""
    found = [r for r in app.table("items") if r["series_id"] and r["status"] == "todo"]
    return [app.do("item", id=r["id"])["item"] for r in sorted(found, key=lambda r: r["occurrence_date"])]


def far(app: App, one: dict[str, Any], **given: Any) -> Any:
    """ "From this one on", pressed under a change made to `one`."""
    return app.full("edit", payload={"id": one["id"], "from_date": one["occurrence_date"], **given}, provisional=False)


def alike(item: dict[str, Any], *but: str) -> dict[str, Any]:
    """What one time has in common with the next: not which it is, its days, or what's in the plan."""
    its = {"id", "occurrence_date", "due", "release", "start", "end", "waiting_on", *but}
    return {k: v for k, v in item.items() if k not in its}


CHANGES: dict[str, dict[str, Any]] = {
    "its name": {"title": "Laundry and sheets"},
    "its name, its length Friday's": {"title": "Read chapter 4"},
    "its tag": {"area": "Home"},
    "its kind": {"preset": "Assignment"},
    "a kind done in other pieces": {"preset": "Reading"},
    "its length": {"duration_min": 75},
    "a short one": {"duration_min": 15},
    "a long one": {"duration_min": 240},
    "Friday decides": {"duration_min": None},
    "a hard deadline": {"firmness": "hard"},
    "no deadline": {"firmness": "none"},
    "pointless late": {"expires": True},
    "runs by itself": {"background": True},
}


def test_a_time_says_the_day_its_repeat_has_it_on(app: App) -> None:
    assert [t["occurrence_date"] for t in laundry(app)[:3]] == ["2026-10-20", "2026-10-27", "2026-11-03"]
    app.do("add", title="Once", duration_min=30)
    once = next(r for r in app.table("items") if r["title"] == "Once")
    assert app.do("item", id=once["id"])["item"]["occurrence_date"] is None


@pytest.mark.parametrize("what", CHANGES)
def test_the_later_ones_become_what_this_one_did(app: App, what: str) -> None:
    decided = {"duration_min": None} if "Friday's" in what else {}
    first, second, *rest = laundry(app, **decided)
    given = CHANGES[what]
    app.do("edit", id=first["id"], **given)
    changed, *later = times(app)
    assert alike(changed) != alike(first) and [alike(t) for t in later] == [alike(t) for t in [second, *rest]]
    far(app, changed, **given)
    now = times(app)
    assert [t["id"] for t in now] == [t["id"] for t in [first, second, *rest]]  # the same ones, changed in place
    assert all(alike(t) == alike(changed) for t in now), [
        (k, v, alike(changed)[k]) for t in now for k, v in alike(t).items() if v != alike(changed)[k]
    ]
    app.now_utc += 28 * 1440
    app.do("materialize")
    made = [t for t in times(app) if t["id"] not in {n["id"] for n in now}]
    assert made and all(alike(t) == alike(changed) for t in made), "and those made later"


@pytest.mark.parametrize("what", CHANGES)
def test_undo_takes_back_the_later_ones_then_this_one(app: App, what: str) -> None:
    before = laundry(app)
    given = CHANGES[what]
    one = app.full("edit", payload={"id": before[0]["id"], **given}, provisional=False)
    after_one = times(app)
    later = far(app, before[0], **given)
    app.do("undo", command_id=later.command_id)
    assert times(app) == after_one, "back to just this one"
    app.do("undo", command_id=one.command_id)
    assert times(app) == before


def test_its_due_moves_every_later_one_as_far(app: App) -> None:
    first, *_ = laundry(app, due="2026-10-20T20:00")
    app.do("edit", id=first["id"], due="2026-10-21T18:00")
    far(app, first, due="2026-10-21T18:00")
    assert [t["due"] for t in times(app)[:3]] == ["2026-10-21T18:00", "2026-10-28T18:00", "2026-11-04T18:00"]


def test_two_changes_each_go_as_far_as_you_said(app: App) -> None:
    first, second, *_ = laundry(app)
    app.do("edit", id=first["id"], duration_min=90)
    app.do("edit", id=first["id"], title="Laundry and sheets")
    far(app, first, title="Laundry and sheets")
    one, two, *_ = times(app)
    assert (one["title"], one["duration_min"]) == ("Laundry and sheets", 90)
    assert (two["title"], two["duration_min"]) == ("Laundry and sheets", 60)
    far(app, first, duration_min=90)
    assert {t["duration_min"] for t in times(app)} == {90}


def test_one_that_ends_up_as_its_repeat_has_it_goes_on_with_it(app: App) -> None:
    """It was changed alone first, and stayed apart from its repeat for good: a later change from an earlier one on
    left it out."""
    first, second, *_ = laundry(app)
    app.do("edit", id=second["id"], duration_min=90)
    far(app, second, duration_min=90)
    app.do("edit", id=first["id"], title="Washing")
    far(app, first, title="Washing")
    assert {(t["title"]) for t in times(app)} == {"Washing"}
    assert [t["duration_min"] for t in times(app)[:3]] == [60, 90, 90]


def test_one_with_something_of_its_own_still_stays_apart(app: App) -> None:
    first, second, third, *_ = laundry(app)
    app.do("edit", id=second["id"], title="Laundry at Sam's")
    app.do("edit", id=first["id"], duration_min=90)
    far(app, first, duration_min=90)
    assert [t["duration_min"] for t in times(app)[:3]] == [90, 60, 90], "one you changed alone is as you left it"
    app.do("edit", id=second["id"], duration_min=30)
    far(app, second, duration_min=30)
    assert [(t["title"], t["duration_min"]) for t in times(app)[1:3]] == [("Laundry at Sam's", 30), ("Laundry", 30)]


def test_one_moved_in_time_takes_the_later_ones_from_its_own_day(app: App) -> None:
    first, second, third, *_ = laundry(app, due="2026-10-20T20:00")
    app.do("edit", id=second["id"], due="2026-11-05T20:00")  # put off past the third
    app.do("edit", id=second["id"], duration_min=90)
    far(app, second, duration_min=90)
    now = {t["id"]: t for t in times(app)}
    assert [now[t["id"]]["duration_min"] for t in (first, second, third)] == [60, 90, 90]
    assert now[second["id"]]["due"] == "2026-11-05T20:00" and now[third["id"]]["due"] == "2026-11-03T20:00"


def test_a_step_that_repeats_stays_its_projects(app: App) -> None:
    project = app.do("add", title="Move house", preset="Project")["item"]["id"]
    first, *_ = laundry(app, parent_id=project)
    app.do("edit", id=first["id"], title="Pack a room")
    far(app, first, title="Pack a room")
    assert {(t["title"], t["parent_id"]) for t in times(app) if t["parent_id"]} == {("Pack a room", project)}


def test_the_work_done_on_it_and_how_it_repeats_go_on(app: App) -> None:
    first, *_ = laundry(app)
    app.do("log", id=first["id"], start=f"{DAY}T07:00", end=f"{DAY}T07:30")
    row = app.do("series_list")[0]
    app.do("edit", id=first["id"], duration_min=90)
    far(app, first, duration_min=90)
    one = times(app)[0]
    assert (one["done_min"], one["remaining_min"]) == (30, 60)
    assert app.do("series_list")[0] | {"title": row["title"]} == row
