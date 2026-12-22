"""Start over on a learner means "learn from what I do from now on" (30 Nov). It was undone the next night, and on the
test users' line a minute later: Friday learned again from the same finished things, so Insights' "Start over" lasted
until then and its Undo then failed."""

import random
from pathlib import Path

import pytest

from friday.commands.estimates import friday_guess
from friday.commands.learned import learn_nightly
from friday.commands.registry import Ctx
from friday.commands.writer import Writer
from friday.planner.service import replan
from friday.planner.store import kv_get, load_settings
from tests.commands.helpers import App, new_app
from tests.commands.test_learned import finish


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path, now="2026-10-01T09:00", horizon_days=3)
    app.do("area_add", name="CS")
    return app


def read_from(app: App, title: str = "problem set") -> int:
    """How many finished things a new length of this title is read from (at most five)."""
    ctx = Ctx(app.conn, Writer(app.conn, 1), app.now_utc, "you", 1, load_settings(app.conn))
    guess = friday_guess(ctx, title, "CS", "Assignment")
    assert guess is not None
    return guess.detail["like"]


def have(app: App) -> int:
    return app.do("learning")["progress"]["lengths"]["have"]


def eight_learned(app: App) -> None:
    for n in range(8):
        finish(app, f"problem set {n + 1}", 180, n + 1)
    app.at("2026-10-12T09:00")
    assert (read_from(app), have(app)) == (5, 8)


def test_start_over_stays_started_over_the_next_night(app: App) -> None:
    eight_learned(app)
    app.do("learn_reset", module="durations")
    assert read_from(app) == 0
    app.at("2026-10-13T03:00")
    learn_nightly(app.conn, app.now_utc)
    assert read_from(app) == 0


def test_after_start_over_insights_counts_from_zero(app: App) -> None:
    eight_learned(app)
    assert have(app) == 8
    app.do("learn_reset", module="durations")
    assert have(app) == 0


def test_what_was_finished_the_minute_you_start_over_is_forgotten_too(app: App) -> None:
    """Finish it, open Insights, Start over, all within a minute: it said 1 timed right after."""
    finish(app, "problem set 1", 180, 1)
    app.do("learn_reset", module="durations")
    assert (read_from(app), have(app)) == (0, 0)


def test_what_you_finish_after_start_over_is_learned_from_alone(app: App) -> None:
    eight_learned(app)
    app.do("learn_reset", module="durations")
    for n in range(3):
        finish(app, f"problem set {n + 1}", 60, 13 + n)
    assert (have(app), read_from(app)) == (3, 3)


def test_undoing_start_over_brings_back_what_was_learned(app: App) -> None:
    eight_learned(app)
    app.do("learn_reset", module="durations")
    app.do("undo", command_id=app.results[-1].command_id)
    assert (read_from(app), have(app)) == (5, 8)
    assert kv_get(app.conn, "learned_durations_since") is None


def test_a_second_start_over_counts_from_the_second(app: App) -> None:
    eight_learned(app)
    app.do("learn_reset", module="durations")
    for n in range(6):
        finish(app, f"essay {n + 1}", 60, 13 + n)
    app.at("2026-10-19T20:00").do("learn_reset", module="durations")
    finish(app, "reading 1", 30, 20)
    assert have(app) == 1
    assert (read_from(app), read_from(app, "essay"), read_from(app, "reading")) == (0, 0, 1)


def test_start_over_everything_starts_lengths_and_hours_over(app: App) -> None:
    app.do("learn_reset", module="all")
    assert kv_get(app.conn, "learned_durations_since") and kv_get(app.conn, "learned_energy_since")


@pytest.mark.parametrize("module", ["weights", "state", "proposals", "energy"])
def test_starting_another_learner_over_leaves_lengths_alone(app: App, module: str) -> None:
    eight_learned(app)
    app.do("learn_reset", module=module)
    assert kv_get(app.conn, "learned_durations_since") is None and have(app) == 8
    assert read_from(app) == 5


def monday_evidence(app: App, days: tuple[int, ...], month: int = 10) -> None:
    """Mondays where the 10am deep block happens and the 3pm one never does (as in test_learned)."""
    for day in days:
        on = f"2026-{month:02d}-{day:02d}"
        app.at(f"{on}T08:00")
        late = app.do("add", text="deep work @deep ~1h")["item"]["id"]
        early = app.do("add", text="morning work @deep ~1h")["item"]["id"]
        app.do("pin", id=late, start=f"{on}T15:00", kind="locked")
        app.do("pin", id=early, start=f"{on}T10:00", kind="locked")
        replan(app.conn, app.now_utc)
        app.at(f"{on}T18:00").do("review_submit", entries=[
            {"block_key": f"T{late}@{on}T15:00", "status": "not_done"},
            {"block_key": f"T{early}@{on}T10:00", "status": "done"},
        ])  # fmt: skip
        app.do("drop", id=late)
        app.do("done", id=early)


def test_good_and_bad_hours_start_over_too(app: App) -> None:
    monday_evidence(app, (5, 12, 19, 26))
    app.at("2026-10-28T09:00")
    learn_nightly(app.conn, app.now_utc)
    first = kv_get(app.conn, "learned_energy")["observations"]
    app.do("learn_reset", module="energy")
    app.at("2026-10-29T03:00")
    learn_nightly(app.conn, app.now_utc)
    assert kv_get(app.conn, "learned_energy") is None  # was: the same four Mondays learned again
    monday_evidence(app, (2, 9, 16, 23), month=11)
    app.at("2026-11-25T03:00")
    learn_nightly(app.conn, app.now_utc)
    assert kv_get(app.conn, "learned_energy")["observations"] == first  # the four Mondays since, not all eight


@pytest.mark.parametrize("seed", range(4))
def test_random_days_learn_only_from_after_the_last_start_over(tmp_path: Path, seed: int) -> None:
    """Days of finishing timed things, Start overs and nights in a random order: lengths are always read from what was
    finished since the last Start over (its latest five), and Insights says the same count."""
    rng = random.Random(seed)
    app = new_app(tmp_path, now="2026-10-01T09:00", horizon_days=3)
    app.do("area_add", name="CS")
    since_reset, made = 0, 0
    for day in range(1, 21):
        for _ in range(rng.choice((0, 1, 1, 2))):
            made += 1
            finish(app, f"task {made}", rng.choice((30, 60, 120)), day)
            since_reset += 1
        if rng.random() < 0.2:
            app.at(f"2026-10-{day:02d}T21:00").do("learn_reset", module=rng.choice(("durations", "all")))
            since_reset = 0
        app.at(f"2026-10-{day + 1:02d}T03:00")
        learn_nightly(app.conn, app.now_utc)
        assert have(app) == since_reset
        assert read_from(app, "task") == min(5, since_reset), (seed, day)


def test_a_break_before_start_over_isnt_counted_as_set_aside(app: App) -> None:
    """Insights' "N timed on a break don't count" counts from Start over too: a break before it isn't mentioned."""
    app.at("2026-09-30T09:00").do("vacation_add", name="Sick", start="2026-10-01", end="2026-10-03", mode="light")
    for n in range(8):
        finish(app, f"problem set {n + 1}", 180, n + 1)
    assert app.do("learning")["progress"]["lengths"]["aside"] == 3
    app.at("2026-10-12T09:00").do("learn_reset", module="durations")
    assert app.do("learning")["progress"]["lengths"] == {"have": 0, "need": 1, "aside": 0}
