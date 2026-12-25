"""When a new version of Friday for Linux counts as up (23 Dec, the audit): once it has answered, not once its port is
open. One whose answers fail on your data cleared start.sh's `trying` all the same, so the version before was never put
back: opening Friday said it didn't start, each time, with nothing in the app to get out of it. The real server class,
with a stand-in for what it answers."""

import socket
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
import uvicorn
from fastapi import FastAPI, HTTPException

from friday.core import data_copy
from friday.server.events import Hub
from friday.server.main import Quick


def within(seconds: float, holds: Callable[[], bool]) -> bool:
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if holds():
            return True
        time.sleep(0.02)
    return False


class Running:
    def __init__(self, status: Callable[[], dict], data: Path | None = None) -> None:
        app = FastAPI()
        app.get("/api/q/status")(status)
        app.get("/")(lambda: {})
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            self.port = free.getsockname()[1]
        self.server = Quick(uvicorn.Config(app, port=self.port, log_level="critical"), Hub())
        self.server.data = data
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        assert within(20, lambda: self.server.started)

    def stop(self) -> None:
        self.server.stop()
        self.thread.join(20)


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "friday-app"
    for number in ("0.9.1.1", "0.9.2.1", "0.9.3.1"):
        (folder / "versions" / number).mkdir(parents=True)
    (folder / "current").symlink_to("versions/0.9.3.1")
    (folder / "previous").symlink_to("versions/0.9.2.1")
    (folder / "trying").write_text("1\n")
    monkeypatch.setenv("FRIDAY_APP_HOST", "linux")
    monkeypatch.setenv("FRIDAY_APP_PATH", str(folder))
    return folder


@pytest.fixture
def run() -> Iterator[Callable[[Callable[[], dict]], Running]]:
    ran: list[Running] = []

    def go(status: Callable[[], dict], data: Path | None = None) -> Running:
        ran.append(Running(status, data))
        return ran[-1]

    yield go
    for one in ran:
        one.stop()


def test_a_version_whose_answers_fail_hasnt_come_up(root: Path, run: Callable) -> None:
    def broken() -> dict:
        raise HTTPException(500)

    run(broken)
    time.sleep(2.5)  # long enough to have asked more than once
    assert (root / "trying").read_text() == "1\n", "start.sh puts the one before back"
    assert (root / "versions" / "0.9.1.1").exists(), "nothing is dropped until it has"


def test_one_that_hangs_hasnt_come_up(root: Path, run: Callable) -> None:
    let_go = threading.Event()

    def hangs() -> dict:
        let_go.wait(20)
        return {}

    run(hangs)
    time.sleep(1.5)
    assert (root / "trying").exists()
    let_go.set()  # slow, then there: up after all
    assert within(20, lambda: not (root / "trying").exists())


def test_one_that_answers_has_even_if_not_at_first(root: Path, run: Callable) -> None:
    asked = []

    def status() -> dict:
        asked.append(1)
        if len(asked) < 3:
            raise HTTPException(503)
        return {"ready": False}  # not set up yet is an answer too

    run(status)
    assert within(20, lambda: not (root / "trying").exists())
    assert within(5, lambda: not (root / "versions" / "0.9.1.1").exists()), "older versions go"
    assert (root / "versions" / "0.9.2.1").exists()
    count = len(asked)
    time.sleep(1.5)
    assert len(asked) == count, "asked no more once it has"


def test_one_stopped_before_it_answered_hasnt(root: Path, run: Callable) -> None:
    def broken() -> dict:
        raise HTTPException(500)

    one = run(broken)
    one.stop()
    names = [t.name for t in threading.enumerate()]
    assert within(5, lambda: "linux-came-up" not in [t.name for t in threading.enumerate()]), names
    assert (root / "trying").exists()


def test_the_copy_of_your_data_is_kept_until_it_has_come_up(root: Path, tmp_path: Path, run: Callable) -> None:
    """24 Dec, the user's answer: the data from before the update is there to go back to for as long as start.sh may put
    the version before back, and gone once it won't: what's done from then on is never written over."""
    data = tmp_path / "data"
    data.mkdir()
    with sqlite3.connect(data / "friday.db") as conn:
        conn.execute("CREATE TABLE items (title TEXT)")
    data_copy.copy(data, "0.9.3.1")
    let_answer = threading.Event()

    def status() -> dict:
        if not let_answer.is_set():
            raise HTTPException(500)
        return {}

    run(status, data)
    time.sleep(1.5)
    assert (data / "before-update" / "friday.db").exists() and (root / "trying").exists()
    let_answer.set()
    assert within(20, lambda: not (data / "before-update").exists())
    assert not (root / "trying").exists(), "start.sh has nothing to put back by then"
    # it's named aside, then deleted: nothing of it's left soon after (25 Dec, GitHub's checks looked in between)
    assert within(20, lambda: [f.name for f in data.iterdir()] == ["friday.db"]), sorted(data.iterdir())


def test_the_macs_server_asks_itself_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, run: Callable) -> None:
    monkeypatch.delenv("FRIDAY_APP_HOST", raising=False)
    monkeypatch.setenv("FRIDAY_APP_PATH", str(tmp_path))
    asked = []
    run(lambda: asked.append(1) or {})
    time.sleep(1.5)
    assert asked == []
