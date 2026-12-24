"""Finished projects (commands/archive.py). Glass box: what archiving keeps to bring back, and the estimate the
Finished shelf compares against (leaf steps' lengths, dropped ones left out). Black box through the commands: archive,
unarchive, delete and the Finished list, with Undo; something that isn't a project refused."""

from pathlib import Path

import pytest

from friday.commands.archive import ARCHIVED
from friday.commands.eventwrites import write_events
from friday.commands.fetching import sync
from friday.core.items import FieldError
from friday.planner.store import kv_get
from friday.sim.fakes import FakeGoogle, event
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, now="2026-11-09T09:00", horizon_days=14)


def essay(app: App) -> tuple[int, dict[str, int]]:
    # no length of its own beyond its steps': one would be a "More on" step (proposal (h))
    project = app.do("add", title="Essay", preset="Project", due="2026-11-20T17:00")["item"]["id"]
    steps = {
        name: app.do("add", title=name, parent_id=project, duration_min=minutes)["item"]["id"]
        for name, minutes in (("Outline", 60), ("Draft", 180), ("Revise", 60))
    }
    return project, steps


def status(app: App, item_id: int) -> str:
    return next(r["status"] for r in app.table("items") if r["id"] == item_id)


# Glass box


def test_archiving_keeps_the_open_steps_it_dropped(app: App) -> None:
    project, steps = essay(app)
    app.do("done", id=steps["Outline"])
    app.do("project_archive", id=project)
    kept = kv_get(app.conn, ARCHIVED, {})[str(project)]["steps"]
    assert sorted(kept) == sorted([steps["Draft"], steps["Revise"]])  # the done one wasn't dropped


def test_the_estimate_is_the_steps_lengths_without_the_dropped_ones(app: App) -> None:
    project, steps = essay(app)
    app.do("drop", id=steps["Revise"])  # you dropped it before archiving: not part of the plan any more
    app.at("2026-11-10T13:00").do("log", id=steps["Draft"], start="2026-11-10T09:00", end="2026-11-10T12:30")
    app.do("project_archive", id=project)
    [finished] = app.do("projects_finished")
    # its two steps, as the estimate beside it counts them (23 Dec, the audit: "3 steps" beside two steps' hours)
    assert finished["estimate_min"] == 60 + 180 and finished["actual_min"] == 210 and finished["steps"] == 2


# Black box


def test_archived_it_leaves_the_open_projects_for_finished(app: App) -> None:
    project, steps = essay(app)
    app.do("project_archive", id=project)
    assert [p["item"]["id"] for p in app.do("projects")] == []
    [finished] = app.do("projects_finished")
    assert (finished["id"], finished["title"], finished["finished"]) == (project, "Essay", "2026-11-09T09:00")
    assert {status(app, s) for s in steps.values()} == {"dropped"}


def test_unarchived_it_comes_back_with_its_steps_but_not_ones_you_dropped(app: App) -> None:
    project, steps = essay(app)
    app.do("drop", id=steps["Revise"])
    app.do("project_archive", id=project)
    app.do("project_unarchive", id=project)
    assert [p["item"]["id"] for p in app.do("projects")] == [project]
    assert (status(app, steps["Outline"]), status(app, steps["Draft"]), status(app, steps["Revise"])) == (
        "todo", "todo", "dropped",
    )  # fmt: skip
    assert app.do("projects_finished") == []
    assert str(project) not in kv_get(app.conn, ARCHIVED, {})


def test_a_project_ticked_done_is_finished_too_and_can_open_again(app: App) -> None:
    project, _ = essay(app)
    app.do("done", id=project)
    assert [f["id"] for f in app.do("projects_finished")] == [project]
    app.do("project_unarchive", id=project)
    assert [p["item"]["id"] for p in app.do("projects")] == [project]


def test_deleted_it_leaves_finished_and_undo_brings_it_back(app: App) -> None:
    project, steps = essay(app)
    app.do("project_archive", id=project)
    deleted = app.full("project_delete", payload={"id": project}, provisional=False)
    assert app.do("projects_finished") == [] and status(app, project) == "dropped"
    app.do("undo", command_id=deleted.command_id)
    assert [f["id"] for f in app.do("projects_finished")] == [project]


