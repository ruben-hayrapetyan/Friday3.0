"""Pausing an ongoing project (23 Dec, the audit). Paused on its week's first day, the hours timed that day were deleted
with the week; paused on any other day, the week under way was still planned, though the card says "no time is planned
for it"; and one paused, then deleted in Settings, made the night's job fail every night from the day it was to come
back. A pause takes the week under way out of the plan and keeps what you did in it; back before the week is over, it
goes on where it was. Monday 9 November 2026, 9am."""

import json
from pathlib import Path
from typing import Any

import pytest

from friday.core.time import format_utc, parse_utc
from friday.planner.ongoing import ONGOING, carried_minutes
from friday.planner.service import replan
from friday.planner.store import kv_get
from tests.commands.helpers import App, new_app

MONDAY = "2026-11-09T09:00"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, now=MONDAY, horizon_days=14)


def guitar(app: App, hours: float = 6) -> int:
    return app.do("ongoing_add", title="Guitar", hours_per_week=hours)["id"]


def card(app: App) -> dict[str, Any]:
    [shown] = app.do("ongoing_projects")
    return shown


def timed_hours(app: App, series: int, start: str, end: str) -> None:
    """The week under way timed from `start` to `end`, with Start and Stop."""
    app.at(start).do("start", id=card(app)["week"]["item_id"])
    app.at(end).do("stop")


def minutes_kept(app: App) -> int:
    return sum(p["minutes"] for p in app.table("progress"))


def planned_ahead(app: App, series: int) -> list[tuple[str, str]]:
    """The project's time still to come, in a fresh plan."""
    replan(app.conn, app.now_utc)
    plan = max(p["id"] for p in app.table("plans"))
    mine = {r["id"] for r in app.table("items") if r["series_id"] == series}
    return [
        (b["start_utc"], b["end_utc"])
        for b in app.table("blocks")
        if b["plan_id"] == plan and b["item_id"] in mine and parse_utc(b["end_utc"]) > app.now_utc
    ]


HOW = [
    pytest.param(("ongoing_set", {"paused_until": "resume"}), ("ongoing_set", {"paused_until": ""}), id="its card"),
    pytest.param(("ongoing_set", {"paused_until": "2026-12-01"}), ("ongoing_set", {"paused_until": ""}), id="a date"),
    pytest.param(("series_stop", {}), ("series_resume", {}), id="Settings, Repeating"),
]
Step = tuple[str, dict[str, Any]]


@pytest.mark.parametrize(("pause", "resume"), HOW)
def test_paused_on_its_weeks_first_day_the_hours_timed_stay(app: App, pause: Step, resume: Step) -> None:
    series = guitar(app)
    timed_hours(app, series, "2026-11-09T10:00", "2026-11-09T12:00")
    app.do(pause[0], id=series, **pause[1])
    assert minutes_kept(app) == 120
    assert card(app)["touched"] == ["2026-11-09"] and card(app)["week"] is None
    assert planned_ahead(app, series) == []
    app.at("2026-11-10T09:00").do(resume[0], id=series, **resume[1])
    assert (card(app)["week"]["done_min"], card(app)["week"]["target_min"]) == (120, 360)
    assert planned_ahead(app, series) != []


@pytest.mark.parametrize(("pause", "resume"), HOW)
@pytest.mark.parametrize("worked", [True, False])
def test_paused_later_in_the_week_nothing_more_is_planned(app: App, pause: Step, resume: Step, worked: bool) -> None:
    series = guitar(app)
    if worked:
        timed_hours(app, series, "2026-11-10T10:00", "2026-11-10T11:30")
    app.at("2026-11-11T09:00")
    assert planned_ahead(app, series) != []
    app.do(pause[0], id=series, **pause[1])
    assert planned_ahead(app, series) == []
    assert minutes_kept(app) == (90 if worked else 0)
    app.at("2026-11-12T09:00").do(resume[0], id=series, **resume[1])
    week = card(app)["week"]
    assert week["start"].startswith("2026-11-09") and week["done_min"] == (90 if worked else 0)
    assert planned_ahead(app, series) != []
    dates = [r["occurrence_date"] for r in app.table("items") if r["series_id"] == series]
    assert len(dates) == len(set(dates))  # the week once, not a second beside it


