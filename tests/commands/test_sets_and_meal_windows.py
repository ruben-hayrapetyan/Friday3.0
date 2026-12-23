"""23 Dec, the audit, two things the build worked out wrong.

Parts of one set ("PS 7 odds", "PS 7 evens") go one after the other. Any two to-dos of a kind due the same day that
share two first words were taken for one: "Study for Bio final" and "Study for Chem final", so when Bio's study didn't
fit, Chem got no time at all, with hours free. Now they're parts of one set only when they're about the same course and
their words say so: a number they share ("PS 7"), numbers alone apart ("Chem HW 5", "Chem HW 6"), or the course itself
in those two words.

A meal whose window an event covers moves to the free time beside it. An event from 11:45 in a lunch window from 11:30
left the 15 minutes between, which a 30-minute lunch can't use, and so there was no lunch, with the morning free."""

from pathlib import Path

import pytest

from friday.core.time import GridSpec, make_grid, parse_local, to_utc
from friday.planner.build import build_problem, nearest_room
from friday.planner.prepare import build_input
from friday.planner.service import replan
from friday.planner.snapshot import take_snapshot
from tests.commands.helpers import TZ, App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def waits(app: App, titles: list[str], preset: str) -> list[tuple[str, str]]:
    """Which of these, due the same day, waits for which."""
    ids = {}
    for title in titles:
        made = app.do("add", title=title, preset=preset, due="2026-10-22T14:00", duration_min=60, firmness="hard")
        ids[f"item:{made['item']['id']}"] = title
    problem = build_problem(build_input(take_snapshot(app.conn, app.now_utc)))
    return [(ids[k], ids[d.key]) for k in ids for d in problem.items[k].depends_on]


@pytest.mark.parametrize(
    ("titles", "preset"),
    [
        (["Study for Bio final", "Study for Chem final"], "Exam prep"),
        (["Prep: CS 2112 Final", "Prep: CS 3410 Final"], "Exam prep"),
        (["Study for CS 2112 Final", "Study for CS 3410 Final"], "Exam prep"),
        (["Email Prof Jones", "Email Prof Smith"], "Task"),
        (["Lab report for Bio", "Lab report for Chem"], "Assignment"),
        (["HW 3 MATH", "HW 3 PHYS"], "Assignment"),
    ],
)
def test_different_things_that_begin_alike_dont_wait_for_each_other(app: App, titles: list[str], preset: str) -> None:
    assert waits(app, titles, preset) == []


@pytest.mark.parametrize(
    ("titles", "preset"),
    [
        (["PS 7 evens", "PS 7 odds"], "Assignment"),
        (["Chem HW 5", "Chem HW 6"], "Assignment"),
        (["Read chapter 9", "Read chapter 10"], "Reading"),
        (["CS 2110 PS 7 evens", "CS 2110 PS 7 odds"], "Assignment"),
        (["Psych essay draft", "Psych essay outline"], "Assignment"),
    ],
)
def test_parts_of_one_set_still_go_in_order(app: App, titles: list[str], preset: str) -> None:
    assert waits(app, titles, preset) == [(titles[1], titles[0])]


def test_one_exams_study_that_doesnt_fit_leaves_the_others_its_time(app: App) -> None:
    bio = app.do("add", title="Study for Bio final", preset="Exam prep", due="2026-10-22T09:00", duration_min=40 * 60)
    chem = app.do("add", title="Study for Chem final", preset="Exam prep", due="2026-10-22T14:00", duration_min=6 * 60)
    assert bio["item"]["id"] != chem["item"]["id"]
    replan(app.conn, app.now_utc)
    plan = app.do("plan", start="2026-10-19T00:00", end="2026-10-23T00:00")
    assert [b for b in plan["blocks"] if b["item_id"] == chem["item"]["id"]]


# --- the meal's window -----------------------------------------------------------------------------------------------


def day(days: int = 1):  # noqa: ANN201
    start = to_utc(parse_local("2026-10-19T09:00"), TZ)
    return make_grid(start, GridSpec(timezone=TZ, horizon_days=days), start + days * 1440)


def utc(hhmm: str, date: str = "2026-10-19") -> int:
    return to_utc(parse_local(f"{date}T{hhmm}"), TZ)


def test_a_window_an_event_leaves_a_sliver_of_opens_back_before_it() -> None:
    busy = [(utc("11:45"), utc("14:15"))]
    room = nearest_room(day(), busy, utc("11:30"), utc("14:00"), 2, 2)
    assert room == (utc("11:15"), utc("11:45"))
    assert nearest_room(day(), busy, utc("11:30"), utc("14:00"), 3, 2) == (utc("11:00"), utc("11:45"))


def test_a_gap_too_short_for_the_meal_isnt_its_window() -> None:
    busy = [(utc("11:00"), utc("12:00")), (utc("12:15"), utc("14:00"))]
    assert nearest_room(day(), busy, utc("11:30"), utc("14:00"), 2, 2) == (utc("14:00"), utc("14:30"))


def test_half_hour_slots_hold_the_meals_length_not_twice_it() -> None:
    date = "2026-10-30"  # past the first week a slot is half an hour
    busy = [(utc("12:00", date), utc("15:00", date))]
    room = nearest_room(day(14), busy, utc("12:00", date), utc("15:00", date), 2, 2)
    assert room == (utc("11:30", date), utc("12:00", date))


@pytest.mark.parametrize(
    ("busy", "expected"),
    [
        ([("11:45", "14:15")], [("11:15", "11:45")]),
        ([("11:00", "12:00"), ("12:15", "14:00")], [("14:00", "14:30")]),
    ],
)
def test_lunch_is_planned_beside_the_event(app: App, busy: list[tuple[str, str]], expected: list) -> None:
    app.do("series_add", title="Lunch", preset="Routine", every="day", release_offset_min=450, due_offset_min=600,
           min_min=30, ideal_min=30, max_min=30)  # fmt: skip
    app.do("settings_set", key="engine", value={})  # as many tries as a real plan gets: the only place is one half hour
    for start, end in busy:
        app.do("add", title="Seminar", when="fixed", start=f"2026-10-20T{start}", end=f"2026-10-20T{end}")
    replan(app.conn, app.now_utc)
    lunch = next(r["id"] for r in app.table("items") if r["title"] == "Lunch" and r["occurrence_date"] == "2026-10-20")
    plan = app.do("plan", start="2026-10-20T04:00", end="2026-10-21T04:00")
    assert [(b["start"][11:], b["end"][11:]) for b in plan["blocks"] if b["item_id"] == lunch] == expected
