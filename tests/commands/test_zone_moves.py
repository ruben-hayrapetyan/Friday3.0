"""What happened is read in the zone it happened in, after Friday moves (19 Dec, the user: "while the main calendar
might be right the insights popups seem to be wrong. check all of them"; their Friday followed their Mac from New York
to Vienna and read two months of meals, sleep and work in Vienna's time). Two weeks lived in New York (lunch 12:30,
dinner 7pm, work 9 to 11, bed 11:30pm, up 7:30am), then Friday moves to Los Angeles, three hours behind: every habit is
still its own clock time, and what's shown from New York says so. The calendar draws moments where you are now
(test_timezone_change.py)."""

from datetime import date, timedelta
from pathlib import Path

import pytest

from friday.core.items import FieldError
from friday.planner.snapshot import sleep_facts
from friday.planner.store import load_settings
from tests.commands.helpers import WEEKDAY_SLEEP, WEEKEND_SLEEP, App, new_app

NY, LA = "America/New_York", "America/Los_Angeles"
FIRST = date(2026, 10, 5)  # a Monday


def lived_in_new_york(app: App) -> None:
    app.do("settings_set", key="meal_tracking", value={"on": True})
    app.do("settings_set", key="sleep_tracking", value={"on": True})
    essay = app.do("add", text="essay due nov 30 ~30h")["item"]["id"]
    for d in range(14):
        day, morning = FIRST + timedelta(days=d), FIRST + timedelta(days=d + 1)
        app.at(f"{day}T23:30")
        app.do("meal_log", kind="lunch", start=f"{day}T12:30", end=f"{day}T13:00")
        app.do("meal_log", kind="dinner", start=f"{day}T19:00", end=f"{day}T19:40")
        app.do("log", id=essay, start=f"{day}T09:00", end=f"{day}T11:00")
        app.do("sleep_mark", kind="bed")
        app.at(f"{morning}T07:30")
        app.do("sleep_mark", kind="up")


@pytest.fixture
def moved(tmp_path: Path) -> App:
    app = new_app(tmp_path, now="2026-10-04T09:00")
    lived_in_new_york(app)
    app.at("2026-10-19T09:00")  # New York's 9am: 6am in Los Angeles
    app.do("settings_set", key="time", value={"timezone": LA, "horizon_days": 7})
    return app


def test_meals_usual_times_stay_the_clocks_they_were_eaten_at(moved: App) -> None:
    learned = {(x["kind"], x["group"]): x["usual_start"] for x in moved.do("meals", weeks=2)["learned"]}
    assert learned[("lunch", "weekdays")] == "12:30" and learned[("dinner", "weekdays")] == "19:00"


def test_a_meal_from_new_york_shows_at_its_time_there_and_says_where(moved: App) -> None:
    days = {d["date"]: d["meals"] for d in moved.do("meals", weeks=2)["days"]}
    lunch = next(m for m in days["2026-10-16"] if m["kind"] == "lunch")
    said = (lunch["start"], lunch["end"], lunch["minutes"], lunch["zone"])
    assert said == ("2026-10-16T12:30", "2026-10-16T13:00", 30, NY)


def test_a_meal_eaten_since_the_move_is_in_the_zone_you_are_in(moved: App) -> None:
    moved.at("2026-10-19T13:00")  # 1pm in New York, 10am in Los Angeles: a snack
    moved.do("meal_log", kind="snack", start="2026-10-19T09:40", end="2026-10-19T09:50")  # Los Angeles' clock
    days = {d["date"]: d["meals"] for d in moved.do("meals", weeks=2)["days"]}
    snack = next(m for m in days["2026-10-19"] if m["kind"] == "snack")
    assert (snack["start"], snack["zone"]) == ("2026-10-19T09:40", None)


def test_a_night_in_new_york_keeps_its_times_there_its_evening_and_its_plan(moved: App) -> None:
    nights = {n["date"]: n for n in moved.do("sleep", weeks=2)["nights"]}
    night = nights["2026-10-16"]  # a Friday: a weekday night
    said = (night["bed"], night["up"], night["slept_min"], night["zone"])
    assert said == ("2026-10-16T23:30", "2026-10-17T07:30", 480, NY)
    # the sleep setting's plan, on New York's clock too: Friday's bedtime, Saturday morning's wake
    planned = (night["planned_bed"][11:], night["planned_up"][11:])
    assert planned == (WEEKDAY_SLEEP["bedtime"], WEEKEND_SLEEP["wake"])


