"""Friday for Linux (H251–H254): the server as Linux/run.sh starts it, with no Mac app around it.

run.sh says so with FRIDAY_APP_HOST=linux and names Friday's folder in FRIDAY_APP_PATH (~/.local/share/friday-app):
each version in versions/, `current` the one running, `previous` the one before it. The Mac app's half of the
updater (Mac/Sources/Updater.swift) is here and in Linux/start.sh: once a new version is downloaded, checked and
unpacked into updates/ (commands/updates.py), `install` leaves it waiting in `pending` and, for "right away", stops
the server with RESTART, which asks systemd to start it again (Linux/service.sh), and start.sh puts the new version in
on the way. Stopped any other way, Friday stays stopped (7 Dec, the user: "every time a user tries to kill the process
it regenerates ... it should be able to be killed and started"). A new version that doesn't come up in two starts is put
back by start.sh, which says so in `failed`, and your data with it (core/data_copy.py); `started` clears `trying` once
this server has answered (`came_up`), and keeps only the current and previous versions."""

import contextlib
import logging
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from friday.core import data_copy
from friday.core.in_page import in_page

log = logging.getLogger("friday.linux")
VERSION = re.compile(r"\d+\.\d+\.\d+(?:\.[01])?")  # 16 Dec: the whole number, its last saying whose line it is
ASIDE = ".unused-"  # beside updates/: updates that weren't used, on their way out
RESTART = 75  # how this server ends to be started again: the service's RestartForceExitStatus (Linux/service.sh)
stopping: Callable[[], None] | None = None  # this server's own way to shut down (server/main.py Quick)
restart_asked = False
restarting: threading.Timer | None = None  # to a version just put in, once the page has seen it's ready
# how the desktop's own calendars stand, as their reader last said (server/desktop_calendars.py), for the status
desktop_calendars: Literal["reading", "package", "none", "failed"] | None = None


def is_linux_app() -> bool:
    return os.environ.get("FRIDAY_APP_HOST") == "linux"


def computer_words(text: str) -> str:
    """Words about the Mac as Friday for Linux says them ("this Mac" and "the Mac" are "this computer", "your Mac's"
    "your computer's"), and as one in a page does, which may be a phone's ("this device"); on a Mac, as written. The
    page does the same for its own words (web/src/host.ts)."""
    here = "computer" if is_linux_app() else "device" if in_page() else None
    if here is None:
        return text
    named = re.sub(r"\b([Tt]his|[Yy]our) Mac\b", lambda m: f"{m[1]} {here}", text)
    return re.sub(r"\b([Tt])he Mac\b(?! app)", lambda m: f"{m[1]}his {here}", named)


def root() -> Path | None:
    """Friday's folder, when this server is Friday for Linux."""
    where = os.environ.get("FRIDAY_APP_PATH")
    return Path(where) if is_linux_app() and where else None


def port_beside() -> int | None:
    """The port of the Friday for Linux whose Python runs this (`fridayd mcp`, which an assistant starts, not run.sh):
    kept beside its versions, since a second person's Friday on a computer has another (Linux/ask.py)."""
    folder = next((up.parent for up in Path(sys.executable).resolve().parents if up.name == "versions"), None)
    if folder is None or not (folder / "start.sh").is_file():
        return None
    with contextlib.suppress(OSError, ValueError):
        port = int((folder / "port").read_text())
        if 1024 <= port <= 65535:
            return port
    return None


def came_up(
    answers: Callable[[], bool], over: Callable[[], bool], every: float = 0.5, data: Path | None = None
) -> None:
    """`started`, once `answers` says this server does: asked beside it, until it does or is `over`. Its port being open
    isn't enough (23 Dec, the audit): one whose every answer failed counted as up, and was never put back. `data`: the
    folder it keeps yours in.

    Updates unpacked and then not used are set aside here, before anyone can ask for one. They were looked for once it
    had answered and dropped its old versions, seconds in, and an update begun by then went with them, half unpacked:
    "The download didn't hold this version of Friday" (24 Dec)."""
    set_aside()

    def ask() -> None:
        while not over():
            if answers():
                started(data)
                return
            time.sleep(every)

    if root() is not None:
        threading.Thread(target=ask, name="linux-came-up", daemon=True).start()


