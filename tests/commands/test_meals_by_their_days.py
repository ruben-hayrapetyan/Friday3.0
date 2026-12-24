"""What Friday learned of a meal goes to the routine of the days it learned it on, and what it says is what the calendar
shows (24 Dec, the audit). With a weekday breakfast and a weekend one, from Friday evening to Sunday the weekend's was
offered the weekdays' hours, and "stop planning breakfast", said of the weekday ones you skip, stopped the weekend's; a
lunch with no set time read "planned 4am to 4am" and a yes shut it into half an hour; and "Lunch is planned at 30 min
from today" left an hour on the calendar. A scratch Friday, Monday 19 October 2026, 9am in New York."""

from datetime import date, timedelta
from pathlib import Path

import pytest

from friday.commands.eating import decide
from friday.core.time import parse_utc, to_local
from friday.planner.service import replan
from tests.commands.helpers import TZ, App, new_app
from tests.commands.test_meal_routines import routine
from tests.commands.test_meals import on

WEEKDAYS, WEEKENDS = "mon,tue,wed,thu,fri", "sat,sun"
WEEK = [date(2026, 10, 19) + timedelta(days=n) for n in range(5)]  # this Monday to Friday
WEEKEND_DAYS = [date(2026, 10, d) for d in (3, 4, 10, 11, 17, 18)]


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path)
    on(app)
    return app


def two_breakfasts(app: App) -> None:
    """Weekdays 7 to 8:30am, weekends 10 to 11:30am."""
    routine(app, "Breakfast", "07:00", "08:30", every=WEEKDAYS)
    routine(app, "Breakfast", "10:00", "11:30", every=WEEKENDS)


def ate(app: App, days: list[date], start: str, minutes: int = 20) -> None:
    begun = int(start[:2]) * 60 + int(start[3:])
    end = f"{(begun + minutes) // 60:02d}:{(begun + minutes) % 60:02d}"
    for day in days:
        app.at(f"{day}T{end}").do("meal_log", kind="breakfast", start=f"{day}T{start}", end=f"{day}T{end}")


def windows(app: App, title: str = "Breakfast") -> dict[str, set[tuple[str, str]]]:
    """When the open ones may be, on weekdays and at weekends."""
    out: dict[str, set[tuple[str, str]]] = {"weekdays": set(), "weekends": set()}
    clock = lambda at: to_local(parse_utc(at), TZ).strftime("%H:%M")  # noqa: E731
    for r in app.table("items"):
        if r["title"] == title and r["status"] == "todo":
            group = "weekends" if date.fromisoformat(r["occurrence_date"]).weekday() > 4 else "weekdays"
            out[group].add((clock(r["release_utc"]), clock(r["due_utc"])))
    return out


def lengths(app: App) -> dict[str, set[int]]:
    out: dict[str, set[int]] = {"weekdays": set(), "weekends": set()}
    for r in app.table("items"):
        if r["title"] == "Breakfast" and r["status"] == "todo":
            group = "weekends" if date.fromisoformat(r["occurrence_date"]).weekday() > 4 else "weekdays"
            out[group].add(r["ideal_units"] * 15)
    return out


def let_friday_decide(app: App) -> list[str]:
    app.do("rule_add", text="Let Friday decide breakfast")
    return decide(app.conn, app.now_utc)


FRI_EVENING, SATURDAY = "2026-10-23T21:00", "2026-10-24T09:00"


# Its time


@pytest.mark.parametrize("when", [FRI_EVENING, SATURDAY])
def test_weekday_breakfasts_on_time_ask_nothing_of_the_weekends(app: App, when: str) -> None:
    two_breakfasts(app)
    ate(app, WEEK, "07:45")
    app.at(when)
    assert app.do("meals")["times"] == []  # the weekend's was offered 7:15 to 8:45am
    assert let_friday_decide(app) == []
    assert windows(app)["weekends"] == {("10:00", "11:30")}


@pytest.mark.parametrize("when", [FRI_EVENING, SATURDAY, "2026-10-26T06:00"])
def test_weekday_breakfasts_at_another_hour_move_the_weekdays_only(app: App, when: str) -> None:
    two_breakfasts(app)
    ate(app, WEEK, "09:30")
    app.at(when)
    [offer] = app.do("meals")["times"]
    assert (offer["start"], offer["end"], offer["usual_start"]) == ("07:00", "08:30", "09:30")
    assert offer["days"] == "weekdays"
    said = app.do("meal_use_time", kind="breakfast")["message"]
    assert "on weekdays" in said
    found = windows(app)
    assert found["weekends"] == {("10:00", "11:30")} and found["weekdays"] == {(offer["new_start"], offer["new_end"])}
    assert app.do("meals")["times"] == []