def test_paused_until_a_day_in_the_same_week_it_goes_on_that_morning(app: App) -> None:
    series = guitar(app)
    timed_hours(app, series, "2026-11-09T10:00", "2026-11-09T12:00")
    app.at("2026-11-10T09:00").do("ongoing_set", id=series, paused_until="2026-11-13")
    app.at("2026-11-13T04:00").do("materialize")  # the night's job
    assert card(app)["active"] and card(app)["week"]["done_min"] == 120


def test_a_week_paused_to_its_end_is_in_the_weeks_before_and_isnt_short(app: App) -> None:
    series = guitar(app)
    timed_hours(app, series, "2026-11-10T10:00", "2026-11-10T11:30")
    app.at("2026-11-11T09:00").do("ongoing_set", id=series, paused_until="2026-11-17")
    app.at("2026-11-17T04:00").do("materialize")
    app.at("2026-11-17T09:00")
    assert carried_minutes(app.conn, app.now_utc) == {}  # you paused it: it owes the next week nothing
    assert [w["done_min"] for w in card(app)["past"]] == [90]
    assert card(app)["week"]["start"].startswith("2026-11-16") and card(app)["week"]["carried_min"] == 0


def test_pausing_what_youre_timing_stops_the_timer_and_keeps_its_time(app: App) -> None:
    series = guitar(app)
    app.at("2026-11-11T10:00").do("start", id=card(app)["week"]["item_id"])
    app.at("2026-11-11T10:40").do("ongoing_set", id=series, paused_until="resume")
    assert app.table("timer") == [] and minutes_kept(app) == 40
    assert planned_ahead(app, series) == []


def test_time_planned_and_not_answered_yet_still_counts_that_night(app: App) -> None:
    """Untimed work counts as done unless you say otherwise: pausing the project at noon mustn't take the morning."""
    series = guitar(app)
    app.do("add", title="class", when="fixed", start="2026-11-09T10:30", end="2026-11-09T23:00")
    app.do("pin", id=card(app)["week"]["item_id"], start="2026-11-09T09:00", end="2026-11-09T10:30", kind="locked")
    replan(app.conn, app.now_utc)
    app.at("2026-11-09T12:00").do("ongoing_set", id=series, paused_until="resume")
    replan(app.conn, app.now_utc)
    app.at("2026-11-10T04:00").do("close_day")
    assert minutes_kept(app) == 90


def test_a_setting_changed_while_paused_reaches_the_week_it_comes_back_to(app: App) -> None:
    series = guitar(app)
    timed_hours(app, series, "2026-11-09T10:00", "2026-11-09T12:00")
    app.do("ongoing_set", id=series, paused_until="2026-11-12")
    app.do("ongoing_set", id=series, hours_per_week=4, title="Bass")
    app.at("2026-11-12T04:00").do("materialize")
    [week] = [r for r in app.table("items") if r["series_id"] == series and r["occurrence_date"] == "2026-11-09"]
    assert (week["title"], week["target_units"], week["status"]) == ("Bass", 16, "todo")


def test_undo_of_a_pause_puts_the_week_back_as_it_was(app: App) -> None:
    series = guitar(app)
    timed_hours(app, series, "2026-11-09T10:00", "2026-11-09T12:00")
    before = card(app)
    paused = app.full("ongoing_set", payload={"id": series, "paused_until": "resume"}, provisional=False)
    app.do("undo", command_id=paused.command_id)
    assert card(app) == before and minutes_kept(app) == 120


@pytest.mark.parametrize("command", ["ongoing_delete", "series_delete"])
@pytest.mark.parametrize("day", ["2026-11-09", "2026-11-11"])
def test_deleted_from_either_page_the_hours_stay(app: App, command: str, day: str) -> None:
    series = guitar(app)
    timed_hours(app, series, "2026-11-09T09:30", "2026-11-09T10:30")
    app.at(f"{day}T18:00").do(command, id=series)
    assert minutes_kept(app) == 60 and card_gone(app)
    assert not any(r["status"] == "todo" for r in app.table("items"))


def card_gone(app: App) -> bool:
    return app.do("ongoing_projects") == []


