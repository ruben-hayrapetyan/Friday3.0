"""Other ways are made afresh (C89; the system test had failed since C64): a way, its pick and "Which should win?"
let go of where your blocks are. Held there before (minimize_changes, in the wellbeing stage, above every
preference), no reweighing could move them: on a roomy week every seed came out as your plan, or a way paid in
wellbeing for each hour it moved and looked worse than it was. Your pins and what you're timing still hold."""

import dataclasses
from datetime import date, timedelta
from pathlib import Path

import pytest

from friday.commands.registry import Ctx
from friday.commands.ways import difference, way_out
from friday.commands.writer import Writer
from friday.core.time import parse_local, to_utc
from friday.engine.evaluate import evaluate
from friday.planner.assemble import AssembledPlan
from friday.planner.learning import learnable
from friday.planner.prepare import build_input
from friday.planner.service import replan
from friday.planner.snapshot import BlockRow, at_your_weights, take_snapshot
from friday.planner.store import load_settings
from friday.planner.views import current, other_way, signature
from tests.commands.helpers import TZ, App, new_app

MONDAY = date(2026, 10, 19)


@pytest.fixture
def app(tmp_path: Path) -> App:
    """The system test's week (tests/system/test_one_way_system.py): five 5-hour essays and three readings."""
    app = new_app(tmp_path, horizon_days=14)
    for n in range(1, 6):
        app.do("add", title=f"Essay {n}", preset="Assignment", due=f"{MONDAY + timedelta(days=n + 2)}T23:59",
               duration_min=300)  # fmt: skip
    for n in range(1, 4):
        app.do("add", title=f"Reading {n}", preset="Reading", due=f"{MONDAY + timedelta(days=n + 1)}T23:59",
               duration_min=90)  # fmt: skip
    replan(app.conn, app.now_utc)
    return app


def blocks(app: App) -> set[tuple[int, str]]:
    return {(b["item_id"], b["start"]) for b in app.do("plan")["blocks"] if b["item_id"]}


# Glass box: what the planner is given


def test_a_plan_made_afresh_holds_none_of_your_blocks_where_they_are(app: App) -> None:
    snapshot = take_snapshot(app.conn, app.now_utc, 1)
    assert build_input(snapshot).minimize_changes_scale == 1.0  # an ordinary replan keeps your plan
    afresh = dataclasses.replace(snapshot, cold_once=True)
    assert build_input(afresh).minimize_changes_scale == 0.0
    assert build_input(afresh).current == build_input(snapshot).current  # still known, just not held


def test_a_rule_change_s_loosening_still_applies_when_not_made_afresh(app: App) -> None:
    snapshot = dataclasses.replace(take_snapshot(app.conn, app.now_utc, 1), next_stability=0.3)
    assert build_input(snapshot).minimize_changes_scale == 0.3


def test_a_preferred_pin_still_holds_in_a_way(app: App) -> None:
    """A lock can't move anyway; a preferred pin is held by the same rule, by its own part (×10), which stays."""
    essay = next(b for b in app.do("plan")["blocks"] if b["title"] == "Essay 1")
    app.do("pin", id=essay["item_id"], start=essay["start"], end=essay["end"], kind="preferred")
    replan(app.conn, app.now_utc)
    snapshot = take_snapshot(app.conn, app.now_utc, 1)
    for seed in (1, 2, 3):
        _, plan = other_way(snapshot, seed)
        held = [b for b in plan.blocks if b.item_id == essay["item_id"]]
        assert any(b.start_utc <= snapshot.pins[0].start_utc and b.end_utc >= snapshot.pins[0].end_utc for b in held)


# Black box: what you see


def test_every_seed_on_a_roomy_week_is_a_way_of_its_own_and_none_is_worse_on_deadlines_or_wellbeing(app: App) -> None:
    mine = app.do("plan")["blocks"]
    snapshot = take_snapshot(app.conn, app.now_utc, 1)
    found = [other_way(snapshot, seed)[1] for seed in range(1, 7)]
    assert all(signature(p.blocks) != signature(snapshot.plan_blocks) for p in found)
    assert len({signature(p.blocks) for p in found}) >= 2
    assert all(p.report["stage_values"]["deadlines"] == 0 and p.report["stage_values"]["wellbeing"] == 0 for p in found)
    assert sum(b["end"] > b["start"] for b in mine) and all(p.blocks for p in found)