def set_aside() -> None:
    """Everything in updates/ but what waits for the next start, moved out of the way in an instant; `started` drops
    it. On a full disk it stays: Friday starts whatever becomes of it."""
    folder = root()
    updates = folder / "updates" if folder else None
    if folder is None or updates is None or not updates.is_dir():
        return
    pending = waiting()
    unused = [f for f in updates.iterdir() if pending is None or not pending.resolve().is_relative_to(f.resolve())]
    if not unused:
        return
    try:
        aside = Path(tempfile.mkdtemp(prefix=ASIDE, dir=folder))
        for found in unused:
            found.rename(aside / found.name)
    except OSError as wrong:
        log.info("updates that weren't used stay: %s", wrong)


def started(data: Path | None = None) -> None:
    """This server has answered: the version it is came up, so start.sh has nothing to put back, nor is your data from
    before it needed any more; versions older than the one before are dropped, as are updates unpacked and then not used
    (`set_aside`)."""
    folder = root()
    if folder is None:
        return
    (folder / "trying").unlink(missing_ok=True)
    if data is not None:
        try:
            data_copy.drop(data)
        except OSError as wrong:
            log.info("the copy of your data from before the update stays: %s", wrong)
    keep = {(folder / name).resolve() for name in ("current", "previous") if (folder / name).exists()}
    versions = folder / "versions"
    for found in versions.iterdir() if versions.is_dir() else []:
        if found.is_dir() and VERSION.fullmatch(found.name) and found.resolve() not in keep:
            shutil.rmtree(found, ignore_errors=True)
    for aside in folder.glob(f"{ASIDE}*"):  # and what a server that stopped here had left
        shutil.rmtree(aside, ignore_errors=True)


def waiting() -> Path | None:
    """The new version waiting for the next start, if there is one."""
    folder = root()
    pending = folder / "pending" if folder else None
    if pending is None or not pending.is_file():
        return None
    return Path(pending.read_text().strip())


def waiting_version() -> str | None:
    path = waiting()
    found = accepted(path) if path is not None else None
    return (found / "VERSION").read_text().strip() if found is not None else None


def forget_waiting() -> None:
    """The version waiting for the next start doesn't go in after all, nor does this server restart for it."""
    global restarting
    folder = root()
    if folder is not None:
        (folder / "pending").unlink(missing_ok=True)
    if restarting is not None:
        restarting.cancel()
        restarting = None


def put_back() -> str | None:
    """The version start.sh put back after it didn't come up (it's said in Settings → Updates), or None."""
    folder = root()
    if folder is None:
        return None
    failed, found = folder / "failed", ""
    with contextlib.suppress(OSError):  # on a full disk it's what a link points at (start.sh)
        found = os.readlink(failed) if failed.is_symlink() else failed.read_text().strip()
    return found if VERSION.fullmatch(found) else None


def forget_put_back() -> None:
    folder = root()
    if folder is not None:
        (folder / "failed").unlink(missing_ok=True)


def accepted(staged: str | Path) -> Path | None:
    """Only a Friday the updater unpacked into updates/ is ever put in, whatever the page sends (as Updater.swift's
    `accepted`): a whole one, its run.sh and its Python there."""
    folder = root()
    if folder is None:
        return None
    path = Path(staged).resolve()
    if not path.is_relative_to((folder / "updates").resolve()):
        return None
    if not (path / "run.sh").is_file() or not (path / "friday" / "python" / "bin" / "python3.12").is_file():
        return None
    version = (path / "VERSION").read_text().strip() if (path / "VERSION").is_file() else ""
    return path if VERSION.fullmatch(version) else None


def serving(stop: Callable[[], None]) -> None:
    """This server answers; `stop` shuts it down as a signal would, without one."""
    global stopping
    stopping = stop


def restart() -> None:
    """Ends this server to be started again: it shuts down, then exits with RESTART (server/main.py). Not by a signal
    to itself: uvicorn raises a signal again once it has shut down, and a Friday ended by a signal stays stopped."""
    global restart_asked
    restart_asked = True
    if stopping is not None:
        stopping()


def install(staged: str | Path, now: bool, stop: float = 1.0) -> bool:
    """The new version waits for the next start (start.sh puts it in); right away, this server stops after `stop`
    seconds, once the page has its answer, and systemd starts it again (`restart`); once, however often it's asked
    (the server itself and each open page). False when `staged` isn't one to put in."""
    global restarting
    folder = root()
    path = accepted(staged)
    if folder is None or path is None:
        return False
    note = folder / ".pending.new"
    note.write_text(f"{path}\n")
    note.replace(folder / "pending")
    forget_put_back()
    log.info("update %s waits for the next start%s", path.name, ", now" if now else "")
    if now and not (restarting is not None and restarting.is_alive()):
        restarting = threading.Timer(stop, restart)
        restarting.start()
    return True
