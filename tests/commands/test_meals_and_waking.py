"""24 Dec, the audit: a meal's time counts only the hours you're awake as free. Up at 7:30 with a seminar at 7:45,
breakfast (7:30 to 9:30) was squeezed into the quarter hour before it, as the hour before you wake looked free, with
9:45 free after; and Saturday's brunch, 8 to 10, was skipped whole, up at 9 with soccer from then to 10:30."""

from pathlib import Path

import pytest

from friday.core.time import format_local, parse_utc, to_local
from friday.planner.service import replan
from friday.planner.store import current_plan
from tests.commands.helpers import TZ, App, new_app


def eaten(app: App, title: str) -> dict[str, tuple[str, str]]:
    """When the plan has the meal, by day."""
    replan(app.conn, app.now_utc)
    found = app.conn.execute(
        "SELECT b.start_utc, b.end_utc FROM blocks b JOIN items i ON i.id = b.item_id WHERE b.plan_id = ? "
        "AND i.title = ? ORDER BY b.start_utc", [current_plan(app.conn)["id"], title]
    ).fetchall()  # fmt: skip
    local = lambda t: format_local(to_local(parse_utc(t), TZ))  # noqa: E731
    return {local(a)[:10]: (local(a)[11:16], local(b)[11:16]) for a, b in found}


def meal(app: App, title: str, opens: str, closes: str, every: str = "day") -> None:
    after_four = lambda t: int(t[:2]) * 60 + int(t[3:]) - 240  # noqa: E731
    app.do("series_add", title=title, preset="Routine", every=every, release_offset_min=after_four(opens),
           due_offset_min=after_four(closes), min_min=30, ideal_min=30, max_min=30)  # fmt: skip


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=7)


def test_breakfast_before_a_class_right_after_waking_goes_after_it(app: App) -> None:
    meal(app, "Breakfast", "07:30", "09:30")
    app.do("add", title="Seminar", when="fixed", start="2026-10-20T07:45", end="2026-10-20T09:45")
    days = eaten(app, "Breakfast")
    assert days["2026-10-20"] == ("09:45", "10:15")
    assert "07:30" <= days["2026-10-21"][0] <= "09:00"  # an ordinary day's stays in its own time


def test_brunch_on_a_late_morning_with_an_event_at_waking_goes_after_it(app: App) -> None:
    meal(app, "Brunch", "08:00", "10:00")
    app.do("add", title="Soccer", when="fixed", start="2026-10-24T09:00", end="2026-10-24T10:30")
    days = eaten(app, "Brunch")
    assert days["2026-10-24"] == ("10:30", "11:00")
    assert days["2026-10-25"][0] == "09:00"  # Sunday, up at 9: the hour of it left is room enough


def test_a_meal_wholly_before_you_wake_is_just_after(app: App) -> None:
    meal(app, "Breakfast", "07:30", "08:30")
    assert eaten(app, "Breakfast")["2026-10-24"] == ("09:00", "09:30")  # Saturday, up at 9
