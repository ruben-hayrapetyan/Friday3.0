"""The job loop: when nightly and tick are due, and what they do (with a stand-in for the worker)."""

import sqlite3
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from friday.integrations import sync as integrations
from friday.planner.service import replan
from friday.planner.store import load_settings
from friday.server import jobs
from friday.server.events import Hub
from friday.server.jobs import backup, nightly_due, run_due, tick_due
from tests.commands.helpers import App, new_app


class Worker:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []

    def request(self, delay_s: float, warm: bool = True, reason: str = "commands") -> None:
        self.requests.append({"warm": warm, "reason": reason})


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=3)


def run_jobs(app: App, worker: Worker, tmp_path: Path) -> list[str]:
    return run_due(app.conn, app.now_utc, Hub(), worker, tmp_path / "backups")  # type: ignore[arg-type]


def test_nightly_is_due_once_after_its_time_and_catches_up_after_downtime(app: App) -> None:
    settings = load_settings(app.conn)
    at = app.at("2026-10-20T03:31").now_utc
    assert nightly_due(None, at, settings)
    assert not nightly_due(at, app.at("2026-10-21T03:00").now_utc, settings)
    assert nightly_due(at, app.at("2026-10-21T03:30").now_utc, settings)
    assert nightly_due(at, app.at("2026-10-25T12:00").now_utc, settings)  # off for days: runs once on start


def test_nightly_closes_yesterday_backs_up_and_asks_for_a_cold_replan(app: App, tmp_path: Path) -> None:
    essay = app.do("add", text="essay due wed ~1h")["item"]["id"]
    app.do("pin", id=essay, start="2026-10-19T10:00", kind="locked")
    replan(app.conn, app.now_utc)
    app.at("2026-10-20T04:00")
    worker = Worker()
    assert run_jobs(app, worker, tmp_path) == [
        "config",  # first since 24 Dec: the rest go by what the file changed
        "zone",
        "nightly",
        "day_start_repeats",
        "tick",
        "questions",
        "clashes",
        "integrations",
        "sync",
        "publish",
        "event_writes",
        "ratings",
        "meals",
        "pointless",
        "updates",
    ]
    assert [r["last_error"] for r in app.table("job_runs") if r["last_error"]] == []
    assumed = [(p["item_id"], p["minutes"]) for p in app.table("progress") if p["source"] == "assumed"]
    assert assumed == [(essay, 60)]
    assert (tmp_path / "backups" / "friday-2026-10-20.db").exists()
    assert {"warm": False, "reason": "nightly"} in worker.requests
    assert run_jobs(app, worker, tmp_path) == []  # nothing is due again straight away


def test_a_reviewed_day_gets_no_assumptions(app: App, tmp_path: Path) -> None:
    essay = app.do("add", text="essay due wed ~1h")["item"]["id"]
    app.do("pin", id=essay, start="2026-10-19T10:00", kind="locked")
    replan(app.conn, app.now_utc)
    app.at("2026-10-19T12:00").do("review_submit", entries=[])
    app.at("2026-10-20T04:00")
    run_jobs(app, Worker(), tmp_path)
    assert [p["source"] for p in app.table("progress")] == ["review"]


def test_materialize_adds_the_occurrences_that_came_into_range(app: App) -> None:
    app.do("add", text="gym every mon,wed ~1h")
    assert app.do("materialize")["message"] == "0 new occurrences"
    assert app.at("2026-10-26T09:00").do("materialize")["message"] == "2 new occurrences"


def test_tick_replans_when_a_block_boundary_passed_and_not_for_a_timer(app: App, tmp_path: Path) -> None:
    app.do("add", text="essay due tue 17:00 ~2h")
    replan(app.conn, app.now_utc)
    app.conn.execute("INSERT INTO job_runs (name, last_run_utc) VALUES ('nightly', '2026-10-19T13:00Z')")
    worker = Worker()
    assert (
        run_jobs(app, worker, tmp_path)
        == [
            "config",
            "zone",
            "day_start_repeats",
            "tick",
            "questions",
            "clashes",
            "integrations",
            "sync",
            "publish",
            "event_writes",
            "ratings",
            "meals",
            "pointless",
            "updates",
        ]  # fmt: skip
        and worker.requests == []
    )
    app.at("2026-10-19T09:15").do("start", id=1)  # the timer is an overlay on the plan, not a reason to replan
    app.at("2026-10-19T09:16")
    run_jobs(app, worker, tmp_path)
    assert worker.requests == []
    app.at(max(b["end"] for b in app.do("plan")["blocks"]))
    run_jobs(app, worker, tmp_path)
    assert worker.requests == [{"warm": True, "reason": "tick"}]


