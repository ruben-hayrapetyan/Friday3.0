"""24 Dec, the audit: a weekly goal has what's left of it in the plan, whatever the plan before had. Guitar, 10 hours a
week, lowered to 5: all four sessions stayed, that day and every day after, and with the 10 hours done and logged Friday
still planned 6 more. Giving a planned quarter hour up was charged for, and nothing said the goal didn't want it. With
the engine a real Friday uses as well as the tests' short one: only the first let go of all of it by luck."""

import json
from pathlib import Path

import pytest

from friday.core.settings import DEFAULTS
from friday.core.time import format_local, format_utc, parse_utc, to_local
from friday.planner.service import replan
from friday.planner.store import current_plan
from tests.commands.helpers import QUICK_ENGINE, TZ, App, new_app


@pytest.fixture(params=["the tests' engine", "a real one"])
def app(tmp_path: Path, request: pytest.FixtureRequest) -> App:
    """Monday 14 Dec, 8am, with Guitar at 10 hours a week, planned."""
    app = new_app(tmp_path, now="2026-12-14T08:00", horizon_days=14)
    own = DEFAULTS["engine"].model_dump()
    app.do("settings_set", key="engine", value=own if request.param == "a real one" else QUICK_ENGINE)
    app.do("ongoing_add", title="Guitar", hours_per_week=10, carry=0)
    assert minutes(planned(app)) == pytest.approx(600, abs=30)
    return app


def planned(app: App) -> list[tuple[str, int]]:
    """This week's sessions still ahead in a new plan: local start and minutes."""
    replan(app.conn, app.now_utc)
    found = app.conn.execute(
        "SELECT start_utc, end_utc FROM blocks WHERE plan_id = ? AND item_id = ? AND end_utc > ? ORDER BY start_utc",
        [current_plan(app.conn)["id"], this_week(app), format_utc(app.now_utc)],
    ).fetchall()
    return [(format_local(to_local(parse_utc(a), TZ))[:16], parse_utc(b) - parse_utc(a)) for a, b in found]


def this_week(app: App) -> int:
    return app.do("ongoing_projects")[0]["week"]["item_id"]


def minutes(sessions: list[tuple[str, int]]) -> int:
    return sum(m for _, m in sessions)


def lower(app: App, how: str, hours: int) -> None:
    if how == "this week":
        app.do("edit", id=this_week(app), target_min=hours * 60)
    else:
        app.do("ongoing_set", id=app.do("ongoing_projects")[0]["id"], hours_per_week=hours)


@pytest.mark.parametrize("how", ["this week", "every week"])
def test_a_goal_lowered_lets_go_of_the_hours_it_no_longer_wants(app: App, how: str) -> None:
    lower(app, how, 5)
    assert minutes(planned(app)) == pytest.approx(300, abs=30)
    app.at("2026-12-14T09:00")
    assert minutes(planned(app)) == pytest.approx(300, abs=30)  # nor does the next plan bring them back


def test_a_goal_met_early_has_nothing_more_planned(app: App) -> None:
    app.at("2026-12-15T07:45")
    app.do("log", id=this_week(app), start="2026-12-14T09:00", end="2026-12-14T19:00")
    assert planned(app) == []


def test_a_goal_partly_met_early_keeps_whats_left(app: App) -> None:
    app.at("2026-12-14T16:00")
    app.do("progress", id=this_week(app), share=0.8)  # 8 of the 10 hours, whatever was planned since the morning
    assert minutes(planned(app)) == pytest.approx(120, abs=30)


def test_a_session_you_put_there_stays_when_the_goal_is_met(app: App) -> None:
    app.do("pin", id=this_week(app), start="2026-12-19T15:00", end="2026-12-19T17:00", kind="preferred")
    app.at("2026-12-15T07:45")
    app.do("log", id=this_week(app), start="2026-12-14T09:00", end="2026-12-14T19:00")
    assert planned(app) == [("2026-12-19T15:00", 120)]


def test_a_goal_you_didnt_change_keeps_its_sessions_where_they_are(app: App) -> None:
    before = planned(app)
    assert planned(app) == before
    lower(app, "every week", 11)  # raised, the sessions there stay and more is added
    after = planned(app)
    assert minutes(after) >= minutes(before)
    kept = sum(m for start, m in before if any(s[:10] == start[:10] for s, _ in after))
    assert kept >= minutes(before) - 60


def test_the_most_a_goal_may_have_follows_its_hours(app: App) -> None:
    """The most a week is half as much again as its hours unless you set one of your own: lowered on this week alone, it
    had stayed at 15 hours for a goal of 5."""
    week = this_week(app)
    most = lambda: next(r["cap_units"] for r in app.table("items") if r["id"] == week)  # noqa: E731
    app.do("edit", id=week, target_min=300)
    assert most() == 30
    app.do("edit", id=week, cap_min=360)
    app.do("edit", id=week, target_min=240)
    assert most() == 24  # yours stays


@pytest.mark.parametrize("how", ["edit", "series_edit"])
def test_the_most_a_goal_may_have_follows_its_hours_every_week_from_then_on(app: App, how: str) -> None:
    """The weeks already made, the one you've put time in, and those not made yet, which kept 15 hours at most."""
    week = next(r for r in app.table("items") if r["id"] == this_week(app))
    app.do("log", id=week["id"], start="2026-12-14T06:00", end="2026-12-14T07:00")
    its = {"id": week["id"] if how == "edit" else week["series_id"], "from_date": week["occurrence_date"]}
    app.do(how, **its, target_min=300)
    weeks = [r for r in app.table("items") if r["title"] == "Guitar" and r["status"] == "todo"]
    assert week["id"] in {r["id"] for r in weeks} and len(weeks) > 1
    assert {(r["target_units"], r["cap_units"]) for r in weeks} == {(20, 30)}
    later = json.loads(app.table("series")[-1]["template"])
    assert (later["target_units"], later["cap_units"]) == (20, 30)
