"""An ongoing project changed, deleted, ended or started again says the same everywhere (24 Dec, the audit). Its hours
raised rewrote the weeks already over, so a finished week read 4 of 8 hours and this one was asked to make up the
rest; deleted while its timer ran, its week stayed behind as a to-do and went on being planned; deleted "From this one
on", it stayed on the shelf for good, at 4 hours a week; and started again from Settings, Repeating, it kept the day
its pause was to end, which started it by itself after a later stop. Monday 9 November 2026, 9am."""

from pathlib import Path
from typing import Any

import pytest

from friday.planner.ongoing import ONGOING
from friday.planner.service import replan
from friday.planner.store import kv_get
from tests.commands.helpers import App, new_app
from tests.commands.test_ongoing_projects import guitar, weeks


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, now="2026-11-09T09:00", horizon_days=14)


def shelf(app: App) -> list[dict[str, Any]]:
    return app.do("ongoing_projects")


def logged(app: App, item: int, day: str, start: int, end: int) -> None:
    app.at(f"{day}T{end:02d}:00").do("log", id=item, start=f"{day}T{start:02d}:00", end=f"{day}T{end:02d}:00")


def planned(app: App) -> set[int]:
    replan(app.conn, app.now_utc)
    plan = max(p["id"] for p in app.table("plans"))
    return {b["item_id"] for b in app.table("blocks") if b["plan_id"] == plan}


# Its hours changed


def finished_a_week(app: App) -> int:
    """Four hours a week, all four done last week; it's Tuesday of the second."""
    series = guitar(app)
    logged(app, weeks(app, series)[0]["id"], "2026-11-10", 14, 18)
    app.at("2026-11-17T09:00").do("materialize")
    return series


def test_more_hours_from_this_week_leave_the_week_you_finished_as_it_was(app: App) -> None:
    series = finished_a_week(app)
    app.do("ongoing_set", id=series, hours_per_week=8)
    [card] = shelf(app)
    assert [(w["start"][:10], w["target_min"], w["done_min"]) for w in card["past"]] == [("2026-11-09", 240, 240)]
    assert (card["week"]["target_min"], card["week"]["carried_min"]) == (480, 0)
    assert all(w["target_units"] == 32 for w in weeks(app, series)[1:])  # this one and those to come


def test_a_rhythm_or_carry_leaves_it_too_and_a_new_name_is_everywhere(app: App) -> None:
    series = finished_a_week(app)
    was = weeks(app, series)[0]
    app.do("area_add", name="Music")
    app.do("ongoing_set", id=series, rhythm_days=4, carry=1.0, title="Classical guitar", area="Music")
    over, now = weeks(app, series)[:2]
    for key in ("target_units", "cap_units", "neglect_carry", "daily_ceiling_units", "max_chunk_units"):
        assert over[key] == was[key]
    assert (now["neglect_carry"], now["daily_ceiling_units"]) == (1.0, 4)
    assert over["title"] == now["title"] == "Classical guitar" and over["area_id"] == now["area_id"] is not None


# Deleted while it's timed


@pytest.mark.parametrize("earlier", [False, True])
def test_deleted_while_timed_its_time_is_kept_and_nothing_stays_to_do(app: App, earlier: bool) -> None:
    series = guitar(app)
    week = weeks(app, series)[0]["id"]
    if earlier:
        logged(app, week, "2026-11-09", 10, 11)
    app.at("2026-11-09T14:00").do("start", id=week)
    app.at("2026-11-09T15:00").do("ongoing_delete", id=series)
    assert app.table("timer") == [] and shelf(app) == []
    assert sum(p["minutes"] for p in app.table("progress")) == (120 if earlier else 60)
    assert [i["status"] for i in app.table("items") if i["title"] == "Guitar"] == ["done"]
    assert planned(app) == set()
    app.do("undo", command_id=deleted(app))
    assert [t["item_id"] for t in app.table("timer")] == [week] and len(shelf(app)) == 1


