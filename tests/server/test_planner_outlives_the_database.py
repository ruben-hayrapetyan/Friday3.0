"""The planner's thread outlives a database it can't write to, and plans again (23 Dec, the audit: held for some ten
seconds as a plan was being saved, or a full disk, the banner saying so failed the same way and ended the thread:
changes were saved and nothing was planned again until Friday restarted, with nothing said). And a plan asked for from
scratch stays that when something changes while it's made."""

import sqlite3
import time
from pathlib import Path
from typing import Any

import pytest

from friday.core import problems
from friday.planner.service import plan_snapshot
from friday.planner.snapshot import take_snapshot
from friday.planner.store import current_plan, kv_get
from friday.server import worker
from friday.server.worker import Job, Supervisor, Waiter
from tests.commands.helpers import App, new_app
from tests.server.test_worker_supervisor import Pipe, Recorder, never_cancelled


class Alive:
    exitcode = None

    def is_alive(self) -> bool:
        return True


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path, horizon_days=3)
    app.do("add", text="essay due tue 17:00 ~2h")
    return app


@pytest.fixture
def made(app: App, tmp_path: Path) -> Supervisor:
    """A supervisor whose child is a stand-in that says nothing by itself."""
    made = Supervisor(tmp_path / "friday.db", Recorder(), lambda: app.now_utc, tmp_path / "rules")  # type: ignore[arg-type]
    made.pipe, made.process = Pipe(), Alive()  # type: ignore[assignment]
    return made


def held(*args: Any, **kwargs: Any) -> None:
    raise sqlite3.OperationalError("database is locked")


def turns(made: Supervisor, *steps: Any) -> list[int]:
    """The loop run with these steps in turn, then stopped; returns the turns it got to."""
    got: list[int] = []
    waiting = list(steps)

    def step(conn: sqlite3.Connection) -> None:
        got.append(len(got) + 1)
        now = waiting.pop(0)
        if not waiting:
            made.stopping.set()
        now(conn)

    made.step = step  # type: ignore[method-assign]
    made.loop()
    return got


def wait_of(made: Supervisor) -> float | None:
    return None if made.due is None else made.due - time.monotonic()


def test_the_thread_goes_on_when_even_saying_so_fails(made: Supervisor, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker, "set_problem", held)
    waiting = Waiter(10**6)
    made.waiters.append(waiting)
    assert turns(made, held, held, lambda conn: None) == [1, 2, 3]  # said from the second on (24 Dec)
    assert waiting.done.is_set() and waiting.plan_id is None  # whoever waits for a plan is answered, not left waiting


def test_what_was_being_planned_is_asked_for_again_a_little_later(made: Supervisor) -> None:
    turns(made, held, lambda conn: None)
    assert 20 < (wait_of(made) or 0) <= 31, "at once would go round and round while the database is held"


def test_a_change_made_meanwhile_isnt_put_off_by_the_retry(made: Supervisor) -> None:
    made.request(0)
    turns(made, held, lambda conn: None)
    assert (wait_of(made) or 0) <= 0


def test_a_fault_that_isnt_the_databases_isnt_tried_over_and_over(made: Supervisor) -> None:
    def broken(conn: sqlite3.Connection) -> None:
        raise RuntimeError("a bad snapshot")

    turns(made, broken, lambda conn: None)
    assert made.due is None


def test_a_transaction_left_open_is_let_go(made: Supervisor) -> None:
    seen: list[bool] = []

    def begun(conn: sqlite3.Connection) -> None:
        conn.execute("BEGIN IMMEDIATE")
        held()

    turns(made, begun, lambda conn: seen.append(conn.in_transaction))
    assert seen == [False]


def test_a_finished_plan_that_couldnt_be_saved_is_made_again_from_scratch_if_it_was(
    app: App, made: Supervisor, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = worker.save_plan
    monkeypatch.setattr(worker, "save_plan", held)
    made.request(0, warm=False, reason="nightly")
    made.maybe_start(app.conn)
    (snapshot, warm) = made.pipe.said[0]  # type: ignore[attr-defined]
    assert warm is False
    plan = plan_snapshot(snapshot, False, never_cancelled())
    turns(made, lambda conn: made.finished(conn, "plan", plan), lambda conn: None)
    assert current_plan(app.conn, 1) is None and (made.warm, made.reason) == (False, "nightly")
    monkeypatch.setattr(worker, "save_plan", real)
    made.due = 0.0  # its half minute is up
    made.maybe_start(app.conn)
    assert made.pipe.said[-1][1] is False  # type: ignore[attr-defined]
    made.finished(app.conn, "plan", plan)
    assert current_plan(app.conn, 1) is not None


@pytest.mark.parametrize(("first", "then"), [(False, False), (True, True)])
def test_a_plan_from_scratch_made_stale_is_followed_by_one_from_scratch(
    app: App, made: Supervisor, first: bool, then: bool
) -> None:
    """23 Dec, the audit: something changed while the night's plan from scratch was being made, and only a warm one
    took its place, though "any cold request makes it cold"."""
    made.job = Job(take_snapshot(app.conn, app.now_utc, 1), first, "nightly")
    made.request(0)
    made.maybe_start(app.conn)
    assert made.job.cancelled and made.warm is then
    made.job = None  # its answer thrown away
    made.maybe_start(app.conn)
    assert made.pipe.said[-1][1] is then  # type: ignore[attr-defined]
    assert made.warm is True  # the next one is warm again


# What the Plan page's red pill says of it (24 Dec, the second audit: "the planner failed; see the server log", for a
# hold-up of a few seconds too, which the retry put right by itself)


def pill(app: App) -> str | None:
    return kv_get(app.conn, "server_problems", {}).get("worker")


def test_a_passing_hold_up_isnt_said_and_one_that_lasts_is_in_words(app: App, made: Supervisor) -> None:
    turns(made, held, lambda conn: None)
    assert pill(app) is None and made.due is not None
    made.stopping.clear()
    turns(made, held, lambda conn: None)
    assert pill(app) == "Friday couldn't make a new plan, so the last one stays. It tries again by itself."


def test_a_plan_saved_since_makes_the_next_hold_up_a_first_one(app: App, made: Supervisor) -> None:
    turns(made, held, lambda conn: None)
    made.job = Job(take_snapshot(app.conn, app.now_utc, 1), True, "commands")
    made.finished(app.conn, "plan", plan_snapshot(made.job.snapshot, True, never_cancelled()))
    made.stopping.clear()
    turns(made, held, lambda conn: None)
    assert pill(app) is None


def test_any_other_fault_is_said_at_once_with_its_details_in_diagnose(app: App, made: Supervisor) -> None:
    def broken(conn: sqlite3.Connection) -> None:
        raise RuntimeError("a bad snapshot")

    turns(made, broken, lambda conn: None)
    assert pill(app) == (
        "Friday couldn't make a new plan, so the last one stays. It tries again with your next change; if this stays, "
        "the details are in Settings → Advanced → Diagnose."
    )
    (kept,) = problems.kept(app.conn, 1)
    assert (kept["where"], kept["what"]) == ("Planning", "Friday couldn't make a new plan")
    assert "RuntimeError: a bad snapshot" in kept["detail"] and "in broken" in kept["detail"]
