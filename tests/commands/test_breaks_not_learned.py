"""Days on a break teach nothing about your usual meals and sleep, and Insights' figures leave them out (30 Nov, a
tester's notes: "Friday is (was?) counting meals logged over break into the overall insights (I essentially never had
dinner around 7 until break started)", and "the insights averaged times don't match regardless of which combination of
filters"). The 18 Nov design: learning and Insights pause on break days, whatever the break plans."""

from pathlib import Path

import pytest

from tests.commands.helpers import App, new_app

WEEK = ("2026-10-05", "2026-10-06", "2026-10-07", "2026-10-08", "2026-10-09")  # Mon to Fri, before the break
BREAK = ("2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15", "2026-10-16")  # Mon to Fri, on it


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)  # Monday 19 October, 9am


def dinner(app: App) -> dict:
    return next(x for x in app.do("meals")["learned"] if x["kind"] == "dinner" and x["group"] == "weekdays")


@pytest.mark.parametrize("plans_meals", [True, False], ids=["a break planning meals", "one that doesn't"])
def test_dinners_on_a_break_dont_move_your_usual_dinner(app: App, plans_meals: bool) -> None:
    app.do("settings_set", key="meal_tracking", value={"on": True})
    app.do("vacation_add", name="Fall break", start=BREAK[0], end=BREAK[-1], mode="off", plan_meals=plans_meals)
    for day in WEEK:
        app.do("meal_log", kind="dinner", start=f"{day}T17:30", end=f"{day}T18:00")
    for day in BREAK:
        app.do("meal_log", kind="dinner", start=f"{day}T19:00", end=f"{day}T19:45")
    usual = dinner(app)
    assert (usual["usual_start"], usual["usual_min"], usual["days"]) == ("17:30", 30, 5)


def test_skips_count_only_days_off_a_break(app: App) -> None:
    app.do("settings_set", key="meal_tracking", value={"on": True})
    app.do("vacation_add", name="Fall break", start=BREAK[0], end=BREAK[-1], mode="off", plan_meals=True)
    for day in WEEK[:4]:
        app.do("meal_log", kind="dinner", start=f"{day}T17:30", end=f"{day}T18:00")
    app.do("meal_skip", kind="dinner", date=WEEK[4])
    for day in BREAK:
        app.do("meal_skip", kind="dinner", date=day)
    usual = dinner(app)
    assert (usual["days"], usual["skip_share"]) == (5, 0.2)  # 1 of 5, not 6 of 10


def nights(app: App, days: tuple[str, ...], bed: str, up: str) -> None:
    for day in days:
        app.do("sleep_mark", kind="bed", at=f"{day}T{bed}")
        nxt = f"{day[:8]}{int(day[8:]) + 1:02d}"
        app.do("sleep_mark", kind="up", at=f"{nxt}T{up}")


def test_nights_on_a_break_are_marked_and_left_out_of_the_average(app: App) -> None:
    app.do("settings_set", key="sleep_tracking", value={"on": True})
    app.do("vacation_add", name="Fall break", start=BREAK[0], end=BREAK[-1], mode="off", keep_sleep=True)
    nights(app, WEEK, "23:00", "07:00")  # 8 hours
    nights(app, BREAK, "00:00", "10:00")  # 10 hours, on the break
    sleep = app.do("sleep")
    marked = {n["date"]: n["on_break"] for n in sleep["nights"]}
    assert all(marked[d] for d in BREAK if d in marked) and not any(marked[d] for d in WEEK if d in marked)
    assert sleep["average_slept_min"] == 480  # the break's 10-hour nights aren't in it
