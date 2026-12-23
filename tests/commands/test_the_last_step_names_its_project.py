"""Done answers with the project it finished (23 Dec, the audit): ticking a project's last step finishes the project,
its popup goes and it moves to Finished, and the page could only say that the step was done."""

from pathlib import Path

import pytest

from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def project(app: App, title: str, steps: int, **over: object) -> tuple[int, list[int]]:
    # as long as its steps together: a longer one has a step for the rest, "More on Kiln"
    top = app.do("add", title=title, preset="Project", duration_min=60 * steps, **over)["item"]["id"]
    made = [app.do("add", title=f"{title} {n + 1}", parent_id=top, duration_min=60)["item"]["id"] for n in range(steps)]
    return top, made


def test_only_the_last_step_names_it(app: App) -> None:
    _, (first, last) = project(app, "Kiln", 2)
    assert app.do("done", id=first)["finished_project"] is None
    assert app.do("done", id=last)["finished_project"] == "Kiln"
    assert [f["title"] for f in app.do("projects_finished")] == ["Kiln"]


def test_a_to_do_on_its_own_and_the_project_itself_name_none(app: App) -> None:
    alone = app.do("add", title="Laundry", duration_min=30)["item"]["id"]
    assert app.do("done", id=alone)["finished_project"] is None
    top, _ = project(app, "Kiln", 2)
    assert app.do("done", id=top)["finished_project"] is None


def test_a_project_inside_another_is_named_only_when_the_one_at_the_top_is_done(app: App) -> None:
    top, (inner, other) = project(app, "House", 2)
    leaf = app.do("add", title="Paint", parent_id=inner, duration_min=60)["item"]["id"]
    assert app.do("done", id=leaf)["finished_project"] is None  # its own project is a step still under House
    assert app.do("done", id=other)["finished_project"] == "House"
    app.do("reopen", id=top)
