"""The meal and sleep cards' figures come from the period picked at the top of Insights, 2, 4 or 12 weeks, and the
days listed under them are that period's (30 Nov, the user: "i don't think the averages make sense", "from the period
selected above (the 2, 4, 12 weeks)": the figures were 8 weeks, the last 7 nights and two weeks, side by side)."""

from datetime import date, timedelta
from pathlib import Path

import pytest

from tests.commands.helpers import App, new_app

TODAY = date(2026, 10, 19)  # a Monday


def weekdays_back(first: int, last: int) -> list[str]:
    """Weekdays from `first` to `last` days ago."""
    days = (TODAY - timedelta(days=n) for n in range(first, last + 1))
    return sorted(d.isoformat() for d in days if d.weekday() < 5)


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path)
    app.do("settings_set", key="meal_tracking", value={"on": True})
    app.do("settings_set", key="sleep_tracking", value={"on": True})
    for day in weekdays_back(15, 27):  # three and four weeks ago: dinner at 5:30, 8-hour nights
        app.do("meal_log", kind="dinner", start=f"{day}T17:30", end=f"{day}T18:00")
    for day in weekdays_back(1, 13):  # the last two weeks: dinner at 7, 6-hour nights
        app.do("meal_log", kind="dinner", start=f"{day}T19:00", end=f"{day}T19:30")
    return app


def dinner(app: App, weeks: int) -> dict:
    out = app.do("meals", weeks=weeks)
    return next(x for x in out["learned"] if x["kind"] == "dinner" and x["group"] == "weekdays") | {"out": out}


def test_two_weeks_figures_are_the_last_two_weeks(app: App) -> None:
    usual = dinner(app, 2)
    recent = len(weekdays_back(1, 13))
    assert (usual["usual_start"], usual["days"]) == ("19:00", recent)
    assert usual["out"]["weeks"] == 2 and len(usual["out"]["days"]) == recent  # the days listed are the ones counted


def test_four_weeks_figures_count_all_four(app: App) -> None:
    usual = dinner(app, 4)
    every = len(weekdays_back(1, 13)) + len(weekdays_back(15, 27))
    assert usual["days"] == every and len(usual["out"]["days"]) == every


def test_without_a_period_it_is_two_weeks(app: App) -> None:
    out = app.do("meals")
    assert out["weeks"] == 2 and len(out["days"]) == len(weekdays_back(1, 13))


def test_sleep_average_is_the_periods(tmp_path: Path) -> None:
    app = new_app(tmp_path)
    app.do("settings_set", key="sleep_tracking", value={"on": True})
    for day in weekdays_back(15, 27):
        nxt = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
        app.do("sleep_mark", kind="bed", at=f"{day}T23:00")
        app.do("sleep_mark", kind="up", at=f"{nxt}T07:00")  # 8 hours
    for day in weekdays_back(1, 13):
        nxt = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
        app.do("sleep_mark", kind="bed", at=f"{day}T23:00")
        app.do("sleep_mark", kind="up", at=f"{nxt}T05:00")  # 6 hours
    two, four = app.do("sleep", weeks=2), app.do("sleep", weeks=4)
    assert two["average_slept_min"] == 360 and two["weeks"] == 2
    assert 360 < four["average_slept_min"] < 480 and len(four["nights"]) > len(two["nights"])
    counted = [n["slept_min"] for n in four["nights"] if n["slept_min"] is not None and not n["left_out"]]
    assert four["average_slept_min"] == round(sum(counted) / len(counted))  # the nights listed, every one


@pytest.mark.parametrize("weeks", [2, 4, 12])
def test_naps_listed_are_the_periods_too(tmp_path: Path, weeks: int) -> None:
    """1 Dec, a tester's notes: with 4 weeks picked, "Your naps" said "None in the last two weeks" beside the period's
    figures. The naps listed are the period's, as the nights are."""
    app = new_app(tmp_path)
    app.do("settings_set", key="sleep_tracking", value={"on": True})
    ago = [3, 10, 20, 27, 60, 83]  # days back: two weeks hold 2, four 4, twelve 6
    for n in ago:
        day = (TODAY - timedelta(days=n)).isoformat()
        app.do("nap_log", start=f"{day}T15:00", end=f"{day}T15:30")
    naps = app.do("sleep", weeks=weeks)["naps"]
    assert len(naps) == sum(n < weeks * 7 for n in ago)
    assert [x["date"] for x in naps] == sorted((x["date"] for x in naps), reverse=True), "newest first"


def test_naps_without_a_period_are_two_weeks(tmp_path: Path) -> None:
    app = new_app(tmp_path)
    app.do("settings_set", key="sleep_tracking", value={"on": True})
    for n in (5, 20):
        day = (TODAY - timedelta(days=n)).isoformat()
        app.do("nap_log", start=f"{day}T15:00", end=f"{day}T15:30")
    assert len(app.do("sleep")["naps"]) == 1
