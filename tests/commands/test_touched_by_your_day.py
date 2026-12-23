"""The days an ongoing project was worked on are your days (23 Dec, the audit): work at 12:10am, before your day starts
at 4, was the next date's while the page was still on the night before, so its card read "Last touched -1 days ago"."""

from pathlib import Path

import pytest

from tests.commands.helpers import new_app


@pytest.mark.parametrize(
    ("start", "end", "day"),
    [
        ("2026-10-21T00:10", "2026-10-21T00:40", "2026-10-20"),
        ("2026-10-21T03:30", "2026-10-21T03:55", "2026-10-20"),
        ("2026-10-21T04:05", "2026-10-21T04:35", "2026-10-21"),
        ("2026-10-20T23:00", "2026-10-20T23:30", "2026-10-20"),
    ],
)
def test_work_counts_on_the_day_it_is_for_you(tmp_path: Path, start: str, end: str, day: str) -> None:
    app = new_app(tmp_path, now="2026-10-19T09:00")
    app.do("ongoing_add", title="Guitar", hours_per_week=6)
    [card] = app.do("ongoing_projects")
    app.at(start).do("start", id=card["week"]["item_id"])
    app.at(end).do("stop")
    [card] = app.do("ongoing_projects")
    assert card["touched"] == [day]
    assert card["touched"][-1] <= app.do("calendar", days=1)["today"]
