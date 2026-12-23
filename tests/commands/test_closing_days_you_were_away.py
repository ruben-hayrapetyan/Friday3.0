"""Days that ended with the computer off (23 Dec, the simulated people: after a week away, work planned on its days
counted as done in the first plan and as not done in the next, so it was planned again). Each day counts as it would
have with Friday running: the night's job closes every day since it last ran, and a plan made before it keeps them."""

from pathlib import Path

import pytest

from friday.planner.prepare import progress_minutes
from friday.planner.snapshot import take_snapshot
from friday.server.jobs import record
from tests.commands.helpers import App, new_app
from tests.commands.test_progress import placed, replan


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def counted(app: App, item: int) -> int:
    """What the planner takes as done."""
    return progress_minutes(take_snapshot(app.conn, app.now_utc))[0].get(item, 0)


def three_days(app: App) -> int:
    """An essay locked in for an hour on Monday, Tuesday and Wednesday, planned on Monday morning."""
    essay = placed(app, "essay due 2026-11-20 ~10h", "09:00", "10:00")
    for day in ("20", "21"):
        app.do("pin", id=essay, start=f"2026-10-{day}T14:00", end=f"2026-10-{day}T15:00")
    replan(app.conn, app.now_utc)
    record(app.conn, "nightly", app.now_utc, 1, None)
    return essay


def assumed(app: App) -> list[tuple[str, int]]:
    return sorted((p["start_utc"][:10], p["minutes"]) for p in app.table("progress") if p["source"] == "assumed")


EACH_DAY = [("2026-10-19", 60), ("2026-10-20", 60), ("2026-10-21", 60)]


def away(app: App) -> App:
    """Back on Thursday the 29th; the plan had more of the essay on later days, which is let go of here."""
    app.conn.execute("DELETE FROM blocks WHERE start_utc > '2026-10-22'")
    app.conn.execute("DELETE FROM pins")
    return app.at("2026-10-29T09:00")


def test_each_day_since_is_closed(app: App) -> None:
    three_days(app)
    away(app).do("close_day")
    assert assumed(app)[:3] == EACH_DAY


def test_what_counts_as_done_is_the_same_before_the_night_job_after_it_and_after_a_plan(app: App) -> None:
    essay = three_days(app)
    before = counted(away(app), essay)
    assert before >= 180
    app.do("close_day")
    assert counted(app, essay) == before
    replan(app.conn, app.now_utc)
    assert counted(app, essay) == before


def test_a_plan_made_before_the_night_job_keeps_the_days_to_close(app: App) -> None:
    essay = three_days(app)
    before = counted(away(app), essay)
    replan(app.conn, app.now_utc)
    assert counted(app, essay) == before
    app.do("close_day")
    assert assumed(app)[:3] == EACH_DAY
    replan(app.conn, app.now_utc)
    assert counted(app, essay) == before


def test_a_day_you_reviewed_or_closed_is_left_as_it_is(app: App) -> None:
    essay = three_days(app)
    app.at("2026-10-20T20:00")
    entry = {"block_key": f"T{essay}@2026-10-20T14:00", "status": "not_done"}
    app.do("review_submit", date="2026-10-20", entries=[entry])
    away(app).do("close_day")
    app.do("close_day")
    assert [a for a in assumed(app) if a[0] == "2026-10-20"] == []
    assert len(assumed(app)) == len(set(assumed(app)))


def test_one_day_named_closes_only_that_day(app: App) -> None:
    three_days(app)
    away(app).do("close_day", date="2026-10-20")
    assert assumed(app) == [("2026-10-20", 60)]


def test_the_slider_says_all_that_was_done_by_then(app: App) -> None:
    """The audit, 23 Dec: "a quarter done" said in the evening became three quarters overnight, as the day's block was
    added on top of it. The plan already left it out (prepare.assumed_blocks); the night's job didn't."""
    essay = three_days(app)
    app.at("2026-10-19T22:00").do("progress", id=essay, share=0.25)
    said = counted(app, essay)
    app.at("2026-10-20T08:00").do("close_day")
    assert counted(app, essay) == said
    app.at("2026-10-21T08:00").do("close_day")  # Tuesday's hour came after it
    assert counted(app, essay) == said + 60


def test_a_review_leaves_out_what_the_slider_had_too(app: App) -> None:
    essay = three_days(app)
    app.at("2026-10-19T22:00").do("progress", id=essay, share=0.25)
    said = counted(app, essay)
    app.do("review_submit", entries=[])
    assert counted(app, essay) == said
