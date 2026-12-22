"""A phone's tap that seems later than now counts from now, never refused (19 Dec, the iPhone harness: Start, a nap and
Pause were refused "that's later than now", and the phone took them back). A tap's time is the phone's clock, to the
second; the Mac's runs a little apart, and a test world's moves in whole minutes, so a tap late in a minute looked up to
59 seconds ahead. Ahead means the clocks differ, not that you tapped in the future: it's now. A time you chose, to the
minute, later than now is still refused. A scratch Friday on Monday 19 October 2026, 9am, New York."""

from pathlib import Path

import pytest

from friday.core.items import FieldError
from friday.core.time import parse_local, to_utc
from tests.commands.helpers import TZ, App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path)
    app.do("settings_set", key="meal_tracking", value={"on": True})
    app.do("settings_set", key="sleep_tracking", value={"on": True})
    return app


def at(app: App, local: str) -> None:
    app.now_utc = to_utc(parse_local(f"2026-10-19T{local}"), TZ)


def essay(app: App) -> int:
    return app.do("add", text="essay due fri 5pm ~3h")["item"]["id"]


@pytest.mark.parametrize("ahead", ["2026-10-19T09:00:59", "2026-10-19T09:03:10"])
def test_a_start_tapped_ahead_of_the_macs_clock_starts_now(app: App, ahead: str) -> None:
    item = essay(app)
    app.do("start", id=item, at=ahead)
    assert app.table("timer")[0]["start_utc"].startswith("2026-10-19T13:00")  # 9am New York: now


def test_a_stop_tapped_ahead_ends_now(app: App) -> None:
    item = essay(app)
    app.do("start", id=item)
    at(app, "09:40")
    app.do("stop", at="2026-10-19T09:40:45")
    assert app.do("item", id=item)["item"]["done_min"] == 40


def test_meals_naps_and_sleep_tapped_ahead_are_now(app: App) -> None:
    at(app, "12:00")
    app.do("meal_start", kind="lunch", at="2026-10-19T12:00:50")
    assert app.table("meals")[-1]["start_utc"].startswith("2026-10-19T16:00")
    at(app, "12:30")
    app.do("meal_end", at="2026-10-19T12:31:05")
    assert app.table("meals")[-1]["end_utc"].startswith("2026-10-19T16:30")
    at(app, "13:30")
    app.do("nap_start", at="2026-10-19T13:30:40")
    assert app.table("naps")[-1]["start_utc"].startswith("2026-10-19T17:30")
    at(app, "22:00")
    app.do("sleep_mark", kind="done", at="2026-10-19T22:00:30")
    assert any(r["at_utc"].startswith("2026-10-20T02:00") for r in app.table("sleep_marks"))


@pytest.mark.parametrize(("command", "fields"), [
    ("start", {"at": "2026-10-19T09:30"}),
    ("meal_start", {"kind": "lunch", "at": "2026-10-19T09:30"}),
])  # fmt: skip
def test_a_time_you_chose_later_than_now_is_still_refused(app: App, command: str, fields: dict) -> None:
    extra = {"id": essay(app)} if command == "start" else {}
    with pytest.raises(FieldError, match="later than now"):
        app.do(command, **extra, **fields)
