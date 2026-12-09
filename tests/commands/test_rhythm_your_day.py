"""An ongoing project's rhythm is at most a piece a day, your day: from its day start to the next, as the planner
counts it (8 Dec, found in the gate: the system test read two hours on a Saturday and failed, run at 4:55pm). Kept up
3pm to 7am, a 3-hour week in three pieces had Friday night's at 12am Saturday and Saturday's at 4:30pm, an hour on
each of two days; the test had grouped them by the calendar's date. Replayed at that minute on Friday's own defaults
(`fridayd init`), and at hours across two days, the planner never puts more than a piece on one of your days."""

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from friday.core.db import connect
from friday.core.time import parse_local, to_utc
from friday.planner.service import replan
from friday.server.main import initialize
from tests.commands.helpers import TZ, App
from tests.system.test_ongoing_pipeline import minutes_by_day

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def sketching(tmp_path: Path, now: str) -> tuple[App, list[dict]]:
    """The system test's own Friday at `now`: kept awake from 14 hours on (its awake()), Sketching 3 h a week in 3."""
    initialize(tmp_path / "friday.db", TZ, "23:30", "07:30", 60)
    app = App(connect(tmp_path / "friday.db"), to_utc(parse_local(now), TZ))
    at = datetime.fromisoformat(now)
    bed = at + timedelta(minutes=(-at.minute) % 15, hours=14)
    sleep = {"bedtime": bed.strftime("%H:%M"), "wake": (bed + timedelta(hours=8)).strftime("%H:%M"), "margin_min": 0}
    app.do("settings_set", key="sleep", value=dict.fromkeys(WEEKDAYS, sleep))
    app.do("settings_set", key="engine", value=app.do("settings")["engine"] | {"chains": 2})  # not this machine's count
    made = app.do("ongoing_add", title="Sketching", hours_per_week=3)
    app.do("ongoing_set", id=made["id"], rhythm_days=3)
    week = next(o for o in app.do("ongoing_projects") if o["title"] == "Sketching")["week"]["item_id"]
    replan(app.conn, app.now_utc)
    return app, app.do("item", id=week)["blocks"]


def day_start(app: App) -> str:
    return app.do("settings")["time"]["day_start"]


def test_the_found_case_two_pieces_on_one_date_are_an_hour_on_each_of_two_of_your_days(tmp_path: Path) -> None:
    app, blocks = sketching(tmp_path, "2026-12-08T16:55")
    dates = [b["start"][:10] for b in blocks]
    days = minutes_by_day(blocks, day_start(app))
    assert len(blocks) >= 2 and all(minutes <= 60 for minutes in days.values()), days
    if len(set(dates)) < len(dates):  # the found case: two on one date, as on 8 Dec (Saturday the 12th)
        assert len(days) == len(blocks)


@pytest.mark.parametrize("hour", range(0, 48, 4))
def test_never_more_than_a_piece_on_one_of_your_days_whatever_the_hour(tmp_path: Path, hour: int) -> None:
    now = (datetime(2026, 12, 8, 0, 55) + timedelta(hours=hour)).strftime("%Y-%m-%dT%H:%M")
    app, blocks = sketching(tmp_path, now)
    days = minutes_by_day(blocks, day_start(app))
    assert blocks and all(minutes <= 60 for minutes in days.values()), (now, days)
