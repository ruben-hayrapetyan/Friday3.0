"""The night's job goes on past a step that fails (23 Dec, the audit: a pause left by a deleted project made
`materialize` fail every night, and with it went the learning, the backup and the night's plan, night after night,
with nothing said). The failure is still written down, for Settings → Diagnose."""

from pathlib import Path
from typing import Any

import pytest

from friday.server import jobs
from tests.commands.helpers import App, new_app
from tests.server.test_jobs import Worker, run_jobs


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=3).at("2026-10-20T04:00")


def nightly_row(app: App) -> dict[str, Any]:
    return next(r for r in app.table("job_runs") if r["name"] == "nightly")


@pytest.mark.parametrize("broken", ["close_day", "materialize"])
def test_a_step_that_fails_doesnt_stop_the_rest(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, broken: str
) -> None:
    real, ran = jobs.run, []

    def run(conn: Any, name: str, *args: Any, **kwargs: Any) -> Any:
        ran.append(name)
        if name == broken:
            raise ValueError(f"{name} broke")
        return real(conn, name, *args, **kwargs)

    learned: list[int] = []
    monkeypatch.setattr(jobs, "run", run)
    monkeypatch.setattr(jobs, "learn_nightly", lambda conn, now_utc, user_id=1: learned.append(now_utc))
    worker = Worker()
    run_jobs(app, worker, tmp_path)
    assert ran[:2] == ["close_day", "materialize"] and learned == [app.now_utc]
    assert (tmp_path / "backups" / "friday-2026-10-20.db").exists()
    assert {"warm": False, "reason": "nightly"} in worker.requests
    assert (nightly_row(app)["last_status"], nightly_row(app)["last_error"]) == ("error", f"ValueError: {broken} broke")


def test_a_night_that_went_well_says_so(app: App, tmp_path: Path) -> None:
    run_jobs(app, Worker(), tmp_path)
    assert (nightly_row(app)["last_status"], nightly_row(app)["last_error"]) == ("ok", None)
