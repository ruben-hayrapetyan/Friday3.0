"""Start over on a learner means "learn from what I do from now on" (30 Nov). It was undone the next night, and on the
test users' line a minute later: the nightly fit (and the every-minute `lengths` job) learned again from the same
finished things, so Insights' "Start over" lasted until then and its Undo then failed."""

import random
from pathlib import Path

import pytest

from friday.commands.learned import learn_lengths_soon, learn_nightly
from friday.planner.service import replan
from friday.planner.store import kv_get
from tests.commands.helpers import App, new_app
from tests.commands.test_learned import finish


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path, now="2026-10-01T09:00", horizon_days=3)
    app.do("area_add", name="CS")
    return app


def lengths_learned(app: App) -> int | None:
    """How many finished things the learned lengths were fitted on, or None when none are learned."""
    kept = kv_get(app.conn, "learned_durations")
    return kept["model"]["n"] if kept else None


def have(app: App) -> int:
    return app.do("learning")["progress"]["lengths"]["have"]


def eight_learned(app: App) -> None:
    for n in range(8):
        finish(app, f"problem set {n + 1}", 180, n + 1)
    app.at("2026-10-12T09:00")
    learn_nightly(app.conn, app.now_utc)
    assert lengths_learned(app) == 8


def test_start_over_stays_started_over_the_next_night(app: App) -> None:
    eight_learned(app)
    app.do("learn_reset", module="durations")
    app.at("2026-10-13T03:00")
    learn_nightly(app.conn, app.now_utc)
    assert lengths_learned(app) is None


def test_after_start_over_insights_counts_from_zero(app: App) -> None:
    eight_learned(app)
    assert have(app) == 8
    app.do("learn_reset", module="durations")
    assert have(app) == 0


def test_what_you_finish_after_start_over_is_learned_from_alone(app: App) -> None:
    eight_learned(app)
    app.do("learn_reset", module="durations")
    for n in range(5):
        finish(app, f"essay {n + 1}", 60, 13 + n)
    assert have(app) == 5
    app.at("2026-10-19T03:00")
    learn_nightly(app.conn, app.now_utc)
    assert lengths_learned(app) == 5


def test_four_after_start_over_are_not_enough(app: App) -> None:
    eight_learned(app)
    app.do("learn_reset", module="durations")
    for n in range(4):
        finish(app, f"essay {n + 1}", 60, 13 + n)
    app.at("2026-10-19T03:00")
    learn_nightly(app.conn, app.now_utc)
    assert lengths_learned(app) is None and have(app) == 4


def test_undoing_start_over_brings_back_what_was_learned(app: App) -> None:
    eight_learned(app)
    app.do("learn_reset", module="durations")
    app.do("undo", command_id=app.results[-1].command_id)
    assert lengths_learned(app) == 8 and have(app) == 8
    assert kv_get(app.conn, "learned_durations_since") is None
    app.at("2026-10-13T03:00")
    learn_nightly(app.conn, app.now_utc)
    assert lengths_learned(app) == 8


def test_a_second_start_over_counts_from_the_second(app: App) -> None:
    eight_learned(app)
    app.do("learn_reset", module="durations")
    for n in range(6):
        finish(app, f"essay {n + 1}", 60, 13 + n)
    app.at("2026-10-19T20:00").do("learn_reset", module="durations")
    finish(app, "reading 1", 30, 20)
    assert have(app) == 1
    app.at("2026-10-21T03:00")
    learn_nightly(app.conn, app.now_utc)
    assert lengths_learned(app) is None


def test_start_over_everything_starts_lengths_and_hours_over(app: App) -> None:
    app.do("learn_reset", module="all")
    assert kv_get(app.conn, "learned_durations_since") and kv_get(app.conn, "learned_energy_since")


