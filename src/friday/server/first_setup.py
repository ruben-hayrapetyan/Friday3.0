"""A Friday set up for the first time: `fridayd init` (the Mac app and Friday for Linux run it), and one in a page."""

from pathlib import Path

from friday.commands.registry import run
from friday.core.db import connect
from friday.planner.store import kv_set, load_settings
from friday.server.app import wall_clock

BEDTIME, WAKE, MARGIN_MIN = "23:30", "07:30", 60  # until you say
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def initialize(db_path: Path, timezone: str | None, bedtime: str, wake: str, margin_min: int) -> None:
    """The first setup: what isn't there yet, and nothing you have (24 Dec, the second audit: the Mac app sets up a
    Friday whose timezone has gone, and would have put 11:30pm to 7:30am over your nights)."""
    unknown = "couldn't detect your timezone; pass --timezone, e.g. America/New_York"
    if timezone is None and not db_path.exists():
        raise SystemExit(unknown)
    conn = connect(db_path)
    now = wall_clock()

    def setting(key: str, value: object) -> None:
        run(conn, "settings_set", {"key": key, "value": value}, now_utc=now, actor="cli", provisional=False)

    settings = load_settings(conn)
    zone, nights = settings["time"].timezone, settings["sleep"]
    if zone is None:
        if timezone is None:
            raise SystemExit(unknown)
        setting("time", {"timezone": timezone})
    if nights is None:
        setting("sleep", dict.fromkeys(WEEKDAYS, {"bedtime": bedtime, "wake": wake, "margin_min": margin_min}))
    if zone is None or nights is None:
        kv_set(conn, "config_stamp", None)  # friday.toml is laid over what's now there (server/config.py)
    settings = load_settings(conn)
    conn.close()
    night = settings["sleep"]["mon"]
    has = f"{db_path} ({settings['time'].timezone}, sleep {night.bedtime}–{night.wake})"
    if zone is None or nights is None:
        print(f"Friday is set up in {has}. Start it with `fridayd`.")
    else:
        print(f"Friday was set up already in {has}. Change these in Settings.")