def test_something_that_isnt_a_project_is_refused(app: App) -> None:
    task = app.do("add", title="Buy stamps", duration_min=15)["item"]["id"]
    with pytest.raises(FieldError, match="isn't a project"):
        app.do("project_archive", id=task)
    project, steps = essay(app)
    with pytest.raises(FieldError, match="isn't a project"):
        app.do("project_archive", id=steps["Draft"])  # a step isn't a project of its own


def test_finished_counts_your_steps_not_fridays_more_on_step(app: App) -> None:
    """A guard (24 Nov: a test agent saw Finished count an Essay's own "More on" step among its steps; not reproduced
    here): Finished counts your steps, as the Projects page does, not Friday's "More on" step."""
    made = app.do("template_apply", template="Essay", title="Seminar paper", hours=6, due="2026-12-10T17:00")["item"]
    mine = [i for i in app.do("items", status="all") if i["parent_id"] == made["id"]]
    # by its name: once its hours are all in your steps it's let go, dropped, and no longer kept as the project's (23
    # Dec: looked for by its number, it was counted among yours here, and in Finished)
    yours = [i for i in mine if not i["title"].startswith("More on")]
    assert [i["title"] for i in yours] == ["Outline", "Draft", "Revise"]
    app.do("project_archive", id=made["id"])
    [finished] = app.do("projects_finished")
    assert finished["steps"] == len(yours), (finished["steps"], [i["title"] for i in mine])


# 23 Dec, the audit: a finished project opened again kept its finish, so finished again it counted twice: "Done this
# week" said 2 of one project, and its length was learned twice. Opened again, it's as if it hadn't been finished.
def test_a_project_finished_twice_is_finished_once(app: App) -> None:
    project = app.do("add", title="Shelf", preset="Project", duration_min=60)["item"]["id"]
    app.do("done", id=project)
    app.do("project_unarchive", id=project)
    assert app.table("completions") == [] and app.do("stats")["done_this_week"] == 0
    app.do("done", id=project)
    assert len(app.table("completions")) == 1 and app.do("stats")["done_this_week"] == 1


def test_one_put_away_and_brought_back_keeps_its_steps_finishes(app: App) -> None:
    project, steps = essay(app)
    app.do("done", id=steps["Outline"])
    app.do("project_archive", id=project)
    app.do("project_unarchive", id=project)
    assert [c["item_id"] for c in app.table("completions")] == [steps["Outline"]]