def test_paused_then_deleted_in_settings_nothing_is_left_of_the_pause(app: App) -> None:
    series, laundry = guitar(app), app.do("add", text="laundry every week ~1h")["series_id"]
    app.do("ongoing_set", id=series, paused_until="2026-11-20")
    app.do("series_delete", id=series)
    assert str(series) not in (kv_get(app.conn, ONGOING, {}) or {})
    app.at("2026-11-20T04:00").do("materialize")
    assert any(r["series_id"] == laundry and r["occurrence_date"] > "2026-11-30" for r in app.table("items"))


@pytest.mark.parametrize("until", ["2026-11-20", None])
def test_a_pause_left_by_one_deleted_before_goes_by_itself(app: App, until: str | None) -> None:
    """A database already stuck: its pause runs out for a repeat that's gone. One left with no date goes too: a repeat
    made later can get the same number, and would come up as an ongoing project."""
    kept = guitar(app)
    left = kv_get(app.conn, ONGOING, {}) | {"77": {"rhythm_days": None, "priority": 3, "paused_until": until}}
    app.conn.execute("UPDATE kv SET value = ? WHERE key = ?", [json.dumps(left), ONGOING])
    app.at("2026-11-21T04:00").do("materialize")
    assert list(kv_get(app.conn, ONGOING, {})) == [str(kept)]
    app.at("2026-11-22T04:00").do("materialize")
    assert card(app)["title"] == "Guitar"


def test_any_repeat_stopped_with_time_in_todays_keeps_it(app: App) -> None:
    """The same loss on an ordinary repeat: "Gym" timed this morning, then stopped in Settings."""
    made = app.do("add", text="gym every day ~1h")["series_id"]
    [today] = [r["id"] for r in app.table("items") if r["occurrence_date"] == "2026-11-09"]
    app.at("2026-11-09T10:00").do("start", id=today)
    app.at("2026-11-09T10:30").do("stop")
    app.do("series_stop", id=made)
    assert minutes_kept(app) == 30
    assert [r for r in app.table("items") if r["status"] == "todo"] == []
    app.do("series_resume", id=made)
    mine = [r for r in app.table("items") if r["occurrence_date"] == "2026-11-09"]
    assert [(r["id"], r["status"]) for r in mine] == [(today, "todo")]
    assert app.do("item", id=today)["item"]["done_min"] == 30


def test_a_rhythm_taken_off_leaves_the_sittings_it_was_made_with(app: App) -> None:
    """23 Dec, the audit: ten hours on one day a week, then "Any day" again, and each sitting still had to be five
    hours long, so the project went nowhere in an ordinary week."""
    series = guitar(app, hours=10)

    def least() -> set[int]:
        weeks = {r["min_chunk_units"] for r in app.table("items") if r["series_id"] == series}
        [row] = [s for s in app.table("series") if s["id"] == series]
        return weeks | {json.loads(row["template"])["min_chunk_units"]}

    made = least()
    app.do("ongoing_set", id=series, rhythm_days=1)
    assert least() == {20}
    app.do("ongoing_set", id=series, rhythm_days=0)
    assert least() == made == {2}


def test_a_project_left_with_the_long_sittings_is_put_right_by_its_next_change(app: App) -> None:
    series = guitar(app, hours=10)
    app.conn.execute("UPDATE items SET min_chunk_units = 20 WHERE series_id = ?", [series])
    app.do("ongoing_set", id=series, priority=4)
    assert {r["min_chunk_units"] for r in app.table("items") if r["series_id"] == series} == {2}


def test_the_pause_of_a_week_that_isnt_over_is_read_by_its_end(app: App) -> None:
    """Back after the week ended, the old one stays as it was left and the new one starts at nothing."""
    series = guitar(app)
    timed_hours(app, series, "2026-11-09T10:00", "2026-11-09T12:00")
    app.do("ongoing_set", id=series, paused_until="resume")
    app.at("2026-11-18T09:00").do("ongoing_set", id=series, paused_until="")
    assert card(app)["week"]["done_min"] == 0 and card(app)["week"]["start"].startswith("2026-11-16")
    [old] = [r for r in app.table("items") if r["occurrence_date"] == "2026-11-09"]
    assert old["status"] == "dropped" and old["due_utc"] < format_utc(app.now_utc)
