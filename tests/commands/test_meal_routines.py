"""A meal and its routine agree (23 Dec, the audit): eating lunch ticked off "Pack lunch" and left Lunch planned; a meal
forgotten until the next one began was four hours long; a learned time accepted after lunch planned a second one that
day; and a window shorter than you take was offered itself, again and again. Monday 2026-10-19, New York."""

from datetime import date, timedelta
from pathlib import Path

import pytest

from friday.commands.eating import decide, meals_today
from friday.commands.registry import Ctx
from friday.commands.writer import Writer
from friday.planner.service import replan
from friday.planner.store import load_settings
from tests.commands.helpers import App, new_app
from tests.commands.test_meals import at, on


@pytest.fixture
def app(tmp_path: Path) -> App:  # Monday 2026-10-19, 9am
    app = new_app(tmp_path)
    on(app)
    return app


def routine(app: App, title: str, opens: str, closes: str, minutes: int = 30, every: str = "day") -> None:
    offset = lambda t: int(t[:2]) * 60 + int(t[3:]) - 4 * 60  # noqa: E731 (from the day's start, 4am)
    app.do("series_add", title=title, preset="Routine", every=every, release_offset_min=offset(opens),
           due_offset_min=offset(closes), min_min=15, ideal_min=minutes, max_min=minutes)  # fmt: skip


def statuses(app: App, day: str = "2026-10-19") -> dict[str, str]:
    return {r["title"]: r["status"] for r in app.table("items") if r["occurrence_date"] == day}


def last_week(app: App, kind: str, start: str, minutes: int, days: int = 14) -> None:
    for back in range(1, days + 1):
        day = date(2026, 10, 19) - timedelta(days=back)
        begun = int(start[:2]) * 60 + int(start[3:])
        end = f"{(begun + minutes) // 60:02d}:{(begun + minutes) % 60:02d}"
        app.do("meal_log", kind=kind, start=f"{day}T{start}", end=f"{day}T{end}")


def on_the_phone(app: App) -> dict:
    ctx = Ctx(app.conn, Writer(app.conn, 1), app.now_utc, "you", 1, load_settings(app.conn))
    return meals_today(ctx).model_dump()


# Which routine is the meal's


@pytest.mark.parametrize("made_first", ["Pack lunch", "Lunch"])
def test_lunch_is_lunch_and_packing_it_is_not(app: App, made_first: str) -> None:
    windows = {"Pack lunch": ("07:00", "09:00"), "Lunch": ("11:30", "14:30")}
    for title in sorted(windows, key=lambda t: t != made_first):
        routine(app, title, *windows[title])
    at(app, "08:00")
    assert app.do("meals")["next"] == "breakfast"  # packing it isn't time to eat it
    at(app, "12:10")
    assert app.do("meals")["next"] == "lunch" and on_the_phone(app)["next"] == "lunch"
    app.do("meal_log", kind="lunch", start="2026-10-19T11:40", end="2026-10-19T12:10")
    assert statuses(app) == {"Pack lunch": "todo", "Lunch": "done"}


def test_starting_to_pack_lunch_times_it_and_logs_no_lunch(app: App) -> None:
    routine(app, "Pack lunch", "07:00", "09:00")
    routine(app, "Lunch", "11:30", "14:30")
    at(app, "08:00")
    pack = next(
        r["id"] for r in app.table("items") if r["title"] == "Pack lunch" and r["occurrence_date"] == "2026-10-19"
    )
    assert app.do("start", id=pack)["item_id"] == pack
    assert app.table("meals") == []


@pytest.mark.parametrize("title", ["Family dinner", "Dinner with Mira", "Cook dinner"])
def test_a_meal_by_a_longer_name_is_still_the_meal(app: App, title: str) -> None:
    """The only one that day may well be it, cooking and all."""
    routine(app, title, "17:00", "21:00")
    at(app, "18:00")
    assert app.do("meals")["next"] == "dinner"
    app.do("meal_log", kind="dinner", start="2026-10-19T17:15", end="2026-10-19T18:00")
    assert statuses(app) == {title: "done"}


def test_what_you_learn_goes_to_the_meal_not_to_packing_it(app: App) -> None:
    routine(app, "Make lunch", "10:00", "11:00", minutes=15)
    routine(app, "Lunch", "11:30", "14:30")
    last_week(app, "lunch", "12:00", 45)
    longer = {"kind": "lunch", "planned_min": 30, "usual_min": 45, "new_min": 45, "days": None}
    assert app.do("meals")["changes"] == [longer]
    app.do("meal_use_length", kind="lunch")
    ideal = {r["title"]: r["ideal_units"] for r in app.table("items") if r["occurrence_date"] == "2026-10-19"}
    assert ideal == {"Make lunch": 1, "Lunch": 3}


# A meal you forgot to end


def test_the_next_meal_ends_one_you_forgot_at_its_usual_length(app: App) -> None:
    last_week(app, "dinner", "18:30", 45)
    app.at("2026-10-19T18:30").do("meal_start", kind="dinner")
    said = app.at("2026-10-20T08:00").do("meal_start", kind="breakfast")["message"]
    dinner = next(m for m in app.table("meals") if m["kind"] == "dinner" and m["date"] == "2026-10-19")
    assert (dinner["start_utc"], dinner["end_utc"]) == ("2026-10-19T22:30Z", "2026-10-19T23:15Z")  # not 10:30pm
    assert said.startswith("Eating breakfast since 8am") and "dinner" in said and "your usual 45 min" in said
    (usual,) = [x for x in app.do("meals")["learned"] if x["kind"] == "dinner" and x["group"] == "weekdays"]
    assert usual["usual_min"] == 45


