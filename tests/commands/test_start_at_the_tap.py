"""A Start counted from when you tapped it, not from when it reached Friday (18 Dec, the audit for "every action
instant": the phone never sent the time of a tap, so a Start made while the Mac slept, or iCloud was slow, was timed
from when the Mac got it). `start` takes `at`, the tap's local time to the second, and counts from then, however soon
it came (24 Dec, the user's answer: "always count from the tap"; within the minute it was from now). A time you chose,
to the minute, is never later than now, nor more than a day back; a tap is taken however late it comes (23 Dec,
test_late_taps.py). A scratch Friday on Monday 19 October 2026, 9am."""

from pathlib import Path

import pytest

from friday.core.items import FieldError
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def essay(app: App) -> int:
    return app.do("add", text="essay due fri 5pm ~3h")["item"]["id"]


def timer_start(app: App) -> str:
    return app.table("timer")[0]["start_utc"]


def test_a_start_that_came_late_counts_from_the_tap(app: App) -> None:
    item = essay(app)
    out = app.do("start", id=item, at="2026-10-19T08:50:12")  # tapped ten minutes before it came
    assert timer_start(app) == "2026-10-19T12:50:12Z"  # 8:50:12am New York, to the second
    assert out["started"] == "2026-10-19T08:50" and app.do("status")["timer"]["started"] == "2026-10-19T08:50"
    app.do("stop")
    assert app.do("item", id=item)["item"]["done_min"] == 10


def test_a_start_that_came_at_once_counts_from_the_tap_too(app: App) -> None:
    item = essay(app)
    app.do("start", id=item, at="2026-10-19T08:59:30")  # half a minute before it came
    assert timer_start(app) == "2026-10-19T12:59:30Z"


def test_a_start_alongside_counts_from_its_own_tap(app: App) -> None:
    first, second = essay(app), app.do("add", text="laundry ~1h")["item"]["id"]
    app.do("start", id=first)
    app.do("start", id=second, alongside=True, at="2026-10-19T08:55")
    started = {r["item_id"]: r["start_utc"][:16] for r in app.table("timer")}
    assert started == {first: "2026-10-19T13:00", second: "2026-10-19T12:55"}


@pytest.mark.parametrize(("at", "said"), [
    ("2026-10-19T09:30", "later than now"),
    ("2026-10-18T08:00", "more than a day ago"),
])  # fmt: skip
def test_a_tap_later_than_now_or_days_ago_is_refused(app: App, at: str, said: str) -> None:
    with pytest.raises(FieldError, match=said):
        app.do("start", id=essay(app), at=at)


def test_a_stop_that_came_late_ends_at_the_tap(app: App) -> None:
    item = essay(app)
    app.do("start", id=item)
    app.at("2026-10-19T09:40")
    app.do("stop", at="2026-10-19T09:30:10")  # tapped ten minutes before it came
    assert app.do("item", id=item)["item"]["done_min"] == 30


def test_a_stop_that_came_at_once_ends_at_the_tap_too(app: App) -> None:
    item = essay(app)
    app.do("start", id=item)
    app.at("2026-10-19T09:40")
    app.do("stop", at="2026-10-19T09:39:10")  # fifty seconds before it came
    assert app.do("item", id=item)["item"]["done_min"] == 39


def test_a_stop_said_by_the_minute_still_counts_to_it(app: App) -> None:
    """The Mac's "Forgot to stop?": a time you choose, to the minute, as before."""
    item = essay(app)
    app.do("start", id=item)
    app.at("2026-10-19T09:40")
    app.do("stop", at="2026-10-19T09:15")
    assert app.do("item", id=item)["item"]["done_min"] == 15
