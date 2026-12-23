"""23 Dec, the audit, through real plans: what today's hours already worked leave of today's limits, meals beside a full
day, what an Off break still plans, and a time you put on the calendar yourself (dragged, or its timer running) that an
Easy pace, exam focus or a rule takes for its own to move."""

from pathlib import Path

import pytest

from friday.core.time import format_local, parse_utc, to_local
from friday.planner.service import replan
from friday.planner.snapshot import take_snapshot
from friday.planner.solve import prepared_problem
from friday.planner.store import current_plan
from tests.commands.helpers import TZ, App, new_app

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def planned(app: App) -> list[tuple[str, str, int]]:
    """The plan now: each block's title, local start and minutes."""
    replan(app.conn, app.now_utc)
    found = app.conn.execute(
        "SELECT i.title, b.start_utc, b.end_utc FROM blocks b JOIN items i ON i.id = b.item_id WHERE b.plan_id = ? "
        "ORDER BY b.start_utc", [current_plan(app.conn)["id"]]
    )  # fmt: skip
    return [(t, format_local(to_local(parse_utc(a), TZ))[:16], parse_utc(b) - parse_utc(a)) for t, a, b in found]


def of(app: App, title: str) -> list[tuple[str, int]]:
    return [(start, minutes) for t, start, minutes in planned(app) if t == title]


def meal(app: App, title: str, opens: int, closes: int) -> None:
    app.do("series_add", title=title, preset="Routine", every="day", release_offset_min=opens, due_offset_min=closes,
           min_min=30, ideal_min=45, max_min=45)  # fmt: skip


# The daily limit


def test_dinner_stays_once_youve_worked_the_days_limit(tmp_path: Path) -> None:
    app = new_app(tmp_path, horizon_days=7)
    app.do("settings_set", key="daily_cap", value=dict.fromkeys(DAYS, 4.0))
    meal(app, "Dinner", 810, 990)  # 5:30pm to 8:30pm
    # it needs every day's four hours to be done by Thursday night
    essay = app.do("add", title="Essay", duration_min=16 * 60, due="2026-10-22T23:00", firmness="hard")["item"]["id"]
    assert sum(m for start, m in of(app, "Essay") if start.startswith("2026-10-19")) == 240  # dinner takes none of it
    app.do("start", id=essay)
    app.at("2026-10-19T13:00").do("stop")
    assert [start[:10] for start, _ in of(app, "Dinner")][:3] == ["2026-10-19", "2026-10-20", "2026-10-21"]


def test_todays_room_in_the_forecast_is_what_todays_hours_left(tmp_path: Path) -> None:
    app = new_app(tmp_path, horizon_days=7)
    app.do("settings_set", key="daily_cap", value=dict.fromkeys(DAYS, 6.0))
    essay = app.do("add", title="Essay", duration_min=20 * 60, due="2026-10-23T17:00")["item"]["id"]
    app.at("2026-10-19T17:00").do("log", id=essay, start="2026-10-19T09:00", end="2026-10-19T14:00")
    _, problem, allocation = prepared_problem(take_snapshot(app.conn, app.now_utc))
    assert problem.day_caps[0] == 4 and allocation.room[0] == 4  # an hour, where the forecast had said over four


def test_a_most_a_day_counts_the_hours_already_worked(tmp_path: Path) -> None:
    app = new_app(tmp_path, now="2026-10-24T14:00", horizon_days=7)  # Saturday, 2pm
    app.do("rule_add", text="at most 4 hours of work a day on weekends", strength="Strongly")
    essay = app.do("add", title="Essay", preset="Assignment", duration_min=600, due="2026-10-25T22:00")["item"]["id"]
    app.do("log", id=essay, start="2026-10-24T09:30", end="2026-10-24T13:30")
    today = sum(m for start, m in of(app, "Essay") if start.startswith("2026-10-24"))
    assert today <= 60  # 4 hours done this morning are the 4 it may have; it planned 3 more


def test_hours_of_what_you_finished_today_count_too(tmp_path: Path) -> None:
    app = new_app(tmp_path, now="2026-10-24T14:00", horizon_days=7)
    app.do("rule_add", text="at most 4 hours of work a day on weekends", strength="Strongly")
    lab = app.do("add", title="Lab report", preset="Assignment", duration_min=240, due="2026-10-25T22:00")["item"]["id"]
    app.do("log", id=lab, start="2026-10-24T09:30", end="2026-10-24T13:30")
    app.do("done", id=lab)
    app.do("add", title="Essay", preset="Assignment", duration_min=360, due="2026-10-25T22:00")
    assert sum(m for start, m in of(app, "Essay") if start.startswith("2026-10-24")) <= 120  # the plan's 6 h all Sunday
    _, problem, _ = prepared_problem(take_snapshot(app.conn, app.now_utc))
    assert [units for _, units in problem.done_today] == [16]