def deleted(app: App) -> int:
    row = app.conn.execute("SELECT max(id) AS id FROM command_log WHERE command = 'ongoing_delete'").fetchone()
    return int(row["id"])


def test_deleted_a_minute_into_its_first_sitting_it_goes_altogether(app: App) -> None:
    series = guitar(app)
    app.do("start", id=weeks(app, series)[0]["id"])
    app.at("2026-11-09T09:01").do("ongoing_delete", id=series)
    assert app.table("timer") == [] and [i for i in app.table("items") if i["title"] == "Guitar"] == []


def test_deleting_it_leaves_the_timer_on_something_else_going(app: App) -> None:
    series = guitar(app)
    essay = app.do("add", title="essay", duration_min=60)["item"]["id"]
    app.do("start", id=essay)
    app.at("2026-11-09T10:00").do("ongoing_delete", id=series)
    assert [t["item_id"] for t in app.table("timer")] == [essay]


# Deleted from one week on, or ended


def test_deleted_from_this_week_on_it_leaves_the_shelf_at_once(app: App) -> None:
    series = guitar(app)
    logged(app, weeks(app, series)[0]["id"], "2026-11-10", 14, 18)
    app.at("2026-11-17T09:00").do("materialize")
    app.do("series_delete", id=series, from_id=weeks(app, series)[1]["id"])
    assert shelf(app) == [] and str(series) not in (kv_get(app.conn, ONGOING, {}, 1) or {})
    assert [w["occurrence_date"] for w in weeks(app, series)] == ["2026-11-09"]  # what you did stays


def test_deleted_from_a_later_week_on_it_stays_until_the_week_before_is_over(app: App) -> None:
    series = guitar(app)
    app.at("2026-11-10T09:00").do("series_delete", id=series, from_id=weeks(app, series)[1]["id"])
    [card] = shelf(app)
    assert card["week"]["target_min"] == 240
    app.at("2026-11-15T23:00")
    assert len(shelf(app)) == 1
    app.at("2026-11-16T09:00")
    assert shelf(app) == []


def test_a_weekly_goal_made_elsewhere_leaves_the_shelf_once_its_last_week_is_over(app: App) -> None:
    goal = app.do("series_add", title="Practice Spanish", preset="Goal", amount="target", target_min=120, every="week",
                  start_date="2026-11-09")["id"]  # fmt: skip
    app.do("series_end", id=goal, last="2026-11-20")
    assert [c["title"] for c in shelf(app)] == ["Practice Spanish"]
    app.at("2026-11-18T09:00").do("materialize")  # its last week, from the 16th
    assert [c["week"]["target_min"] for c in shelf(app)] == [120]
    app.at("2026-11-23T09:00").do("materialize")
    assert shelf(app) == []


# Paused until a day, started again before it


def test_started_again_in_settings_its_pause_has_no_day_left(app: App) -> None:
    series = guitar(app, paused_until="2026-11-20")
    app.at("2026-11-10T09:00").do("series_resume", id=series)
    [card] = shelf(app)
    assert (card["active"], card["paused_until"]) == (True, None)
    app.at("2026-11-12T09:00").do("series_stop", id=series)
    app.at("2026-11-20T09:00").do("materialize")
    assert shelf(app)[0]["active"] is False  # stopped with no day to come back


def test_stopped_in_settings_while_paused_until_a_day_it_stays_stopped(app: App) -> None:
    series = guitar(app, paused_until="2026-11-20")
    app.at("2026-11-10T09:00").do("series_stop", id=series)
    app.at("2026-11-20T09:00").do("materialize")
    assert shelf(app)[0]["active"] is False


def test_a_pause_until_a_day_still_ends_on_it(app: App) -> None:
    guitar(app, paused_until="2026-11-20")
    app.at("2026-11-12T09:00").do("materialize")
    assert (shelf(app)[0]["active"], shelf(app)[0]["paused_until"]) == (False, "2026-11-20")
    app.at("2026-11-20T09:00").do("materialize")
    assert (shelf(app)[0]["active"], shelf(app)[0]["paused_until"]) == (True, None)
