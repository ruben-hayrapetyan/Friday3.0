"""A project is planned by its steps, so an hour locked for the project itself holds nothing once it has one (24 Dec,
the simulated crowd, 18 lives of 401: locked for Monday 1:30pm while it was one piece of work, then given a step, it
was planned nowhere on Monday and nothing said so). Friday says so; and a project with steps can't be given a time."""

from pathlib import Path

import pytest

from friday.core.items import FieldError
from tests.commands.helpers import App, new_app

LOCK = {"start": "2026-10-20T13:30", "end": "2026-10-20T14:30", "kind": "locked"}
SAID = (
    "Your lock on Thesis (Tue 1:30pm) doesn't count any more: Thesis is planned by its steps now. "
    "Lock one of them instead"
)


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)  # Monday 19 Oct, 9am


def made(app: App, **fields: object) -> int:
    return app.do("add", **{"title": "Thesis", "preset": "Project", "duration_min": 240, **fields})["item"]["id"]


def step(app: App, project: int, title: str = "Outline") -> int:
    return app.do("add", title=title, duration_min=60, parent_id=project)["item"]["id"]


def said(app: App) -> list[str]:
    app.do("replan")
    return [n for n in app.do("status")["notices"] if "Thesis" in n]


def planned(app: App, item_id: int) -> list[str]:
    plan = app.do("plan", start="2026-10-19T00:00", end="2026-10-26T00:00")
    return [b["start"] for b in plan["blocks"] if b["item_id"] == item_id]


def test_a_lock_from_before_its_first_step_says_it_no_longer_counts(app: App) -> None:
    thesis = made(app)
    app.do("pin", id=thesis, **LOCK)
    assert said(app) == []
    assert LOCK["start"] in planned(app, thesis)  # one piece of work: held, as ever
    outline = step(app, thesis)
    assert said(app) == [SAID]
    app.do("drop", id=outline)  # one piece of work again: so is its lock
    assert said(app) == []
    assert LOCK["start"] in planned(app, thesis)


@pytest.mark.parametrize("over", ["unpinned", "past", "finished", "only asked for"])
def test_nothing_is_said_of_one_that_is_no_lock_ahead(app: App, over: str) -> None:
    thesis = made(app)
    app.do("pin", id=thesis, **(LOCK | ({"kind": "preferred"} if over == "only asked for" else {})))
    step(app, thesis)
    if over == "unpinned":
        app.do("unpin", id=thesis)
    elif over == "past":
        app.now_utc += 30 * 60  # Tuesday, 3pm
    elif over == "finished":
        app.do("done", id=thesis)
    assert said(app) == []


def test_a_lock_on_a_step_is_kept_and_says_nothing(app: App) -> None:
    thesis = made(app)
    outline = step(app, thesis)
    app.do("pin", id=outline, **LOCK)
    assert said(app) == []
    assert LOCK["start"] in planned(app, outline)


def test_an_events_time_held_for_it_says_so_as_the_events(app: App) -> None:
    thesis = made(app)
    event = app.do("add", title="Writing hour", when="fixed", start=LOCK["start"], end=LOCK["end"])["item"]["id"]
    app.do("event_hold", id=event, task_id=thesis)
    assert said(app) == []
    step(app, thesis)
    assert said(app) == [
        "Writing hour's time for Thesis (Tue 1:30pm) doesn't count any more: Thesis is planned by its steps now. "
        "Pick one of them for it instead"
    ]


@pytest.mark.parametrize("kind", ["locked", "preferred"])
def test_a_project_with_steps_cant_be_given_a_time(app: App, kind: str) -> None:
    thesis = made(app)
    outline = step(app, thesis)
    event = app.do("add", title="Writing hour", when="fixed", start=LOCK["start"], end=LOCK["end"])["item"]["id"]
    for name, given in (
        ("pin", {"id": thesis, **LOCK, "kind": kind}),
        ("event_hold", {"id": event, "task_id": thesis}),
    ):
        with pytest.raises(FieldError, match="Thesis is planned by its steps: pick one of them instead"):
            app.do(name, **given)
    assert app.table("pins") == []
    app.do("drop", id=outline)
    app.do("pin", id=thesis, **LOCK)  # no steps now: one piece of work again
    assert len(app.table("pins")) == 1
