"""A plan's spacing is saved with it (9 Dec: the Dock's `now` asked how far apart to keep your repeats on every call,
three quick trial plans each time, 8 s on a user's week, and the phone's snapshot waited on it). A replan works out how
far each spaced time is brought closer and which are let go, and saves that with the plan; what reads the plan builds
with it and makes no trial plans; a plan saved before it was works it out, as before.

Glass box: what the views build from against the replan's own input; brought closer twice against once by the sum;
the saved form. Black box: every query that reads the plan answers with working it out made impossible, and the
Dock's `now` makes no trial plan."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from friday.core.time import parse_utc
from friday.planner import prepare, service
from friday.planner.assemble import AssembledPlan
from friday.planner.build import Spacing
from friday.planner.prepare import build_input
from friday.planner.service import replan
from friday.planner.snapshot import take_snapshot
from friday.planner.spacing import LastDone, brought_closer, let_go_of, loosened, spaced
from tests.commands.helpers import App, new_app
from tests.commands.test_series_spacing import laundry, weekly_laundry
from tests.commands.test_suggestion_effect import suggested


@pytest.fixture
def app(tmp_path: Path) -> App:
    """Weekly laundry kept a week apart with a trip over its next due, and daily stretching asked to be 3 days apart:
    times brought closer, and some let go of the one before."""
    app = new_app(tmp_path, now="2026-11-02T09:00", horizon_days=14)
    app.do("series_spacing", id=weekly_laundry(app), days=7)
    app.do("add", text="Trip", when="fixed", start="2026-11-04T08:00", end="2026-11-09T23:59")
    stretch = app.do("series_add", title="Stretch", every="day", duration_min=60, start_date="2026-11-02")
    app.do("series_spacing", id=stretch["id"], days=3)
    replan(app.conn, app.now_utc)
    return app


def saved(app: App) -> dict:
    return json.loads(app.table("plans")[-1]["report"])["spacing"]


def set_saved(app: App, spacing: dict | None) -> None:
    plan = app.table("plans")[-1]
    report = json.loads(plan["report"])
    if spacing is None:
        report.pop("spacing")  # as a plan saved before 9 Dec
    else:
        report["spacing"] = spacing
    app.conn.execute("UPDATE plans SET report = ? WHERE id = ?", [json.dumps(report), plan["id"]])


def working_it_out_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    def refused(*_: object) -> Spacing:
        raise AssertionError("worked out the spacing again: the plan has it")

    monkeypatch.setattr(prepare, "kept_apart", refused)


# glass box


def test_a_replan_saves_how_it_kept_repeats_apart(app: App) -> None:
    kept = saved(app)
    assert kept["closer"] and kept["let_go"]  # this week has both
    assert Spacing.read(kept) == build_input(take_snapshot(app.conn, app.now_utc), work_out_spacing=True).spacing


def test_what_reads_the_plan_builds_from_what_the_replan_built_from(app: App) -> None:
    snapshot = take_snapshot(app.conn, app.now_utc)
    read, worked = build_input(snapshot), build_input(snapshot, work_out_spacing=True)
    assert list(read.items) == list(worked.items) and list(read.dependencies) == list(worked.dependencies)
    assert read.spacing == worked.spacing == snapshot.spacing


def test_what_reads_the_plan_keeps_the_plans_spacing_not_its_own(app: App) -> None:
    """Saved as nothing brought closer: the views build so, the full waits, though working it out would bring them
    closer (they show the plan as it was made, until the next replan)."""
    set_saved(app, {"closer": {}, "let_go": []})
    read = build_input(take_snapshot(app.conn, app.now_utc))
    assert read.spacing == Spacing()
    full = [d for d in read.dependencies if d.why == "spacing"]
    worked = [d for d in build_input(take_snapshot(app.conn, app.now_utc), work_out_spacing=True).dependencies
              if d.why == "spacing"]  # fmt: skip
    assert sum(d.lag_min for d in full) > sum(d.lag_min for d in worked)


def test_a_plan_saved_before_it_was_works_it_out_as_before(app: App) -> None:
    worked = saved(app)
    set_saved(app, None)
    snapshot = take_snapshot(app.conn, app.now_utc)
    assert snapshot.spacing is None
    assert build_input(snapshot).spacing == Spacing.read(worked)


def test_a_replan_works_it_out_afresh_whatever_the_plan_saved(app: App) -> None:
    worked = saved(app)
    set_saved(app, {"closer": {}, "let_go": []})
    app.do("add", title="A small thing", duration_min=15)  # a change, so the replan saves a new plan
    replan(app.conn, app.now_utc)
    assert saved(app) == worked


def test_no_spaced_repeat_saves_nothing_brought_closer(tmp_path: Path) -> None:
    app = new_app(tmp_path)
    app.do("add", title="Essay", duration_min=120, due="2026-10-21T23:00")
    replan(app.conn, app.now_utc)
    assert saved(app) is None
    assert build_input(take_snapshot(app.conn, app.now_utc)).spacing is None


def test_the_saved_form_reads_back_as_it_was() -> None:
    kept = Spacing({22: 600, 3: 75}, frozenset({22}))
    assert kept.saved() == {"closer": {"3": 75, "22": 600}, "let_go": [22]}
    assert Spacing.read(json.loads(json.dumps(kept.saved()))) == kept
    assert Spacing.read(None) is None and Spacing.read({}) is None


def test_brought_closer_twice_is_brought_closer_once_by_both() -> None:
    """How a replan's rounds add up to what it saves: waits shortened, a wait gone to nothing, a time that goes back to
    its own window once closer than its own start, and one let go."""
    a, b, c = laundry(1, "2026-11-09T01:00Z"), laundry(2, "2026-11-16T01:00Z"), laundry(3, "2026-11-23T01:00Z")
    a = replace(a, release_utc="2026-11-02T01:00Z")
    done = LastDone(parse_utc("2026-11-04T22:00Z"), parse_utc("2026-11-05T01:00Z"), parse_utc("2026-11-05T01:00Z"))
    items, waits, originals = spaced([a, b, c], {7: 7.0}, {7: done})
    for first, then in [({1: 60, 2: 120}, {1: 120, 3: 60}), ({2: 60}, {2: 10_000}), ({1: 60}, {1: 20_000})]:
        both = {k: first.get(k, 0) + then.get(k, 0) for k in first.keys() | then.keys()}
        once = brought_closer(items, waits, originals, both)
        assert brought_closer(*brought_closer(items, waits, originals, first), originals, then) == once
    late = {1: 2.0, 3: 1.5}  # as late as each would be, and an hour: 3 h and 2.5 h
    round_one = loosened(items, waits, originals, late)
    assert round_one == brought_closer(items, waits, originals, {1: 180, 3: 150})
    back, kept = let_go_of(*round_one, originals, {3})
    assert back[2] == originals[3] and all(w.item_id != 3 for w in kept)
    assert let_go_of(items, waits, originals, set()) == (items, waits)


# black box


def test_the_docks_now_makes_no_trial_plan(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    tried: list[int] = []
    quick = service.quick_late
    monkeypatch.setattr(service, "quick_late", lambda *a, **k: (tried.append(1), quick(*a, **k))[1])
    app.do("now")
    app.do("fits", minutes=60)
    assert tried == []


def test_every_query_that_reads_the_plan_reads_its_spacing(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    block = next(b for b in app.do("plan", start="2026-11-02T04:00", end="2026-11-09T04:00")["blocks"]
                 if b["start"] > "2026-11-02T09:00")  # fmt: skip
    working_it_out_fails(monkeypatch)
    app.do("now")
    app.do("fits", minutes=60)
    app.do("why_not", key=block["key"])
    app.do("triage")
    app.do("lighten", start="2026-11-02", days=7)
    screening = {"title": "Film screening", "preset": "Event", "start": "2026-11-03T19:00", "end": "2026-11-03T21:00"}
    assert app.do("suggestion_effect", id=suggested(app, screening))["event"]


def test_lock_conflicts_build_with_the_plan_just_made(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """Checked right after a replan, on the snapshot it solved: the spacing the replan saved, whatever the plan before
    it had (the snapshot's is the plan before's)."""
    stretch = next(i for i in app.do("items") if i["title"] == "Stretch")
    app.do("pin", id=stretch["id"], start="2026-11-02T10:00", kind="locked")
    snapshot = replace(take_snapshot(app.conn, app.now_utc), spacing=Spacing())  # the plan before kept none closer
    built: list = []
    quick = service.quick_late
    monkeypatch.setattr(service, "quick_late", lambda inp, **k: (built.append(inp.spacing), quick(inp, **k))[1])
    report = {"late_hours": {"999": 3.0}}  # late work besides what's locked: it's checked
    plan = AssembledPlan(generation=0, settings_version=0, blocks=[], stage_values={}, report=report)
    service.lock_conflicts(snapshot, plan)
    assert built and all(spacing == Spacing.read(saved(app)) for spacing in built[-2:])
