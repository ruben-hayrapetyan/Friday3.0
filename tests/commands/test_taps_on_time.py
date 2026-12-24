"""Meals, naps and sleep taps counted from when you tapped them, as Start and Stop are (18 Dec, the audit for "every
action instant": the phone never sent a tap's time, so one that reached Friday late was stamped when it came). A time
to the second is a phone's tap, and counts from then, however soon it came (24 Dec, the user's answer: "always count
from the tap"; within the minute it was from now). A time to the minute is one you chose, as before. "Done eating" or
"I'm up" tapped hours on is still taken as forgotten (your usual length), whether its time came as the tap's or as now.
A scratch Friday on Monday 19 October 2026."""

from pathlib import Path

import pytest

from friday.core.time import parse_local, to_utc
from tests.commands.helpers import TZ, App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:  # Monday 2026-10-19, 9am
    app = new_app(tmp_path)
    app.do("settings_set", key="meal_tracking", value={"on": True})
    app.do("settings_set", key="sleep_tracking", value={"on": True})
    return app


def at(app: App, local: str) -> None:
    app.now_utc = to_utc(parse_local(f"2026-10-19T{local}"), TZ)


def meal(app: App) -> dict:
    return app.table("meals")[-1]


def test_eating_tapped_before_it_came_starts_and_ends_at_the_taps(app: App) -> None:
    at(app, "12:20")
    app.do("meal_start", kind="lunch", at="2026-10-19T12:05:40")  # tapped a quarter hour before it came
    assert meal(app)["start_utc"].startswith("2026-10-19T16:05")  # 12:05pm New York
    at(app, "12:45")
    app.do("meal_end", at="2026-10-19T12:30:05")
    assert meal(app)["end_utc"].startswith("2026-10-19T16:30")


def test_a_tap_that_came_at_once_is_from_the_tap_too(app: App) -> None:
    at(app, "12:20")
    app.do("meal_start", kind="lunch", at="2026-10-19T12:19:30")
    assert meal(app)["start_utc"].startswith("2026-10-19T16:19")


def test_done_eating_tapped_hours_on_is_still_your_usual_length(app: App) -> None:
    at(app, "12:00")
    app.do("meal_start", kind="lunch")
    at(app, "16:10")
    said = app.do("meal_end", at="2026-10-19T16:00:00")  # tapped four hours on, come ten minutes later
    assert "counted as your usual" in said["message"]


def test_a_time_you_chose_is_kept_as_you_said_it(app: App) -> None:
    at(app, "12:00")
    app.do("meal_start", kind="lunch")
    at(app, "16:10")
    app.do("meal_end", at="2026-10-19T15:00")  # the Mac's "ended at", to the minute: as said, not forgotten
    assert meal(app)["end_utc"].startswith("2026-10-19T19:00")


def test_a_sleep_tap_and_a_nap_count_from_their_taps(app: App) -> None:
    at(app, "13:30")
    app.do("nap_start", at="2026-10-19T13:10:20")
    assert app.table("naps")[-1]["start_utc"].startswith("2026-10-19T17:10")
    at(app, "22:30")
    app.do("sleep_mark", kind="done", at="2026-10-19T22:00:00")
    assert any(r["at_utc"].startswith("2026-10-20T02:00") for r in app.table("sleep_marks"))
