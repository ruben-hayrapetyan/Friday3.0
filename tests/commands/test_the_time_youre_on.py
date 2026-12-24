"""24 Dec, the audit: what you're timing has the time you're in, whatever was planned there and whichever to-do you made
first. The plan is made as people's Fridays make it (the engine's own settings, three chains), Monday 2026-10-19."""

from pathlib import Path

import pytest

from friday.planner.prepare import timer_hold
from friday.planner.service import replan
from friday.planner.snapshot import take_snapshot
from friday.planner.solve import prepared_problem
from tests.commands.helpers import App, new_app

DAY = "2026-10-19"


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path, horizon_days=14)
    app.do("settings_set", key="engine", value={"chains": 3})
    return app


def add(app: App, title: str, minutes: int, due: str, **more) -> int:
    return app.do("add", title=title, duration_min=minutes, due=due, **more)["item"]["id"]


def planned(app: App, item_id: int) -> list[tuple[str, str]]:
    """Its blocks still ahead or on now, in order."""
    blocks = app.do("plan", start=f"{DAY}T00:00", end="2026-11-02T00:00")["blocks"]
    now = app.local_now()
    return sorted((b["start"], b["end"]) for b in blocks if b["item_id"] == item_id and b["end"] > now)


def on(app: App, clock: str) -> set[str]:
    """What the plan has at that time today."""
    at = f"{DAY}T{clock}"
    blocks = app.do("plan", start=f"{DAY}T00:00", end="2026-10-20T00:00")["blocks"]
    return {b["title"] for b in blocks if b["start"] <= at < b["end"]}


# The one planned for now, made before or after it


@pytest.mark.parametrize("first", [True, False], ids=["made first", "made last"])
def test_it_wins_the_time_from_what_was_planned_there(app: App, first: bool) -> None:
    """The newer to-do of the two kept the time: they were written in the order they were made, the last one winning."""
    sets = lambda: [add(app, f"Problem set {k}", 120, f"{DAY}T22:00", preset="Assignment") for k in (1, 2)]  # noqa: E731
    essay = None if not first else add(app, "Essay", 120, "2026-10-21T20:00", preset="Assignment")
    sets()
    essay = essay or add(app, "Essay", 120, "2026-10-21T20:00", preset="Assignment")
    replan(app.conn, app.now_utc)
    app.at(f"{DAY}T09:50").do("start", id=essay)
    for clock in ("09:50", "10:05"):
        app.at(f"{DAY}T{clock}")
        replan(app.conn, app.now_utc)
        assert on(app, "10:15") == {"Essay"}, (clock, planned(app, essay))


@pytest.mark.parametrize("hours", [2, 3, 4])
def test_it_is_held_with_a_long_problem_set_due_today(app: App, hours: int) -> None:
    """Both fit by their dues, the essay now and the problem set after it: with 3 hours of it, the search never found
    that plan, though it is the better one."""
    essay = add(app, "Essay", 60, "2026-10-20T23:00", firmness="hard")
    other = add(app, "Problem set", hours * 60, f"{DAY}T17:00", firmness="hard")
    replan(app.conn, app.now_utc)
    app.do("start", id=essay)
    app.at(f"{DAY}T09:20")
    replan(app.conn, app.now_utc)
    assert planned(app, essay)[0][0] <= f"{DAY}T09:30", (planned(app, essay), planned(app, other))
    assert on(app, "09:45") == {"Essay"}
    assert planned(app, other)[-1][1] <= f"{DAY}T17:00"


# A to-do done in one go, with a class before it could be finished


@pytest.mark.parametrize("minutes", [60, 120])
def test_an_errand_is_held_until_the_class_and_the_rest_is_one_piece(app: App, minutes: int) -> None:
    app.do("add", title="Lecture", preset="Class", start=f"{DAY}T10:15", end=f"{DAY}T11:15")
    add(app, "Call the bank", 30, f"{DAY}T18:00", preset="Task")
    errand = add(app, "Errand", minutes, "2026-10-20T20:00", preset="Errand")
    replan(app.conn, app.now_utc)
    app.at(f"{DAY}T09:20").do("start", id=errand)
    replan(app.conn, app.now_utc)
    now, *rest = planned(app, errand)
    assert now[0] <= f"{DAY}T09:30" and now[1] <= f"{DAY}T10:15", (now, rest)
    assert len(rest) == 1, rest  # what's left of it is done in one go
    assert on(app, "09:45") == {"Errand"}


def test_an_errand_that_fits_before_the_class_stays_whole(app: App) -> None:
    app.do("add", title="Lecture", preset="Class", start=f"{DAY}T10:45", end=f"{DAY}T11:45")
    errand = add(app, "Errand", 60, "2026-10-20T20:00", preset="Errand")
    replan(app.conn, app.now_utc)
    app.at(f"{DAY}T09:20").do("start", id=errand)
    replan(app.conn, app.now_utc)
    assert len(planned(app, errand)) == 1, planned(app, errand)
    assert on(app, "09:45") == {"Errand"}


# Something that runs by itself, started beside it


def test_the_laundry_started_beside_it_doesnt_take_its_hold(app: App) -> None:
    laundry = add(app, "Laundry", 120, f"{DAY}T22:00", background=True)
    essay = add(app, "Essay", 60, "2026-10-20T23:00", firmness="hard")
    add(app, "Other", 240, f"{DAY}T17:00", firmness="hard")
    app.do("start", id=essay)
    app.at(f"{DAY}T09:30").do("start", id=laundry, alongside=True)
    for clock in ("09:40", "10:20"):  # at 10:20 more than its hour is done, and it's still being timed
        app.at(f"{DAY}T{clock}")
        snap = take_snapshot(app.conn, app.now_utc)
        hold = timer_hold(snap)
        assert hold is not None and hold[0] == essay
        item = prepared_problem(snap)[1].items.get(f"item:{essay}")
        assert item is not None and item.need > 0 and item.held, clock


def test_with_only_the_laundry_running_nothing_is_held(app: App) -> None:
    laundry = add(app, "Laundry", 120, f"{DAY}T22:00", background=True)
    app.do("start", id=laundry)
    app.at(f"{DAY}T09:30")
    snap = take_snapshot(app.conn, app.now_utc)
    assert timer_hold(snap) is None
    assert f"item:{laundry}" not in prepared_problem(snap)[1].items  # begun, nothing more of it is yours to plan


def test_two_timed_together_both_have_time_left(app: App) -> None:
    """Read beside the podcast, both past their time: each is still going, whichever you started last."""
    read = add(app, "Read", 30, "2026-10-20T23:00")
    podcast = add(app, "Podcast", 30, "2026-10-20T23:00")
    app.do("start", id=read)
    app.do("start", id=podcast, alongside=True)
    app.at(f"{DAY}T10:00")
    items = prepared_problem(take_snapshot(app.conn, app.now_utc))[1].items
    assert items[f"item:{read}"].need > 0 and items[f"item:{podcast}"].need > 0
