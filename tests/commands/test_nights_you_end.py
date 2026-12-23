"""23 Dec, the audit: "Going to bed" and "Done with work" end the night they're tapped in, whichever side of 4am, when
Friday's day starts, the tap or the plan falls. Tapped after 4 (a bedtime of 4:30am) it wasn't seen, and work was
planned right after it; and just before 4 the plan already begins in the new day, whose own night it was then taken to
end, so the whole next day was emptied."""

from pathlib import Path

import pytest

from friday.core.time import parse_local, to_utc
from friday.planner.build import build_problem
from friday.planner.prepare import build_input
from friday.planner.service import replan
from friday.planner.snapshot import take_snapshot
from tests.commands.helpers import TZ, App, new_app

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)  # Monday 19 Oct 2026, 9am


def sleeps(app: App, bedtime: str, wake: str) -> None:
    app.do("settings_set", key="sleep", value={d: {"bedtime": bedtime, "wake": wake, "margin_min": 60} for d in DAYS})
    app.do("settings_set", key="sleep_tracking", value={"on": True})


def utc(local: str) -> int:
    return to_utc(parse_local(local), TZ)


def first_open(app: App) -> int:
    """The first quarter hour open to work, as the planner sees it now."""
    problem = build_problem(build_input(take_snapshot(app.conn, app.now_utc)))
    return next(int(problem.grid.start[s]) for s in range(problem.grid.S) if not problem.core[s])


@pytest.mark.parametrize("kind", ["bed", "done"])
@pytest.mark.parametrize("at", ["03:30", "03:50", "03:59", "04:00", "04:20"])
def test_a_tap_ends_that_night_and_no_more(app: App, kind: str, at: str) -> None:
    sleeps(app, "04:30", "12:30")
    app.at(f"2026-10-20T{at}").do("sleep_mark", kind=kind)
    assert first_open(app) == utc("2026-10-20T12:30")


@pytest.mark.parametrize("now", ["03:40", "03:50", "04:10", "06:00"])
def test_an_ordinary_nights_tap_too_whenever_friday_plans_in_it(app: App, now: str) -> None:
    sleeps(app, "23:30", "07:30")
    app.at("2026-10-19T23:10").do("sleep_mark", kind="bed")
    app.at(f"2026-10-20T{now}")
    assert first_open(app) == utc("2026-10-20T07:30")


def test_going_to_bed_just_before_four_leaves_the_next_day_its_work(app: App) -> None:
    sleeps(app, "23:30", "07:30")
    essay = app.do("add", title="Essay", duration_min=360, due="2026-10-21T21:00", firmness="hard")["item"]["id"]
    app.at("2026-10-21T03:50").do("sleep_mark", kind="bed")
    replan(app.conn, app.now_utc)
    plan = app.do("plan", start="2026-10-21T04:00", end="2026-10-23T00:00")
    assert {b["start"][:10] for b in plan["blocks"] if b["item_id"] == essay} == {"2026-10-21"}
    assert not app.do("status")["late"]


def test_once_youre_up_last_nights_tap_ends_nothing_more(app: App) -> None:
    sleeps(app, "04:30", "12:30")
    app.at("2026-10-20T04:20").do("sleep_mark", kind="bed")
    app.at("2026-10-20T10:00").do("sleep_mark", kind="up")
    app.at("2026-10-20T10:10")
    assert first_open(app) < utc("2026-10-20T12:30")
    assert take_snapshot(app.conn, app.now_utc).sleep.done_utc is None  # type: ignore[union-attr]


def test_with_no_up_tapped_the_morning_is_still_yours(app: App) -> None:
    """Past the time you wake, last night's tap says nothing of today: what was planned this morning did happen."""
    sleeps(app, "23:30", "07:30")
    app.at("2026-10-19T23:10").do("sleep_mark", kind="bed")
    app.at("2026-10-20T10:00")
    assert take_snapshot(app.conn, app.now_utc).sleep.done_utc is None  # type: ignore[union-attr]
    assert first_open(app) == utc("2026-10-20T10:00")