# A goal on a Push


def test_a_push_plans_the_hours_the_goals_card_says(tmp_path: Path) -> None:
    app = new_app(tmp_path, now="2026-11-09T09:00", horizon_days=7)
    app.do("ongoing_add", title="Guitar", hours_per_week=4)
    app.do("pace", name="Push")
    minutes = sum(m for _, m in of(app, "Guitar"))
    assert app.do("ongoing_projects")[0]["aim_min"] == 480 and minutes >= 450  # 360 before, whatever was free


# An Off break


def trip(app: App, **more: object) -> None:
    app.do("vacation_add", name="Trip", start="2026-10-21", end="2026-10-22", mode="off", **more)


BREAK = {"2026-10-21", "2026-10-22"}


@pytest.fixture
def week(tmp_path: Path) -> App:
    app = new_app(tmp_path, horizon_days=7)
    meal(app, "Lunch", 450, 600)
    app.do("series_add", title="Groceries", every="day", duration_min=45, release_offset_min=540, due_offset_min=1200)
    app.do("add", title="Essay", duration_min=20 * 60, due="2026-10-23T23:00")
    return app


def days_of(app: App) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for title, start, _ in planned(app):
        out.setdefault(title, set()).add(start[:10])
    return out


def test_an_off_break_with_meals_planned_as_usual_plans_them(week: App) -> None:
    trip(week, plan_meals=True)
    found = days_of(week)
    assert found["Lunch"] >= BREAK
    assert not BREAK & (found["Essay"] | found["Groceries"])  # nothing else


def test_an_off_break_with_repeats_planned_as_usual_plans_them_on_their_days(week: App) -> None:
    trip(week, plan_repeating=True)
    found = days_of(week)
    assert found["Groceries"] >= BREAK
    assert not BREAK & (found["Essay"] | found.get("Lunch", set()))
    late = {s["title"] for s in week.do("status")["slipping"]}
    assert "Groceries" not in late


def test_an_off_break_with_neither_plans_nothing(week: App) -> None:
    trip(week)
    assert not any(BREAK & days for days in days_of(week).values())


# A time you put on the calendar yourself


@pytest.fixture
def easy(tmp_path: Path) -> tuple[App, int]:
    """Easy pace, on which Friday places no open-ended work of its own."""
    app = new_app(tmp_path)
    novel = app.do("add", title="Write my novel", preset="Side project")["item"]["id"]
    app.do("add", title="Essay", preset="Assignment", duration_min=240, due="2026-10-20T17:00")
    app.do("pace", name="Easy")
    return app, novel


def test_open_ended_work_you_drag_stays_on_an_easy_day(easy: tuple[App, int]) -> None:
    app, novel = easy
    assert of(app, "Write my novel") == []
    app.do("pin", id=novel, start="2026-10-19T15:00", end="2026-10-19T16:00", kind="preferred")
    assert of(app, "Write my novel") == [("2026-10-19T15:00", 60)]


def test_open_ended_work_youre_timing_keeps_its_time_on_an_easy_day(easy: tuple[App, int]) -> None:
    app, novel = easy
    app.do("start", id=novel)
    found = of(app, "Write my novel")
    assert [start for start, _ in found] == ["2026-10-19T09:00"]


@pytest.fixture
def focus(tmp_path: Path) -> tuple[App, int]:
    """Exam focus, a math final in three days, and another course's essay due after it."""
    app = new_app(tmp_path, horizon_days=14)
    app.do("rule_add", text="focus on exams 5 days before them")
    app.do("add", title="Math final", preset="Exam", start="2026-10-22T09:00", end="2026-10-22T11:00")
    essay = app.do("add", title="Chem essay", preset="Assignment", duration_min=240, due="2026-10-27T17:00")["item"]
    return app, essay["id"]


def test_work_you_drag_into_the_days_before_an_exam_stays_and_the_rest_waits(focus: tuple[App, int]) -> None:
    app, essay = focus
    assert all(start >= "2026-10-22T11:00" for start, _ in of(app, "Chem essay"))
    app.do("pin", id=essay, start="2026-10-19T15:00", end="2026-10-19T17:00", kind="preferred")
    first, *rest = of(app, "Chem essay")
    assert first == ("2026-10-19T15:00", 120)
    assert rest and all(start >= "2026-10-22T11:00" for start, _ in rest)


def test_work_youre_timing_before_an_exam_keeps_its_time(focus: tuple[App, int]) -> None:
    app, essay = focus
    app.do("start", id=essay)
    assert of(app, "Chem essay")[0][0] == "2026-10-19T09:00"
