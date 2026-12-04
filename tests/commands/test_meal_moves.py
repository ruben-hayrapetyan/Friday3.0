"""A meal whose time is taken moves to the free time nearest it, at its usual length, rather than being skipped (3 Dec,
a tester: lunch and dinner skipped "for events that can be worked through + have a 'locked in' task"; the user's
choice: "Move the meal").

Two causes, one idea (meals look for room around what's fixed in time, and are moved there): an event you work
through left its time looking free though a task was held (locked) in it, so the meal wasn't let out of its window;
and when it was let out (an event you go to over the whole window), being out of its window was priced far above going
without (2000 an hour against 20 a quarter hour short), so it was skipped all the same. Now the meal's window moves to
the nearest free time within two hours, where it costs nothing.

Black box: what the plan has for lunch and dinner around a class on Monday 19 Oct 2026. Glass box: planner/build.py
nearest_room and meal_room."""

from pathlib import Path

import pytest

from friday.core.time import GridSpec, format_local, make_grid, parse_local, parse_utc, to_local, to_utc
from friday.planner.build import MEAL_REACH_MIN, nearest_room
from friday.planner.service import replan
from tests.commands.helpers import TZ, App, new_app

DAY = "2026-10-19"


@pytest.fixture
def app(tmp_path: Path) -> App:  # Monday 9am
    app = new_app(tmp_path)
    # lunch 11:30am-2:30pm and dinner 5:30-8:30pm, 30 minutes, at least 15 (the day starts at 4am)
    for title, opens, closes in [("Lunch", 450, 630), ("Dinner", 810, 990)]:
        app.do("series_add", title=title, preset="Routine", every="day", release_offset_min=opens,
               due_offset_min=closes, min_min=15, ideal_min=30, max_min=30)  # fmt: skip
    return app


def event(app: App, start: str, end: str, title: str = "Seminar") -> int:
    return app.do("add", title=title, when="fixed", start=f"{DAY}T{start}", end=f"{DAY}T{end}")["item"]["id"]


def task(app: App, minutes: int = 180) -> int:
    return app.do("add", title="Essay", duration_min=minutes, due="2026-10-21T17:00", firmness="hard")["item"]["id"]


def meal(app: App, title: str) -> list[tuple[str, str]]:
    """The meal's planned times on Monday, after a replan, as local hh:mm."""
    replan(app.conn, app.now_utc)
    plan = app.table("plans")[-1]["id"]
    ids = {r["id"] for r in app.table("items") if r["title"] == title and r["occurrence_date"] == DAY}
    hm = lambda u: format_local(to_local(parse_utc(u), TZ))[11:]  # noqa: E731
    out = sorted(
        (hm(b["start_utc"]), hm(b["end_utc"]))
        for b in app.table("blocks")
        if b["plan_id"] == plan and b["item_id"] in ids
    )
    joined: list[tuple[str, str]] = []
    for a, z in out:
        if joined and joined[-1][1] == a:
            joined[-1] = (joined[-1][0], z)
        else:
            joined.append((a, z))
    return joined


# --- black box ------------------------------------------------------------------------------------------------------


def test_the_testers_case_lunch_moves_beside_a_class_worked_through_holding_a_task(app: App) -> None:
    seminar = event(app, "11:30", "14:30")
    app.do("event_choice", id=seminar, choice="through")
    app.do("event_hold", id=seminar, task_id=task(app))
    assert meal(app, "Lunch") == [("11:00", "11:30")]  # was none


def test_dinner_moves_the_same_way(app: App) -> None:
    seminar = event(app, "17:30", "20:30", "Evening lab")
    app.do("event_choice", id=seminar, choice="through")
    app.do("event_hold", id=seminar, task_id=task(app))
    assert meal(app, "Dinner") == [("17:00", "17:30")]


def test_a_task_you_locked_there_yourself_moves_the_meal_too(app: App) -> None:
    essay = task(app, 180)
    app.do("pin", id=essay, start=f"{DAY}T11:30", end=f"{DAY}T14:30", kind="locked")
    assert meal(app, "Lunch") == [("11:00", "11:30")]


def test_an_event_you_go_to_over_the_whole_window_moves_the_meal_too(app: App) -> None:
    """The case next to it: let out of its window, it was priced out of it and skipped all the same."""
    event(app, "11:30", "14:30")
    assert meal(app, "Lunch") == [("11:00", "11:30")]


