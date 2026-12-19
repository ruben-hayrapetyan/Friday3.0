"""Friday keeps when its time zone changed, so what happened can be read in the zone it happened in (19 Dec, the user:
"while the main calendar might be right the insights popups seem to be wrong"; their Friday had followed their Mac from
New York to Chicago, back, to Chicago again and to Vienna, and two months of meals, sleep and work were read in Vienna's
time: lunch at noon showed at 6pm). The calendar draws moments in the zone you're in; a habit's time of day is the
clock's where you were. A scratch Friday from Monday 19 October 2026, 9am, New York."""

from pathlib import Path

import pytest

from friday.core import zones
from friday.core.db import MIGRATIONS
from friday.core.time import parse_utc
from tests.commands.helpers import TZ, App, new_app

LA = "America/Los_Angeles"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def move_to(app: App, zone: str, horizon: int = 7) -> int:
    return app.full("settings_set", payload={"key": "time", "value": {"timezone": zone, "horizon_days": horizon}},
                    provisional=False).command_id  # fmt: skip


def zone_at(app: App, utc: str) -> str:
    return zones.zone_at(zones.history(app.conn, 1), parse_utc(utc), fallback="Etc/UTC")


def test_the_zone_at_a_moment_is_the_one_friday_had_then(app: App) -> None:
    app.at("2026-10-21T09:00")  # New York
    move_to(app, LA)
    assert zone_at(app, "2026-10-20T16:30Z") == TZ  # lunch on Tuesday, in New York
    assert zone_at(app, "2026-10-21T13:01Z") == LA  # since the move
    assert zone_at(app, "2026-01-01T00:00Z") == TZ  # before anything Friday knows: the first zone it had


def test_a_zone_change_undone_leaves_the_history_as_it_was(app: App) -> None:
    app.at("2026-10-21T09:00")
    command = move_to(app, LA)
    app.do("undo", command_id=command)
    assert zones.history(app.conn, 1) == [(parse_utc("2026-10-19T13:00Z"), TZ)]


def test_another_time_setting_changed_is_no_move(app: App) -> None:
    app.at("2026-10-21T09:00")
    move_to(app, TZ, horizon=14)
    assert [tz for _, tz in zones.history(app.conn, 1)] == [TZ]


def test_the_history_before_this_is_read_from_the_change_list(app: App) -> None:
    """Data from before the history was kept: the migration reads it from the settings changes in the change list,
    leaving out an undone one and one that only changed another time setting."""
    app.at("2026-10-21T09:00")
    move_to(app, LA)
    app.at("2026-10-22T09:00")
    move_to(app, LA, horizon=14)
    app.at("2026-10-23T09:00")
    undone = move_to(app, "America/Chicago")
    app.do("undo", command_id=undone)
    app.conn.execute("DELETE FROM zones")
    sql = next(MIGRATIONS.glob("051_*.sql")).read_text()
    backfill = next(s for s in sql.split(";\n") if s.strip().upper().startswith("INSERT"))
    app.conn.execute(backfill)
    assert zones.history(app.conn, 1) == [(parse_utc("2026-10-19T13:00Z"), TZ), (parse_utc("2026-10-21T13:00Z"), LA)]
