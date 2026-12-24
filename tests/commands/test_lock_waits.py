"""A to-do you locked in place that waits on another (26 Nov, the random worlds: "Slides" locked at 7pm was made to
wait for a 4-hour "Step 0"; the day had two hours free before 7pm, and Friday planned the 4 hours a week later, after
the slides, without a word). A lock is fixed in time as an event is: what it waits on is due by it, and when there's
no room for that, Friday says so."""

from pathlib import Path

import pytest

from friday.planner.snapshot import take_snapshot
from friday.planner.solve import prepared_problem
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=14)  # Monday 19 Oct, 9am


def blocks(app: App, item_id: int) -> list[tuple[str, str]]:
    plan = app.do("plan", start="2026-10-19T00:00", end="2026-11-02T00:00")
    return [(b["start"], b["end"]) for b in plan["blocks"] if b["item_id"] == item_id]


def locked_waiting(app: App, at: str, hours: int, lock_hours: int = 1) -> tuple[int, int]:
    slides = app.do("add", title="Slides", duration_min=lock_hours * 60, due="2026-10-30T17:00")["item"]["id"]
    step = app.do("add", title="Step 0", duration_min=hours * 60, shape="one_sitting")["item"]["id"]
    app.do("pin", id=slides, start=at, kind="locked")
    app.do("depend", item_id=slides, depends_on_id=step)
    app.do("replan")
    return slides, step


def test_what_a_locked_to_do_waits_on_is_planned_before_the_lock(app: App) -> None:
    # Weeks of work with later dues, which Friday would start first; Step 0 has none of its own
    for n in range(4):
        app.do("add", title=f"Essay {n}", duration_min=8 * 60, due=f"2026-10-2{3 + n}T17:00", firmness="hard")
    slides, step = locked_waiting(app, "2026-10-21T19:00", hours=3)
    planned = blocks(app, step)
    assert planned and max(end for _, end in planned) <= "2026-10-21T19:00", planned
    assert blocks(app, slides)[0][0] == "2026-10-21T19:00"  # your lock stands
    assert not [n for n in app.do("status")["notices"] if n.startswith("Your lock on Slides")]


def test_a_lock_with_no_room_before_it_for_what_it_waits_on_is_said(app: App) -> None:
    slides, step = locked_waiting(app, "2026-10-19T10:00", hours=4)  # an hour from now; Step 0 is 4 hours at once
    assert blocks(app, slides)[0][0] == "2026-10-19T10:00"  # your lock stands
    assert min(start for start, _ in blocks(app, step)) >= "2026-10-19T11:00"
    assert [n for n in app.do("status")["notices"] if n.startswith("Your lock on Slides")] == [
        "Your lock on Slides (Mon 10am) comes before Step 0 is done, and it waits on Step 0: move the lock, "
        "or let it stop waiting"
    ]


def test_what_waits_on_a_locked_to_do_starts_after_the_lock(app: App) -> None:
    first = app.do("add", title="Outline", duration_min=60)["item"]["id"]
    then = app.do("add", title="Draft", duration_min=2 * 60, due="2026-10-30T17:00")["item"]["id"]
    app.do("pin", id=first, start="2026-10-22T14:00", kind="locked")
    app.do("depend", item_id=then, depends_on_id=first)
    app.do("replan")
    assert min(start for start, _ in blocks(app, then)) >= "2026-10-22T15:00", blocks(app, then)


# 24 Dec, the audit: what waits on the lock is wanted by then, and its own due is still its due


def late(app: App) -> dict[str, float]:
    """Hours late, by title."""
    return app.do("status")["late"]


def said(app: App) -> str:
    """Every word of the Inbox's questions and the plan's notices."""
    status = app.do("status")
    return " | ".join([*status["notices"], *(f"{d['title']} {d['detail']}" for d in status["decisions"])])


def test_a_locked_practice_exam_leaves_its_study_guide_the_days_after_it(app: App) -> None:
    """The lock's time became the last the guide could be planned at all: 12 of its 30 hours had no place with three
    days free before the exam, and the locked practice exam lost its own block."""
    due = "2026-10-23T14:00"
    guide = app.do("add", title="Study guide", preset="Exam prep", duration_min=30 * 60, due=due)["item"]["id"]
    exam = app.do("add", title="Practice exam", preset="Exam prep", duration_min=120, due=due)["item"]["id"]
    app.do("depend", item_id=exam, depends_on_id=guide)
    app.do("pin", id=exam, start="2026-10-20T19:00", end="2026-10-20T21:00", kind="locked")
    app.do("replan")
    assert blocks(app, exam) == [("2026-10-20T19:00", "2026-10-20T21:00")]
    assert hours(blocks(app, guide)) == 30 and blocks(app, guide)[-1][1] <= due
    assert late(app) == {} and "late" not in said(app)
    assert "Your lock on Practice exam (Tue 7pm) comes before Study guide is done" in said(app)