def test_backups_keep_the_newest(app: App, tmp_path: Path) -> None:
    for day in (18, 19, 20):
        backup(app.conn, tmp_path / "backups", 2, date(2026, 10, day))
    assert sorted(p.name for p in (tmp_path / "backups").iterdir()) == ["friday-2026-10-19.db", "friday-2026-10-20.db"]


class FullDisk:
    """The live database, whose copy stops part of the way through."""

    def backup(self, copy: Any) -> None:
        copy.execute("CREATE TABLE half (a)")
        copy.commit()
        raise sqlite3.OperationalError("disk I/O error")


def test_a_backup_that_fails_leaves_no_file_and_the_days_good_one(app: App, tmp_path: Path) -> None:
    """24 Dec, the second audit: a full disk left an empty friday-DATE.db, which read as that day's backup, and
    restored, as a new, empty Friday."""
    folder = tmp_path / "backups"
    good = backup(app.conn, folder, 2, date(2026, 10, 18)).read_bytes()
    for day in (18, 19):  # a second one of the same day too
        with pytest.raises(sqlite3.OperationalError):
            backup(FullDisk(), folder, 2, date(2026, 10, day))  # type: ignore[arg-type]
        assert [p.name for p in folder.iterdir()] == ["friday-2026-10-18.db"]
    assert (folder / "friday-2026-10-18.db").read_bytes() == good


def test_empty_backups_from_before_push_no_good_one_out(app: App, tmp_path: Path) -> None:
    folder = tmp_path / "backups"
    backup(app.conn, folder, 2, date(2026, 10, 14))
    for day in (15, 16, 17):
        (folder / f"friday-2026-10-{day}.db").touch()
    (folder / "friday-2026-10-17.db.part").write_bytes(b"cut short")  # Friday quit in the middle of one
    backup(app.conn, folder, 2, date(2026, 10, 18))
    assert sorted(p.name for p in folder.iterdir()) == ["friday-2026-10-14.db", "friday-2026-10-18.db"]


def test_jobs_wait_until_friday_is_set_up(tmp_path: Path) -> None:
    app = new_app(tmp_path)
    app.do("settings_set", key="sleep", value=None)
    # but for the settings file, which may be what sets it up (24 Dec, tests/server/test_config_in_part.py)
    assert run_jobs(app, Worker(), tmp_path) == ["config"]


def test_the_daemon_log_file_takes_every_logger_under_friday(tmp_path: Path) -> None:
    import logging

    from friday.server.logs import install

    where = install(tmp_path, "info")
    logging.getLogger("friday.commands").info("add by you: C7, 12 ms")
    logging.getLogger("friday.worker").warning("the solver worker exited")
    text = where.read_text()
    assert "friday.commands: add by you: C7" in text and "WARNING friday.worker" in text


def test_meals_you_let_friday_decide_are_planned_by_the_job(app: App, tmp_path: Path) -> None:
    app.do("settings_set", key="meal_tracking", value={"on": True})
    for day in range(12, 19):
        app.do("meal_log", kind="breakfast", start=f"2026-10-{day}T08:00", end=f"2026-10-{day}T08:15")
    app.do("rule_add", text="Let Friday decide breakfast")
    worker = Worker()
    run_jobs(app, worker, tmp_path)
    assert any(r["title"] == "Breakfast" for r in app.table("items"))
    assert {"warm": True, "reason": "meals"} in worker.requests


def test_the_integrations_are_read_before_the_calendars_and_mail(app: App, tmp_path: Path) -> None:
    """11 Nov, Friday Test: a first read of the Mac's calendars took minutes, and the integrations (quick) waited
    behind it; they come first now."""
    ran = run_jobs(app, Worker(), tmp_path)
    assert "integrations" in ran and "sync" in ran
    assert ran.index("integrations") < ran.index("sync"), ran


@pytest.mark.parametrize("keep", [0, -1])
def test_backups_kept_none_or_fewer_still_keep_todays_alone(app: App, tmp_path: Path, keep: int) -> None:
    # `[:-0]` is nothing to remove: 0 kept every backup ever made; -1 removed only the oldest
    for day in (18, 19, 20):
        backup(app.conn, tmp_path / "backups", keep, date(2026, 10, day))
    assert [p.name for p in (tmp_path / "backups").iterdir()] == ["friday-2026-10-20.db"]


@pytest.mark.parametrize("every", [0, -5])
def test_a_tick_of_no_minutes_comes_once_a_minute(every: int) -> None:
    settings = {"jobs": SimpleNamespace(tick_replan_min=every)}
    assert tick_due(None, 100, settings) and tick_due(99, 100, settings)
    assert not tick_due(100, 100, settings)  # not every pass of the loop, every thirty seconds