def test_a_nap_in_new_york_shows_at_its_time_there(tmp_path: Path) -> None:
    app = new_app(tmp_path, now="2026-10-16T18:00")
    app.do("settings_set", key="sleep_tracking", value={"on": True})
    app.do("nap_log", start="2026-10-16T14:00", end="2026-10-16T14:20")
    app.at("2026-10-19T09:00")
    app.do("settings_set", key="time", value={"timezone": LA, "horizon_days": 7})
    (nap,) = app.do("sleep", weeks=2)["naps"]
    assert (nap["start"], nap["end"], nap["minutes"], nap["zone"]) == ("2026-10-16T14:00", "2026-10-16T14:20", 20, NY)


def test_when_you_work_best_stays_the_hours_you_worked(moved: App) -> None:
    insights = moved.do("insights", weeks=4)
    assert insights["best_hours"] == "You get the most done on Mondays, 9am to 11am."
    assert insights["heat_hours"][0] == 8  # nothing before 8am: the hours you worked were 9 to 11


def test_a_meal_from_new_york_edited_since_is_edited_on_its_own_clock(moved: App) -> None:
    days = {d["date"]: d["meals"] for d in moved.do("meals", weeks=2)["days"]}
    lunch = next(m for m in days["2026-10-16"] if m["kind"] == "lunch")
    moved.do("meal_edit", id=lunch["id"], end="2026-10-16T13:15")  # as the popup shows it: New York's 1:15pm
    days = {d["date"]: d["meals"] for d in moved.do("meals", weeks=2)["days"]}
    edited = next(m for m in days["2026-10-16"] if m["id"] == lunch["id"])
    said = (edited["start"], edited["end"], edited["minutes"], edited["zone"])
    assert said == ("2026-10-16T12:30", "2026-10-16T13:15", 45, NY)


def test_a_nap_and_a_bedtime_from_new_york_edited_since_are_edited_on_their_own_clock(tmp_path: Path) -> None:
    app = new_app(tmp_path, now="2026-10-16T18:00")
    app.do("settings_set", key="sleep_tracking", value={"on": True})
    app.do("nap_log", start="2026-10-16T14:00", end="2026-10-16T14:20")
    app.at("2026-10-16T23:30")
    app.do("sleep_mark", kind="bed")
    app.at("2026-10-17T07:30")
    app.do("sleep_mark", kind="up")
    app.at("2026-10-19T09:00")
    app.do("settings_set", key="time", value={"timezone": LA, "horizon_days": 7})
    (nap,) = app.do("sleep", weeks=2)["naps"]
    app.do("nap_edit", id=nap["id"], end="2026-10-16T14:30")
    (nap,) = app.do("sleep", weeks=2)["naps"]
    assert (nap["start"], nap["end"], nap["minutes"], nap["zone"]) == ("2026-10-16T14:00", "2026-10-16T14:30", 30, NY)
    night = next(n for n in app.do("sleep", weeks=2)["nights"] if n["date"] == "2026-10-16")
    app.do("sleep_mark_edit", id=night["bed_id"], at="2026-10-16T23:45")
    night = next(n for n in app.do("sleep", weeks=2)["nights"] if n["date"] == "2026-10-16")
    assert (night["bed"], night["slept_min"], night["zone"]) == ("2026-10-16T23:45", 465, NY)


def test_a_time_missing_from_a_night_elsewhere_is_filled_in_on_that_nights_clock(tmp_path: Path) -> None:
    """24 Dec (the audit): the 8am you got up at in New York, filled in from Los Angeles, was saved as 8am there, so the
    night was three hours longer; and it's shown, moved and removed on that clock too."""
    app = new_app(tmp_path, now="2026-10-16T18:00")
    app.do("settings_set", key="sleep_tracking", value={"on": True})
    app.at("2026-10-16T23:00")
    app.do("sleep_mark", kind="bed")
    app.at("2026-10-19T09:00")
    app.do("settings_set", key="time", value={"timezone": LA, "horizon_days": 7})
    said = app.do("sleep_mark", kind="up", at="2026-10-17T08:00", zone=NY)
    assert "8am" in said["message"]
    night = lambda: next(n for n in app.do("sleep", weeks=2)["nights"] if n["date"] == "2026-10-16")  # noqa: E731
    assert (night()["bed"], night()["up"], night()["slept_min"]) == ("2026-10-16T23:00", "2026-10-17T08:00", 540)
    assert night()["zone"] == NY
    app.do("sleep_mark_edit", id=night()["up_id"], at="2026-10-17T08:30")
    assert (night()["up"], night()["slept_min"]) == ("2026-10-17T08:30", 570)
    assert "8:30am" in app.do("sleep_mark_remove", id=night()["up_id"])["message"]


