"""The desktop's calendars read by a program of their own (server/desktop_calendars.py, Linux/calendars.py; 22 Dec):
started with Friday for Linux once it answers, with the system's Python, its word on how the desktop stands kept for
the status; started again if it ends; stopped with Friday. A stand-in plays the program."""

import ast
import contextlib
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from friday.core import linux_app
from friday.server import desktop_calendars
from friday.server.desktop_calendars import DesktopCalendars

STAND_IN = """
import os, sys, time
args = dict(zip(sys.argv[1::2], sys.argv[2::2]))
with open(os.path.join(os.path.dirname(args["--state"]), "ran"), "a") as out:
    out.write(f"{os.getpid()} {args['--port']} {args['--parent']}\\n")
print("reading", flush=True)
print("a word Friday doesn't know", flush=True)
{then}
"""


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "app" / "versions" / "9.0.0").mkdir(parents=True)
    (tmp_path / "app" / "current").symlink_to("versions/9.0.0")
    monkeypatch.setenv("FRIDAY_APP_HOST", "linux")
    monkeypatch.setenv("FRIDAY_APP_PATH", str(tmp_path / "app"))
    monkeypatch.setattr(linux_app, "desktop_calendars", None)
    monkeypatch.setattr(desktop_calendars, "PYTHON", sys.executable)
    return tmp_path / "app" / "versions" / "9.0.0"


@pytest.fixture
def reader(root: Path, tmp_path: Path) -> Iterator[Callable[[str], DesktopCalendars]]:
    made: list[DesktopCalendars] = []

    def start(then: str) -> DesktopCalendars:
        (root / "calendars.py").write_text(STAND_IN.replace("{then}", then))
        reader = desktop_calendars.start(8765, tmp_path)
        assert reader is not None
        made.append(reader)
        return reader

    yield start
    for one in made:
        one.stop()


def until(true: Callable[[], object], seconds: float = 20) -> None:
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, "it never came"
        time.sleep(0.02)


def runs(tmp_path: Path) -> list[list[str]]:
    ran = tmp_path / "ran"
    return [line.split() for line in ran.read_text().splitlines()] if ran.exists() else []


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_it_runs_beside_friday_and_says_how_the_desktop_stands(
    reader: Callable[[str], DesktopCalendars], tmp_path: Path
) -> None:
    one = reader("time.sleep(60)")
    until(lambda: linux_app.desktop_calendars == "reading")
    ((pid, port, parent),) = runs(tmp_path)
    assert (port, parent) == ("8765", str(os.getpid()))
    one.stop()
    assert not alive(int(pid))