@pytest.mark.parametrize("steps", [False, True], ids=["two to-dos", "two steps"])
def test_work_done_before_its_own_due_isnt_late_for_a_lock(app: App, steps: bool) -> None:
    """Outline ended two days before its due and was "17h 30m late", counted from the lock on what waits for it."""
    due = "2026-10-23T17:00"
    if steps:
        paper = app.do("add", title="Paper", preset="Project", due=due, firmness="hard")["item"]["id"]
        first, then = (
            app.do("add", title=t, duration_min=m, parent_id=paper)["item"]["id"]
            for t, m in (("Outline", 1200), ("Draft", 60))
        )
    else:
        first = app.do("add", title="Outline", preset="Assignment", duration_min=1200, due=due)["item"]["id"]
        then = app.do("add", title="Draft", duration_min=60, due=due, firmness="hard")["item"]["id"]
        app.do("depend", item_id=then, depends_on_id=first)
    app.do("pin", id=then, start="2026-10-20T15:00", end="2026-10-20T16:00", kind="locked")
    app.do("replan")
    assert blocks(app, first)[-1][1] <= due
    assert late(app) == {} and "late" not in said(app) and "Keep Draft where you locked it" not in said(app)
    assert "Your lock on Draft (Tue 3pm) comes before Outline is done" in said(app)


def test_past_its_own_due_it_is_late_by_its_own_due(app: App) -> None:
    first = app.do("add", title="Outline", preset="Assignment", duration_min=1200, due="2026-10-20T17:00")["item"]["id"]
    then = app.do("add", title="Draft", duration_min=60, due="2026-10-23T17:00", firmness="hard")["item"]["id"]
    app.do("depend", item_id=then, depends_on_id=first)
    app.do("pin", id=then, start="2026-10-19T15:00", end="2026-10-19T16:00", kind="locked")
    app.do("replan")
    end = blocks(app, first)[-1][1]
    assert end > "2026-10-20T17:00"
    day, clock = int(end[8:10]), int(end[11:13]) + int(end[14:16]) / 60
    assert late(app)["Outline"] == pytest.approx((day - 20) * 24 + clock - 17, abs=0.3)


def test_locking_next_weeks_repeat_doesnt_make_this_weeks_late(tmp_path: Path) -> None:
    app = new_app(tmp_path, horizon_days=14)
    week = dict(every="sun", due_offset_min=16 * 60, release_offset_min=16 * 60 - 7 * 1440, duration_min=60)
    laundry = app.do("series_add", title="Laundry", preset="Assignment", **week)["id"]
    app.do("series_spacing", id=laundry, days=7)
    app.at("2026-10-24T10:00")
    app.do("replan")
    _, after = sorted((r["due_utc"], r["id"]) for r in app.table("items") if r["title"] == "Laundry")[:2]
    app.do("pin", id=after[1], start="2026-10-30T17:00", end="2026-10-30T18:00", kind="locked")
    app.do("replan")
    assert late(app) == {} and "Laundry will be late" not in said(app)
    assert "Keep Laundry where you locked it" not in said(app)
    assert "comes before Laundry is done" not in said(app)  # the line on its spacing says how close they are


def test_a_rules_last_day_is_counted_from_its_own_due(app: App) -> None:
    app.do("rule_add", text="if math homework becomes overdue, it must be done before sunday")
    due = "2026-10-28T17:00"
    first, then = (
        app.do("add", title=f"Math homework {k}", preset="Assignment", duration_min=m, due=due, firmness="hard")[
            "item"
        ]["id"]
        for k, m in ((1, 480), (2, 60))
    )
    app.do("depend", item_id=then, depends_on_id=first)
    item = lambda: prepared_problem(take_snapshot(app.conn, app.now_utc))[1].items[f"item:{first}"]  # noqa: E731
    without = item().cutoff_utc
    app.do("pin", id=then, start="2026-10-20T15:00", end="2026-10-20T16:00", kind="locked")
    assert item().cutoff_utc == without is not None


def hours(blocks: list[tuple[str, str]]) -> float:
    minutes = lambda t: int(t[8:10]) * 1440 + int(t[11:13]) * 60 + int(t[14:16])  # noqa: E731
    return sum(minutes(end) - minutes(start) for start, end in blocks) / 60
