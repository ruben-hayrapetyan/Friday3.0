"""24 Dec, the audit: what runs by itself asks a quarter hour of you, however it's counted. On a day with a limit of 4
hours, laundry timed from 9 to 11:30 took 2 and a half of them, and an essay due that night was planned past it; marked
done, it also took back the morning's essay, done beside it. What waits for it waits while it runs, from when it really
began. And a timer left on past midnight is the evening's work, not today's: at 8am it had used up the day's limit."""

import json
from pathlib import Path

import pytest

from friday.core.time import format_local, format_utc, parse_utc, to_local
from friday.planner.prepare import build_input, progress_minutes
from friday.planner.service import replan
from friday.planner.snapshot import take_snapshot
from friday.planner.solve import prepared_problem
from friday.planner.store import current_plan
from tests.commands.helpers import TZ, App, new_app

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def add(app: App, title: str, minutes: int = 60, **fields: object) -> int:
    return app.do("add", title=title, duration_min=minutes, **fields)["item"]["id"]


def limited(tmp_path: Path, hours: float) -> App:
    app = new_app(tmp_path, horizon_days=7)
    app.do("settings_set", key="daily_cap", value=dict.fromkeys(DAYS, hours))
    return app


def planned(app: App, item_id: int) -> list[tuple[str, str]]:
    """Its blocks still ahead or under way in a new plan."""
    replan(app.conn, app.now_utc)
    found = app.conn.execute(
        "SELECT start_utc, end_utc FROM blocks WHERE plan_id = ? AND item_id = ? AND end_utc > ? ORDER BY start_utc",
        [current_plan(app.conn)["id"], item_id, format_utc(app.now_utc)],
    ).fetchall()
    local = lambda t: format_local(to_local(parse_utc(t), TZ))[:16]  # noqa: E731
    return [(local(a), local(b)) for a, b in found]


@pytest.mark.parametrize("done", [False, True], ids=["still on the list", "marked done"])
def test_timed_laundry_takes_a_quarter_hour_of_the_days_limit(tmp_path: Path, done: bool) -> None:
    app = limited(tmp_path, 4)
    laundry = add(app, "Laundry", 150, background=True, due="2026-10-19T22:00")
    essay = add(app, "Essay", 210, due="2026-10-19T23:00", firmness="hard")
    assert planned(app, essay)[0][0] == "2026-10-19T09:00"
    app.do("start", id=laundry)
    app.at("2026-10-19T11:30").do("stop")
    if done:
        app.do("done", id=laundry)
    _, problem, _ = prepared_problem(take_snapshot(app.conn, app.now_utc))
    assert {item.title: units for item, units in problem.done_today} == {"Laundry": 1, "Essay": 10}
    assert problem.day_caps[0] == 16 - 11
    assert all(end <= "2026-10-19T23:00" for _, end in planned(app, essay))
    assert json.loads(current_plan(app.conn)["report"])["late_hours"] == {}


def folding(app: App) -> tuple[int, int]:
    """Clothes to fold once the laundry, 2 hours, is over."""
    fold = add(app, "Fold clothes", 60, due="2026-10-19T23:00", firmness="hard")
    laundry = add(app, "Laundry", 120, background=True, due="2026-10-19T22:00")
    app.do("depend", item_id=fold, depends_on_id=laundry)
    return fold, laundry


def test_a_lock_thats_over_doesnt_let_it_start_before_the_laundry_is(tmp_path: Path) -> None:
    app = new_app(tmp_path, horizon_days=7)
    fold, laundry = folding(app)
    app.do("pin", id=fold, start="2026-10-19T12:00", end="2026-10-19T13:00", kind="locked")
    replan(app.conn, app.now_utc)
    app.at("2026-10-19T13:30").do("review_task", item_id=fold, status="not_done")
    app.at("2026-10-19T14:00").do("start", id=laundry)
    app.at("2026-10-19T14:20")
    assert planned(app, fold)[0][0] == "2026-10-19T16:00"


def test_a_lock_ahead_still_stands(tmp_path: Path) -> None:
    app = new_app(tmp_path, horizon_days=7)
    fold, laundry = folding(app)
    app.at("2026-10-19T14:00").do("start", id=laundry)
    app.do("pin", id=fold, start="2026-10-19T15:00", end="2026-10-19T16:00", kind="locked")
    app.at("2026-10-19T14:20")
    assert planned(app, fold) == [("2026-10-19T15:00", "2026-10-19T16:00")]


def test_it_runs_from_when_it_really_began(tmp_path: Path) -> None:
    """A laundry block missed in the morning, answered "not done", counted as when it began: what waits for it was
    planned with the machine still on."""
    app = new_app(tmp_path, horizon_days=7)
    fold, laundry = folding(app)
    replan(app.conn, app.now_utc)
    app.at("2026-10-19T13:30").do("review_task", item_id=laundry, status="not_done")
    app.do("review_task", item_id=fold, status="not_done")
    app.at("2026-10-19T14:00").do("start", id=laundry)
    app.at("2026-10-19T14:20")
    began, length = build_input(take_snapshot(app.conn, app.now_utc)).running[laundry]
    assert (format_local(to_local(began, TZ))[:16], length) == ("2026-10-19T14:00", 120)
    assert planned(app, fold)[0][0] == "2026-10-19T16:00"


def test_a_timer_left_on_overnight_is_the_evenings_work(tmp_path: Path) -> None:
    app = limited(tmp_path, 8)
    essay = add(app, "Essay", 1200, due="2026-10-25T23:00")
    other = add(app, "Problem set", 300, due="2026-10-20T17:00", firmness="hard")
    app.at("2026-10-19T22:00").do("start", id=essay)
    app.at("2026-10-20T08:00")
    running = progress_minutes(take_snapshot(app.conn, app.now_utc))[1].get(essay, 0)
    assert all(end <= "2026-10-20T17:00" for _, end in planned(app, other))
    app.do("stop")
    assert running == progress_minutes(take_snapshot(app.conn, app.now_utc))[1].get(essay, 0) == 0


def test_a_timer_on_since_this_morning_is_todays(tmp_path: Path) -> None:
    app = limited(tmp_path, 8)
    essay = add(app, "Essay", 1200, due="2026-10-25T23:00")
    app.do("start", id=essay)
    app.at("2026-10-19T11:00")
    assert progress_minutes(take_snapshot(app.conn, app.now_utc))[1][essay] == 120
