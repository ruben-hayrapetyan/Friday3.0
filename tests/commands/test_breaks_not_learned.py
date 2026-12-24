"""A break's meals and sleep count toward what's usual only when the break says so: a switch apart from planning them
(30 Nov, a tester's notes: "counting meals logged over break into the overall insights (I essentially never had dinner
around 7 until break started)"; the user: "it should be two separate switches, one for planning, one for counting (if
enabled in the global settings)"). Counting is off by default (Settings → Breaks), whatever the break plans."""

from pathlib import Path

import pytest

from tests.commands.helpers import App, new_app

WEEK = ("2026-10-05", "2026-10-06", "2026-10-07", "2026-10-08", "2026-10-09")  # Mon to Fri, before the break
BREAK = ("2026-10-12", "2026-10-13", "2026-10-14", "2026-10-15", "2026-10-16")  # Mon to Fri, on it


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)  # Monday 19 October, 9am


def dinner(app: App, weeks: int = 4) -> dict:
    found = app.do("meals", weeks=weeks)["learned"]
    return next(x for x in found if x["kind"] == "dinner" and x["group"] == "weekdays")


def dinners(app: App, **switches: bool) -> None:
    app.do("settings_set", key="meal_tracking", value={"on": True})
    app.do("vacation_add", name="Fall break", start=BREAK[0], end=BREAK[-1], mode="off", **switches)
    for day in WEEK:
        app.do("meal_log", kind="dinner", start=f"{day}T17:30", end=f"{day}T18:00")
    for day in BREAK:
        app.do("meal_log", kind="dinner", start=f"{day}T19:00", end=f"{day}T19:45")


@pytest.mark.parametrize("plans", [True, False], ids=["planning meals", "not planning them"])
def test_by_default_a_breaks_dinners_dont_count_whatever_it_plans(app: App, plans: bool) -> None:
    dinners(app, plan_meals=plans)
    usual = dinner(app)
    assert (usual["usual_start"], usual["usual_min"], usual["days"]) == ("17:30", 30, 5)


def test_switched_on_its_dinners_count(app: App) -> None:
    dinners(app, plan_meals=False, count_meals=True)
    assert dinner(app)["days"] == 10


def test_the_default_for_every_break_is_in_settings(app: App) -> None:
    app.do("settings_set", key="breaks", value={"count_meals": True})
    dinners(app)
    assert dinner(app)["days"] == 10
    (v,) = app.do("vacations")["vacations"]
    assert v["count_meals"] is True and "count_meals" not in v["own"]


def test_skips_count_only_the_days_that_count(app: App) -> None:
    app.do("settings_set", key="meal_tracking", value={"on": True})
    app.do("vacation_add", name="Fall break", start=BREAK[0], end=BREAK[-1], mode="off", plan_meals=True)
    for day in WEEK[:4]:
        app.do("meal_log", kind="dinner", start=f"{day}T17:30", end=f"{day}T18:00")
    app.do("meal_skip", kind="dinner", date=WEEK[4])
    for day in BREAK:
        app.do("meal_skip", kind="dinner", date=day)
    usual = dinner(app)
    assert (usual["days"], usual["skip_share"]) == (5, 0.2)  # 1 of 5, not 6 of 10


# 24 Dec, the audit: Insights' Learned said "5 of 4 days of the same meal recorded", a full meter, and nothing learned:
# the page counted a break's days itself, and knew nothing of a meal you only ever skip. The server says both now.
def so_far(app: App, weeks: int = 2) -> tuple[int, list[tuple[str, str | None]]]:
    found = app.do("meals", weeks=weeks)
    return found["known_days"], [(x["kind"], x["usual_start"]) for x in found["known"]]


def test_how_far_a_meal_is_from_learned_counts_the_days_it_is_learned_from(app: App) -> None:
    app.do("settings_set", key="meal_tracking", value={"on": True})
    app.do("vacation_add", name="Fall break", start=BREAK[0], end=BREAK[-1], mode="off")
    assert so_far(app) == (0, [])
    for day in BREAK:
        app.do("meal_log", kind="lunch", start=f"{day}T12:00", end=f"{day}T12:30")
    assert so_far(app) == (0, [])  # on a break that doesn't count them
    for day in WEEK[:3]:
        app.do("meal_log", kind="lunch", start=f"{day}T12:00", end=f"{day}T12:30")
    app.do("meal_log", kind="lunch", start=f"{WEEK[0]}T15:00", end=f"{WEEK[0]}T15:20")  # the same day's again
    app.do("meal_log", kind="lunch", start="2026-10-10T12:00", end="2026-10-10T12:30")  # a Saturday: learned apart
    app.do("meal_log", kind="dinner", start=f"{WEEK[3]}T18:00", end=f"{WEEK[3]}T18:30")  # and another meal
    assert so_far(app) == (3, [])
    app.do("meal_log", kind="lunch", start=f"{WEEK[3]}T12:00", end=f"{WEEK[3]}T12:30")
    assert so_far(app) == (4, [("lunch", "12:00")])


def test_a_meal_only_ever_skipped_is_learned(app: App) -> None:
    app.do("settings_set", key="meal_tracking", value={"on": True})
    for day in WEEK:
        app.do("meal_skip", kind="breakfast", date=day)
    assert so_far(app) == (5, [("breakfast", None)])


def test_what_is_learned_is_the_same_whatever_period_is_shown(app: App) -> None:
    dinners(app, plan_meals=True)
    app.now_utc += 10 * 24 * 60  # those dinners are three weeks back: in the eight weeks Friday learns from
    assert app.do("meals", weeks=2)["learned"] == []  # the card's own figures are of the days listed
    assert so_far(app, 2) == so_far(app, 12) == (5, [("dinner", "17:30")])


def nights(app: App, days: tuple[str, ...], bed: str, up: str) -> None:
    for day in days:
        app.do("sleep_mark", kind="bed", at=f"{day}T{bed}")
        app.do("sleep_mark", kind="up", at=f"{day[:8]}{int(day[8:]) + 1:02d}T{up}")


@pytest.mark.parametrize(("count", "average"), [(False, 480), (True, 540)], ids=["not counted", "counted"])
def test_a_breaks_nights_are_marked_and_counted_only_when_it_says(app: App, count: bool, average: int) -> None:
    app.do("settings_set", key="sleep_tracking", value={"on": True})
    app.do("vacation_add", name="Fall break", start=BREAK[0], end=BREAK[-1], mode="off", keep_sleep=True,
           count_sleep=count)  # fmt: skip
    nights(app, WEEK, "23:00", "07:00")  # 8 hours
    nights(app, BREAK, "22:00", "08:00")  # 10 hours, on the break
    sleep = app.do("sleep", weeks=4)
    marked = {n["date"]: n["left_out"] for n in sleep["nights"]}
    assert all(marked[d] is not count for d in BREAK if d in marked) and not any(marked[d] for d in WEEK if d in marked)
    assert sleep["average_slept_min"] == average  # 8 h, or the mean of 8 h and 10 h
