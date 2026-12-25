"""A new version is unpacked beside its place and put there whole, by a rename.

23 Dec, the audit: a version waiting for you to quit was deleted and copied afresh into the same place when it was
downloaded again; quitting during that copy moved half an app into Applications and deleted the working one."""

import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from friday.sync import updates as net


def disk(app: str = "new", watch: Callable[[], None] = lambda: None, breaks: bool = False) -> Callable[..., Any]:
    """`hdiutil` and `ditto` stood in for: the image holds a Friday of three files, copied one by one, `watch` called
    between them; `breaks`: the copy fails after the first."""

    def run(command: list[str], **_: Any) -> subprocess.CompletedProcess:
        done = subprocess.CompletedProcess(command, 0, "", "")
        if command[0] != "ditto":
            return done
        target = Path(command[2])
        for n, name in enumerate(("Contents/MacOS/Friday", "Contents/Resources/a", "Contents/Resources/b")):
            if breaks and n:
                raise subprocess.CalledProcessError(1, command)
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            (target / name).write_text(app)
            watch()
        return done

    return run


def whole(app: Path) -> str | None:
    """Which Friday is there: all of one, or none; half of one fails."""
    if not app.exists():
        return None
    found = {str(f.relative_to(app)): f.read_text() for f in app.rglob("*") if f.is_file()}
    assert set(found) == {"Contents/MacOS/Friday", "Contents/Resources/a", "Contents/Resources/b"}, found
    (which,) = set(found.values())
    return which


def test_a_version_unpacked_again_is_never_half_there(tmp_path: Path) -> None:
    staged = net.unpack(tmp_path / "Friday.dmg", tmp_path, disk("first"))
    assert staged == tmp_path / "Friday.app" and whole(staged) == "first"
    seen: list[str | None] = []
    assert net.unpack(tmp_path / "Friday.dmg", tmp_path, disk("again", lambda: seen.append(whole(staged)))) == staged
    assert set(seen) <= {"first", None} and len(seen) == 3
    assert whole(staged) == "again"
    assert [p.name for p in tmp_path.iterdir()] == ["Friday.app"]  # nothing left beside it


def test_the_first_time_too_it_appears_whole(tmp_path: Path) -> None:
    seen: list[bool] = []
    net.unpack(tmp_path / "Friday.dmg", tmp_path, disk(watch=lambda: seen.append((tmp_path / "Friday.app").exists())))
    assert seen == [False] * 3


def test_a_copy_that_breaks_off_leaves_the_one_that_was_waiting(tmp_path: Path) -> None:
    staged = net.unpack(tmp_path / "Friday.dmg", tmp_path, disk("first"))
    with pytest.raises(net.UpdateError):
        net.unpack(tmp_path / "Friday.dmg", tmp_path, disk("again", breaks=True))
    assert whole(staged) == "first"
    assert [p.name for p in tmp_path.iterdir()] == ["Friday.app"]


def test_what_an_interrupted_unpacking_left_is_cleared_by_the_next(tmp_path: Path) -> None:
    def stopped(command: list[str], **_: Any) -> subprocess.CompletedProcess:
        if command[0] == "ditto":
            (Path(command[2]) / "Contents").mkdir(parents=True)
            raise KeyboardInterrupt  # Friday quit meanwhile
        return subprocess.CompletedProcess(command, 0, "", "")

    with pytest.raises(KeyboardInterrupt):
        net.unpack(tmp_path / "Friday.dmg", tmp_path, stopped)
    assert not (tmp_path / "Friday.app").exists()
    assert whole(net.unpack(tmp_path / "Friday.dmg", tmp_path, disk())) == "new"
    assert [p.name for p in tmp_path.iterdir()] == ["Friday.app"]


def test_an_image_without_friday_leaves_nothing(tmp_path: Path) -> None:
    def empty(command: list[str], **_: Any) -> subprocess.CompletedProcess:
        if command[0] == "ditto":
            (Path(command[2]) / "Contents").mkdir(parents=True)
        return subprocess.CompletedProcess(command, 0, "", "")

    with pytest.raises(net.UpdateError, match="didn't hold Friday"):
        net.unpack(tmp_path / "Friday.dmg", tmp_path, empty)
    assert list(tmp_path.iterdir()) == []
