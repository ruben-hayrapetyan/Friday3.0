"""The job loop's banners and failures (server/jobs.py): a job that raises is recorded and the others still run,
publishing's failure is said in words, `friday.toml` changing tells the app, and Google or Gmail chosen but not
connected is said with where to connect."""

import sqlite3
import time
from pathlib import Path
from typing import Any

import pytest

from friday.planner.store import kv_get
from friday.server import jobs
from friday.server.jobs import run_due
from tests.commands.helpers import App, new_app


class Recorder:
    def __init__(self) -> None:
        self.events: list[str] = []

    def publish(self, event: str, data: Any = None) -> None:
        self.events.append(event)


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=3)


def run_jobs(app: App, tmp_path: Path, hub: Recorder | None = None) -> list[str]:
    return run_due(app.conn, app.now_utc, hub or Recorder(), None, tmp_path / "backups")  # type: ignore[arg-type]


def problems(app: App) -> dict[str, str]:
    return kv_get(app.conn, "server_problems", {}, 1)


def job_run(app: App, name: str) -> dict[str, Any]:
    return next(r for r in app.table("job_runs") if r["name"] == name)


def test_a_failing_publish_is_said_recorded_and_the_other_jobs_still_run(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def publish_plan(*args: Any) -> None:
        raise RuntimeError("quota exceeded")

    monkeypatch.setattr(jobs, "publish_plan", publish_plan)
    ran = run_jobs(app, tmp_path)
    assert "publish" in ran and ran[-1] == "updates"
    assert problems(app)["publish"] == (
        "Your latest plan isn't on Google Calendar yet: Google failed in a way Friday didn't expect (RuntimeError: "
        "quota exceeded). The details are in Settings → Advanced → Diagnose."
    )
    run = job_run(app, "publish")
    assert run["last_status"] == "error" and run["last_error"] == "RuntimeError: quota exceeded"
    assert job_run(app, "event_writes")["last_status"] == "ok"
    monkeypatch.setattr(jobs, "publish_plan", lambda *args: None)
    app.at("2026-10-19T09:05")
    run_jobs(app, tmp_path)
    assert "publish" not in problems(app) and job_run(app, "publish")["last_status"] == "ok"


class RefreshError(Exception):
    """Google's, for a sign-in it no longer takes."""


OFFLINE = OSError("Unable to find the server at www.googleapis.com")
EXPIRED = RefreshError("invalid_grant: Token has been expired or revoked.", {"error": "invalid_grant"})


def publishing(app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception | None, min: int = 1) -> Any:
    """The banner a minute (or more) later, with publishing going this way."""

    def publish_plan(*args: Any) -> bool:
        if error is not None:
            raise error
        return True

    monkeypatch.setattr(jobs, "publish_plan", publish_plan)
    app.now_utc += min
    run_jobs(app, tmp_path)
    return problems(app).get("publish")


def test_a_moment_without_internet_isnt_said_of_publishing_and_a_long_one_is_in_words(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """24 Dec, the second audit: the red pill read "Publishing to Google Calendar failed: Unable to find the server at
    www.googleapis.com" at the first plan made with the Wi-Fi off."""
    for _ in range(5):
        assert publishing(app, tmp_path, monkeypatch, OFFLINE) is None
    assert publishing(app, tmp_path, monkeypatch, OFFLINE) == (
        "Your latest plan isn't on Google Calendar yet: Friday can't reach the internet. It sends it once you're back "
        "online."
    )
    assert publishing(app, tmp_path, monkeypatch, None) is None
    assert publishing(app, tmp_path, monkeypatch, OFFLINE, 60) is None  # another moment, counted from its own start


def test_an_expired_sign_in_says_at_once_to_connect_again(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert publishing(app, tmp_path, monkeypatch, EXPIRED) == (
        "Your latest plan isn't on Google Calendar yet: Google wants you to sign in again. Connect it again in "
        "Settings → Integrations and Friday sends it."
    )


def test_google_slow_or_down_waits_too_and_is_said_without_its_code(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    down = RuntimeError("<HttpError 503 when requesting https://www.googleapis.com/calendar/v3/x?key=1>")
    down.status_code = 503  # type: ignore[attr-defined]
    assert publishing(app, tmp_path, monkeypatch, down) is None
    said = publishing(app, tmp_path, monkeypatch, down, 6)
    assert "Google had a problem on its side (503)" in said and "http" not in said.lower()
    assert "RuntimeError" in job_run(app, "publish")["last_error"]  # as Google said it, for Diagnose


def test_a_changed_settings_file_tells_the_app(app: App, tmp_path: Path, no_personal_config: Path) -> None:
    run_jobs(app, tmp_path)
    (no_personal_config / "friday.toml").write_text("[planner]\ndebounce_s = 7\n")
    heard = Recorder()
    app.at("2026-10-19T09:05")
    run_jobs(app, tmp_path, heard)
    assert "items.changed" in heard.events
    assert [r["actor"] for r in app.table("command_log")][-1] == "config"


def test_google_chosen_but_not_connected_says_where_to_connect(app: App, tmp_path: Path) -> None:
    app.do("settings_set", key="gcal", value={"read": ["primary"]})
    run_jobs(app, tmp_path)
    assert problems(app)["google"] == (
        "Google isn't connected: press Connect under Google Calendar in Settings → Integrations"
    )


def test_gmail_on_without_its_permission_says_to_allow_it(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # An account connected for its calendars only: no Gmail scope.
    monkeypatch.setattr(jobs, "connected", lambda folder, scopes=(): not scopes)
    app.do("settings_set", key="gmail", value={"enabled": True})
    assert jobs.google_problem(app.conn, jobs.load_settings(app.conn), tmp_path) == (
        "Gmail isn't allowed yet: press Allow Gmail beside your account under Gmail in Settings → Integrations"
    )
    monkeypatch.setattr(jobs, "connected", lambda folder, scopes=(): True)
    assert jobs.google_problem(app.conn, jobs.load_settings(app.conn), tmp_path) is None


def test_the_job_loop_outlives_a_database_held_too_long(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # Recording a job's run is a write: the database held past its five seconds raised "database is locked" out of
    # the loop's thread, and no sync, plan tick or backup ran again until Friday restarted
    calls: list[int] = []

    def run_due(*args: Any) -> list[str]:
        calls.append(1)
        if len(calls) == 1:
            raise sqlite3.OperationalError("database is locked")
        return []

    monkeypatch.setattr(jobs, "run_due", run_due)
    monkeypatch.setattr(jobs, "WAKE_S", 0.05)
    loop = jobs.JobLoop(tmp_path / "friday.db", Recorder(), None, lambda: app.now_utc)  # type: ignore[arg-type]
    loop.start()
    try:
        for _ in range(100):
            if len(calls) >= 2:
                break
            time.sleep(0.05)
        assert len(calls) >= 2 and loop.thread.is_alive()
        assert "database is locked" in caplog.text
    finally:
        loop.stop()
