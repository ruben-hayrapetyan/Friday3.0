"""Meals follow you when you change timezone (20 Dec, the user's choice "Meals follow me", after Friday kept asking
about lunch and dinner once they'd moved to Vienna). Breakfast, lunch and dinner keep their times on your clock
wherever you are (12:30pm stays 12:30pm), the way you eat; every other repeat keeps its real moment, as chosen on
10 Nov (C87: a 2pm New York lecture is 2pm New York time).

Before: a New York lunch from 11:30am was 5:30pm in Vienna, and Insights offered to move it after every move.

Black box: Monday 19 Oct 2026, 9am in New York; moved to Vienna then (3pm there). Europe's clocks go back on 25 Oct,
the US's on 1 Nov: the week between, Vienna is 5 hours ahead of New York, not 6.
"""

from datetime import date, timedelta
from pathlib import Path

import pytest

from friday.core.time import parse_utc, to_local
from tests.commands.helpers import TZ, App, new_app

VIENNA = "Europe/Vienna"
MEALS = {  # each meal's routine, its window from the 4am day start: 7:30-9:30am, 11:30am-2:30pm, 5:30-8:30pm
    "Breakfast": (210, 330, "07:30", "09:30"),
    "Lunch": (450, 630, "11:30", "14:30"),
    "Dinner": (810, 990, "17:30", "20:30"),
}


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path)  # Monday 19 Oct 2026, 9am New York
    for title, (opens, closes, _, _) in MEALS.items():
        app.do("series_add", title=title, preset="Routine", every="day", release_offset_min=opens,
               due_offset_min=closes, min_min=15, ideal_min=30, max_min=30)  # fmt: skip
    return app


def move(app: App, zone: str) -> None:
    app.do("settings_set", key="time", value={"timezone": zone, "horizon_days": 16})


def clock(moment: str, zone: str) -> str:
    return to_local(parse_utc(moment), zone).strftime("%H:%M")


def open_times(app: App, title: str, field: str, since: str = "2026-10-19") -> dict[str, str]:
    """Each open time's date and `field` (a UTC moment), from `since` on."""
    open_ones = [r for r in app.table("items") if r["title"] == title and r["status"] == "todo" and r[field]]
    return {r["occurrence_date"]: r[field] for r in open_ones if r["occurrence_date"] >= since}


def on_clock(app: App, title: str, zone: str, since: str = "2026-10-19") -> set[tuple[str, str]]:
    opens, closes = open_times(app, title, "release_utc", since), open_times(app, title, "due_utc", since)
    assert len(opens) >= 14  # through the week the clocks are apart (26-31 Oct)
    return {(clock(opens[d], zone), clock(closes[d], zone)) for d in opens}


@pytest.mark.parametrize("title", MEALS)
def test_a_meal_keeps_its_time_on_your_clock_when_you_move(app: App, title: str) -> None:
    _, _, opens, closes = MEALS[title]
    move(app, VIENNA)
    assert on_clock(app, title, VIENNA) == {(opens, closes)}


def test_and_again_when_you_move_back(app: App) -> None:
    move(app, VIENNA)
    app.at("2026-10-21T09:00")  # Wednesday, 9am New York
    move(app, TZ)
    assert on_clock(app, "Lunch", TZ, since="2026-10-21") == {("11:30", "14:30")}
    # the days before, in Vienna, stay when they were: 11:30am there
    assert on_clock(app, "Lunch", VIENNA, since="2026-10-19") >= {("11:30", "14:30")}


def test_after_a_move_friday_doesnt_ask_to_move_a_meal_you_eat_at_its_usual_time(app: App) -> None:
    """The user's case: lunch eaten in its window for a week, then a move: no offer to move it."""
    app.do("settings_set", key="meal_tracking", value={"on": True})
    for back in range(1, 8):
        day = date(2026, 10, 19) - timedelta(days=back)
        app.do("meal_log", kind="lunch", start=f"{day}T12:30", end=f"{day}T13:00")
        app.do("meal_log", kind="dinner", start=f"{day}T18:30", end=f"{day}T19:00")
    assert app.do("meals")["times"] == []
    app.at("2026-10-19T09:05")  # the move after they were written (in its same minute, which clock is ambiguous)
    move(app, VIENNA)
    assert app.do("meals")["times"] == []


def test_every_other_repeat_keeps_its_real_moment(app: App) -> None:
    """C87 for the rest: a weekly lecture and a routine that isn't a meal stay on New York's clock."""
    app.do("add", title="Lecture", when="fixed", start="2026-10-20T14:00", end="2026-10-20T15:15", every="week")
    app.do("series_add", title="Practice", preset="Routine", every="day", release_offset_min=180, due_offset_min=300,
           min_min=30, ideal_min=30, max_min=30)  # 7am to 9am New York  # fmt: skip
    move(app, VIENNA)
    assert {clock(m, TZ) for m in open_times(app, "Lecture", "start_utc").values()} == {"14:00"}
    assert {clock(m, TZ) for m in open_times(app, "Practice", "release_utc").values()} == {"07:00"}


def test_a_meal_time_you_changed_for_one_day_stays_the_moment_you_chose(app: App) -> None:
    friday = next(r for r in app.table("items") if r["title"] == "Lunch" and r["occurrence_date"] == "2026-10-23")
    app.do("edit", id=friday["id"], release="2026-10-23T13:00", due="2026-10-23T15:00")  # a late lunch that day
    move(app, VIENNA)
    moved = next(r for r in app.table("items") if r["id"] == friday["id"])
    assert (clock(moved["release_utc"], TZ), clock(moved["due_utc"], TZ)) == ("13:00", "15:00")
    others = {d: m for d, m in open_times(app, "Lunch", "release_utc").items() if d != "2026-10-23"}
    assert {clock(m, VIENNA) for m in others.values()} == {"11:30"}


def test_undoing_the_move_puts_the_meals_back(app: App) -> None:
    move(app, VIENNA)
    app.do("undo", command_id=app.results[-1].command_id)
    assert on_clock(app, "Lunch", TZ) == {("11:30", "14:30")}


def test_a_meal_routine_ended_before_the_move_is_left_as_it_was(app: App) -> None:
    """Only what's still to come follows you: an ended routine's zone is history."""
    (old,) = [s for s in app.table("series") if '"Dinner"' in s["template"]]
    app.do("series_edit", id=old["id"], title="Dinner", from_date="2026-10-19")  # ended yesterday, on as a copy
    move(app, VIENNA)
    assert next(s for s in app.table("series") if s["id"] == old["id"])["zone"] == TZ
    assert on_clock(app, "Dinner", VIENNA) == {("17:30", "20:30")}
