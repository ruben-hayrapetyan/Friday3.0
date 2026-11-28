"""Work planned exactly as long as it is, on the days past the plan's fine week too (28 Nov, the random pace tests: a
1-hour step under "Toward the end" was planned 45 minutes on a Friday and 30 on the Monday, 1 h 15 m in all). Past
the fine week the plan's slots are half hours, and the engine lets a 15-minute remainder take a whole one (W4); the
saved block now ends where the work does (planner/assemble.py coarse_overshoot). From Monday 19 Oct 2026, 9am, with
seven fine days of fourteen: the 26th on is coarse."""

from pathlib import Path

import pytest

from friday.core.time import format_utc, parse_utc
from friday.planner.service import replan
from tests.commands.helpers import App, new_app
from tests.commands.test_project_pace import planned


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=14)


def sessions(app: App, item: int) -> list[tuple[int, int]]:
    return sorted((s, e) for i, s, e in planned(app) if i == item)


@pytest.mark.parametrize("minutes", [15, 45, 75, 105, 135])
def test_a_to_do_on_the_coarse_days_is_planned_as_long_as_it_is(app: App, minutes: int) -> None:
    made = app.do("add", title="Read", duration_min=minutes, release="2026-10-27T09:00", due="2026-10-29T17:00")
    replan(app.conn, app.now_utc)
    found = sessions(app, made["item"]["id"])
    assert sum(e - s for s, e in found) == minutes, [(format_utc(s), e - s) for s, e in found]


@pytest.mark.parametrize("minutes", [30, 60, 120])
def test_whole_half_hours_are_untouched(app: App, minutes: int) -> None:
    made = app.do("add", title="Read", duration_min=minutes, release="2026-10-27T09:00", due="2026-10-29T17:00")
    replan(app.conn, app.now_utc)
    found = sessions(app, made["item"]["id"])
    assert sum(e - s for s, e in found) == minutes
    assert all((e - s) % 30 == 0 for s, e in found)


@pytest.mark.parametrize("pace", ["front", "linear", "back"])
def test_the_reported_project_under_each_pace(app: App, pace: str) -> None:
    """Three steps (3 h, 1 h, 2 h) due Monday the 26th at 5pm, the last not waiting: each planned exactly its length."""
    made = app.do("add", title="Lab report", preset="Project", due="2026-10-26T17:00", firmness="hard")["item"]["id"]
    ids = [app.do("add", title=f"Part {n}", preset="Assignment", duration_min=m, parent_id=made)["item"]["id"]
           for n, m in enumerate([180, 60, 120])]  # fmt: skip
    app.do("step_any_time", id=ids[2], any_time=True)
    app.do("project_set", id=made, pacing=pace)
    replan(app.conn, app.now_utc)
    for step, minutes in zip(ids, [180, 60, 120], strict=True):
        found = sessions(app, step)
        assert sum(e - s for s, e in found) == minutes, (pace, [(format_utc(s), e - s) for s, e in found])
        assert found[-1][1] <= parse_utc("2026-10-26T21:00Z")  # 5pm in New York


def test_only_the_last_coarse_session_is_trimmed_and_never_to_nothing(app: App) -> None:
    """A 75-minute to-do split over coarse days: what's planned adds up to 75, every session at least 15 minutes,
    and only one session isn't a whole half hour."""
    made = app.do("add", title="Write", duration_min=75, release="2026-10-27T09:00", due="2026-11-01T17:00")
    app.do("add", title="Busy", duration_min=600, release="2026-10-27T09:00", due="2026-10-27T23:00")
    replan(app.conn, app.now_utc)
    found = sessions(app, made["item"]["id"])
    assert sum(e - s for s, e in found) == 75
    assert all(e - s >= 15 for s, e in found)
    assert sum((e - s) % 30 != 0 for s, e in found) == 1


class HalfHours:
    """Two 15-minute slots (0-15, 15-30), then two half hours (30-60, 60-90)."""

    start = [0, 15, 30, 60]
    end = [15, 30, 60, 90]
    units = [1, 1, 2, 2]

    def slots_in(self, lo: int, hi: int) -> list[int]:
        return [s for s in range(4) if self.start[s] >= lo and self.end[s] <= hi]

    def slots_overlapping(self, lo: int, hi: int) -> list[int]:
        return [s for s in range(4) if self.start[s] < hi and self.end[s] > lo]


@pytest.mark.parametrize(
    ("lo", "hi", "slots"),
    [
        (30, 45, [2]),  # a 15-minute remainder saved in a half-hour slot holds that slot
        (0, 45, [0, 1, 2]),  # a block running into one, trimmed there
        (30, 90, [2, 3]),  # whole half hours, as before
        (45, 60, []),  # one ending a half hour without starting it holds nothing new
        (0, 15, [0]),  # fine slots, as before
    ],
)
def test_a_saved_block_holds_the_slots_it_was_planned_in(lo: int, hi: int, slots: list[int]) -> None:
    from friday.planner.build import held

    assert sorted(held(HalfHours(), lo, hi)) == slots


def test_a_trimmed_session_stays_put_when_the_plan_is_made_again(app: App) -> None:
    made = app.do("add", title="Read", duration_min=45, release="2026-10-27T09:00", due="2026-10-29T17:00")
    replan(app.conn, app.now_utc)
    before = sessions(app, made["item"]["id"])
    app.at("2026-10-19T09:20")
    replan(app.conn, app.now_utc)
    assert sessions(app, made["item"]["id"]) == before