def test_the_dialog_finds_two_ways_and_the_one_picked_becomes_the_plan(app: App) -> None:
    ways = [w for seed in range(1, 7) if (w := app.do("other_way", seed=seed)["way"])]
    assert len({w["signature"] for w in ways}) >= 2
    way = ways[0]
    app.do("other_way_pick", weights=way["weights"], seed=way["seed"], rule_totals=way["rule_totals"])
    replan(app.conn, app.now_utc)
    assert blocks(app) == {(b["item_id"], b["start"]) for b in way["blocks"]}


def test_after_the_pick_your_plan_is_held_again(app: App) -> None:
    way = next(w for seed in range(1, 7) if (w := app.do("other_way", seed=seed)["way"]))
    app.do("other_way_pick", weights=way["weights"], seed=way["seed"], rule_totals=way["rule_totals"])
    replan(app.conn, app.now_utc)
    picked = blocks(app)
    replan(app.conn, app.now_utc + 15)  # an ordinary replan a quarter-hour on: nothing changed, so the pick stands
    assert len(blocks(app) & picked) >= 0.9 * len(picked)


# 23 Dec, the audit: a way is solved with each rule's weight times a random factor, and was described, and learned from
# when picked, by costs at those weights beside your plan's at yours: with your very sittings, "Fewer, longer sittings".


def test_a_way_is_measured_at_your_weights(app: App) -> None:
    """Its totals are what your own rules make of its blocks, whatever it was solved with (within the rounding)."""
    snapshot = take_snapshot(app.conn, app.now_utc, 1)
    names = [r for r in learnable(snapshot.settings) if r != "minimize_changes"]  # a way is made with that one off
    checked = 0
    for seed in (1, 2, 4):
        way = app.do("other_way", seed=seed)["way"]
        blocks = tuple(
            BlockRow(b["item_id"], utc(b["start"]), utc(b["end"]), False) for b in way["blocks"] if b["item_id"]
        )
        state = current(dataclasses.replace(snapshot, plan_blocks=blocks, cold_once=True))
        yours = at_your_weights(evaluate(state.problem, state.plan).rule_totals, names, 1, {})
        theirs = at_your_weights(way["rule_totals"], names, 1, way["weights"])
        for rule in names:
            assert theirs[rule] == pytest.approx(yours[rule], rel=0.02, abs=20), (seed, rule)
            checked += yours[rule] > 0
    assert checked


def utc(local: str) -> int:
    return to_utc(parse_local(local), TZ)


def test_the_same_costs_at_other_weights_are_much_the_same(app: App) -> None:
    ctx = Ctx(app.conn, Writer(app.conn, 1), app.now_utc, "you", 1, load_settings(app.conn, 1))
    learned = {"late_night": 2.0}  # and your plan was made with what Friday has learned of you
    yours = {"rule_totals": {"chunk_cost": 1600, "finish_early": 199, "late_night": 600}, "weighed": learned}
    factors = {"chunk_cost": 0.2, "finish_early": 1.774, "late_night": 1.5}
    totals = {"chunk_cost": 320, "finish_early": 353, "late_night": 900}

    def said(totals: dict[str, int]) -> str:
        report = {"rule_totals": totals, "weighed": factors | {"late_night": 3.0}}
        return way_out(ctx, yours, factors, 4, AssembledPlan(1, 1, [], {}, report)).summary

    assert said(totals) == "Much the same, arranged differently"
    assert said(totals | {"finish_early": 706}) == "Arranged differently; but work finished closer to its due"


def test_a_way_says_what_its_weights_were_multiplied_by(app: App) -> None:
    """The factors it was made with, over what's already learned: what reads its costs at your own weights."""
    snapshot = dataclasses.replace(take_snapshot(app.conn, app.now_utc, 1), weighed={"chunk_cost": 2.0})
    factors, plan = other_way(snapshot, 1)
    assert plan.report["weighed"] == pytest.approx(factors | {"chunk_cost": 2 * factors["chunk_cost"]})


def test_a_difference_too_small_to_be_more_than_rounding_isnt_said() -> None:
    rules = ("chunk_cost", "energy")
    assert difference({"chunk_cost": 1200}, {"chunk_cost": 1199}, rules) == "Much the same, arranged differently"
    assert difference({"chunk_cost": 1200}, {"chunk_cost": 1000}, rules) == "Fewer, longer sittings"
    assert difference({}, {"energy": 3}, rules) == "Arranged differently; but less work in your best hours"