def test_a_job_whose_time_cant_be_told_is_said_and_the_others_still_run(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Whether a job is due was asked outside its try: one raising there (a time that can't be read) stopped every
    # job after it, each pass
    def broken(*args: Any) -> bool:
        raise ValueError("nightly_replan_at: '25:99' isn't a time")

    monkeypatch.setattr(jobs, "nightly_due", broken)
    ran = run_jobs(app, Worker(), tmp_path)
    assert "nightly" in ran and ran[-1] == "updates"
    (nightly,) = [r for r in app.table("job_runs") if r["name"] == "nightly"]
    assert nightly["last_status"] == "error" and "isn't a time" in nightly["last_error"]


def test_integrations_asked_for_are_read_at_once_not_only_once_their_minute_is_up(app: App, tmp_path: Path) -> None:
    """13 Nov: a first read (and a Reminders list switched back on) waited for the job's minute, up to a minute and
    a half; asked for (connected, a list switched, Sync now), the integrations are read at the loop's next wake."""
    run_jobs(app, Worker(), tmp_path)
    assert run_jobs(app, Worker(), tmp_path) == []  # within the minute: nothing due
    integrations.read_soon(app.conn, 1)
    assert run_jobs(app, Worker(), tmp_path) == ["integrations"]
    assert run_jobs(app, Worker(), tmp_path) == []  # asked once, read once


def test_the_loop_wakes_when_a_read_is_asked_for_and_still_stops_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import threading
    import time

    loop = jobs.JobLoop(tmp_path / "unused.db", Hub(), None, lambda: 0)
    integrations.READ_NOW.clear()
    threading.Timer(0.2, integrations.READ_NOW.set).start()
    began = time.monotonic()
    loop.rest()
    assert time.monotonic() - began < 20, "slept its thirty seconds through a read asked for"
    assert not integrations.READ_NOW.is_set()  # woken once, not every pass after
    loop.stopping.set()
    integrations.READ_NOW.set()
    monkeypatch.setattr(loop.stopping, "wait", lambda s: pytest.fail("waited to let a command commit while stopping"))
    loop.rest()


# 25 Nov, the user: "currently friday doesn't change timezones automatically": the Mac was on Chicago time
# (/etc/localtime changed that afternoon) and Friday still on New York's, so every time it showed was an hour off.
def in_the_app(monkeypatch: pytest.MonkeyPatch, zone: str | None) -> None:
    monkeypatch.setenv("FRIDAY_APP_VERSION", "0.6.8")
    monkeypatch.setattr(jobs, "device_zone", lambda: zone)


def zone(app: App) -> str:
    return load_settings(app.conn)["time"].timezone


def test_friday_follows_the_macs_time_zone_when_it_changes(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    worker = Worker()
    in_the_app(monkeypatch, "America/New_York")
    run_jobs(app, worker, tmp_path)
    assert zone(app) == "America/New_York"
    in_the_app(monkeypatch, "America/Chicago")  # landed in Chicago
    app.now_utc += 2
    run_jobs(app, worker, tmp_path)
    assert zone(app) == "America/Chicago"
    assert {"warm": True, "reason": "time zone"} in worker.requests
    said = app.conn.execute("SELECT actor, command FROM command_log ORDER BY id DESC LIMIT 1").fetchone()
    assert (said["actor"], said["command"]) == ("job", "settings_set")  # in the change list, Friday's doing


def test_a_zone_you_set_by_hand_stands_until_the_mac_moves_again(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    worker = Worker()
    in_the_app(monkeypatch, "America/Chicago")
    run_jobs(app, worker, tmp_path)
    assert zone(app) == "America/Chicago"  # differed at the first look: followed
    app.do("settings_set", key="time", value=load_settings(app.conn)["time"].model_dump() | {"timezone": "Asia/Tokyo"})
    app.now_utc += 2
    run_jobs(app, worker, tmp_path)
    assert zone(app) == "Asia/Tokyo"  # yours, while the Mac stays where it is
    in_the_app(monkeypatch, "Europe/London")
    app.now_utc += 2
    run_jobs(app, worker, tmp_path)
    assert zone(app) == "Europe/London"


def test_outside_the_mac_app_the_zone_is_left_alone(app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FRIDAY_APP_VERSION", raising=False)
    monkeypatch.setattr(jobs, "device_zone", lambda: "Asia/Tokyo")
    run_jobs(app, Worker(), tmp_path)
    assert zone(app) == "America/New_York"


def test_the_device_zone_is_read_from_its_zoneinfo_link(tmp_path: Path) -> None:
    from friday.core.time import device_zone

    zones = tmp_path / "var" / "db" / "timezone" / "zoneinfo" / "America"
    zones.mkdir(parents=True)
    (zones / "Chicago").write_text("")
    link = tmp_path / "localtime"
    link.symlink_to(zones / "Chicago")
    assert device_zone(str(link)) == "America/Chicago"
    plain = tmp_path / "plain"
    plain.write_text("")
    assert device_zone(str(plain)) is None