def test_a_meal_goes_after_when_after_is_nearer(app: App) -> None:
    event(app, "10:30", "14:30")  # free before 10:30, an hour from the window; after 2:30pm, right at its end
    assert meal(app, "Lunch") == [("14:30", "15:00")]


def test_room_for_its_minimum_in_the_window_keeps_it_there(app: App) -> None:
    """As before: a quarter hour left in the window is room enough (the minimum), so it isn't moved."""
    event(app, "10:30", "14:15")
    assert meal(app, "Lunch") == [("14:15", "14:30")]


def test_worked_through_with_nothing_held_the_meal_stays_in_its_window(app: App) -> None:
    seminar = event(app, "11:30", "14:30")
    app.do("event_choice", id=seminar, choice="through")
    [(start, end)] = meal(app, "Lunch")
    assert start >= "11:30" and end <= "14:30"


def test_room_left_in_the_window_keeps_the_meal_in_it(app: App) -> None:
    seminar = event(app, "11:30", "13:30")
    app.do("event_choice", id=seminar, choice="through")
    app.do("event_hold", id=seminar, task_id=task(app, 120))
    [(start, end)] = meal(app, "Lunch")
    assert start >= "13:30" and end <= "14:30"


def test_your_own_lunch_pinned_in_its_window_stays_there(app: App) -> None:
    """The meal's own lock isn't something in its way."""
    replan(app.conn, app.now_utc)
    (lunch,) = [r for r in app.table("items") if r["title"] == "Lunch" and r["occurrence_date"] == DAY]
    app.do("pin", id=lunch["id"], start=f"{DAY}T12:00", end=f"{DAY}T12:30", kind="locked")
    assert meal(app, "Lunch") == [("12:00", "12:30")]


def test_with_no_free_time_within_two_hours_there_is_no_lunch_and_nothing_late(app: App) -> None:
    event(app, "09:15", "16:45", "Field trip")
    assert meal(app, "Lunch") == []
    assert not [n for n in (app.do("status")["notices"] or []) if "Lunch" in n]


# --- glass box ------------------------------------------------------------------------------------------------------


def grid():
    spec = GridSpec(timezone=TZ, horizon_days=1)
    return make_grid(to_utc(parse_local(f"{DAY}T09:00"), TZ), spec, to_utc(parse_local("2026-10-20T09:00"), TZ))


def at(hhmm: str) -> int:
    return to_utc(parse_local(f"{DAY}T{hhmm}"), TZ)


def test_nearest_room_takes_the_side_nearer_the_window() -> None:
    g = grid()
    assert nearest_room(g, [(at("11:30"), at("14:30"))], at("11:30"), at("14:30"), 2) == (at("11:00"), at("11:30"))
    assert nearest_room(g, [(at("10:00"), at("14:30"))], at("11:30"), at("14:30"), 2) == (at("14:30"), at("15:00"))


def test_nearest_room_is_as_long_as_the_meal_and_never_past_the_reach() -> None:
    g = grid()
    room = nearest_room(g, [(at("09:00"), at("15:30"))], at("11:30"), at("14:30"), 2)
    assert room == (at("15:30"), at("16:00"))
    assert nearest_room(g, [(at("09:00"), at("16:45"))], at("11:30"), at("14:30"), 2) is None
    assert MEAL_REACH_MIN == 120  # the reach the tests above are drawn for


def test_nearest_room_inside_the_window_is_no_move() -> None:
    g = grid()
    assert nearest_room(g, [(at("11:30"), at("13:00"))], at("11:30"), at("14:30"), 2) == (at("13:00"), at("13:30"))


def test_nearest_room_past_the_first_week_where_a_slot_runs_into_the_window() -> None:
    """3 Dec, found by Diagnose on Alex's sample: on a half-hour-slot day, a free run whose last slot (11:30-12:00) runs
    into a window opening at 11:45 had no slot starting in it; an IndexError, and no plan made."""
    spec = GridSpec(timezone=TZ, horizon_days=14)
    g = make_grid(to_utc(parse_local(f"{DAY}T09:00"), TZ), spec, to_utc(parse_local("2026-11-02T09:00"), TZ))
    later = "2026-10-30"  # past the first week: half-hour slots
    t = lambda hhmm: to_utc(parse_local(f"{later}T{hhmm}"), TZ)  # noqa: E731
    room = nearest_room(g, [(t("12:00"), t("15:00"))], t("11:45"), t("14:45"), 2)
    assert room is not None and room[0] <= t("11:30") and room[1] <= t("12:00")
