"""Every step and prep is shown with its project's or exam's name, however it was added (4 Dec, the user, asked why
the calendar said "Prep: CS Final" but only "Prep" for Math and Chem: those were added with the exam's "Add prep",
which keeps the name typed, and "New exam" names it "Prep: <exam>"; "everything should have the associated
project/exam name with it"). Shown, not stored (commands/owners.py): the calendar's blocks, the Now bar, the timer,
and the to-do list (ItemOut.of, the web's `named`).

Black box: what the plan, the items and the timer say. Glass box: owners.named."""

from pathlib import Path

import pytest

from friday.commands.owners import named
from friday.planner.service import replan
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=14)  # Monday 19 Oct 2026, 9am


def titles(app: App, item_id: int) -> set[str]:
    replan(app.conn, app.now_utc)
    plan = app.do("plan", start="2026-10-19T00:00", end="2026-11-02T00:00")
    return {b["title"] for b in plan["blocks"] if b["item_id"] == item_id}


def exam(app: App, title: str = "Math 1920 Final") -> int:
    return app.do("add", title=title, when="fixed", start="2026-10-23T09:00", end="2026-10-23T11:00")["item"]["id"]


def test_prep_added_from_the_exam_reads_with_the_exam_s_name(app: App) -> None:
    """The user's Math and Chem: "Add prep" sends the name typed, "Prep", and the exam it's before."""
    final = exam(app)
    prep = app.do("add", title="Prep", preset="Exam prep", due="2026-10-23T09:00", duration_min=120, before=[final])
    prep_id = prep["item"]["id"]
    assert prep["item"]["title"] == "Prep" and prep["item"]["of"] == "Math 1920 Final"  # kept as typed, said whose
    assert titles(app, prep_id) == {"Prep: Math 1920 Final"}


def test_prep_that_already_names_its_exam_is_left_as_it_is(app: App) -> None:
    """New exam's way: "Prep: CS Final"."""
    final = exam(app, "CS Final")
    prep_id = app.do("add", title="Prep: CS Final", preset="Exam prep", due="2026-10-23T09:00", duration_min=120,
                     before=[final])["item"]["id"]  # fmt: skip
    assert titles(app, prep_id) == {"Prep: CS Final"}


def test_a_step_reads_with_its_project_s_name(app: App) -> None:
    project = app.do("add", title="Psych Final Portfolio", preset="Project", due="2026-10-30T17:00")["item"]["id"]
    step = app.do("add", title="Contribution A Revision", duration_min=60, parent_id=project, due="2026-10-22T17:00")
    assert titles(app, step["item"]["id"]) == {"Contribution A Revision: Psych Final Portfolio"}


def test_a_step_of_a_step_reads_with_the_top_project_s_name(app: App) -> None:
    """A step with steps of its own isn't planned itself (17 Nov); its steps say the project at the top."""
    project = app.do("add", title="Psych Final Portfolio", preset="Project", due="2026-10-30T17:00")["item"]["id"]
    step = app.do("add", title="Contribution A", duration_min=60, parent_id=project, due="2026-10-22T17:00")
    part = app.do("add", title="Outline", duration_min=30, parent_id=step["item"]["id"], due="2026-10-21T17:00")
    assert titles(app, part["item"]["id"]) == {"Outline: Psych Final Portfolio"}


def test_a_project_renamed_is_said_so_everywhere_at_once(app: App) -> None:
    project = app.do("add", title="Portfolio", preset="Project", due="2026-10-30T17:00")["item"]["id"]
    step = app.do("add", title="Draft", duration_min=60, parent_id=project, due="2026-10-22T17:00")["item"]["id"]
    app.do("edit", id=project, title="Psych Final Portfolio")
    assert titles(app, step) == {"Draft: Psych Final Portfolio"}
    assert app.do("item", id=step)["item"]["title"] == "Draft"  # your name for it, unchanged


def test_a_task_of_nothing_keeps_its_own_name(app: App) -> None:
    laundry = app.do("add", title="Laundry", duration_min=60, due="2026-10-21T17:00")["item"]["id"]
    assert titles(app, laundry) == {"Laundry"}
    assert app.do("item", id=laundry)["item"]["of"] is None


def test_the_timer_says_whose_it_is_too(app: App) -> None:
    final = exam(app)
    prep_id = app.do("add", title="Prep", preset="Exam prep", due="2026-10-23T09:00", duration_min=120,
                     before=[final])["item"]["id"]  # fmt: skip
    assert app.do("start", id=prep_id)["title"] == "Prep: Math 1920 Final"


@pytest.mark.parametrize(
    ("title", "of", "said"),
    [
        ("Prep", "CS Final", "Prep: CS Final"),
        ("Prep: CS Final", "CS Final", "Prep: CS Final"),
        ("prep for cs final", "CS Final", "prep for cs final"),
        ("Laundry", None, "Laundry"),
        ("Draft", "  Portfolio ", "Draft: Portfolio"),
        # 24 Dec, the audit: a project "AI" was never said with "Email the TA", as "Email" has "ai" in it
        ("Email the TA", "AI", "Email the TA: AI"),
        ("Start outline", "Art", "Start outline: Art"),
        ("Unit 12 notes", "Unit 1", "Unit 12 notes: Unit 1"),
        ("Kapitel überarbeiten", "Über", "Kapitel überarbeiten: Über"),
        ("Read about ai", "AI", "Read about ai"),
        ("Slides (AI)", "AI", "Slides (AI)"),
        ("Homework for C++ (draft)", "C++", "Homework for C++ (draft)"),  # not read as a pattern
        ("Homework", "C++", "Homework: C++"),
    ],
)
def test_named(title: str, of: str | None, said: str) -> None:
    assert named(title, of) == said


@pytest.mark.parametrize(("title", "owner", "shown"), [
    ("Email Sam", "AI", "Email Sam: AI"),  # 24 Dec, the audit: "ai" was found in "email", and the name left out
    ("Start slides", "Art", "Start slides: Art"),
    ("Label figures", "Lab", "Label figures: Lab"),
    ("Plan the AI demo", "AI", "Plan the AI demo"),
    ("plan the ai demo", "AI", "plan the ai demo"),
    ("Write C++ notes", "C++", "Write C++ notes"),
    ("Write C notes", "C++", "Write C notes: C++"),
    ("Prep: CS Final", "CS Final", "Prep: CS Final"),
    ("Notes (Art)", " Art ", "Notes (Art)"),
])  # fmt: skip
def test_its_projects_name_is_there_only_as_words_of_its_own(title: str, owner: str, shown: str) -> None:
    assert named(title, owner) == shown
