"""Your usual pace picked for a day your week has at another (23 Dec, the audit: with Wednesdays at Easy, Normal for
today answered "Normal pace from today" and the day stayed Easy; nothing could make one Wednesday Normal)."""

from pathlib import Path

import pytest

from tests.commands.helpers import App, new_app

WEDNESDAY = "2026-10-21T09:00"


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path, now=WEDNESDAY)
    app.do("settings_set", key="pace", value={"weekly": {"wed": "Easy", "sat": "Easy"}})
    return app


def periods(app: App) -> list[tuple]:
    return [(p["pace_name"], p["start_date"], p["end_date"]) for p in app.table("pace_periods")]


def test_normal_for_today_makes_an_easy_wednesday_normal(app: App) -> None:
    assert app.do("paces")["now_label"] == "Easy"
    said = app.do("pace", name="Normal", for_days=1)["message"]
    assert app.do("paces")["now_label"] == "Normal"
    assert said == "Normal pace, today only. Then your week's own paces again."
    app.at("2026-10-28T09:00")  # and only this one
    assert app.do("paces")["now_label"] == "Easy"


def test_normal_through_saturday_covers_both_easy_days(app: App) -> None:
    said = app.do("pace", name="Normal", until="2026-10-24")["message"]
    assert said == "Normal pace, today through Sat, Oct 24. Then your week's own paces again."
    app.at("2026-10-24T09:00")
    assert app.do("paces")["now_label"] == "Normal"
    app.at("2026-10-31T09:00")
    assert app.do("paces")["now_label"] == "Easy"


def test_normal_until_you_change_it_keeps_your_week_and_says_so(app: App) -> None:
    """An endless Normal would switch the week's paces off for good without a word."""
    app.do("pace", name="Push")
    said = app.do("pace", name="Normal")["message"]
    assert said == "Normal pace from today. Your week's own paces still hold: Easy on Wednesdays and Saturdays."
    assert periods(app) == [] and app.do("paces")["now_label"] == "Easy"


def test_days_your_week_leaves_alone_need_no_period(app: App) -> None:
    app.at("2026-10-22T09:00").do("pace", name="Push")
    said = app.do("pace", name="Normal", for_days=1)["message"]  # a Thursday
    assert said == "Normal pace from today." and periods(app) == []


def test_the_reviews_usual_pace_for_next_week_keeps_your_week(app: App) -> None:
    """Finishing the weekly review sends the usual pace for next week unless you pick another: your week as it is."""
    app.do("pace", name="Normal", start="2026-10-26", for_days=7)
    assert periods(app) == []
    app.at("2026-10-28T09:00")
    assert app.do("paces")["now_label"] == "Easy"
