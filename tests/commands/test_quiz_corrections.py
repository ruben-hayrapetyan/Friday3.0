"""Work after a quiz isn't its prep (9 Dec, the user: "quiz"; a stress world's "Quiz corrections", due at 11pm, was
read as the quiz's prep, so never planned after its due: done with work at 8pm, it was dropped where an assignment is
planned the next day and asked about). Black box: the add box's chip, quick add, the form, and the plan."""

from pathlib import Path

import pytest

from friday.planner.service import replan
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, now="2026-11-02T20:00", horizon_days=7)


def preset_of(app: App, title: str) -> str:
    return next(i["preset"] for i in app.do("items") if i["title"] == title)


def test_the_add_box_reads_quiz_corrections_as_an_assignment_and_quiz_prep_as_prep(app: App) -> None:
    assert app.do("parse", text="quiz corrections due tonight 11pm ~45m")["fields"]["preset"] == "Assignment"
    assert app.do("parse", text="quiz 3 review due tonight 11pm ~45m")["fields"]["preset"] == "Exam prep"


def test_added_either_way_quiz_corrections_are_an_assignment(app: App) -> None:
    app.do("add", text="Quiz corrections due tonight 11pm ~45m")
    app.do("add", title="Midterm exam corrections", duration_min=45, due="2026-11-03T23:00")
    app.do("add", title="Quiz 3", duration_min=45, due="2026-11-03T23:00")
    assert preset_of(app, "Quiz corrections") == "Assignment"
    assert preset_of(app, "Midterm exam corrections") == "Assignment"
    assert preset_of(app, "Quiz 3") == "Exam prep"


def test_done_with_work_quiz_corrections_due_tonight_are_planned_tomorrow_and_asked_about(app: App) -> None:
    """Done with work at 8pm: nothing more tonight. Corrections due at 11pm are late then, and worth doing late:
    planned the next day, and the Inbox asks. Prep for tonight's quiz isn't worth doing after it: not planned."""
    app.do("settings_set", key="sleep_tracking", value={"on": True})
    app.do("add", title="Quiz corrections", duration_min=45, due="2026-11-02T23:00")
    app.do("add", title="Quiz 4 review", duration_min=45, due="2026-11-02T23:00")
    app.do("sleep_mark", kind="done")
    replan(app.conn, app.now_utc)
    blocks = app.do("plan", start="2026-11-02T04:00", end="2026-11-09T04:00")["blocks"]
    corrections = [b for b in blocks if b["title"] == "Quiz corrections"]
    assert corrections and all(b["start"] >= "2026-11-03T04:00" for b in corrections)
    assert not [b for b in blocks if b["title"] == "Quiz 4 review"]
    status = app.do("status")
    assert [d["title"] for d in status["decisions"] if d.get("kind") == "late"] == ["2 things will be late"]
    assert {i["title"] for i in status["late_items"]} == {"Quiz corrections", "Quiz 4 review"}