def test_opened_again_the_app_it_came_from_hears_of_it(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """As reopening any to-do says: a Trello card stayed done there while its project was open here."""
    from friday.commands import items  # noqa: PLC0415

    told: list[tuple[int, str]] = []
    monkeypatch.setattr(items, "back_to_its_app", lambda ctx, item_id, op: told.append((item_id, op)))
    project = app.do("add", title="Shelf", preset="Project", duration_min=60)["item"]["id"]
    app.do("done", id=project)
    app.do("project_unarchive", id=project)
    assert told == [(project, "done"), (project, "reopen")]


# 24 Dec, the audit: a project archived or deleted with a meeting among its steps left the meeting on your Google
# calendar for good; and one deleted from its To-do details (opened from Search) left its steps planned under a project
# that was gone. However it goes, its steps go with it as each would by itself.

CALENDAR = "Classes@group"
DELETES = ["project_delete", "project_archive", "drop"]


def on_google(app: App) -> FakeGoogle:
    google = FakeGoogle({CALENDAR: [event("a1", "Lecture", "2026-11-10T10:00", "2026-11-10T11:15")]})
    app.do("settings_set", key="gcal", value={"read": ["Classes"], "trusted": ["Classes"]})
    sync(app.conn, app.now_utc, google=google)
    app.do("settings_set", key="gcal",
           value={"read": ["Classes"], "trusted": ["Classes"], "new_events_to": CALENDAR})  # fmt: skip
    return google


def sent(app: App, google: FakeGoogle) -> set[str]:
    """What's on the calendar once Friday's changes have gone out and it has been read again."""
    write_events(app.conn, app.now_utc, google=google)
    sync(app.conn, app.now_utc, google=google)
    return {e["summary"] for e in google.calendars_by_id[CALENDAR] if e.get("status") != "cancelled"}


def thesis_with_meetings(app: App) -> tuple[int, FakeGoogle]:
    google = on_google(app)
    project = app.do("add", title="Thesis", preset="Project")["item"]["id"]
    part = app.do("add", title="Chapter 1", duration_min=60, parent_id=project)["item"]["id"]
    app.do("add", title="Kickoff", start="2026-11-09T10:00", end="2026-11-09T11:00", parent_id=project)
    app.do("add", title="Group meeting", start="2026-11-12T15:00", end="2026-11-12T16:00", parent_id=project)
    app.do("add", title="Read-through", start="2026-11-13T15:00", end="2026-11-13T16:00", parent_id=part)
    assert sent(app, google) == {"Lecture", "Kickoff", "Group meeting", "Read-through"}
    return project, google


@pytest.mark.parametrize("command", DELETES)
def test_its_meetings_to_come_leave_your_calendar_and_undo_puts_them_back(app: App, command: str) -> None:
    project, google = thesis_with_meetings(app)
    app.at("2026-11-10T09:00")  # the kickoff is over: it happened, and stays on your calendar
    made = app.full(command, payload={"id": project}, provisional=False)
    assert {i["title"] for i in app.table("items") if i["status"] == "todo"} == {"Lecture"}
    assert sent(app, google) == {"Lecture", "Kickoff"}
    app.do("undo", command_id=made.command_id)
    assert {"Group meeting", "Read-through"} <= sent(app, google)


def test_unarchived_its_meetings_are_back_on_your_calendar(app: App) -> None:
    project, google = thesis_with_meetings(app)
    app.do("project_archive", id=project)
    assert "Group meeting" not in sent(app, google)
    app.do("project_unarchive", id=project)
    assert {"Group meeting", "Read-through", "Kickoff"} <= sent(app, google)


@pytest.mark.parametrize("command", ["project_delete", "drop"])
def test_deleted_from_its_page_or_its_details_its_steps_go_with_it(app: App, command: str) -> None:
    project, steps = essay(app)
    inner = app.do("add", title="Find quotes", duration_min=30, parent_id=steps["Draft"])["item"]["id"]
    app.do("done", id=steps["Outline"])
    other = app.do("add", title="Laundry", duration_min=30)["item"]["id"]
    app.do("start", id=inner)
    app.at("2026-11-09T09:40")
    made = app.full(command, payload={"id": project}, provisional=False)
    assert {status(app, i) for i in (project, *steps.values(), inner)} == {"dropped"} and status(app, other) == "todo"
    assert app.table("timer") == [] and [p["minutes"] for p in app.table("progress")] == [40]  # its time kept
    app.do("replan")
    assert {b["item_id"] for b in app.do("plan")["blocks"]} == {other}
    app.do("undo", command_id=made.command_id)
    assert (status(app, project), status(app, steps["Outline"]), status(app, inner)) == ("todo", "done", "todo")


def test_a_step_deleted_takes_the_steps_under_it_and_leaves_the_others(app: App) -> None:
    project, steps = essay(app)
    inner = app.do("add", title="Find quotes", duration_min=30, parent_id=steps["Draft"])["item"]["id"]
    app.do("drop", id=steps["Draft"])
    assert (status(app, steps["Draft"]), status(app, inner)) == ("dropped", "dropped")
    assert (status(app, project), status(app, steps["Outline"])) == ("todo", "todo")


# 24 Dec, the user's answer: the shelf opens with the last 30 and "Show older" has the rest, which Friday left out
def test_every_finished_project_is_sent_the_last_first(app: App) -> None:
    made = [app.do("add", title=f"Kiln {n}", preset="Project", duration_min=60)["item"]["id"] for n in range(33)]
    for n, project in enumerate(made):
        app.at(f"2026-11-09T10:{n:02d}").do("done", id=project)
    assert [f["id"] for f in app.do("projects_finished")] == made[::-1]
    app.do("project_unarchive", id=made[0])  # the oldest, opened again from the far end of it
    app.do("project_delete", id=made[1])
    assert [f["id"] for f in app.do("projects_finished")] == made[:1:-1]
