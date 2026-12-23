"""What you choose is learned from at the weights you set (23 Dec, the audit). A plan's points hold the weights it was
made with, and once you took what Friday had learned, every later move was compared with the learned weights already in
its points: the same taste read as "no change from your weights", and pulled what was learned back to them. Monday 19
October 2026."""

import json
from datetime import date
from pathlib import Path

import pytest

from friday.planner.learning import day_versions
from friday.planner.service import replan
from friday.planner.snapshot import take_snapshot
from tests.commands.helpers import App, new_app

LEARNED = {"chunk_cost": 2.0, "even_load": 0.5, "late_night": 1.6}  # within twice or half of what you set


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path, horizon_days=3)
    app.do("add", text="essay due wed 17:00 ~5h")
    app.do("add", text="problem set due thu 17:00 ~4h")
    return app


def learn(app: App, theta: dict[str, float]) -> None:
    """The weights Friday learned, taken."""
    app.conn.execute(
        "INSERT INTO learned_profile (version, created_utc, theta, answer_noise, state, proposals, wall_decisions, "
        "evidence, status) VALUES (1, '2026-10-01T13:00Z', ?, 0.05, NULL, '{}', '{}', '{}', 'active')",
        [json.dumps(theta)],
    )


def report(app: App) -> dict:
    return json.loads(app.table("plans")[-1]["report"])


def points(app: App, times: dict[str, float]) -> dict[str, float]:
    """The current plan's points by rule, at your own weights."""
    scale = take_snapshot(app.conn, app.now_utc).settings["engine"].scale
    return {r: p / scale / times.get(r, 1.0) for r, p in report(app)["rule_totals"].items()}


def compared(app: App) -> tuple[dict[str, float], dict[str, float]]:
    """The last comparison: the version you chose and the other, by rule."""
    last = app.table("comparisons")[-1]
    return json.loads(last["features_a"])["rules"], json.loads(last["features_b"])["rules"]


def same(found: dict[str, float], wanted: dict[str, float]) -> None:
    assert found and any(found.values())
    assert found == pytest.approx({r: wanted.get(r, 0.0) for r in found})


def move(app: App) -> None:
    essay = next(r["id"] for r in app.table("items") if r["title"] == "essay")
    app.do("pin", id=essay, start="2026-10-20T19:00", end="2026-10-20T21:00")
    replan(app.conn, app.now_utc)


def test_a_move_after_learning_is_kept_at_your_own_weights(app: App) -> None:
    learn(app, LEARNED)
    replan(app.conn, app.now_utc)
    assert report(app)["rule_totals"]["chunk_cost"] and report(app)["weighed"] == LEARNED
    before = points(app, LEARNED)
    move(app)
    chosen, other = compared(app)
    same(chosen, points(app, LEARNED))
    same(other, before)


def test_each_plan_is_read_by_the_weights_it_was_made_with(app: App) -> None:
    replan(app.conn, app.now_utc)
    before = points(app, {})
    learn(app, LEARNED)
    move(app)
    chosen, other = compared(app)
    same(chosen, points(app, LEARNED))
    same(other, before)


def test_a_plan_from_before_this_is_read_as_the_one_after_it(app: App) -> None:
    learn(app, LEARNED)
    replan(app.conn, app.now_utc)
    before = points(app, LEARNED)
    old = {k: v for k, v in report(app).items() if k != "weighed"}
    app.conn.execute("UPDATE plans SET report = ? WHERE id = (SELECT max(id) FROM plans)", [json.dumps(old)])
    move(app)
    same(compared(app)[1], before)


def test_with_nothing_learned_the_points_are_as_they_were(app: App) -> None:
    replan(app.conn, app.now_utc)
    assert report(app)["weighed"] == {}
    move(app)
    same(compared(app)[0], points(app, {}))


def test_the_evenings_question_reads_one_day_the_same_before_and_after_learning(app: App) -> None:
    replan(app.conn, app.now_utc)
    day = date(2026, 10, 20)
    [before] = day_versions(take_snapshot(app.conn, app.now_utc), day, n=0)
    learn(app, LEARNED)
    app.conn.execute(  # and an answer to "Which should win?"
        "INSERT INTO kv (user_id, key, value) VALUES (1, 'rule_wins', ?)",
        [json.dumps([{"winner": "chunk_cost", "loser": "even_load"}])],
    )
    [after] = day_versions(take_snapshot(app.conn, app.now_utc), day, n=0)
    assert after.blocks == before.blocks and any(before.features.values())
    assert after.features == pytest.approx(before.features, abs=0.05)  # points are whole numbers, over a hundred


def test_another_way_picked_is_read_at_your_own_weights_too(app: App) -> None:
    learn(app, LEARNED)
    replan(app.conn, app.now_utc)
    before = points(app, LEARNED)
    way = {"chunk_cost": 2.0, "energy": 3.0}
    totals = {"chunk_cost": 800, "energy": 600, "late_night": 400}
    app.do("other_way_pick", weights=way, seed=1, rule_totals=totals)
    chosen, other = compared(app)
    same(chosen, {"chunk_cost": 2.0, "energy": 2.0, "late_night": 2.5})  # 8 / (2 × 2), 6 / 3, 4 / 1.6
    same(other, before)
    replan(app.conn, app.now_utc)
    assert report(app)["weighed"] == pytest.approx(LEARNED | {"chunk_cost": 4.0, "energy": 3.0})
