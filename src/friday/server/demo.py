"""`fridayd demo`: the sample student's term (sim/sample.py) in a folder of its own, served like the real thing, with
its Google, Gmail and AI standing in for yours. It never reads your friday.toml, secrets or data."""

import os
from collections.abc import Callable
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta
from pathlib import Path

from friday.commands.registry import run
from friday.core.db import connect
from friday.ingest import llm
from friday.planner.store import kv_get, kv_set
from friday.server import jobs
from friday.server.app import wall_clock
from friday.sim import cornell
from friday.sim.history import open_lived_in
from friday.sim.profiles import PROFILES
from friday.sim.sample import SAMPLE_DAY, ZONE, term
from friday.sim.whole import made_whole

# As the sample student has set it up: Google and mail read, and Claude chosen to read them (a new Friday has no AI)
CHOSEN = (("gcal", {"read": ["primary"]}), ("gmail", {"enabled": True}), ("llm", {"provider": "claude"}))


def run_demo(
    folder: Path,
    port: int,
    serve: Callable[..., None],
    initialize: Callable[..., None],
    case: str | None = None,
    ready: bool = False,
    shift_minutes: int = 0,
) -> None:
    """`serve` and `initialize` are main's, passed in so this module needn't import it. `case` is one of the
    test profiles (sim/profiles.py) instead of the sample term; `ready` has them three weeks into using
    Friday (sim/history.py): set up as they would themselves, with work done, reviews, a project, rules and
    yesterday's review and some of the inbox still to answer. `shift_minutes`: lived and served as if it were that many
    minutes from now (the screen tests run as this week's Thursday at 2pm, so a sample planned from its Monday reads
    the same whatever day and hour they run)."""
    clock = wall_clock if not shift_minutes else (lambda: wall_clock() + shift_minutes)
    folder.mkdir(parents=True, exist_ok=True)
    os.environ["FRIDAY_CONFIG"] = str(folder / "friday.toml")  # none there: no config, no secrets
    db_path = folder / "friday.db"
    student = PROFILES[case] if case else None
    if not db_path.exists():
        with made_whole(db_path) as making:
            if student and ready:
                print(f"Living {student.name}'s last three weeks (about a minute)…", flush=True)
                open_lived_in(making, student, clock()).close()
            else:
                with redirect_stdout(None):  # its last line is for your own Friday: "Start it with `fridayd`"
                    initialize(making, ZONE.key, "23:30", "07:30", 60)
                conn = connect(making)
                for key, value in CHOSEN:
                    run(conn, "settings_set", {"key": key, "value": value}, now_utc=clock(), actor="cli",
                        provisional=False)  # fmt: skip
                conn.close()
    conn = connect(db_path)
    kv_set(conn, "demo", True)  # said on every page, so the sample isn't taken for your own data
    # The week the sample was made for, whenever it's opened again (23 Dec, the audit: the next week the same events
    # came a week later, and nearly all of them waited in the Inbox as moved)
    made_for = kv_get(conn, SAMPLE_DAY)
    if made_for is None:
        made_for = (datetime.now() + timedelta(minutes=shift_minutes)).date().isoformat()
        kv_set(conn, SAMPLE_DAY, made_for)
    conn.close()
    day = date.fromisoformat(made_for)
    sample = cornell.term(student, day) if student else term(day)
    address = cornell.address(student) if student else "student@cornell.edu"  # the stand-in account
    jobs.SAMPLE_APIS.update(google={address: sample.google}, mail={address: sample.gmail})
    # whichever AI is chosen, for "Ask AI" and the jobs alike; None asks none, in the demo too (24 Dec)
    llm.client = lambda settings=None: None if llm.provider_of(settings) == "none" else sample.ai
    who = f"{student.name}: {student.about}" if student else "a sample term"
    print(f"Made-up sample data ({who}; not your calendars or mail) in {folder}, at http://localhost:{port}.")
    serve(db_path, "127.0.0.1", port, clock)