def test_it_starts_again_when_it_ends_but_not_at_once(
    reader: Callable[[str], DesktopCalendars], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(desktop_calendars, "AGAIN", 0.5)
    began = time.monotonic()
    reader("sys.exit(1)")
    until(lambda: len(runs(tmp_path)) >= 3)
    assert time.monotonic() - began >= 1  # half a second between each


def test_stopped_while_it_waits_to_start_again_it_never_does(
    reader: Callable[[str], DesktopCalendars], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(desktop_calendars, "AGAIN", 0.3)
    one = reader("sys.exit(0)")
    until(lambda: len(runs(tmp_path)) == 1 and one.child is not None and one.child.poll() is not None)
    one.stop()
    time.sleep(0.6)
    assert len(runs(tmp_path)) == 1


@pytest.mark.parametrize("then", ["sys.exit(1)", "raise RuntimeError('no such type')", "os.kill(os.getpid(), 9)"])
def test_one_that_broke_says_so(reader: Callable[[str], DesktopCalendars], then: str) -> None:
    """22 Dec, the review: on a Linux whose Python it couldn't run on, it ended at once and Settings said nothing."""
    reader(then)
    until(lambda: linux_app.desktop_calendars == "failed")


def test_one_that_says_it_cant_read_them_says_so_and_goes_on(reader: Callable[[str], DesktopCalendars]) -> None:
    """23 Dec, the audit: said by the reader itself, which stays to try again (Linux/calendars.py `look`)."""
    one = reader("print('failed', flush=True)\ntime.sleep(60)")
    until(lambda: linux_app.desktop_calendars == "failed")
    assert one.child is not None and one.child.poll() is None


def test_one_that_ended_by_itself_stands_as_it_last_said(reader: Callable[[str], DesktopCalendars]) -> None:
    one = reader("print('package', flush=True); sys.exit(0)")
    until(lambda: one.child is not None and one.child.poll() is not None)
    time.sleep(0.1)
    assert linux_app.desktop_calendars == "package"


def test_stopped_with_friday_it_hasnt_broken(reader: Callable[[str], DesktopCalendars]) -> None:
    one = reader("time.sleep(60)")
    until(lambda: linux_app.desktop_calendars == "reading")
    one.stop()
    time.sleep(0.2)
    assert linux_app.desktop_calendars == "reading"


def test_one_that_wont_stop_is_killed(reader: Callable[[str], DesktopCalendars], tmp_path: Path) -> None:
    one = reader("import signal; signal.signal(signal.SIGTERM, signal.SIG_IGN); print('none', flush=True); "
                 "time.sleep(60)")  # fmt: skip
    until(lambda: linux_app.desktop_calendars == "none")
    one.stop()
    assert not alive(int(runs(tmp_path)[0][0]))


def test_only_friday_for_linux_with_its_reader_has_one(root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
                                                       ) -> None:  # fmt: skip
    assert desktop_calendars.start(8765, tmp_path) is None  # a version from before it
    (root / "calendars.py").write_text("raise SystemExit")
    monkeypatch.setattr(desktop_calendars, "PYTHON", str(tmp_path / "no-python"))
    assert desktop_calendars.start(8765, tmp_path) is None  # no Python of the system's own
    monkeypatch.setattr(desktop_calendars, "PYTHON", sys.executable)
    monkeypatch.delenv("FRIDAY_APP_HOST")
    assert desktop_calendars.start(8765, tmp_path) is None  # the Mac app reads the Mac's


def system_python(folder: Path, version: tuple[int, int], ran: Path) -> str:
    """The system's Python, of that version: what it's asked, it answers as that one; what it runs is noted."""
    script = folder / "python3"
    script.write_text(f"""#!/bin/sh
[ "$2" = -c ] && exec "{sys.executable}" -c 'import sys; sys.version_info = ({version[0]}, {version[1]}, 9, "final", 0)
exec(sys.argv[1])' "$3"
echo "$2" >> "{ran}"
exec "{sys.executable}" "$@"
""")
    script.chmod(0o755)
    return str(script)


@pytest.mark.parametrize("version", [(3, 6), (3, 7)])
def test_a_python_older_than_the_readers_is_a_desktop_without_calendars(
    reader: Callable[[str], DesktopCalendars], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: tuple[int, int]
) -> None:
    """23 Dec, the audit: on Fedora 29, say, the reader can't even be read by the system's Python; it was
    started every ten minutes for ever, and Settings said Friday was trying again every minute. "none" has the page
    offer the calendar's private link instead."""
    ran = tmp_path / "started"
    monkeypatch.setattr(desktop_calendars, "PYTHON", system_python(tmp_path, version, ran))
    monkeypatch.setattr(desktop_calendars, "AGAIN", 0.05)
    reader("time.sleep(60)")
    until(lambda: linux_app.desktop_calendars == "none")
    time.sleep(0.5)
    assert not ran.exists() and linux_app.desktop_calendars == "none"


def test_the_readers_own_python_or_a_newer_one_runs_it(
    reader: Callable[[str], DesktopCalendars], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for n, version in enumerate([(3, 8), (3, 14)]):
        folder = tmp_path / str(n)
        folder.mkdir()
        monkeypatch.setattr(linux_app, "desktop_calendars", None)
        monkeypatch.setattr(desktop_calendars, "PYTHON", system_python(folder, version, folder / "started"))
        reader("time.sleep(60)")
        until(lambda: linux_app.desktop_calendars == "reading")


def test_a_python_that_doesnt_say_its_version_is_tried(
    reader: Callable[[str], DesktopCalendars], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    broken = tmp_path / "python3"
    broken.write_text("#!/bin/sh\nexit 1\n")
    broken.chmod(0o755)
    monkeypatch.setattr(desktop_calendars, "PYTHON", str(broken))
    reader("time.sleep(60)")
    until(lambda: linux_app.desktop_calendars == "failed")


def test_the_oldest_python_asked_for_is_the_one_the_reader_is_written_for() -> None:
    source = (Path(__file__).resolve().parents[2] / "Linux" / "calendars.py").read_text()
    ast.parse(source, feature_version=desktop_calendars.OLDEST)
    with pytest.raises(SyntaxError):
        ast.parse(source, feature_version=(3, desktop_calendars.OLDEST[1] - 1))


def test_the_real_reader_ends_when_friday_is_killed(tmp_path: Path) -> None:
    """`ends_with`, in the reader itself: Friday killed outright (kill -9) can't stop it. Its Friday is named to it, as
    `--parent` does: looked up by the reader, one already killed was never missed, and the reader stayed."""
    script = Path(__file__).resolve().parents[2] / "Linux" / "calendars.py"
    inner = (
        "import importlib.util, os, sys; spec = importlib.util.spec_from_file_location('c', sys.argv[1]); "
        "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); "
        "print(os.getpid(), flush=True); m.ends_with(int(sys.argv[2]))"
    )
    outer = (
        "import os, subprocess, sys, time; "
        "subprocess.Popen([sys.executable, '-c', sys.argv[1], sys.argv[2], str(os.getpid())]); time.sleep(60)"
    )
    friday = subprocess.Popen([sys.executable, "-c", outer, inner, str(script)], stdout=subprocess.PIPE, text=True)
    assert friday.stdout is not None
    pid = int(friday.stdout.readline())
    assert alive(pid)
    friday.kill()
    friday.wait()
    try:
        until(lambda: not alive(pid))
    finally:
        with contextlib.suppress(ProcessLookupError):  # never left running, should it not end
            os.kill(pid, signal.SIGKILL)
