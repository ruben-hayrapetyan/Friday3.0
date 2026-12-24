"""Late work said the same wherever it's said: two of one name told apart, and what slips past its due without being
called late named wherever you're sent about it.

23 Dec, the audit: two late to-dos both called "Lab report" (common across two courses, and in every repeat) were one
entry keyed by title, so What gives counted one of them (22 h, not 67.5 h), Other ways said "1 late", and status did the
same beside a list that held both."""

from pathlib import Path

import pytest

from friday.commands import owners
from friday.commands.registry import Ctx
from friday.commands.ways import way_out
from friday.commands.writer import Writer
from friday.planner.assemble import AssembledPlan
from friday.planner.service import replan
from friday.planner.store import load_settings
from tests.commands.helpers import App, new_app
from tests.commands.test_late_step_holds_up import project


@pytest.fixture
def app(tmp_path: Path) -> App:  # Monday 2026-10-19, 9am
    return new_app(tmp_path)


def late_pair(app: App, *tags: str) -> list[int]:
    ids = [
        app.do("add", title="Lab report", area=tag, duration_min=60, due=f"2026-10-1{7 + n}T17:00")["item"]["id"]
        for n, tag in enumerate(tags)
    ]
    replan(app.conn, app.now_utc)
    return ids


def test_what_gives_and_status_count_both(app: App) -> None:
    a, b = late_pair(app, "CS 2110", "CHEM 2090")
    status, triage = app.do("status"), app.do("triage")
    items = {x["item_id"]: x["hours"] for x in status["late_items"]}
    assert set(items) == {a, b} == set(triage["late_ids"])
    named = {"Lab report (CS 2110)": items[a], "Lab report (CHEM 2090)": items[b]}
    assert status["late"] == triage["late"] == named
    assert triage["late_items"] == status["late_items"]


def test_two_of_one_name_and_one_tag_are_told_apart_by_their_due(app: App) -> None:
    late_pair(app, "CS 2110", "CS 2110")
    assert set(app.do("triage")["late"]) == {"Lab report (due Sat, Oct 17)", "Lab report (due Sun, Oct 18)"}


def test_a_name_only_one_has_is_said_as_it_is_and_the_same_everything_still_counts_twice(app: App) -> None:
    ctx = context(app)
    essay = app.do("add", title="Essay", duration_min=60, due="2026-10-17T17:00")["item"]["id"]
    twins = [app.do("add", title="Reading", due="2026-10-17T17:00")["item"]["id"] for _ in range(2)]
    said = owners.hours_by_name(ctx, {essay: 1.0, twins[0]: 2.0, twins[1]: 3.0})
    assert said["Essay"] == 1.0 and len(said) == 3 and sum(said.values()) == 6.0


def test_another_way_counts_both(app: App) -> None:
    a, b = late_pair(app, "CS 2110", "CHEM 2090")
    plan = AssembledPlan(1, 1, [], {}, {"late_hours": {a: 2.0, b: 3.0}, "rule_totals": {}})
    assert way_out(context(app), {}, {}, 1, plan).late == {"Lab report (CS 2110)": 2.0, "Lab report (CHEM 2090)": 3.0}


def context(app: App) -> Ctx:
    return Ctx(app.conn, Writer(app.conn, 1), app.now_utc, "you", 1, load_settings(app.conn, 1))


# 23 Dec, the audit: "See options" on work the Plan page says slips past its due opened "Everything fits. Nothing is
# going late.", the opposite of what was pressed: triage knew hard late work only.


def busy(app: App, *spans: tuple[str, str]) -> None:
    for start, end in spans:
        app.do("add", title="Lab", when="fixed", start=start, end=end)


def test_what_gives_names_the_soft_work_the_plan_page_sends_you_about(app: App) -> None:
    busy(app, ("2026-10-19T09:00", "2026-10-19T23:30"))
    reading = app.do("add", title="Reading", duration_min=60, due="2026-10-19T23:00", firmness="soft")["item"]["id"]
    replan(app.conn, app.now_utc)
    status, triage = app.do("status"), app.do("triage")
    assert triage["late"] == {} and triage["late_items"] == []
    assert [x["item_id"] for x in triage["slipping"]] == [reading]
    assert triage["slipping"] == status["slipping"]


def test_what_gives_names_the_work_the_inbox_asks_about_with_the_steps_behind_it(tmp_path: Path) -> None:
    app = new_app(tmp_path, now="2026-11-30T09:00", horizon_days=7)
    ids = project(app)
    [asked] = [d for d in app.do("status")["decisions"] if d["kind"] == "late"]
    triage = app.do("triage")
    named = {x["item_id"] for x in [*triage["late_items"], *triage["slipping"]]}
    assert {i["item_id"] for i in asked["items"]} == {ids["response"]} <= named
    assert len(triage["slipping"]) == len({x["item_id"] for x in triage["slipping"]})


# 23 Dec, the audit: work that no longer fits before its due wasn't warned about once part of it had a session.
@pytest.mark.parametrize("morning", [True, False])
def test_what_has_no_room_before_its_due_is_said_whatever_sessions_it_has(app: App, morning: bool) -> None:
    busy(app, (f"2026-10-19T{'10:00' if morning else '09:00'}", "2026-10-19T23:30"))
    reading = app.do("add", title="Reading ch 4", duration_min=180, due="2026-10-19T22:00", firmness="soft")
    app.do("edit", id=reading["item"]["id"], expires=True)
    replan(app.conn, app.now_utc)
    assert bool(app.table("blocks")) == morning  # an hour of it this morning, or none
    for at in ("2026-10-19T09:00", "2026-10-19T12:00"):
        app.at(at)
        replan(app.conn, app.now_utc)
        [said] = app.do("status")["slipping"]
        assert (said["title"], said["planned"]) == ("Reading ch 4", False)


def test_a_to_do_just_added_isnt_called_out_of_room_before_its_planned(app: App) -> None:
    """24 Dec, the audit: seen on the site's own clip. Added with a due, a to-do read "Friday has no time for it" until
    the next plan landed, seconds later. What an earlier plan found no room for is still said meanwhile."""
    busy(app, ("2026-10-19T09:00", "2026-10-19T23:30"))
    app.do("add", title="Reading", duration_min=60, due="2026-10-19T23:00", firmness="soft")
    replan(app.conn, app.now_utc)
    app.at("2026-10-19T09:20")

    def said() -> list[str]:
        return [x["title"] for x in app.do("status")["slipping"]]

    assert said() == ["Reading"]
    app.do("add", title="Essay", duration_min=60, due="2026-10-21T17:00")
    late = app.do("add", title="Problem set", duration_min=60, due="2026-10-19T22:00", firmness="soft")["item"]["id"]
    assert said() == ["Reading"]
    replan(app.conn, app.now_utc)
    assert said() == ["Problem set", "Reading"]  # looked at now: this one has no room, and the essay has
    app.do("edit", id=late, title="Problem set 4")
    assert said() == ["Problem set 4", "Reading"]  # the plan looked at it: renamed, its warning doesn't blink


def test_work_whose_only_session_has_passed_isnt_warned_about(app: App) -> None:
    """Nothing of it is ahead, and the plan counts the session as done until you say otherwise: it isn't short."""
    busy(app, ("2026-10-19T10:00", "2026-10-19T23:30"))
    app.do("add", title="Reading ch 4", duration_min=60, due="2026-10-19T22:00", firmness="soft")
    replan(app.conn, app.now_utc)
    app.at("2026-10-19T12:00")
    replan(app.conn, app.now_utc)
    assert app.do("status")["slipping"] == []
