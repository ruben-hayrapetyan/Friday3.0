"""`fridayd try` (server/tryout.py): whether this version of Friday starts here, on this data, asked before an update
goes in (25 Dec, the user: "there shouldn't be a version that doesn't start on a mac"). Black box: the exit code, what
it says, and that your own data and the port you use are left alone."""

import os
import socket
import sqlite3
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from friday.commands.registry import REGISTRY
from friday.core.db import connect
from friday.server import app as app_module
from friday.server import main as fridayd
from friday.server import tryout

PAGE = '<html><head><script type="module" src="/assets/index-1.js"></script></head><body><div id="root"></div></body>'


@pytest.fixture
def web(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "web"
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text(PAGE)
    (folder / "assets" / "index-1.js").write_text("draw()")
    monkeypatch.setattr(fridayd, "WEB_DIST", folder)
    return folder


@pytest.fixture
def data(tmp_path: Path) -> Path:
    """A Friday already set up, with a to-do of yours."""
    folder = tmp_path / "data"
    folder.mkdir()
    fridayd.initialize(folder / "friday.db", "America/New_York", "23:30", "07:30", 60)
    conn = connect(folder / "friday.db")
    fridayd.run(conn, "add", {"text": "essay 3h due friday"}, now_utc=fridayd.wall_clock(), actor="cli")
    conn.close()
    return folder


@pytest.fixture(autouse=True)
def copies(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Where the copies are made; whatever came of it, none stays: it's your whole calendar and mail."""
    folder = tmp_path / "copies"
    folder.mkdir()
    monkeypatch.setattr("tempfile.tempdir", str(folder))
    yield folder
    assert list(folder.iterdir()) == []


def tried(data: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    with pytest.raises(SystemExit) as ended:
        fridayd.main(["--data-dir", str(data), "try"])
    return int(ended.value.code or 0), capsys.readouterr().err.strip()


def bytes_of(folder: Path) -> dict[str, bytes]:
    """What's in a folder, but for the empty notes SQLite keeps beside a database that's open."""
    return {f.name: f.read_bytes() for f in folder.iterdir() if f.is_file() and not f.name.endswith(("-shm", "-wal"))}


def test_a_version_that_starts_says_so_and_your_data_is_as_it_was(data: Path, web: Path, capsys: Any) -> None:
    before = bytes_of(data)
    assert tried(data, capsys) == (0, "")
    assert bytes_of(data) == before


def test_it_starts_for_someone_new_too(tmp_path: Path, web: Path, capsys: Any) -> None:
    """Before a release, tried as the first person to open it; nothing is made in the folder it's pointed at."""
    new = tmp_path / "nobody yet"
    assert tried(new, capsys) == (0, "")
    assert not (new / "friday.db").exists()


def test_nothing_is_planned_synced_or_sent(data: Path, web: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """On a copy of your data a second Friday would write to your calendars and read your mail beside the first."""

    def never(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("it's only trying to start")

    for part in ("Supervisor", "JobLoop"):
        monkeypatch.setattr(app_module, part, never)
    monkeypatch.setattr(app_module.integrations, "Sender", never)
    monkeypatch.setattr(fridayd, "TailnetListener", never)
    monkeypatch.setattr("urllib.request.urlopen", never)
    assert tried(data, capsys) == (0, "")


def test_the_port_you_use_is_left_alone(data: Path, web: Path, capsys: Any) -> None:
    """The Friday you have goes on answering there meanwhile: the new one takes a port of its own."""
    with socket.socket() as yours:
        yours.bind(("127.0.0.1", 0))
        yours.listen()
        port = yours.getsockname()[1]
        conn = connect(data / "friday.db")
        value = fridayd.load_settings(conn)["server"].model_dump() | {"port": port}
        fridayd.run(conn, "settings_set", {"key": "server", "value": value}, now_utc=0, actor="cli")
        conn.close()
        assert tried(data, capsys) == (0, "")


def test_it_tries_with_the_data_as_it_is_now_though_friday_is_running(
    data: Path, web: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What you did a moment ago is still beside the database, not in it."""
    seen: list[int] = []
    comes_up = tryout.comes_up

    def looking(db_path: Path, *rest: Any) -> str | None:
        with sqlite3.connect(db_path) as found:
            seen.append(found.execute("SELECT count(*) FROM items").fetchone()[0])
        return comes_up(db_path, *rest)

    monkeypatch.setattr(tryout, "comes_up", looking)
    yours = connect(data / "friday.db")  # open, as the Friday you have keeps it
    for title in ("one", "two"):
        fridayd.run(yours, "add", {"text": f"{title} 1h"}, now_utc=fridayd.wall_clock(), actor="cli")
    assert tried(data, capsys) == (0, "")
    assert seen == [yours.execute("SELECT count(*) FROM items").fetchone()[0]]
    yours.close()


def test_data_this_version_cant_open_is_said(
    data: Path, web: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fails(*args: Any) -> None:
        raise sqlite3.OperationalError("no such column: due_day")

    monkeypatch.setattr("friday.core.db.migrate", fails)
    code, said = tried(data, capsys)
    assert code == tryout.DOESNT_START
    assert "no such column: due_day" in said


def test_a_status_that_fails_isnt_a_start(data: Path, web: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Its port open, each answer an error: the window would ask for ever."""

    def broken(*args: Any) -> Any:
        raise KeyError("ready")

    monkeypatch.setitem(REGISTRY, "status", replace(REGISTRY["status"], fn=broken))
    code, said = tried(data, capsys)
    assert code == tryout.DOESNT_START
    assert "500" in said


def test_one_that_never_answers_isnt_waited_for_for_ever(data: Path, web: Path, capsys: Any,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    def stuck(*args: Any) -> Any:
        time.sleep(3)

    monkeypatch.setitem(REGISTRY, "status", replace(REGISTRY["status"], fn=stuck))
    monkeypatch.setattr(tryout, "SECONDS", 1.0)
    code, said = tried(data, capsys)
    assert code == tryout.DOESNT_START
    assert "didn't answer" in said


@pytest.mark.parametrize("missing", ["index.html", "assets/index-1.js"])
def test_a_page_that_isnt_all_there_isnt_a_start(data: Path, web: Path, capsys: Any, missing: str) -> None:
    (web / missing).unlink()
    code, said = tried(data, capsys)
    assert code == tryout.DOESNT_START
    assert "page" in said


def test_a_planner_that_cant_compile_here_isnt_a_start(data: Path, web: Path, capsys: Any,
                                                       monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    """Signed without the right to compile, as a download is signed again, the planner stops at its first plan."""

    def refused() -> None:
        raise OSError("mprotect: Permission denied")

    monkeypatch.setattr(tryout, "compile_something", refused)
    code, said = tried(data, capsys)
    assert code == tryout.DOESNT_START
    assert "Permission denied" in said


def test_a_disk_too_full_for_the_copy_says_nothing_of_the_version(data: Path, web: Path, capsys: Any,
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    """It could start: that version isn't to be refused for it."""

    def full(*args: Any) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("friday.core.data_copy.copy_database", full)
    code, said = tried(data, capsys)
    assert code == tryout.NOT_TRIED
    assert "No space left" in said


def test_the_real_thing_in_a_process_of_its_own(data: Path, web: Path) -> None:
    """As the updater runs it, from another folder and with nothing of the tests' own around it."""
    env = {k: v for k, v in os.environ.items() if k != "FRIDAY_DATA_DIR"}
    env |= {"FRIDAY_DATA_DIR": str(data), "FRIDAY_WEB_DIST": str(web)}
    before = bytes_of(data)
    ran = subprocess.run([sys.executable, "-m", "friday.server.main", "try"], env=env, cwd=web, capture_output=True,
                         text=True, timeout=120)  # fmt: skip
    assert (ran.returncode, ran.stdout) == (0, ""), ran.stderr
    assert bytes_of(data) == before
