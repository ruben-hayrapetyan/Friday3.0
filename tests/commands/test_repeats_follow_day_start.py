"""A repeat's times that sat at your day start follow it when it changes (a tester, 4 Dec: weekly to-dos made while
the day started at 4am still ended "Sun 4am" once theirs started later, not "end of day"; the user's choice "Move
them"). Every other time stays at its moment. Glass box: follow_day_start_repeats on series rows; the migration that
leaves the move for repeats made before; the job that runs it at once. Black box through the commands: what the
to-do's copies say before and after a day start changes."""

import json
from pathlib import Path
from typing import Any

import pytest

from friday.commands.series import DAY_START_MOVED
from friday.core.db import MIGRATIONS
from friday.planner.store import kv_get
from friday.server.events import Hub
from friday.server.jobs import follow_old_day_start, run_due
from tests.commands.helpers import TZ, App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)  # Monday 19 Oct 2026, 9am


def day_start(app: App, at: str) -> None:
    app.do("settings_set", key="time", value={"timezone": TZ, "horizon_days": 7, "day_start": at})


def series(app: App, title: str) -> dict[str, Any]:
    (found,) = [s for s in app.table("series") if json.loads(s["template"])["title"] == title]
    return found


def copies(app: App, title: str) -> list[dict[str, Any]]:
    """Its to-do copies as the to-do list has them: (day, opens, due), local."""
    out = app.do("items", status="todo")
    found = [i for i in (out["items"] if isinstance(out, dict) else out) if i["title"] == title]
    assert found, f"no copies of {title}"  # a check over none passes whatever
    return sorted(found, key=lambda i: i.get("due") or "")


def dues(app: App, title: str) -> list[str]:
    return [i["due"][11:16] for i in copies(app, title)]


# Black box: through the commands


def test_a_weekly_to_do_made_at_4am_ends_at_the_new_day_start(app: App) -> None:
    app.do("add", text="laundry every week")
    assert set(dues(app, "laundry")) == {"04:00"}  # its window runs day start to day start: "end of day"
    day_start(app, "06:00")
    assert set(dues(app, "laundry")) == {"06:00"}
    assert series(app, "laundry")["dtstart_local"].endswith("T06:00")


def test_a_daily_one_and_one_on_set_days_move_too(app: App) -> None:
    app.do("add", text="stretch every day")
    app.do("add", text="flashcards mon wed fri")
    day_start(app, "05:30")
    assert set(dues(app, "stretch")) == {"05:30"} and set(dues(app, "flashcards")) == {"05:30"}


def test_the_repeats_made_after_and_before_agree(app: App) -> None:
    app.do("add", text="laundry every week")
    day_start(app, "07:00")
    app.do("add", text="vacuum every week")
    old, new = series(app, "laundry"), series(app, "vacuum")
    assert old["dtstart_local"][11:] == new["dtstart_local"][11:] == "07:00"
    assert (old["release_offset_min"], old["due_offset_min"]) == (new["release_offset_min"], new["due_offset_min"])


def test_a_due_at_a_time_of_its_own_stays(app: App) -> None:
    app.do("add", text="problem set every week due fri 5pm")
    before = dues(app, "problem set")
    day_start(app, "06:00")
    assert dues(app, "problem set") == before == ["17:00"] * len(before)


def times(app: App, title: str) -> list[tuple[str, str]]:
    return [(i["release"][11:16], i["due"][11:16]) for i in copies(app, title)]


def test_a_window_of_its_own_stays(app: App) -> None:
    # 11:30am to 2:30pm each day, counted from a 4am day start
    app.do("series_add", title="email", every="day", release_offset_min=450, due_offset_min=630)
    assert set(times(app, "email")) == {("11:30", "14:30")}
    day_start(app, "06:00")
    assert set(times(app, "email")) == {("11:30", "14:30")}
    assert (series(app, "email")["release_offset_min"], series(app, "email")["due_offset_min"]) == (330, 510)


def test_only_the_time_at_the_day_start_moves(app: App) -> None:
    # open from the day's start, due at 5pm: the opening follows, the due stays
    app.do("series_add", title="report", every="day", release_offset_min=0, due_offset_min=780)
    assert set(times(app, "report")) == {("04:00", "17:00")}
    day_start(app, "06:00")
    assert set(times(app, "report")) == {("06:00", "17:00")}