def test_a_meal_followed_straight_by_another_ends_as_it_starts(app: App) -> None:
    """A snack at 3:30pm, an early dinner at 5pm: nothing was forgotten, so it's as long as it was."""
    app.at("2026-10-19T15:30").do("meal_start", kind="snack")
    said = app.at("2026-10-19T17:00").do("meal_start", kind="dinner")["message"]
    snack = next(m for m in app.table("meals") if m["kind"] == "snack")
    assert snack["end_utc"] == "2026-10-19T21:00Z" and "usual" not in said


def test_a_running_meal_shows_on_the_phone_after_the_day_turns(app: App) -> None:
    """The phone offered breakfast, with no Done eating, while the Mac said you were eating dinner."""
    app.at("2026-10-19T18:30").do("meal_start", kind="dinner")
    for later in ("2026-10-20T08:00", "2026-10-21T08:00"):
        app.at(later)
        phone, mac = on_the_phone(app), app.do("meals")
        assert phone["eating"]["kind"] == "dinner" and phone["next"] is None and phone["again"] is None
        assert (phone["eating"], phone["next"]) == (mac["eating"], mac["next"])
        assert phone["days"] == []  # today's meals: none yet
    app.do("meal_end")
    assert on_the_phone(app)["eating"] is None and on_the_phone(app)["next"] == "breakfast"


# A learned time or plan taken up


def lunches_planned(app: App, day: str) -> list[str]:
    return [r["status"] for r in app.table("items") if r["title"] == "Lunch" and r["occurrence_date"] == day]


@pytest.mark.parametrize("today", ["eaten", "skipped", "ticked off"])
def test_a_new_time_taken_up_after_lunch_starts_tomorrow(app: App, today: str) -> None:
    routine(app, "Lunch", "11:30", "14:30")
    last_week(app, "lunch", "13:45", 30)
    app.at("2026-10-19T14:15")
    if today == "eaten":
        app.do("meal_log", kind="lunch", start="2026-10-19T13:40", end="2026-10-19T14:10")
    elif today == "skipped":
        app.do("meal_skip", kind="lunch")
    else:
        lunch = next(
            r["id"] for r in app.table("items") if r["title"] == "Lunch" and r["occurrence_date"] == "2026-10-19"
        )
        app.do("done", id=lunch)
    was = lunches_planned(app, "2026-10-19")
    assert "from tomorrow" in app.do("meal_use_time", kind="lunch")["message"]
    assert lunches_planned(app, "2026-10-19") == was == (["skipped"] if today == "skipped" else ["done"])
    tomorrow = next(r for r in app.table("items") if r["title"] == "Lunch" and r["occurrence_date"] == "2026-10-20")
    assert tomorrow["release_utc"] == "2026-10-20T16:30Z"  # 12:30pm
    assert app.do("meals")["times"] == []
    replan(app.conn, app.now_utc)
    assert [b for b in app.do("plan", start="2026-10-19T14:15", end="2026-10-20T04:00")["blocks"]
            if b["title"] == "Lunch"] == []  # fmt: skip


def test_a_breakfast_planned_just_after_you_had_it_starts_tomorrow(app: App) -> None:
    last_week(app, "breakfast", "08:45", 25)
    app.at("2026-10-19T09:20").do("meal_log", kind="breakfast", start="2026-10-19T08:45", end="2026-10-19T09:10")
    app.do("meal_plan", kind="breakfast", plan=True)
    days = sorted(r["occurrence_date"] for r in app.table("items") if r["title"] == "Breakfast")
    assert days[0] == "2026-10-20"


def test_a_breakfast_planned_before_you_have_it_starts_today(app: App) -> None:
    last_week(app, "breakfast", "09:45", 25)
    app.do("meal_plan", kind="breakfast", plan=True)
    assert statuses(app)["Breakfast"] == "todo"


# A window shorter than you take


def test_a_window_too_short_for_the_meal_is_widened_once(app: App) -> None:
    routine(app, "Lunch", "12:00", "12:30")
    last_week(app, "lunch", "12:00", 45)
    (offer,) = app.do("meals")["times"]
    assert (offer["start"], offer["end"], offer["new_start"], offer["new_end"]) == ("12:00", "12:30", "12:00", "12:45")
    assert "12pm to 12:45pm" in app.do("meal_use_time", kind="lunch")["message"]
    assert app.do("meals")["times"] == []


def test_a_longer_lunch_has_a_window_it_fits_in(app: App) -> None:
    routine(app, "Lunch", "12:00", "12:30")
    last_week(app, "lunch", "12:00", 45)
    app.do("meal_use_length", kind="lunch")
    for day in ("2026-10-19", "2026-10-22"):
        lunch = next(r for r in app.table("items") if r["title"] == "Lunch" and r["occurrence_date"] == day)
        assert (lunch["ideal_units"], lunch["release_utc"], lunch["due_utc"]) == (3, f"{day}T16:00Z", f"{day}T16:45Z")
    assert app.do("meals")["times"] == [] and app.do("meals")["changes"] == []


def test_friday_deciding_lunch_changes_it_once_not_each_day(app: App) -> None:
    routine(app, "Lunch", "12:00", "12:30")
    last_week(app, "lunch", "12:00", 45)
    app.do("rule_add", text="Let Friday decide lunch")
    assert decide(app.conn, app.now_utc)
    made = len(app.table("series"))
    app.at("2026-10-20T04:30")
    assert decide(app.conn, app.now_utc) == [] and len(app.table("series")) == made
