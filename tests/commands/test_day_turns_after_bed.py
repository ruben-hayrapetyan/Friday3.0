"""The Now bar's day turns an hour after "Going to bed" (4 Dec, the user: "you might have some people with really really
bad sleep schedules in which case you would probably want to just fix it to say 1 hour after they hit 'gone to bed'"),
after a tester in bed at 4:30am was asked "Just up?" at 4:15, still up: the morning's question came at the day start,
4am, whatever their night. With no "Going to bed" tapped, it waits for an hour after the bedtime you set, or the day
start if that's later; with it tapped, an hour after the tap (commands/sleeping.offer, turned, UP_AFTER_H)."""

from pathlib import Path

import pytest

from tests.commands.helpers import App, new_app

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)  # Monday 19 Oct 2026


def sleeps(app: App, bedtime: str, wake: str) -> None:
    app.do("settings_set", key="sleep", value={d: {"bedtime": bedtime, "wake": wake, "margin_min": 60} for d in DAYS})
    app.do("settings_set", key="sleep_tracking", value={"on": True})


def asked(app: App, at: str) -> str | None:
    app.at(at)
    return app.do("sleep")["next"]


def test_the_tester_still_up_at_a_quarter_past_four_isnt_asked_just_up(app: App) -> None:
    sleeps(app, "04:30", "12:30")
    assert asked(app, "2026-10-20T04:15") != "up"


def test_after_their_bedtime_and_an_hour_the_morning_question_comes(app: App) -> None:
    sleeps(app, "04:30", "12:30")
    assert asked(app, "2026-10-20T05:20") != "up"
    assert asked(app, "2026-10-20T05:30") == "up"


def test_going_to_bed_turns_the_day_an_hour_later_whatever_the_bedtime_set(app: App) -> None:
    """A night far from the one set: to bed at 7am though the bedtime says 11:30pm."""
    sleeps(app, "23:30", "07:30")
    app.at("2026-10-20T07:00")
    app.do("sleep_mark", kind="bed")
    assert asked(app, "2026-10-20T07:50") is None
    assert asked(app, "2026-10-20T08:00") == "up"


def test_an_ordinary_night_asks_from_the_day_start_as_before(app: App) -> None:
    sleeps(app, "23:30", "07:30")
    assert asked(app, "2026-10-20T03:55") != "up"
    assert asked(app, "2026-10-20T04:05") == "up"


def test_not_after_three_in_the_afternoon_with_no_bed_tapped(app: App) -> None:
    sleeps(app, "04:30", "12:30")
    assert asked(app, "2026-10-20T15:10") != "up"
