"""A sample student's database is finished or not there, and keeps the week it was made for (23 Dec, the audit). Stopped
while three weeks were lived, `fridayd demo` left an empty student that every later run served as ready; opened again
the next week, the stand-in Google gave the same events a week later, and nearly all of them waited in the Inbox as
moved."""

import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from friday.core.db import connect, one
from friday.ingest import llm
from friday.planner.store import kv_get, kv_set
from friday.server import demo, jobs
from friday.server import main as fridayd
from friday.sim import history, profiles, whole
from friday.sim.profiles import LIVED, PROFILES, build, build_one
from friday.sim.students import STUDENTS
from friday.sim.whole import made_whole
from friday.sim.world import SLEEP

NEW_YORK = ZoneInfo("America/New_York")
FRESH_ONE = next(key for key in PROFILES if key not in LIVED)
LIVED_ONE = next(key for key in PROFILES if key in LIVED)


def minutes(*at: int) -> int:
    return int(datetime(*at, tzinfo=NEW_YORK).timestamp() // 60)


@pytest.fixture(autouse=True)
def nothing_of_yours(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("FRIDAY_CONFIG", str(tmp_path / "unused.toml"))
    monkeypatch.setattr(jobs, "SAMPLE_APIS", {})
    monkeypatch.setattr(llm, "client", llm.client)


class Living:
    """Three weeks lived in a moment, or stopped partway as often as `stops` says."""

    def __init__(self, stops: int = 0) -> None:
        self.stops, self.times = stops, 0

    def __call__(self, db_path: Path, student: Any, now_utc: int) -> Any:
        self.times += 1
        conn = connect(db_path)
        kv_set(conn, "lived", self.times)
        if self.times <= self.stops:
            raise KeyboardInterrupt  # Ctrl-C, the connection left open
        fridayd.initialize(db_path, "America/New_York", "23:30", "07:30", 60)
        return conn


def serve(folder: Path, case: str | None = "maya", ready: bool = True, shift: int = 0) -> Path:
    served: list[Path] = []
    demo.run_demo(folder, 8799, lambda db_path, *rest: served.append(db_path), fridayd.initialize, case, ready, shift)
    return served[0]


def left_in(folder: Path) -> list[str]:
    return sorted(f.name for f in folder.iterdir() if f.is_file())


def test_a_demo_stopped_while_it_lives_starts_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    living = Living(stops=1)
    monkeypatch.setattr(demo, "open_lived_in", living)
    with pytest.raises(KeyboardInterrupt):
        serve(tmp_path / "d")
    assert not (tmp_path / "d" / "friday.db").exists()
    db_path = serve(tmp_path / "d")
    assert db_path == tmp_path / "d" / "friday.db" and living.times == 2
    conn = connect(db_path)
    assert kv_get(conn, "lived") == 2 and kv_get(conn, "demo") is True
    conn.close()
    assert left_in(tmp_path / "d") == ["friday.db"]
    serve(tmp_path / "d")
    assert living.times == 2  # made once, then served


def test_one_killed_outright_is_cleared_away_and_made_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    living = Living()
    monkeypatch.setattr(demo, "open_lived_in", living)
    seen: list[list[str]] = []

    def killed(db_path: Path, *rest: Any) -> Any:
        conn = living(db_path, *rest)
        seen.append(left_in(tmp_path / "d"))
        return conn

    monkeypatch.setattr(demo, "open_lived_in", killed)
    serve(tmp_path / "d")
    making = [name for name in seen[0] if name != "friday.db"]
    assert making and "friday.db" not in seen[0], "made beside its place, never in it"
    (tmp_path / "e").mkdir()
    for name in making:  # as the kill left them
        (tmp_path / "e" / name).write_bytes(b"half a student")
    conn = connect(serve(tmp_path / "e"))
    assert kv_get(conn, "lived") == 2
    conn.close()
    assert left_in(tmp_path / "e") == ["friday.db"]


def test_a_demo_that_couldnt_be_set_up_starts_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    real = demo.run
    monkeypatch.setattr(demo, "run", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError, match="disk full"):
        serve(tmp_path / "d", None, False)
    monkeypatch.setattr(demo, "run", real)
    conn = connect(serve(tmp_path / "d", None, False))
    settings = {r["key"] for r in conn.execute("SELECT key FROM settings")}
    assert {"time", "sleep", "gcal", "gmail"} <= settings  # the whole of its setup


@pytest.mark.parametrize("key", [FRESH_ONE, LIVED_ONE])
def test_a_profile_that_failed_isnt_taken_for_built(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, key: str) -> None:
    living = Living()
    monkeypatch.setattr(profiles, "open_lived_in" if key in LIVED else "open_student", living)
    monkeypatch.setattr(profiles, "replan", lambda *args: None)
    marked = profiles.kv_set
    monkeypatch.setattr(profiles, "kv_set", lambda *args: (_ for _ in ()).throw(RuntimeError("boom")))
    assert build_one((tmp_path, key, 0)) == (key, "RuntimeError: boom")
    assert not (tmp_path / key / "friday.db").exists()
    monkeypatch.setattr(profiles, "kv_set", marked)
    assert build_one((tmp_path, key, 0)) == (key, "") and left_in(tmp_path / key) == ["friday.db"]


# Two at once (24 Dec, the second audit: `fridayd demo` started again before the first was ready took its half-made
# file away, and then put an empty one in its place, served from then on)


def write(making: Path, who: str) -> None:
    conn = connect(making)
    kv_set(conn, "who", who)
    conn.close()


def test_two_made_at_once_leave_the_first_one_finished(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    place = tmp_path / "friday.db"
    with made_whole(place) as first:
        write(first, "first")
        monkeypatch.setattr(whole.os, "getpid", lambda: 1)  # another run's: process 1 always runs
        with made_whole(place) as second:
            assert second != first and first.exists(), "each its own file; the other's is left alone"
            write(second, "second")
        serving = connect(place)
        write(first, "first, to the end")
    assert kv_get(serving, "who") == "second", "the one already served isn't replaced"
    serving.close()
    assert kv_get(connect(place), "who") == "second"
    assert [name for name in left_in(tmp_path) if name.startswith("making")] == []


def test_only_what_no_running_process_is_making_is_cleared(tmp_path: Path) -> None:
    gone = subprocess.Popen([sys.executable, "-c", ""])
    gone.wait()
    for name in (f"making-{gone.pid}-friday.db", f"making-{gone.pid}-friday.db-wal", "making-friday.db"):  # as before
        (tmp_path / name).write_bytes(b"half a student")
    (tmp_path / "making-1-friday.db").write_bytes(b"another run's")
    with made_whole(tmp_path / "friday.db") as making:
        write(making, "mine")
    assert left_in(tmp_path) == ["friday.db", "making-1-friday.db"]


# The week it was made for


@pytest.fixture
def dated(monkeypatch: pytest.MonkeyPatch) -> list[date]:
    """The days the stand-in Google and mail were dated from, one a run."""
    days: list[date] = []
    real = demo.cornell.term
    monkeypatch.setattr(demo.cornell, "term", lambda student, day: (days.append(day), real(student, day))[1])
    return days


@pytest.mark.parametrize("ready", [False, True])
def test_opened_again_a_week_later_its_calendars_are_as_they_were(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dated: list[date], ready: bool
) -> None:
    monkeypatch.setattr(demo, "open_lived_in", Living())
    for shift in (0, 8 * 1440, 30 * 1440):
        serve(tmp_path / "d", "maya", ready, shift)
    assert len(set(dated)) == 1 and len(dated) == 3


def test_the_sample_term_keeps_its_week_too(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    days: list[date] = []
    real = demo.term
    monkeypatch.setattr(demo, "term", lambda day: (days.append(day), real(day))[1])
    for shift in (0, 8 * 1440):
        serve(tmp_path / "d", None, False, shift)
    assert len(set(days)) == 1 and len(days) == 2


def test_a_built_profile_is_served_as_of_the_day_it_was_built(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dated: list[date]
) -> None:
    monkeypatch.setattr(profiles, "replan", lambda *args: None)
    build(tmp_path / FRESH_ONE, FRESH_ONE, minutes(2026, 10, 20, 19, 0))
    serve(tmp_path / FRESH_ONE, FRESH_ONE, False)
    assert dated == [date(2026, 10, 20)]


def test_one_lived_up_to_the_small_hours_is_of_the_day_before(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Monday at 1am is still Sunday: made from last week's term, it was served this week's."""
    monkeypatch.setattr(history, "start", lambda life: life.do("settings_set", key="sleep", value=SLEEP))
    monkeypatch.setattr(history, "live_day", lambda life, day: None)
    conn = history.open_lived_in(tmp_path / "friday.db", STUDENTS["alex"], minutes(2026, 10, 19, 1, 0))
    assert kv_get(conn, "sample_day") == "2026-10-18"
    assert one(conn, "SELECT COUNT(*) AS n FROM plans") == {"n": 1}
