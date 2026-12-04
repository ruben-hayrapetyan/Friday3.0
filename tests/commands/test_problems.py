"""Settings → Advanced → Diagnose (3 Dec, a tester's screenshot: "Friday couldn't read Apple Reminders (FieldError) ...
the details are in Settings → Advanced → Diagnose", where nothing was; the words date from 8 Nov and the details went
only to the server's log). The user's choice: what went wrong, in words, with its detail. `problems` lists what an
integration couldn't read, a plan Friday couldn't make, an error on the server or on your screen, and a failed job.

Black box: what `problems` says after each. Glass box: core/problems keeps the last 100. And every message that
sends you to Diagnose sends you somewhere that exists."""

import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from friday.core import problems as kept
from friday.integrations import sync
from tests.commands.helpers import App, new_app
from tests.integrations.contract import World
from tests.integrations.fake_mac_reminders import HARNESS

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def test_with_nothing_wrong_it_says_nothing(app: App) -> None:
    assert app.do("problems") == []


def test_an_integration_that_cant_be_read_is_there_with_where_in_friday_it_failed(tmp_path: Path) -> None:
    """The tester's: Apple Reminders raised inside the read; its box points to Diagnose, which now has the detail."""
    w = World(HARNESS, new_app(tmp_path), HARNESS.fake(""))
    w.connect()
    w.fake.add("Call mom")

    def broken(*_: object) -> list:
        raise KeyError("due")

    original = sync.found_of
    sync.found_of = broken  # type: ignore[assignment]
    try:
        w.sync()
    finally:
        sync.found_of = original
    (problem,) = w.app.do("problems")
    assert problem["where"] == "Apple Reminders"
    assert problem["what"] == "Friday couldn't read Apple Reminders"
    assert "KeyError: 'due'" in problem["detail"] and "found_of" not in problem["what"]
    assert "broken" in problem["detail"]  # the frame it came from, for the report


def test_a_plan_that_couldnt_be_made_is_there(app: App, tmp_path: Path) -> None:
    from friday.server.worker import Supervisor

    worker = Supervisor.__new__(Supervisor)
    worker.user_id, worker.clock = 1, lambda: app.now_utc
    worker.hub = type("Hub", (), {"publish": lambda *_: None})()
    worker.db_path = tmp_path / "friday.db"

    worker.release = lambda *_: None  # type: ignore[method-assign]
    job = SimpleNamespace(snapshot=SimpleNamespace(generation=3))
    worker.failed(app.conn, job, "Traceback ...\nValueError: no room")  # type: ignore[arg-type]
    (problem,) = app.do("problems")
    assert (problem["where"], problem["what"]) == ("Planning", "Friday couldn't make a new plan")
    assert "ValueError: no room" in problem["detail"]


def test_an_error_on_your_screen_and_a_failed_job_are_there_newest_first(app: App) -> None:
    app.do("report", where="window #/todo", message="x is undefined")
    app.at("2026-10-19T10:00")
    app.conn.execute(
        "INSERT INTO job_runs (user_id, name, last_run_utc, last_status, last_error) VALUES (1, 'sync', ?, 'error', ?)",
        ["2026-10-19T14:00Z", "calendar answered 503"],
    )
    found = app.do("problems")
    assert [(p["where"], p["what"]) for p in found] == [
        ("Friday's sync job", "sync failed"),
        ("The app", "x is undefined"),
    ]


def test_two_weeks_back_by_default_and_the_last_hundred_kept(app: App) -> None:
    for n in range(105):
        kept.note(app.conn, 1, app.now_utc - 15 * 1440 + n, "Gmail", f"old {n}")
    assert app.do("problems") == []
    assert len(app.do("problems", days=30)) == 100
    assert app.do("problems", days=30)[-1]["what"] == "old 5"  # the first five gone


def test_every_message_sending_you_to_diagnose_sends_you_somewhere_there() -> None:
    """The words "Settings → Advanced → Diagnose" anywhere Friday says them, and a Diagnose in Advanced to find."""
    said = [p for p in (ROOT / "src").rglob("*.py") if "Advanced → Diagnose" in p.read_text()]
    said += [
        p
        for p in (ROOT / "web/src").rglob("*.ts*")
        if "Advanced → Diagnose" in p.read_text() and ".test." not in p.name
    ]
    assert said, "the words are said somewhere"
    advanced = (ROOT / "web/src/settings/Advanced.tsx").read_text()
    assert re.search(r'<Block title="Diagnose">\s*<Diagnose />', advanced)
