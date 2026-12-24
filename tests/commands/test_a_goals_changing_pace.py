"""24 Dec, the audit: a week at two paces, through real plans (the amount itself: tests/engine/test_a_goals_pace.py).
Guitar, 10 hours a week. With a Push set for Sunday only and 12 hours done by then, 8 more were planned on Sunday; with
the weekend at Easy, a week asking for 7 hours planned nothing more on Friday with 6 done."""

from pathlib import Path

import pytest

from friday.core.time import format_utc, parse_utc
from friday.planner.service import replan
from friday.planner.store import current_plan
from tests.commands.helpers import App, new_app


def week_at(tmp_path: Path, now: str, done: int, **weekly: str) -> App:
    """Guitar's week from Monday 14 Dec with some weekdays at a pace of their own, `done` hours in it, at `now`."""
    app = new_app(tmp_path, now="2026-12-14T08:00", horizon_days=14)
    app.do("settings_set", key="pace", value={"weekly": weekly})
    app.do("ongoing_add", title="Guitar", hours_per_week=10, carry=0)
    app.at(now)
    for k in range(done):
        app.do("log", id=card(app)["week"]["item_id"], start=f"2026-12-{14 + k // 5}T{10 + k % 5}:00",
               end=f"2026-12-{14 + k // 5}T{11 + k % 5}:00")  # fmt: skip
    replan(app.conn, app.now_utc)
    return app


def card(app: App) -> dict:
    return app.do("ongoing_projects")[0]


def planned(app: App) -> int:
    """Minutes planned of this week's Guitar from now on."""
    found = app.conn.execute(
        "SELECT start_utc, end_utc FROM blocks WHERE plan_id = ? AND item_id = ? AND end_utc > ?",
        [current_plan(app.conn)["id"], card(app)["week"]["item_id"], format_utc(app.now_utc)],
    ).fetchall()
    return sum(parse_utc(b) - parse_utc(a) for a, b in found)


def test_a_push_on_the_last_day_doesnt_double_a_week_already_done(tmp_path: Path) -> None:
    app = week_at(tmp_path, "2026-12-20T09:30", 12, sun="Push")
    assert planned(app) == 0  # the week asks for 11.4


def test_an_easy_weekend_doesnt_end_the_week_on_friday(tmp_path: Path) -> None:
    app = week_at(tmp_path, "2026-12-18T09:00", 6, sat="Easy", sun="Easy")
    assert planned(app) == pytest.approx(68, abs=30)  # 7.1 hours asked for, 6 done


def test_easy_days_gone_by_stay_easy(tmp_path: Path) -> None:
    app = week_at(tmp_path, "2026-12-19T09:30", 3, **dict.fromkeys(("mon", "tue", "wed", "thu", "fri"), "Easy"))
    assert planned(app) == 0  # 2.9 hours asked for all week; on Saturday it was all 10


@pytest.mark.parametrize("now", ["2026-12-14T08:00", "2026-12-17T08:00", "2026-12-20T08:00"])
def test_the_card_says_the_hours_the_plan_goes_by(tmp_path: Path, now: str) -> None:
    """The Ongoing card's "this week at your pace" went by the pace of the day you looked."""
    app = week_at(tmp_path, now, 0, sun="Push")
    assert card(app)["aim_min"] == round(600 * 8 / 7)