@pytest.mark.parametrize("module", ["weights", "state", "proposals", "energy"])
def test_starting_another_learner_over_leaves_lengths_alone(app: App, module: str) -> None:
    eight_learned(app)
    app.do("learn_reset", module=module)
    assert kv_get(app.conn, "learned_durations_since") is None and have(app) == 8
    app.at("2026-10-13T03:00")
    learn_nightly(app.conn, app.now_utc)
    assert lengths_learned(app) == 8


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
    """Days of finishing timed things, Start overs and nightly fits in a random order: lengths are always learned from
    exactly what was finished since the last Start over, Insights says the same count, and fewer than five learn
    nothing."""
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
        assert lengths_learned(app) == (since_reset if since_reset >= 5 else None), (seed, day)


# The test users' line learns lengths as soon as five are timed (the every-minute `lengths` job): where the bug was
# found, Start over undone a minute later.


def test_start_over_stays_started_over_a_minute_later(app: App) -> None:
    eight_learned(app)
    app.do("learn_reset", module="durations")
    app.at("2026-10-12T09:01")
    assert learn_lengths_soon(app.conn, app.now_utc) is False
    assert lengths_learned(app) is None


def test_start_over_can_be_undone_after_the_job_has_looked(app: App) -> None:
    """Was: the job relearned, so Undo found what it had changed changed again and refused."""
    eight_learned(app)
    app.do("learn_reset", module="durations")
    reset = app.results[-1].command_id
    app.at("2026-10-12T09:05")
    learn_lengths_soon(app.conn, app.now_utc)
    app.do("undo", command_id=reset)
    assert lengths_learned(app) == 8 and have(app) == 8


def test_the_job_learns_five_finished_after_start_over_at_once(app: App) -> None:
    eight_learned(app)
    app.do("learn_reset", module="durations")
    for n in range(5):
        finish(app, f"essay {n + 1}", 60, 13 + n)
    assert learn_lengths_soon(app.conn, app.now_utc) is True
    assert lengths_learned(app) == 5


def test_a_break_before_start_over_isnt_counted_as_set_aside(app: App) -> None:
    """Insights' "N timed on a break don't count" counts from Start over too: a break before it isn't mentioned."""
    app.at("2026-09-30T09:00").do("vacation_add", name="Sick", start="2026-10-01", end="2026-10-03", mode="light")
    for n in range(8):
        finish(app, f"problem set {n + 1}", 180, n + 1)
    assert app.do("learning")["progress"]["lengths"]["aside"] == 3
    app.at("2026-10-12T09:00").do("learn_reset", module="durations")
    assert app.do("learning")["progress"]["lengths"] == {"have": 0, "need": 5, "aside": 0}


@pytest.mark.parametrize("seed", range(4))
def test_random_minutes_and_nights_learn_only_after_the_last_start_over(tmp_path: Path, seed: int) -> None:
    """As the random days above, with the every-minute job looking between everything."""
    rng = random.Random(seed)
    app = new_app(tmp_path, now="2026-10-01T09:00", horizon_days=3)
    app.do("area_add", name="CS")
    since_reset, made = 0, 0
    for day in range(1, 21):
        for _ in range(rng.choice((0, 1, 1, 2))):
            made += 1
            finish(app, f"task {made}", rng.choice((30, 60, 120)), day)
            since_reset += 1
            learn_lengths_soon(app.conn, app.now_utc)
        if rng.random() < 0.25:
            app.at(f"2026-10-{day:02d}T21:00").do("learn_reset", module=rng.choice(("durations", "all")))
            since_reset = 0
            app.at(f"2026-10-{day:02d}T21:01")
            learn_lengths_soon(app.conn, app.now_utc)
            assert lengths_learned(app) is None, (seed, day)
        app.at(f"2026-10-{day + 1:02d}T03:00")
        if rng.random() < 0.5:
            learn_nightly(app.conn, app.now_utc)
        learn_lengths_soon(app.conn, app.now_utc)
        assert have(app) == since_reset
        learned = lengths_learned(app)
        assert (learned is None) == (since_reset < 5), (seed, day)
        assert learned is None or learned <= since_reset, (seed, day)  # never from before the last Start over
