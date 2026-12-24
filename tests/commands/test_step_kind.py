"""A step typed into a project is its project's kind of step (29 Nov, the user: "why do projects fall under errands and
not like assignments": the Psych Final Portfolio's template steps were Assignments, and the five typed into it,
"Contribution A Revision", "Get all together", ..., were Errands, a loose to-do's guess). Words that name a kind, a
time, or a kind you chose are kept; loose to-dos are guessed as before."""

from pathlib import Path

import pytest

from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def portfolio(app: App) -> int:
    return app.do("template_apply", template="Essay", title="Psych Final Portfolio", hours=2,
                  due="2026-12-15T23:59", area="PSYCH 1130")["item"]["id"]  # fmt: skip


def kind_of(app: App, item_id: int) -> str:
    return app.do("item", id=item_id)["item"]["preset"]


@pytest.mark.parametrize(
    "typed",
    ["Contribution A Revision", "Contribution B Revision", "What did you do and how was it helpful",
     "Educational Pedegogy Statement", "Get all together"],
)  # fmt: skip
def test_the_reported_steps_are_assignments_like_the_templates(app: App, typed: str) -> None:
    made = portfolio(app)
    step = app.do("add", text=typed, parent_id=made, area="PSYCH 1130")["item"]["id"]
    assert kind_of(app, step) == "Assignment"
    template = [c for c in app.do("projects")[0]["children"] if c["title"] == "Outline"]
    assert template and template[0]["preset"] == kind_of(app, step)


def test_a_step_added_as_fields_is_an_assignment_too(app: App) -> None:
    made = portfolio(app)
    step = app.do("add", title="Get all together", parent_id=made)["item"]["id"]
    assert kind_of(app, step) == "Assignment"


@pytest.mark.parametrize(("typed", "kind"), [("quiz prep 1h", "Exam prep"), ("chapter 3 reading", "Reading")])
def test_words_that_name_a_kind_are_kept(app: App, typed: str, kind: str) -> None:
    made = portfolio(app)
    assert kind_of(app, app.do("add", text=typed, parent_id=made)["item"]["id"]) == kind


def test_a_step_with_a_time_is_still_an_event(app: App) -> None:
    made = portfolio(app)
    step = app.do("add", text="meet Ana tomorrow 3pm-4pm", parent_id=made)["item"]
    assert step["preset"] == "Event"


def test_a_kind_you_chose_is_kept(app: App) -> None:
    made = portfolio(app)
    step = app.do("add", text="buy a binder", parent_id=made, preset="Errand")["item"]["id"]
    assert kind_of(app, step) == "Errand"


def test_not_for_school_a_projects_steps_are_tasks(app: App) -> None:
    app.do("settings_set", key="school", value=False)
    made = app.do("add", title="Kitchen remodel", preset="Project", due="2026-12-15T17:00")["item"]["id"]
    assert kind_of(app, app.do("add", text="get quotes", parent_id=made)["item"]["id"]) == "Task"


@pytest.mark.parametrize("typed", ["Get all together", "buy a binder", "call mom"])
def test_a_loose_to_do_is_guessed_as_before(app: App, typed: str) -> None:
    assert kind_of(app, app.do("add", text=typed)["item"]["id"]) == "Errand"


def test_a_step_of_another_kind_of_parent_is_guessed_as_before(app: App) -> None:
    trip = app.do("add", title="Plan the trip", preset="Errand")["item"]["id"]
    assert kind_of(app, app.do("add", text="book the train", parent_id=trip)["item"]["id"]) == "Errand"


def test_a_step_under_an_event_is_still_refused_for_its_time(app: App) -> None:
    lab = app.do("add", title="Lab", when="fixed", start="2026-10-19T09:00", end="2026-10-19T11:00")["item"]["id"]
    with pytest.raises(Exception, match="set time"):
        app.do("add", title="Write up", parent_id=lab)


@pytest.mark.parametrize("how", ["text", "fields"])
def test_a_dated_step_is_a_task_as_before(app: App, how: str) -> None:
    """A dated to-do with no school words was a Task (C97), never an Errand: dated steps are left as they were."""
    made = portfolio(app)
    if how == "text":
        step = app.do("add", text="Get all together due dec 10", parent_id=made)["item"]
    else:
        step = app.do("add", title="Get all together", due="2026-12-10T17:00", parent_id=made)["item"]
    assert step["preset"] != "Errand"
    loose = app.do("add", title="Get all together", due="2026-12-10T17:00")["item"]
    assert step["preset"] == loose["preset"]


def test_a_typed_step_with_no_due_isnt_refused_for_a_hard_kind(app: App) -> None:
    """An Assignment is hard-due; a step with no due of its own goes with its project's, and isn't refused."""
    made = portfolio(app)
    step = app.do("add", text="Get all together", parent_id=made)["item"]
    assert step["firmness"] in ("none", "hard", "soft")


@pytest.mark.parametrize(("typed", "kind"), [("/errand", "Errand"), ("/chore", "Chore"), ("/task", "Task")])
def test_a_kind_you_typed_is_kept(app: App, typed: str, kind: str) -> None:
    """24 Dec, the audit: "/errand" typed on a step was taken for the guess a loose to-do falls back to, and the step
    was an Assignment of two hours, though /chore and /task were kept."""
    made = portfolio(app)
    step = app.do("add", text=f"Pick up poster {typed}", parent_id=made)["item"]
    loose = app.do("add", text=f"Pick up poster {typed}")["item"]
    assert (step["preset"], step["duration_min"]) == (kind, loose["duration_min"])