def test_each_is_asked_about_in_turn_and_friday_decides_both_in_one_night(app: App) -> None:
    two_breakfasts(app)
    ate(app, WEEKEND_DAYS, "13:00")
    ate(app, WEEK, "09:30")
    app.at(SATURDAY)
    assert [t["usual_start"] for t in app.do("meals")["times"]] == ["09:30"]
    said = let_friday_decide(app)
    assert len(said) == 2 and "on weekdays" in said[0] and "on weekends" in said[1]
    found = windows(app)
    assert found == {"weekdays": {("09:00", "10:30")}, "weekends": {("12:30", "14:00")}}


def test_one_breakfast_for_every_day_goes_by_the_weekdays_as_before(app: App) -> None:
    routine(app, "Breakfast", "07:00", "08:30")
    ate(app, WEEK, "09:30")
    app.at(SATURDAY)
    assert "weekdays" not in app.do("meal_use_time", kind="breakfast")["message"]
    assert windows(app)["weekends"] == windows(app)["weekdays"] == {("09:00", "10:30")}


# Its length


def test_the_length_you_take_on_weekdays_goes_to_the_weekdays(app: App) -> None:
    two_breakfasts(app)
    ate(app, WEEK, "07:15", minutes=60)
    app.at(SATURDAY)
    [change] = app.do("meals")["changes"]
    assert (change["planned_min"], change["new_min"], change["days"]) == (30, 60, "weekdays")
    assert "on weekdays" in app.do("meal_use_length", kind="breakfast")["message"]
    assert lengths(app) == {"weekdays": {60}, "weekends": {30}}
    assert app.do("meals")["changes"] == []


# Which it means (24 Dec, the user's answer: with a routine for weekdays and another for weekends, the Inbox's question
# didn't say which it was about)


def test_a_question_about_the_weekends_says_so(app: App) -> None:
    two_breakfasts(app)
    ate(app, WEEKEND_DAYS, "13:00", minutes=60)
    app.at("2026-10-19T09:00")
    offers = app.do("meals")
    assert [o["days"] for o in [*offers["times"], *offers["changes"]]] == ["weekends", "weekends"]


def test_one_you_skip_on_both_or_have_every_day_names_no_days(app: App) -> None:
    routine(app, "Breakfast", "07:00", "08:30")
    ate(app, WEEK, "09:30", minutes=60)
    app.at(SATURDAY)
    offers = app.do("meals")
    assert offers["times"] and offers["changes"]
    assert {o["days"] for o in [*offers["times"], *offers["changes"]]} == {None}


def test_both_skipped_are_one_question(app: App) -> None:
    two_breakfasts(app)
    for day in [*WEEKEND_DAYS, *WEEK]:
        app.at(f"{day}T11:30").do("meal_skip", kind="breakfast")
    app.at(SATURDAY)
    assert [(p["kind"], p["plan"], p["days"]) for p in app.do("meals")["plans"]] == [("breakfast", False, None)]
    assert app.do("meal_plan", kind="breakfast", plan=False)["message"] == "Breakfast is no longer planned"


# Planned no longer


@pytest.mark.parametrize("decides", [False, True])
def test_breakfasts_you_skip_on_weekdays_stop_on_weekdays(app: App, decides: bool) -> None:
    two_breakfasts(app)
    for day in WEEK:
        app.at(f"{day}T11:00").do("meal_skip", kind="breakfast")
    app.at(SATURDAY)
    assert [(p["kind"], p["plan"], p["days"]) for p in app.do("meals")["plans"]] == [("breakfast", False, "weekdays")]
    if decides:
        [said] = let_friday_decide(app)
    else:
        said = app.do("meal_plan", kind="breakfast", plan=False)["message"]
    assert said == "Breakfast is no longer planned on weekdays"
    found = windows(app)
    assert found["weekdays"] == set() and found["weekends"] == {("10:00", "11:30")}
    assert app.do("meals")["plans"] == []


def test_weekend_breakfasts_kept_ask_nothing_when_only_they_are_known(app: App) -> None:
    two_breakfasts(app)
    ate(app, WEEKEND_DAYS, "10:15")
    app.at("2026-10-19T09:00")
    offers = app.do("meals")
    assert offers["times"] == offers["plans"] == offers["changes"] == []  # the weekdays' were offered 10am


