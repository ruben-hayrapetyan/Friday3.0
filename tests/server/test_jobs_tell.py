"""What the job loop tells the open page and the planner, and tries again (23 Dec, the audit): a change made without a
command of yours reaches both, as one made in the app does; a read you asked for is said however it went; and a time
zone it couldn't change to is tried again."""

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from friday.integrations import sync as integrations
from friday.planner.store import kv_get, load_settings
from friday.server import jobs
from friday.server.jobs import run_due
from tests.commands.helpers import App, new_app
from tests.integrations.contract import THU
from tests.integrations.fake_todoist import HARNESS as TODOIST
from tests.server.test_jobs import Worker, in_the_app, zone
from tests.server.test_jobs_problems import Recorder


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=3)


@pytest.fixture
def todoist(app: App, monkeypatch: pytest.MonkeyPatch) -> Any:
    """A Todoist connected, its to-dos coming straight in."""
    fake = TODOIST.fake(TODOIST.token)
    monkeypatch.setitem(integrations.TRANSPORTS, "todoist", fake.transport)
    source = app.do("integration_connect", kind="todoist", token=TODOIST.token)["source"]["id"]
    app.do("integration_set", id=source, arrival="straight")
    return fake


def passed(app: App, tmp_path: Path) -> tuple[list[str], list[str]]:
    """One pass of the loop eleven minutes on: the page told to read again, and what the planner was asked for (not the
    tick's: with no plan yet it asks each time)."""
    app.now_utc += 11
    hub, worker = Recorder(), Worker()
    run_due(app.conn, app.now_utc, hub, worker, tmp_path / "backups")  # type: ignore[arg-type]
    return [e for e in hub.events if e == "items.changed"], [
        r["reason"] for r in worker.requests if r["reason"] != "tick"
    ]


def settled(app: App, tmp_path: Path) -> None:
    passed(app, tmp_path)
    assert passed(app, tmp_path) == ([], []), "nothing new: nothing said"


# A to-do app's to-dos


def test_one_ticked_off_there_refreshes_the_page_and_replans(app: App, todoist: Any, tmp_path: Path) -> None:
    task = TODOIST.add(todoist, "Pay rent", THU)
    settled(app, tmp_path)
    TODOIST.finish(todoist, task)
    events, asked = passed(app, tmp_path)
    assert [i["status"] for i in app.table("items")] == ["done"]
    assert events == ["items.changed"] and asked == ["integrations"]
    assert passed(app, tmp_path) == ([], [])  # said once


def test_a_suggestion_withdrawn_because_its_done_there_refreshes_the_page(
    app: App, todoist: Any, tmp_path: Path
) -> None:
    (source,) = app.do("integrations")
    app.do("integration_set", id=source["id"], arrival="inbox")
    task = TODOIST.add(todoist, "Pay rent", THU)
    settled(app, tmp_path)
    TODOIST.finish(todoist, task)
    assert passed(app, tmp_path)[0] == ["items.changed"]
    assert [s["status"] for s in app.table("suggestions")] == ["superseded"]


def test_one_you_had_ticked_off_here_first_says_nothing_new(app: App, todoist: Any, tmp_path: Path) -> None:
    TODOIST.add(todoist, "Pay rent", THU)
    settled(app, tmp_path)
    app.do("done", id=app.table("items")[0]["id"])
    integrations.send_writes(app.conn, app.now_utc)
    assert passed(app, tmp_path) == ([], [])


# What a read you asked for came to


def fails(conn: sqlite3.Connection, source: int, said: str | None) -> Any:
    def sync(conn: sqlite3.Connection, *args: Any, **kwargs: Any) -> int:
        conn.execute("DELETE FROM kv WHERE key = 'sync_now'")
        conn.execute("UPDATE sources SET last_error = ? WHERE id = ?", [said, source])
        return 0

    return sync


