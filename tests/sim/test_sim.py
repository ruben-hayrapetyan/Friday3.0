"""The simulator (DESIGN §24.4): a term's events make sense, and a few days lived through the registry keep every
promise: no command fails and no hard deadline is missed."""

from datetime import date
from pathlib import Path

from friday.sim.generate import TermConfig, generate_term
from friday.sim.users import SimUser
from friday.sim.world import World, given_up, run_term


def test_a_term_has_classes_weekly_work_exams_a_project_and_a_life() -> None:
    term = generate_term(TermConfig(weeks=15), seed=0)
    commands = [e.command for e in term.events]
    titles = [e.payload.get("title", "") for e in term.events]
    assert commands.count("area_add") == 4 and commands.count("template_apply") == 1
    assert sum("lecture" in t for t in titles) == 4 and sum(" PS" in t for t in titles) == 4 * 14
    assert sum(t.endswith("prep") for t in titles) == 8
    assert {"lunch", "dinner", "gym", "guitar"} <= set(titles)
    assert term.events == sorted(term.events, key=lambda e: e.at)
    assert generate_term(TermConfig(weeks=15), seed=0) == term  # seeded


def test_a_shifted_chunk_counts_only_its_shift() -> None:
    before = [["2026-09-01T09:00Z", "2026-09-01T11:00Z"]]
    assert given_up(before, [["2026-09-01T09:30Z", "2026-09-01T11:30Z"]]) == 30
    assert given_up(before, before) == 0


def test_three_days_lived_through_the_registry(tmp_path: Path) -> None:
    metrics = run_term(tmp_path, TermConfig(start=date(2026, 8, 31), weeks=2), seed=1, days=3)
    assert metrics.errors == [] and metrics.hard_missed == 0
    assert metrics.days == 3 and len(metrics.plan_seconds) >= 3 and metrics.lived_minutes > 0


# The two numbers a term lived is judged by (23 Dec, the audit: the test above lives three days with nothing hard due in
# them, so "none missed" couldn't fail; and work Friday itself let go of counted as missed, late to the end of the term)


def living(folder: Path) -> World:
    return World(folder, generate_term(TermConfig(start=date(2026, 8, 31), weeks=2), seed=1), SimUser.make(1, []))


def judged(world: World, at: str) -> tuple[int, int, float]:
    world.at(at)
    world.metrics.hard_due = world.metrics.hard_missed = 0
    world.metrics.late_hours = 0.0
    world.deadlines()
    return world.metrics.hard_due, world.metrics.hard_missed, round(world.metrics.late_hours, 2)


def test_a_deadline_met_late_or_never_met_is_counted_as_that(tmp_path: Path) -> None:
    world = living(tmp_path)
    world.at("2026-08-31T09:00")
    for title in ("in time", "late", "never", "dropped", "next week"):
        due = "2026-09-09T17:00" if title == "next week" else "2026-09-02T17:00"
        world.do("add", title=title, duration_min=60, due=due, firmness="hard")
    ids = {r["title"]: r["id"] for r in world.conn.execute("SELECT id, title FROM items")}
    world.at("2026-09-02T16:00")
    world.do("done", id=ids["in time"])
    world.do("drop", id=ids["dropped"])
    world.at("2026-09-02T19:30")
    world.do("done", id=ids["late"])
    assert world.metrics.errors == []
    assert judged(world, "2026-09-03T17:00") == (3, 2, 26.5)  # late by 2.5 h, and a day late still


def test_a_project_handed_in_on_time_misses_nothing(tmp_path: Path) -> None:
    """Friday makes a "More on …" step for a project's hours past its steps, and lets it go once they add up."""
    world = living(tmp_path)
    world.at("2026-08-31T09:00")
    world.do("template_apply", template="Essay", title="Term project", hours=20, due="2026-09-04T17:00")
    world.at("2026-09-02T16:00")
    items = "SELECT id FROM items WHERE status = 'todo' ORDER BY parent_id IS NULL, id"
    while left := world.conn.execute(items).fetchone():
        world.do("done", id=left["id"])
    assert world.metrics.errors == []
    assert "dropped" in {r["status"] for r in world.conn.execute("SELECT status FROM items")}
    due, missed, late = judged(world, "2026-09-14T09:00")
    assert due > 0 and (missed, late) == (0, 0)