def test_stopping_it_with_neither_skipped_stops_both(app: App) -> None:
    two_breakfasts(app)
    assert app.do("meal_plan", kind="breakfast", plan=False)["message"] == "Breakfast is no longer planned"
    assert windows(app) == {"weekdays": set(), "weekends": set()}


# No set time


def lunches(app: App, start: str = "12:15", minutes: int = 30) -> None:
    begun = int(start[:2]) * 60 + int(start[3:])
    for back in range(1, 15):
        day = date(2026, 10, 19) - timedelta(days=back)
        end = f"{(begun + minutes) // 60:02d}:{(begun + minutes) % 60:02d}"
        app.do("meal_log", kind="lunch", start=f"{day}T{start}", end=f"{day}T{end}")


def test_a_lunch_at_any_time_is_offered_room_around_your_usual_one(app: App) -> None:
    app.do("add", text="Lunch every day 30m")
    lunches(app)
    [offer] = app.do("meals")["times"]
    assert offer["start"] == offer["end"]  # the whole day: the page says "any time"
    assert (offer["new_start"], offer["new_end"]) == ("11:30", "13:30")
    assert "11:30am to 1:30pm" in app.do("meal_use_time", kind="lunch")["message"]
    found = windows(app, "Lunch")
    assert found["weekdays"] | found["weekends"] == {("11:30", "13:30")}
    assert app.do("meals")["times"] == []


def test_a_window_that_ends_with_the_day_is_read_to_its_end(app: App) -> None:
    routine(app, "Lunch", "12:00", "28:00")  # noon to 4am, the day's end
    lunches(app, "13:00")
    [offer] = app.do("meals")["times"]
    assert (offer["start"], offer["end"]) == ("12:00", "04:00")  # its middle is 8pm


# The length it says is the one planned


def planned(app: App) -> set[int]:
    """The lengths of the lunches still ahead in the plan."""
    plan = max(p["id"] for p in app.table("plans"))
    mine = {i["id"] for i in app.table("items") if i["title"] == "Lunch"}
    return {
        parse_utc(b["end_utc"]) - parse_utc(b["start_utc"])
        for b in app.table("blocks")
        if b["plan_id"] == plan and b["item_id"] in mine and parse_utc(b["start_utc"]) > app.now_utc
    }


def lunch_up_to(app: App, ideal: int, most: int) -> None:
    app.do("series_add", title="Lunch", preset="Routine", every="day", release_offset_min=450, due_offset_min=630,
           min_min=30, ideal_min=ideal, max_min=most)  # fmt: skip


@pytest.mark.parametrize("planned_before", [True, False])
@pytest.mark.parametrize(("ideal", "most", "took", "length"), [(60, 60, 28, 30), (45, 45, 30, 30), (30, 90, 45, 45)])
def test_the_calendar_has_the_length_friday_said(
    app: App, planned_before: bool, ideal: int, most: int, took: int, length: int
) -> None:
    lunch_up_to(app, ideal, most)
    lunches(app, minutes=took)
    if planned_before:
        replan(app.conn, app.now_utc)
    assert f"planned at {length} min" in app.do("meal_use_length", kind="lunch")["message"]
    replan(app.conn, app.now_utc)
    assert planned(app) == {length}
    assert app.do("meals")["changes"] == []


def test_a_lunch_planned_longer_than_it_takes_is_offered_the_length_you_take(app: App) -> None:
    """Up to an hour, ideally half: the calendar has the hour, so that's what "Friday plans" says."""
    lunch_up_to(app, 30, 60)
    lunches(app, minutes=30)
    replan(app.conn, app.now_utc)
    [change] = app.do("meals")["changes"]
    assert planned(app) == {change["planned_min"]} == {60}
    app.do("meal_use_length", kind="lunch")
    replan(app.conn, app.now_utc)
    assert planned(app) == {30}


def test_a_lunch_of_one_set_length_is_the_length_it_says_too(app: App) -> None:
    app.do("add", text="Lunch every day 11:30am-2pm 30m")
    lunches(app, "12:15", minutes=45)
    [change] = app.do("meals")["changes"]
    assert (change["planned_min"], change["new_min"]) == (30, 45)
    app.do("meal_use_length", kind="lunch")
    replan(app.conn, app.now_utc)
    assert planned(app) == {45} and app.do("meals")["changes"] == []