def test_a_new_links_failed_read_is_shown_and_only_when_it_changes(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(jobs, "sync", lambda *args, **kwargs: 0)
    settled(app, tmp_path)
    app.do("source_add", kind="ics", name="Classes", url="https://cal.example/gone.ics")
    (source,) = app.table("sources")
    monkeypatch.setattr(jobs, "sync", fails(app.conn, source["id"], "The calendar link isn't there any more"))
    assert passed(app, tmp_path) == (["items.changed"], [])  # the page only: nothing to plan again
    assert passed(app, tmp_path) == ([], [])  # the same trouble again isn't news
    monkeypatch.setattr(jobs, "sync", fails(app.conn, source["id"], None))
    assert passed(app, tmp_path) == (["items.changed"], [])  # nor is it when it goes


def test_sync_now_with_nothing_new_still_shows_when_it_read(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(jobs, "sync", fails(app.conn, 0, None))
    settled(app, tmp_path)
    app.do("sync_now")  # the calendars and mail, and the to-do apps
    events, asked = passed(app, tmp_path)
    assert events and asked == []


def test_an_integration_asked_to_be_read_shows_when_it_was_or_why_it_wasnt(
    app: App, todoist: Any, tmp_path: Path
) -> None:
    settled(app, tmp_path)
    integrations.read_soon(app.conn, 1)
    assert passed(app, tmp_path) == (["items.changed"], [])
    todoist.fail_next(503)
    assert passed(app, tmp_path) == (["items.changed"], [])  # failing by itself is news too


def test_a_problem_with_google_shows_at_once(app: App, tmp_path: Path) -> None:
    settled(app, tmp_path)
    app.do("settings_set", key="gcal", value={"read": ["primary"]})
    assert passed(app, tmp_path)[0] == ["items.changed"]
    assert "google" in kv_get(app.conn, "server_problems")


# friday.toml


def test_a_setting_saved_in_friday_toml_replans(app: App, tmp_path: Path, no_personal_config: Path) -> None:
    settled(app, tmp_path)
    (no_personal_config / "friday.toml").write_text('[daily_cap]\nmon = 3\ntue = 3\nwed = 3\nthu = 3\nfri = 3\n'
                                                    "sat = 3\nsun = 3\n")  # fmt: skip
    assert passed(app, tmp_path) == (["items.changed"], ["config"])
    assert load_settings(app.conn)["daily_cap"]["mon"] == 3
    assert passed(app, tmp_path) == ([], [])


# The Mac's time zone


def test_a_zone_that_couldnt_be_changed_to_is_tried_again(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It was written down as seen first, so one "database is locked" left Friday on the old zone for good."""
    in_the_app(monkeypatch, "America/New_York")
    passed(app, tmp_path)
    in_the_app(monkeypatch, "America/Chicago")
    real = jobs.run

    def held(conn: Any, name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "settings_set":
            raise sqlite3.OperationalError("database is locked")
        return real(conn, name, *args, **kwargs)

    monkeypatch.setattr(jobs, "run", held)
    passed(app, tmp_path)
    assert zone(app) == "America/New_York"
    monkeypatch.setattr(jobs, "run", real)
    assert "time zone" in passed(app, tmp_path)[1] and zone(app) == "America/Chicago"


def test_a_zone_friday_toml_sets_is_asked_for_once_not_every_minute(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app.conn.execute("INSERT INTO kv (user_id, key, value) VALUES (1, 'config_keys', ?)", [json.dumps(["time"])])
    in_the_app(monkeypatch, "America/Chicago")
    asked: list[str] = []
    real = jobs.run
    monkeypatch.setattr(jobs, "run", lambda conn, name, *a, **k: (asked.append(name), real(conn, name, *a, **k))[1])
    for _ in range(3):
        passed(app, tmp_path)
    assert asked.count("settings_set") == 1 and zone(app) == "America/New_York"


# The banners (24 Dec, the second audit: set and cleared by three jobs without a word to the open page, one came late
# and stayed in the Plan page's red pill after the trouble was over)


def told(app: App, tmp_path: Path) -> list[str]:
    """A minute later: what the page was told of its status."""
    app.now_utc += 1
    hub = Recorder()
    run_due(app.conn, app.now_utc, hub, None, tmp_path / "backups")  # type: ignore[arg-type]
    return [e for e in hub.events if e == "status.changed"]


def raising(error: Exception) -> Any:
    def job(*args: Any, **kwargs: Any) -> Any:
        raise error

    return job


def test_a_failing_publish_is_told_as_it_comes_and_as_it_goes(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settled(app, tmp_path)
    monkeypatch.setattr(jobs, "publish_plan", raising(RuntimeError("calendar not found")))
    assert told(app, tmp_path) == ["status.changed"]  # the job raises too: told all the same
    assert told(app, tmp_path) == []  # the same trouble again isn't news
    monkeypatch.setattr(jobs, "publish_plan", lambda *args: False)
    assert told(app, tmp_path) == ["status.changed"] and told(app, tmp_path) == []


def test_a_change_waiting_for_google_is_told_as_it_comes_and_as_it_goes(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settled(app, tmp_path)
    monkeypatch.setattr(jobs, "waiting_writes", lambda *args: ["Your change to Dentist isn't in Google yet: …"])
    assert told(app, tmp_path) == ["status.changed"] and told(app, tmp_path) == []
    monkeypatch.setattr(jobs, "waiting_writes", lambda *args: [])
    assert told(app, tmp_path) == ["status.changed"] and told(app, tmp_path) == []


def test_a_settings_file_that_cant_be_used_is_told_as_it_comes_and_as_it_goes(
    app: App, tmp_path: Path, no_personal_config: Path
) -> None:
    settled(app, tmp_path)
    (no_personal_config / "friday.toml").write_text("[planner\n")
    assert told(app, tmp_path) == ["status.changed"] and told(app, tmp_path) == []
    (no_personal_config / "friday.toml").unlink()
    assert told(app, tmp_path) == ["status.changed"] and told(app, tmp_path) == []
