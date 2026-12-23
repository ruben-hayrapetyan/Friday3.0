"""What several parts of the server keep under one key is changed one at a time (23 Dec, the audit: the planner setting
its banner as the job loop set one of its own lost one of the two, 167 times in 200 tried together)."""

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from friday.commands.inbox import record_spend, spend
from friday.core import problems
from friday.core.db import connect, transaction
from friday.planner.store import kv_get
from friday.server.worker import set_problem

ROUNDS = 60


def together(path: Path, *works: Callable[[Any], None]) -> None:
    """Each on a connection and a thread of its own, begun at the same moment."""
    ready = threading.Barrier(len(works))
    failed: list[BaseException] = []

    def go(work: Callable[[Any], None]) -> None:
        conn = connect(path)
        try:
            ready.wait(10)
            work(conn)
        except BaseException as error:  # noqa: BLE001 (raised again below, in the test's own thread)
            failed.append(error)
        finally:
            conn.close()

    threads = [threading.Thread(target=go, args=(work,)) for work in works]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert not failed, failed


def test_two_banners_set_at_once_are_both_kept(tmp_path: Path) -> None:
    path = tmp_path / "friday.db"
    conn = connect(path)
    for n in range(ROUNDS):
        together(path, lambda c, n=n: set_problem(c, 1, "worker", f"planner {n}"),
                 lambda c, n=n: set_problem(c, 1, "sources", f"source {n}"))  # fmt: skip
        assert kv_get(conn, "server_problems") == {"worker": f"planner {n}", "sources": f"source {n}"}
    together(path, lambda c: set_problem(c, 1, "worker", None), lambda c: set_problem(c, 1, "google", "connect it"))
    assert set(kv_get(conn, "server_problems")) == {"sources", "google"}  # one cleared stays cleared


def test_two_problems_noted_at_once_are_both_kept(tmp_path: Path) -> None:
    path = tmp_path / "friday.db"
    conn = connect(path)
    for n in range(ROUNDS // 2):
        together(path, *(lambda c, who=who, n=n: problems.note(c, 1, n, who, "failed") for who in ("Slack", "Canvas")))
    assert len(problems.kept(conn, 1)) == ROUNDS // 2 * 2


def test_two_ai_calls_at_once_are_both_counted(tmp_path: Path) -> None:
    path = tmp_path / "friday.db"
    conn = connect(path)
    for _ in range(ROUNDS // 2):
        together(path, *[lambda c: record_spend(c, 1, "2026-10-19", 10)] * 2)
    assert spend(conn, 1, "2026-10-19") == {"calls": ROUNDS // 2 * 2, "tokens": ROUNDS // 2 * 20}


def test_each_still_works_inside_a_change_of_its_own(tmp_path: Path) -> None:
    conn = connect(tmp_path / "friday.db")
    with transaction(conn):
        set_problem(conn, 1, "worker", "failed")
        problems.note(conn, 1, 5, "Slack", "failed")
        record_spend(conn, 1, "2026-10-19", 10)
        assert conn.in_transaction
    assert kv_get(conn, "server_problems") == {"worker": "failed"} and len(problems.kept(conn, 1)) == 1


def test_a_banner_already_as_it_is_writes_nothing(tmp_path: Path) -> None:
    """The job loop says each of its banners every minute: nothing to wait for the database for."""
    conn = connect(tmp_path / "friday.db")
    set_problem(conn, 1, "sources", "Slack couldn't be read")
    before = conn.total_changes
    set_problem(conn, 1, "sources", "Slack couldn't be read")
    set_problem(conn, 1, "worker", None)
    assert conn.total_changes == before
