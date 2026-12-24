"""Your data as it was before an update of Friday for Linux (core/data_copy.py; 24 Dec, the user's answer): kept before
a new version first starts, brought back when it doesn't come up, and dropped once it does. With Linux/start.sh, for
real: tests/test_linux_start.py."""

import json
import os
import shutil
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing, suppress
from pathlib import Path
from typing import Any

import pytest

from friday.core import data_copy

FILES = {"secrets.json": "a token", "linux-calendars.json": "{}"}


def write(data: Path, *titles: str, close: bool = True) -> sqlite3.Connection:
    conn = sqlite3.connect(data / "friday.db")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE IF NOT EXISTS items (title TEXT)")
    conn.executemany("INSERT INTO items VALUES (?)", [(t,) for t in titles])
    conn.commit()
    if close:
        conn.close()
    return conn


def titles(folder: Path) -> list[str]:
    with closing(sqlite3.connect(folder / "friday.db")) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        return [row[0] for row in conn.execute("SELECT title FROM items ORDER BY rowid")]


def there(data: Path) -> list[str]:
    """What the folder holds, but for what SQLite keeps beside a database."""
    return sorted(f.name for f in data.iterdir() if not f.name.endswith(("-wal", "-shm")))


@pytest.fixture
def data(tmp_path: Path) -> Path:
    folder = tmp_path / "friday"
    folder.mkdir()
    write(folder, "Essay")
    for name, words in FILES.items():
        (folder / name).write_text(words)
    (folder / "secrets.json").chmod(0o600)
    (folder / "fridayd.log").write_text("long")
    (folder / "fridayd.log.1").write_text("longer")
    (folder / "backups").mkdir()
    (folder / "backups" / "friday-2026-12-23.db").write_text("last night's")
    return folder


def changed(data: Path) -> None:
    """As a new version leaves it: its last changes still in the -wal."""
    left = write(data, "Changed", close=False)
    for suffix in ("", "-wal"):
        shutil.copy2(data / f"friday.db{suffix}", data / f"kept{suffix}")
    left.close()
    for suffix in ("", "-wal"):
        (data / f"kept{suffix}").replace(data / f"friday.db{suffix}")
    for name in FILES:
        (data / name).write_text("changed")


def test_the_copy_is_the_data_as_it_stands_what_friday_has_open_too(data: Path) -> None:
    still = write(data, "Just added", close=False)  # in the -wal, not yet in friday.db
    data_copy.copy(data, "0.9.4.1")
    kept = data / "before-update"
    assert titles(kept) == ["Essay", "Just added"]
    assert {n: (kept / n).read_text() for n in FILES} == FILES
    assert sorted(f.name for f in kept.iterdir()) == [
        "friday.db",
        "linux-calendars.json",
        "newer",
        "note",
        "secrets.json",
    ]
    note = data_copy.note_in(kept)
    assert note is not None and note.version == "0.9.4.1" and abs(note.made - time.time()) < 60
    assert kept.stat().st_mode & 0o777 == 0o700 and (kept / "secrets.json").stat().st_mode & 0o777 == 0o600
    still.close()


def test_brought_back_its_as_it_was_and_what_the_new_version_left_is_set_aside(data: Path) -> None:
    data_copy.copy(data, "0.9.4.1")
    changed(data)
    assert data_copy.back(data, "0.9.4.1")
    assert titles(data) == ["Essay"] and {n: (data / n).read_text() for n in FILES} == FILES
    aside = data / "put-back" / "newer"
    assert titles(aside) == ["Essay", "Changed"] and (aside / "secrets.json").read_text() == "changed"
    assert not (data / "before-update").exists()
    assert (data / "backups" / "friday-2026-12-23.db").read_text() == "last night's"
    add = write(data, "Added since")  # it can be written to again, and what's aside isn't the same file
    add.close()
    assert titles(data) == ["Essay", "Added since"] and titles(aside) == ["Essay", "Changed"]


def test_asked_again_it_is_back_already_and_nothing_moves(data: Path) -> None:
    data_copy.copy(data, "0.9.4.1")
    changed(data)
    assert data_copy.back(data, "0.9.4.1")
    write(data, "Added since")
    assert data_copy.back(data, "0.9.4.1") and titles(data) == ["Essay", "Added since"]


@pytest.mark.parametrize("made_for", ["0.9.3.1", None])
def test_only_the_copy_made_for_this_update_comes_back(data: Path, made_for: str | None) -> None:
    """One an update before had left would take you back weeks."""
    if made_for:
        data_copy.copy(data, made_for)
    changed(data)
    assert not data_copy.back(data, "0.9.4.1")
    assert titles(data) == ["Essay", "Changed"] and not (data / "put-back").exists()


