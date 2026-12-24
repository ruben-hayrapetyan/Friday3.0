"""24 Dec, the audit: a to-do long overdue makes the plan's late points large, and a thousandth of them let the plan
give up the weekly share of a paper due weeks away, or the end of a block you dragged, for a slightly tidier week.
That thousandth is for late work alone (its sittings), so what isn't late keeps its share and its place."""

from pathlib import Path

import pytest

from friday.planner.service import replan
from tests.commands.helpers import App, new_app

LONG_OVERDUE = "2026-10-09T17:00"  # ten days


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path, horizon_days=14)
    app.do("settings_set", key="engine", value={"chains": 3})
    return app


def hours(app: App, title: str) -> float:
    blocks = app.do("plan", start="2026-10-19T00:00", end="2026-11-02T00:00")["blocks"]
    minutes = 0
    for b in blocks:
        if b["title"] == title:
            start, end = (int(b[k][11:13]) * 60 + int(b[k][14:16]) for k in ("start", "end"))
            minutes += (end - start) % 1440
    return minutes / 60


@pytest.mark.parametrize("overdue", [0, 1, 3])
def test_a_paper_keeps_its_share_beside_overdue_work(app: App, overdue: int) -> None:
    app.do("add", title="Term paper", preset="Project", due="2026-11-16T17:00", duration_min=1200)
    for k in range(overdue):
        app.do("add", title=f"Lab {k}", preset="Assignment", due=LONG_OVERDUE, duration_min=60)
    replan(app.conn, app.now_utc)
    assert hours(app, "Term paper") == pytest.approx(9.75, abs=0.5)
    assert [hours(app, f"Lab {k}") for k in range(overdue)] == [1.0] * overdue


def test_a_block_you_dragged_keeps_its_length_beside_overdue_work(app: App) -> None:
    reading = app.do("add", title="Reading", duration_min=120, due="2026-10-23T17:00")["item"]["id"]
    for k in range(3):
        app.do("add", title=f"Lab {k}", preset="Assignment", due=LONG_OVERDUE, duration_min=60)
    app.do("pin", id=reading, start="2026-10-19T22:00", end="2026-10-20T00:00")
    replan(app.conn, app.now_utc)
    blocks = app.do("plan", start="2026-10-19T00:00", end="2026-10-21T00:00")["blocks"]
    assert [(b["start"], b["end"]) for b in blocks if b["title"] == "Reading"] == [
        ("2026-10-19T22:00", "2026-10-20T00:00")
    ]


def test_late_work_still_goes_in_sittings(app: App) -> None:
    """What the thousandth is for (M15): late work in a few sittings, not half-hour slivers of four assignments."""
    for d in range(19, 24):
        for h in (11, 14):
            app.do(
                "add", title=f"Class {h}", preset="Class", start=f"2026-10-{d}T{h}:10", end=f"2026-10-{d}T{h + 1}:00"
            )
    for k in range(4):
        app.do("add", title=f"Late {k}", preset="Assignment", due="2026-10-16T17:00", duration_min=240)
    replan(app.conn, app.now_utc)
    blocks = app.do("plan", start="2026-10-19T00:00", end="2026-11-02T00:00")["blocks"]
    late = [(b["title"], b["start"], b["end"]) for b in blocks if b["title"].startswith("Late")]
    assert len(late) <= 12, late  # as many as before the shares were held; without the thousandth it was slivers
