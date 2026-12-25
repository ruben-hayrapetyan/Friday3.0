"""23 Dec, the audit: "What gives" and the reasons it stands on. Each option is worked out from the due the late work
really has (a project step's is its project's) and from now once that's past, does what it says when you press Apply,
and is named so you can tell it from the next."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from friday.core.time import format_local, parse_local, to_local, to_utc
from friday.planner.assemble import PlannedBlock
from friday.planner.prepare import build_input
from friday.planner.service import quick_late, replan
from friday.planner.snapshot import Snapshot, take_snapshot
from friday.planner.views import because, candidate_actions, change_list, skip_actions
from tests.commands.helpers import TZ, App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=14)  # Monday 19 Oct 2026, 9am


def utc(local: str) -> int:
    return to_utc(parse_local(local), TZ)


def snap(app: App) -> Snapshot:
    return take_snapshot(app.conn, app.now_utc)


def tried(app: App, item: int) -> dict[str, tuple]:
    """Every option worked out for one late to-do, whether it would help or not: its steps and its change."""
    snapshot = snap(app)
    return {
        a: (steps, change) for a, steps, change, *_ in candidate_actions(snapshot, build_input(snapshot), {item: 9.0})
    }


def new_dues(app: App, item: int) -> dict[str, str]:
    return {
        a: format_local(to_local(steps[0][1]["due_utc"], TZ))[:16]
        for a, (steps, _) in tried(app, item).items()
        if steps and "due_utc" in steps[0][1]
    }


def hard(app: App, title: str, due: str, minutes: int = 240, **more) -> int:  # noqa: ANN003
    return app.do("add", title=title, duration_min=minutes, due=due, firmness="hard", **more)["item"]["id"]


def event(app: App, title: str, start: str, end: str) -> int:
    return app.do("add", title=title, when="fixed", start=start, end=end)["item"]["id"]


# --- a later due -----------------------------------------------------------------------------------------------------


def step_of_a_project(app: App) -> int:
    thesis = hard(app, "Thesis", "2026-10-23T17:00", 60)
    return app.do("add", title="Write it", duration_min=40 * 60, parent_id=thesis)["item"]["id"]


def test_a_steps_later_due_counts_from_its_projects(app: App) -> None:
    found = new_dues(app, step_of_a_project(app))
    assert found["Move Write it's due 1 day later"] == "2026-10-24T17:00"  # it was Tuesday 9am: a day from now
    assert found["Move Write it's due 3 days later"] == "2026-10-26T17:00"


def test_a_step_can_be_helped_by_the_events_before_its_projects_due(app: App) -> None:
    step = step_of_a_project(app)
    club = event(app, "Poker club", "2026-10-21T18:00", "2026-10-21T22:00")
    offered = skip_actions(snap(app), {step: 9.0}, {"poker club": {"level": "optional"}}, frozenset())
    assert [steps[0][1]["id"] for _, steps, *_ in offered] == [club]
    replan(app.conn, app.now_utc)
    assert app.do("status")["late_items"]
    assert [e["id"] for e in app.do("triage")["events"]] == [club]


def test_an_option_is_judged_as_it_will_be_saved(app: App) -> None:
    """Moving a step's due gives it a deadline of its own: tried without one, it stopped counting as late, and the
    option that made it later came first."""
    step = step_of_a_project(app)
    _, change = tried(app, step)["Move Write it's due 1 day later"]
    [moved] = [i for i in change(build_input(snap(app))).items if i.id == step]
    app.do("edit", id=step, due="2026-10-24T17:00")
    [saved] = [i for i in snap(app).items if i.id == step]
    assert (moved.due_utc, moved.firmness) == (saved.due_utc, saved.firmness) == (saved.due_utc, "hard")


def test_an_overdue_to_dos_new_due_is_ahead_and_says_its_day(app: App) -> None:
    app.at("2026-10-17T09:00")
    report = hard(app, "Report", "2026-10-17T17:00")
    app.at("2026-10-19T09:00")
    assert new_dues(app, report) == {  # it was the 18th, already gone by
        "Move Report's due to Tue": "2026-10-20T17:00",
        "Move Report's due to Thu": "2026-10-22T17:00",
    }


def test_one_due_earlier_today_counts_from_today(app: App) -> None:
    report = hard(app, "Report", "2026-10-19T08:00")
    assert sorted(new_dues(app, report).values()) == ["2026-10-20T08:00", "2026-10-22T08:00"]


def test_overdue_work_is_offered_more_awake_time_and_events_to_skip(app: App) -> None:
    app.at("2026-10-17T09:00")
    report = hard(app, "Report", "2026-10-17T17:00")
    app.at("2026-10-19T09:00")
    club = event(app, "Poker club", "2026-10-19T18:00", "2026-10-19T22:00")
    event(app, "Chess club", "2026-10-22T18:00", "2026-10-22T22:00")  # past the next day: no help to it now
    options = tried(app, report)
    assert any(a.startswith("Stay up an hour later tonight") for a in options)
    offered = skip_actions(snap(app), {report: 40.0}, {"poker club": {"level": "optional"}}, frozenset())
    assert [steps[0][1]["id"] for _, steps, *_ in offered] == [club]


@pytest.mark.parametrize(("now", "due", "one", "three"), [
    ("2026-10-30T09:00", "2026-10-31T23:59", "2026-11-01T23:59", "2026-11-03T23:59"),  # the clocks go back
    ("2027-03-12T09:00", "2027-03-13T23:59", "2027-03-14T23:59", "2027-03-16T23:59"),  # and forward
])  # fmt: skip
def test_a_later_due_keeps_its_time_of_day_over_a_clock_change(
    app: App, now: str, due: str, one: str, three: str
) -> None:  # noqa: E501
    app.at(now)
    report = hard(app, "Report", due)
    small = app.do("add", title="Reading", duration_min=60, due=due, importance=1)["item"]["id"]
    found = new_dues(app, report)
    assert found["Move Report's due 1 day later"] == one
    assert found["Move Report's due 3 days later"] == three
    assert found["Give Reading one more day"] == one, small


# --- locks -----------------------------------------------------------------------------------------------------------


def test_only_locks_ahead_on_open_work_are_let_go_and_applying_works(app: App) -> None:
    old = app.do("add", title="Old work", duration_min=60, due="2026-10-22T17:00")["item"]["id"]
    app.do("pin", id=old, start="2026-10-19T09:15", end="2026-10-19T10:15", kind="locked")
    app.do("done", id=old)
    gone_by = app.do("add", title="Reading", duration_min=120, due="2026-10-24T17:00")["item"]["id"]
    app.do("pin", id=gone_by, start="2026-10-19T09:00", end="2026-10-19T09:30", kind="locked")
    live = app.do("add", title="Slides", duration_min=240, due="2026-10-24T17:00")["item"]["id"]
    app.do("pin", id=live, start="2026-10-19T14:00", end="2026-10-19T18:00", kind="locked")
    app.at("2026-10-19T11:00")
    report = hard(app, "Report", "2026-10-19T20:00", 8 * 60)
    steps, _ = tried(app, report)["Make locked blocks preferred"]
    assert [(command, given["id"]) for command, given in steps] == [("pin", live)]
    app.do("pin", id=live, start="2026-10-19T14:00", end="2026-10-19T18:00", kind="preferred")
    assert "Make locked blocks preferred" not in tried(app, report)  # what's left is over, or its work done


def test_an_events_hold_is_let_go_as_an_event_is(app: App) -> None:
    doc = app.do("add", title="Design doc", duration_min=180, due="2026-10-30T17:00")["item"]["id"]
    slot = event(app, "Doc time", "2026-10-19T13:00", "2026-10-19T16:00")
    app.do("event_hold", id=slot, task_id=doc)
    report = hard(app, "Report", "2026-10-19T20:00", 9 * 60)
    snapshot = snap(app)
    _, before = quick_late(build_input(snapshot), with_fallback=False)
    options = {
        a: (steps, change) for a, steps, change, *_ in candidate_actions(snapshot, build_input(snapshot), before)
    }
    steps, change = options["Make locked blocks preferred"]
    assert steps == [("resolve", {"unlock_pin_ids": [-slot]})]  # a pin there left the event's hold locked
    _, tried_late = quick_late(change(build_input(snapshot)), with_fallback=False)
    for command, given in steps:
        app.do(command, **given)
    _, after = quick_late(build_input(snap(app)), with_fallback=False)
    assert after.get(report, 0) == tried_late.get(report, 0) < before[report]  # as promised


# --- the words -------------------------------------------------------------------------------------------------------


def test_events_to_skip_a_week_or_more_out_say_their_date(app: App) -> None:
    report = hard(app, "Report", "2026-11-13T17:00")
    for day in ("10-21", "10-28", "11-04"):
        event(app, "Poker club", f"2026-{day}T18:00", f"2026-{day}T22:00")
    offered = skip_actions(snap(app), {report: 9.0}, {"poker club": {"level": "optional"}}, frozenset())
    assert [a for a, *_ in offered] == [
        "Skip Poker club (Wed 6pm)",
        "Skip Poker club (Wed, Oct 28 6pm)",
        "Skip Poker club (Wed, Nov 4 6pm)",
    ]


def test_the_sleep_margin_is_not_an_option(app: App) -> None:
    """It closed the hour past bedtime that work may use, saying it opened it. "Stay up an hour later tonight" is it."""
    options = tried(app, hard(app, "Report", "2026-10-21T17:00"))
    assert not any("margin" in a for a in options)
    assert any(a.startswith("Stay up an hour later tonight") for a in options)


def test_two_late_to_dos_of_one_title_are_both_counted(app: App) -> None:
    for day, hours in (("19", 17), ("20", 40)):  # neither can be on time, whatever the plan (engine/late_anyway.py)
        app.do("add", title="Reading response", duration_min=hours * 60, due=f"2026-10-{day}T23:00", firmness="hard")
    replan(app.conn, app.now_utc)
    late = {i["item_id"]: i["hours"] for i in app.do("status")["late_items"]}
    assert len(late) == 2
    out = app.do("triage")
    assert sorted(out["late"].values()) == sorted(late.values()) and len(out["late_ids"]) == 2  # each by its due


def test_a_previews_late_work_too() -> None:
    report = {"late_hours": {"1": 2.5, "2": 1.0, "3": 4.0}}
    title = {1: "Reading response", 2: "Reading response", 3: "Essay"}.__getitem__
    out = change_list(report, {}, TZ, title, late_before={"1": 0.5, "2": 0.25})
    assert out.late_hours == {"Reading response": 3.5, "Essay": 4.0}
    assert out.late_hours_before == {"Reading response": 0.75}


@pytest.mark.parametrize("part", ["late_night", "late_night:past_bed", "late_night:after_midnight"])
def test_the_reason_for_a_late_night_names_the_work_that_went_late(app: App, part: str) -> None:
    first, second = (app.do("add", title=f"PS {n}", duration_min=60)["item"]["id"] for n in (1, 2))

    def plan(ends: str, cost: dict[str, int], other: dict[str, int]) -> SimpleNamespace:
        end = utc(f"2026-10-{ends}")
        return SimpleNamespace(
            blocks=[
                PlannedBlock(first, end - 60, end, cost),
                PlannedBlock(second, utc("2026-10-19T17:00"), utc("2026-10-19T18:00"), other),
            ]
        )

    before = plan("19T18:00", {}, {})
    after = plan("20T00:30", {part: 5000}, {"late_night": 100})
    said = because(snap(app), "finish_early", "late_night", before, after)  # type: ignore[arg-type]
    assert "PS 1" in said and "until 12:30am" in said


# --- how early to finish ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("text", "said"), [
    ("finish work 12 hours before it's due", "(12 hours and 1 day before"),
    ("finish work 1 hour before it's due", "(1 hour and 1 day before"),
    ("finish work 1.5 hours before it's due", "(1.5 hours and 1 day before"),
    ("finish work 3 days before it's due", "(1 and 3 days before"),
])  # fmt: skip
def test_two_rules_about_finishing_early_count_a_day_and_an_hour_as_one(app: App, text: str, said: str) -> None:
    [conflict] = app.do("rule_read", text=text)["conflicts"]
    assert said in conflict["why"]