def test_a_new_copy_takes_the_place_of_an_older_one(data: Path) -> None:
    data_copy.copy(data, "0.9.3.1")
    write(data, "Since")
    data_copy.copy(data, "0.9.4.1")
    assert titles(data / "before-update") == ["Essay", "Since"]
    assert data_copy.note_in(data / "before-update").version == "0.9.4.1"


def test_no_friday_yet_leaves_nothing(tmp_path: Path) -> None:
    data_copy.copy(tmp_path, "0.9.4.1")
    assert list(tmp_path.iterdir()) == [] and not data_copy.back(tmp_path, "0.9.4.1")


# A full disk


def no_room(*_: Any) -> Any:
    raise OSError(28, "No space left on device")


@pytest.mark.parametrize("how", ["measured", "as it copies", "as it copies the files"])
def test_with_no_room_there_is_no_copy_and_not_an_older_one(
    data: Path, how: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Half of one, or one from an update before, would be brought back as if it were whole."""
    data_copy.copy(data, "0.9.4.1")  # the same version, tried before
    write(data, "Since")
    if how == "measured":
        usage = shutil.disk_usage(data)
        monkeypatch.setattr(shutil, "disk_usage", lambda _: usage._replace(free=(data / "friday.db").stat().st_size))
    else:
        monkeypatch.setattr(*((data_copy, "copy_database") if how == "as it copies" else (shutil, "copy2")), no_room)
    before = {"friday.db", "backups", "fridayd.log", "fridayd.log.1", *FILES}
    with pytest.raises(OSError):
        data_copy.copy(data, "0.9.4.1")
    assert set(there(data)) == before
    assert not data_copy.back(data, "0.9.4.1") and titles(data) == ["Essay", "Since"]


def test_on_a_disk_where_a_file_has_one_name_its_moved(data: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_copy.copy(data, "0.9.4.1")
    changed(data)
    monkeypatch.setattr(os, "link", no_room)
    assert data_copy.back(data, "0.9.4.1")
    assert titles(data) == ["Essay"] and titles(data / "put-back" / "newer") == ["Essay", "Changed"]


# Something goes wrong at any step, or the power goes: every step that changes the folder, in turn


class Cut(BaseException):
    """The power goes: nothing after this runs, whatever would have caught an error."""


def at_step(monkeypatch: pytest.MonkeyPatch, nth: int, wrong: BaseException, after: bool) -> list[str]:
    """The nth of the calls that change a folder goes wrong, before or after it's done; each is noted."""
    done: list[str] = []

    def stopping(name: str, real: Callable) -> Callable:
        def call(*args: Any, **kwargs: Any) -> Any:
            done.append(name)
            hit = len(done) == nth
            if hit and not after:
                raise wrong
            result = real(*args, **kwargs)
            if hit:
                raise wrong
            return result

        return call

    for owner, name in ((os, "link"), (Path, "rename"), (Path, "replace"), (Path, "unlink"), (shutil, "rmtree")):
        monkeypatch.setattr(owner, name, stopping(name, getattr(owner, name)))
    return done


STEPS = range(1, 13)


@pytest.mark.parametrize("links", [True, False])
@pytest.mark.parametrize("after", [True, False])
@pytest.mark.parametrize("nth", STEPS)
def test_the_power_going_as_its_brought_back_loses_nothing(
    data: Path, nth: int, after: bool, links: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_copy.copy(data, "0.9.3.1")  # an update before, put back too: what it left makes way
    data_copy.back(data, "0.9.3.1")
    data_copy.copy(data, "0.9.4.1")
    changed(data)
    if not links:
        monkeypatch.setattr(os, "link", no_room)
    with monkeypatch.context() as cut:
        done = at_step(cut, nth, Cut(), after)
        try:
            data_copy.back(data, "0.9.4.1")
        except Cut:
            assert len(done) == nth
    # nothing ran since: start.sh asks again before it runs any Friday
    assert data_copy.back(data, "0.9.4.1")
    assert titles(data) == ["Essay"] and {n: (data / n).read_text() for n in FILES} == FILES
    assert titles(data / "put-back" / "newer") == ["Essay", "Changed"]
    assert there(data) == sorted(["friday.db", "backups", "fridayd.log", "fridayd.log.1", "put-back", *FILES])


def test_the_steps_above_are_all_there_are(data: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_copy.copy(data, "0.9.3.1")
    data_copy.back(data, "0.9.3.1")
    data_copy.copy(data, "0.9.4.1")
    changed(data)
    done = at_step(monkeypatch, 0, Cut(), after=False)
    data_copy.back(data, "0.9.4.1")
    assert 5 < len(done) < STEPS.stop, done


@pytest.mark.parametrize("after", [True, False])
@pytest.mark.parametrize("nth", STEPS)
def test_the_power_going_then_friday_installed_anew_never_mixes_the_two(
    data: Path, nth: int, after: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """setup.sh was run then rather than Friday started: the copy it makes is of one whole state of your data."""
    data_copy.copy(data, "0.9.4.1")
    changed(data)
    with monkeypatch.context() as cut:
        at_step(cut, nth, Cut(), after)
        with suppress(Cut):
            data_copy.back(data, "0.9.4.1")
    data_copy.copy(data, "0.9.5.1")
    assert titles(data) in (["Essay"], ["Essay", "Changed"])
    assert titles(data / "before-update") == titles(data)
    if titles(data) == ["Essay"]:
        assert titles(data / "put-back" / "newer") == ["Essay", "Changed"], "what was there is never lost"


@pytest.mark.parametrize("nth", STEPS)
def test_when_it_cant_be_brought_back_whats_there_stays_whole(
    data: Path, nth: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An error at a step (a folder that can't be written, a disk going): your data is one or the other, never both."""
    data_copy.copy(data, "0.9.4.1")
    changed(data)
    with monkeypatch.context() as wrong:
        at_step(wrong, nth, OSError(5, "Input/output error"), after=False)
        try:
            back = data_copy.back(data, "0.9.4.1")
        except OSError:
            back = False
    assert titles(data) == ["Essay"] if back else titles(data) in (["Essay"], ["Essay", "Changed"])


# Once it has come up


def test_once_the_new_version_has_come_up_the_copy_goes_and_nothing_comes_back(data: Path) -> None:
    data_copy.copy(data, "0.9.4.1")
    changed(data)
    data_copy.drop(data)
    assert "before-update" not in there(data) and not data_copy.back(data, "0.9.4.1")
    assert titles(data) == ["Essay", "Changed"]


def test_the_mac_app_drops_it_as_it_copies_it(data: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """25 Dec: on Linux the server drops it; on a Mac the app does, by this version's own Python."""
    monkeypatch.setenv("FRIDAY_DATA_DIR", str(data))
    assert data_copy.main("copy", "0.9.4.1") == 0 and "before-update" in there(data)
    assert data_copy.main("drop", "0.9.4.1") == 0 and "before-update" not in there(data)
    assert data_copy.main("back", "0.9.4.1") == 1 and titles(data) == ["Essay"]


def test_what_an_update_put_back_had_left_stays_two_weeks_and_its_note_on(data: Path) -> None:
    """Settings goes by the note for as long as it says the update was put back."""
    data_copy.copy(data, "0.9.4.1")
    changed(data)
    data_copy.back(data, "0.9.4.1")
    newer = data / "put-back" / "newer"
    data_copy.drop(data)
    assert titles(newer) == ["Essay", "Changed"]
    then = time.time() - 15 * 24 * 60 * 60
    os.utime(newer, (then, then))
    data_copy.drop(data)
    assert not newer.exists() and data_copy.note_in(data / "put-back").version == "0.9.4.1"
    assert titles(data) == ["Essay"]
    data_copy.drop(data)  # and at every start since


@pytest.mark.parametrize("words", ["", "{}", "[]", '{"version": "0.9.4.1"}', '{"version": "0.9.4.1", "made": "x"}'])
def test_a_copy_whose_note_cant_be_read_never_comes_back(data: Path, words: str) -> None:
    data_copy.copy(data, "0.9.4.1")
    (data / "before-update" / "note").write_text(words)
    write(data, "Since")
    assert not data_copy.back(data, "0.9.4.1") and titles(data) == ["Essay", "Since"]


# As start.sh runs it


def test_it_says_in_the_journal_what_became_of_your_data(
    data: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.setenv("FRIDAY_DATA_DIR", str(data))
    assert data_copy.main("copy", "0.9.4.1") == 0 and capsys.readouterr().err == ""
    assert data_copy.main("back", "0.9.3.1") == 1
    assert "there's no copy of your data from before 0.9.3.1: it stays as it is" in capsys.readouterr().err
    assert data_copy.main("back", "0.9.4.1") == 0
    said = capsys.readouterr().err
    assert "friday: your data is as it was on " in said and str(data / "put-back" / "newer") in said
    monkeypatch.setattr(data_copy, "copy_database", no_room)
    assert data_copy.main("copy", "0.9.5.1") == 1
    assert "no copy of your data was made before 0.9.5.1: " in capsys.readouterr().err
    assert json.loads((data / "put-back" / "note").read_text())["version"] == "0.9.4.1"
