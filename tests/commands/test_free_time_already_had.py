"""24 Dec, the audit: an evening or a weekend day kept partly free counts the free time you've already had. Friday keeps
2 hours of a weekday evening and 4 of a weekend day free: with an essay from 8pm, the evening before it free since you
got home, the plan cut the essay as the evening passed and moved it to another day by 8 o'clock, though the two hours
had been had. Today's hours were counted from now on alone."""

from pathlib import Path

import pytest

from friday.core.time import format_local, parse_utc, to_local
from friday.engine.rules.measures import Reserve
from friday.planner.service import replan
from friday.planner.snapshot import take_snapshot
from friday.planner.solve import prepared_problem
from friday.planner.store import current_plan
from tests.commands.helpers import SLEEP, TZ, App, new_app


def tonight(app: App, day: str) -> list[tuple[str, int]]:
    """Today's blocks in a new plan: local start and minutes."""
    replan(app.conn, app.now_utc)
    found = app.conn.execute(
        "SELECT start_utc, end_utc FROM blocks WHERE plan_id = ? ORDER BY start_utc", [current_plan(app.conn)["id"]]
    ).fetchall()
    said = [(format_local(to_local(parse_utc(a), TZ))[:16], parse_utc(b) - parse_utc(a)) for a, b in found]
    return [(start[11:], minutes) for start, minutes in said if start.startswith(day)]


def monday(tmp_path: Path) -> App:
    """Monday 14 Dec, 5:30pm: classes until then every day, and a 2-hour essay that can start at 8pm."""
    app = new_app(tmp_path, now="2026-12-14T17:30")
    for day in range(14, 19):
        app.do("add", title="Class", when="fixed", start=f"2026-12-{day}T08:30", end=f"2026-12-{day}T17:30")
    app.do("add", title="Essay", duration_min=120, release="2026-12-14T20:00", due="2026-12-17T23:00")
    return app


def saturday(tmp_path: Path) -> App:
    app = new_app(tmp_path, now="2026-12-19T10:00")
    app.do("add", title="Essay", duration_min=120, release="2026-12-19T19:30", due="2026-12-22T23:00")
    return app


def test_the_evenings_work_stays_as_the_evening_passes(tmp_path: Path) -> None:
    app = monday(tmp_path)
    assert tonight(app, "2026-12-14") == [("20:00", 120)]
    for time in ("18:30", "19:30", "19:45", "20:00"):
        app.at(f"2026-12-14T{time}")
        assert tonight(app, "2026-12-14") == [("20:00", 120)], time


def test_a_saturdays_work_stays_as_the_day_passes(tmp_path: Path) -> None:
    app = saturday(tmp_path)
    assert tonight(app, "2026-12-19") == [("19:30", 120)]
    for time in ("15:00", "17:30", "19:00", "19:30"):
        app.at(f"2026-12-19T{time}")
        assert tonight(app, "2026-12-19") == [("19:30", 120)], time


def still_asked(app: App) -> int:
    """The quarter hours tonight's rule still keeps free: the evening's free time less the work it lets in."""
    problem = prepared_problem(take_snapshot(app.conn, app.now_utc))[1]
    kept = [r.free_still(0) for r in problem.rules if isinstance(r, Reserve) and r.on(problem.grid.slots[0].weekday)]
    [units] = kept
    return units


@pytest.mark.parametrize(
    "filled, still",
    [
        ({}, 0),  # home since 5:30pm: 2 hours of the evening's free time had by 8
        ({"add": {"title": "Dinner out", "when": "fixed", "start": "2026-12-14T18:00", "end": "2026-12-14T19:30"}}, 6),
        ({"log": {"id": "essay", "start": "2026-12-14T18:00", "end": "2026-12-14T19:00"}}, 4),
        ({"log": {"id": "essay", "start": "2026-12-14T18:00", "end": "2026-12-14T19:55"}}, 8),
    ],
    ids=["nothing", "an event", "an hour of work", "work all along"],
)
def test_time_that_wasnt_free_isnt_counted_as_had(tmp_path: Path, filled: dict, still: int) -> None:
    """The rule keeps 2 hours from 6pm (core/settings.py): what an event or work took of the evening wasn't free."""
    app = monday(tmp_path)
    essay = next(i["id"] for i in app.table("items") if i["title"] == "Essay")
    app.at("2026-12-14T20:00")
    for command, given in filled.items():
        app.do(command, **{k: essay if v == "essay" else v for k, v in given.items()})
    assert still_asked(app) == still


def test_hours_asleep_arent_free_time_had(tmp_path: Path) -> None:
    """A weekend day's 4 hours count from 10am; up at noon, only the time since then was yours."""
    app = new_app(tmp_path, now="2026-12-19T12:30")
    late = {"bedtime": "02:00", "wake": "12:00", "margin_min": 60}
    app.do("settings_set", key="sleep", value=SLEEP | {"sat": late, "sun": late})
    app.do("add", title="Essay", duration_min=120, due="2026-12-22T23:00")
    assert still_asked(app) == 14
