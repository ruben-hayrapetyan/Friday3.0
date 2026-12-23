"""What waits behind work with no room goes on without it (23 Dec, the audit: the Inbox's "Let them go on without it"
freed only the first step named, said "They go on without it", and the others still waited, unplanned; a wait you had
set yourself was refused). Each keeps the other waits it has."""

from pathlib import Path

import pytest

from friday.core.items import FieldError
from friday.planner.service import replan
from tests.commands.helpers import App, new_app
from tests.commands.test_project_planning import project
from tests.commands.test_step_waits import shown_of

DUE = "2026-10-30T17:00"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=14)


def task(app: App, title: str, **more: object) -> int:
    return int(app.do("add", title=title, preset="Assignment", duration_min=60, due=DUE, **more)["item"]["id"])


def waiting(app: App) -> dict[int, list[int]]:
    """What waits, by what it waits for, as the plan says: {the work with no room: [what waits]}."""
    replan(app.conn, app.now_utc)
    late = next((d for d in app.do("status")["decisions"] if d["kind"] == "late"), {"items": []})
    return {i["item_id"]: [w["id"] for w in i["waiting"]] for i in late["items"] if i["waiting"]}


def crammed(app: App, *steps: str) -> tuple[int, list[int]]:
    """A project whose first step has no room before its due, never planned after it, and the steps below it."""
    made, ids = project(app, DUE, [("Cram", 240), *((s, 60) for s in steps)])
    app.do("edit", id=ids[0], due="2026-10-19T10:00", expires=True)
    return made, ids


def test_every_step_that_waits_for_it_goes_on(app: App) -> None:
    made, (cram, b, c) = crammed(app, "Write B", "Write C")
    app.do("step_waits", id=c, after=[cram])
    assert waiting(app) == {cram: [b, c]}
    said = app.full("go_on_without", payload={"id": cram}, provisional=False)
    assert said.result["message"] == "2 to-dos go on without Cram"
    assert waiting(app) == {}
    assert shown_of(app, made) == {cram: [], b: [], c: []}
    app.do("undo", command_id=said.command_id)
    assert shown_of(app, made) == {cram: [], b: [cram], c: [cram]}


def test_a_step_further_down_still_follows_the_one_above_it(app: App) -> None:
    made, (cram, b, c) = crammed(app, "Write B", "Write C")
    assert waiting(app) == {cram: [b, c]}
    assert app.do("go_on_without", id=cram)["message"] == "Write B goes on without Cram"
    assert shown_of(app, made) == {cram: [], b: [], c: [b]}
    assert waiting(app) == {}


def test_a_step_keeps_the_others_it_waits_for(app: App) -> None:
    made, (cram, b, c) = crammed(app, "Write B", "Write C")
    app.do("step_waits", id=b, after=[])
    app.do("step_waits", id=c, after=[cram, b])
    app.do("go_on_without", id=cram)
    assert shown_of(app, made)[c] == [b]


def test_waits_you_set_outside_a_project_go_too(app: App) -> None:
    cram = task(app, "Cram", expires=True)
    app.do("edit", id=cram, due="2026-10-19T10:00", duration_min=240)
    write, read = task(app, "Write"), task(app, "Read")
    other = task(app, "Outline")
    app.do("depend", item_id=write, depends_on_id=cram)
    app.do("depend", item_id=read, depends_on_id=cram)
    app.do("depend", item_id=read, depends_on_id=other)
    assert waiting(app) == {cram: [write, read]}
    app.do("go_on_without", id=cram)
    assert waiting(app) == {}
    ties = app.conn.execute("SELECT item_id, depends_on_id FROM dependencies").fetchall()
    assert [tuple(t) for t in ties] == [(read, other)]


def test_nothing_of_yours_waiting_is_said(app: App) -> None:
    alone = task(app, "Alone")
    with pytest.raises(FieldError, match="no to-do waits for “Alone” itself"):
        app.do("go_on_without", id=alone)