def test_a_zone_that_isnt_one_is_refused(tmp_path: Path) -> None:
    app = new_app(tmp_path, now="2026-10-17T09:00")
    app.do("settings_set", key="sleep_tracking", value={"on": True})
    with pytest.raises(FieldError):
        app.do("sleep_mark", kind="up", at="2026-10-17T08:00", zone="New York")
    assert app.table("sleep_marks") == []


TOKYO = "Asia/Tokyo"


def nights_with_routines(app: App) -> None:
    """Two weeks of nights in New York: done with work 10:30pm, bed 11:30pm, up 7:30am, ready 8:15am."""
    app.do("settings_set", key="sleep_tracking", value={"on": True, "min_nights": 4})
    for d in range(14):
        day, morning = FIRST + timedelta(days=d), FIRST + timedelta(days=d + 1)
        app.at(f"{morning}T09:00")
        for kind, at in (("done", f"{day}T22:30"), ("bed", f"{day}T23:30"), ("up", f"{morning}T07:30"),
                         ("ready", f"{morning}T08:15")):  # fmt: skip
            app.do("sleep_mark", kind=kind, at=at)


def planners_sleep(app: App) -> tuple[dict, dict]:
    facts = sleep_facts(app.conn, app.now_utc, load_settings(app.conn, 1), 1)
    assert facts is not None
    return facts.routine_min, facts.wind_down_min


def test_the_planners_learned_routine_and_wind_down_stay_after_a_move_far_east(tmp_path: Path) -> None:
    app = new_app(tmp_path, now="2026-10-04T09:00")
    nights_with_routines(app)
    app.at("2026-10-19T09:00")
    before = planners_sleep(app)
    assert before[0] and before[1]  # learned: 45 and 60 minutes by weekday
    page = {k: app.do("sleep", weeks=4)[k] for k in ("routine_min", "wind_down_min")}
    app.do("settings_set", key="time", value={"timezone": TOKYO, "horizon_days": 7})  # bed 11:30pm is 1:30pm there
    assert planners_sleep(app) == before
    assert {k: app.do("sleep", weeks=4)[k] for k in ("routine_min", "wind_down_min")} == page  # the Sleep page's too


def test_a_meal_logged_since_the_move_for_a_time_before_it_keeps_the_clock_it_was_typed_on(moved: App) -> None:
    """19 Dec, the eating pipeline: a meal logged after Friday moved, for a time before the move, was read on the old
    zone's clock, five hours from what was typed. A record is read on the clock it was written on: one logged after
    the move, on the new one (it was typed there); one tapped or logged before, on the old one."""
    moved.at("2026-10-19T09:10")  # New York's 9:10am: 6:10am in Los Angeles, minutes after the move
    moved.do("meal_log", kind="snack", start="2026-10-19T05:30", end="2026-10-19T05:40")  # before the move's moment
    days = {d["date"]: d["meals"] for d in moved.do("meals", weeks=2)["days"]}
    snack = next(m for m in days["2026-10-19"] if m["kind"] == "snack")
    assert (snack["start"], snack["end"], snack["zone"]) == ("2026-10-19T05:30", "2026-10-19T05:40", None)


def test_a_nap_and_a_sleep_tap_logged_since_the_move_keep_the_clock_they_were_typed_on(moved: App) -> None:
    moved.at("2026-10-19T09:10")
    moved.do("nap_log", start="2026-10-19T04:00", end="2026-10-19T04:30")  # Los Angeles' clock, before the move
    nap = next(n for n in moved.do("sleep", weeks=2)["naps"] if n["start"].startswith("2026-10-19"))
    assert (nap["start"], nap["zone"]) == ("2026-10-19T04:00", None)