def test_an_event_stays(app: App) -> None:
    app.do("add", text="salsa every fri 7pm for 1h")
    app.do("add", text="standup every day 4am for 15m")  # at the day start, but an event's time is its own
    before = app.table("series"), [(i["start_utc"], i["end_utc"]) for i in app.table("items")]
    assert len(before[1]) > 2
    day_start(app, "06:00")
    assert (app.table("series"), [(i["start_utc"], i["end_utc"]) for i in app.table("items")]) == before


def test_a_copy_you_moved_yourself_keeps_its_due(app: App) -> None:
    app.do("add", text="laundry every week")
    mine = copies(app, "laundry")[0]
    app.do("edit", id=mine["id"], due="2026-10-25T20:00")
    day_start(app, "06:00")
    assert next(i for i in copies(app, "laundry") if i["id"] == mine["id"])["due"] == "2026-10-25T20:00"


def test_one_done_or_past_keeps_its_times(app: App) -> None:
    app.do("add", text="stretch every day")
    first = copies(app, "stretch")[0]
    app.do("done", id=first["id"])
    was = app.conn.execute("SELECT due_utc, release_utc FROM items WHERE id = ?", [first["id"]]).fetchone()
    day_start(app, "06:00")
    assert app.conn.execute("SELECT due_utc, release_utc FROM items WHERE id = ?", [first["id"]]).fetchone() == was


def test_back_and_forth(app: App) -> None:
    app.do("add", text="laundry every week")
    day_start(app, "06:00")
    day_start(app, "03:00")
    assert set(dues(app, "laundry")) == {"03:00"}
    day_start(app, "04:00")
    assert set(dues(app, "laundry")) == {"04:00"}


def test_the_same_day_start_again_changes_nothing(app: App) -> None:
    app.do("add", text="laundry every week")
    before = app.table("series"), app.table("items")
    day_start(app, "04:00")
    assert (app.table("series"), app.table("items")) == before


# Glass box: the migration and the job, for repeats made before this


def left_at_4am(app: App) -> None:
    """A repeat made at 4am and a day start since moved, as before repeats followed it."""
    app.do("add", text="laundry every week")
    app.conn.execute("UPDATE settings SET value = json_set(value, '$.day_start', '06:00') WHERE key = 'time'")


def test_the_migration_leaves_the_move_for_a_later_day_start(app: App) -> None:
    left_at_4am(app)
    app.conn.executescript((MIGRATIONS / "046_repeats_follow_day_start.sql").read_text())
    assert kv_get(app.conn, DAY_START_MOVED, None, 1) == "04:00"


def test_the_migration_leaves_a_4am_day_start_alone(app: App) -> None:
    app.do("add", text="laundry every week")
    app.conn.executescript((MIGRATIONS / "046_repeats_follow_day_start.sql").read_text())
    assert kv_get(app.conn, DAY_START_MOVED, None, 1) is None


def test_materialize_moves_them_once(app: App) -> None:
    left_at_4am(app)
    app.conn.executescript((MIGRATIONS / "046_repeats_follow_day_start.sql").read_text())
    app.do("materialize")
    assert set(dues(app, "laundry")) == {"06:00"}
    assert kv_get(app.conn, DAY_START_MOVED, None, 1) is None
    before = app.table("series")
    app.do("materialize")
    assert app.table("series") == before


def test_the_job_runs_it_at_once_not_at_night(app: App, tmp_path: Path) -> None:
    left_at_4am(app)
    app.conn.executescript((MIGRATIONS / "046_repeats_follow_day_start.sql").read_text())
    ran = run_due(app.conn, app.now_utc, Hub(), None, tmp_path)
    assert "day_start_repeats" in ran
    assert set(dues(app, "laundry")) == {"06:00"}


def test_the_job_does_nothing_with_nothing_to_move(app: App, tmp_path: Path) -> None:
    app.do("add", text="laundry every week")
    before = app.table("series"), app.table("items")
    follow_old_day_start(app.conn, app.now_utc, {}, Hub(), None, tmp_path, 1)
    assert (app.table("series"), app.table("items")) == before
