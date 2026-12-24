"""What fits a stretch of time you selected (23 Dec, the audit): "Show what fits" for Friday 3 to 4pm listed what fits
now, a paper due Wednesday with it, and left out what can only start on Friday. Wednesday 23 December 2026, 10am."""

from pathlib import Path

import pytest

from friday.core.items import FieldError
from friday.planner.service import replan
from tests.commands.helpers import App, new_app

FRIDAY = "2026-12-25T15:00"


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path, now="2026-12-23T10:00")
    app.do("add", title="Due today", duration_min=60, due="2026-12-23T14:00")
    app.do("add", title="An hour, due Friday at 3:30", duration_min=60, due="2026-12-25T15:30")
    app.do("add", title="Half an hour, due Friday at 3:30", duration_min=30, due="2026-12-25T15:30")
    app.do("add", title="From Friday", duration_min=60, release="2026-12-25T09:00", due="2026-12-29T17:00")
    app.do("add", title="Essay", duration_min=240, due="2026-12-29T17:00")
    replan(app.conn, app.now_utc)
    return app


def titles(app: App, **asked: object) -> set[str]:
    return {f["title"] for f in app.do("fits", **asked)}


def test_now_is_what_fits_now(app: App) -> None:
    due_friday = {"An hour, due Friday at 3:30", "Half an hour, due Friday at 3:30"}
    assert titles(app, minutes=60) == {"Due today", "Essay"} | due_friday


def test_a_time_later_on_is_what_fits_then(app: App) -> None:
    # what's due before it's done would be late, and what can start by then can be done
    assert titles(app, minutes=60, start=FRIDAY) == {"From Friday", "Essay", "Half an hour, due Friday at 3:30"}


def test_whatever_fits_can_be_pinned_there_and_is_planned_there(app: App) -> None:
    for found in app.do("fits", minutes=60, start=FRIDAY):
        app.do("pin", id=found["item_id"], start=FRIDAY, end="2026-12-25T16:00", kind="preferred")
        assert app.do("status")["late_items"] == []
        app.do("unpin", id=found["item_id"])


def test_overdue_work_can_still_be_done_then(app: App) -> None:
    app.do("add", title="Overdue reading", duration_min=30, due="2026-12-22T17:00", firmness="soft")
    assert "Overdue reading" in titles(app, minutes=60, start=FRIDAY)


def test_a_time_that_is_over_or_past_the_plan_fits_nothing(app: App) -> None:
    assert titles(app, minutes=60, start="2026-12-23T08:00") == set()
    assert titles(app, minutes=60, start="2027-03-01T15:00") == set()


def test_a_start_that_isnt_a_time_is_said(app: App) -> None:
    with pytest.raises(FieldError) as refused:
        app.do("fits", minutes=60, start="fridayish")
    assert refused.value.field == "start"


# 24 Dec, the audit: with something already overdue


def test_overdue_work_doesnt_hide_what_another_deadline_would_lose(tmp_path: Path) -> None:
    """Lab needs 3 to 5pm once the overdue report has the morning: a novel at 3 makes it an hour late, though the
    report is two days late either way. Only the worst lateness was compared."""
    app = new_app(tmp_path, now="2026-12-23T10:00")
    app.do("add", title="Class", when="fixed", start="2026-12-23T11:00", end="2026-12-23T15:00")
    app.do("add", title="Lab", duration_min=120, due="2026-12-23T17:00", firmness="hard")
    app.do("add", title="Overdue report", duration_min=60, due="2026-12-21T17:00", firmness="hard")
    app.do("add", title="Novel", duration_min=60)
    replan(app.conn, app.now_utc)
    # the report there leaves the lab the morning
    assert titles(app, minutes=60, start="2026-12-23T15:00") == {"Lab", "Overdue report"}
    assert "Novel" in titles(app, minutes=60, start="2026-12-23T18:00")  # after both, it costs neither anything


# 24 Dec, the audit: a time that has begun


def test_a_time_under_way_is_what_fits_in_the_rest_of_it(app: App) -> None:
    """At 10:07 a drag over 10 to 11 begins at 10: nothing fitted, "without something going late"."""
    app.at("2026-12-23T10:07")
    assert titles(app, minutes=60, start="2026-12-23T10:00") == titles(app, minutes=53)
    assert {f["minutes"] for f in app.do("fits", minutes=60, start="2026-12-23T10:00")} <= {30, 45, 53}
    assert titles(app, minutes=60, start="2026-12-23T09:07") == set()  # over as this minute begins


# 24 Dec, the audit: a side project's day is the one you asked about


def test_a_side_project_fits_a_later_day_whatever_today_has_had(app: App) -> None:
    app.do("add", title="Novel", preset="Side project", daily_ceiling_min=60)
    novel = next(i["id"] for i in app.do("items") if i["title"] == "Novel")
    replan(app.conn, app.now_utc)
    assert "Novel" in titles(app, minutes=60, start=FRIDAY)
    app.do("log", id=novel, start="2026-12-23T08:30", end="2026-12-23T09:30")
    replan(app.conn, app.now_utc)
    assert "Novel" in titles(app, minutes=60, start=FRIDAY)
    assert "Novel" not in titles(app, minutes=60)  # today's hour is done


def test_a_side_project_goes_by_that_days_pace(app: App) -> None:
    app.do("add", title="Novel", preset="Side project", daily_ceiling_min=60)
    app.do("pace", growth=0, for_days=1)
    replan(app.conn, app.now_utc)
    assert "Novel" in titles(app, minutes=60, start=FRIDAY) and "Novel" not in titles(app, minutes=60)
    app.do("pace", growth=1, for_days=1)
    app.do("pace", growth=0, for_days=3)
    replan(app.conn, app.now_utc)
    assert "Novel" not in titles(app, minutes=60, start=FRIDAY)
