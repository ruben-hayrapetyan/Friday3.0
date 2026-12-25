"""A new version tried on this computer before it goes in (25 Dec, the user: "there shouldn't be a version that doesn't
start on a mac unless the mac itself doesn't have up to date software"). Downloaded and unpacked, it's asked whether it
starts here: on a Mac its own program, with `--try` and no window (Mac/Sources/Tryout.swift), so what macOS thinks of
its signature is tried too; on Linux its own Python. Both run its `fridayd try` (server/tryout.py), on a copy of your
data it makes and drops, while the Friday you have goes on."""

import logging
import os
import plistlib
import shutil
import signal
import subprocess
import time
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from friday.core import linux_app
from friday.core.paths import config_path
from friday.sync import updates as net

log = logging.getLogger("friday.updates")
DOESNT_START, NOT_TRIED = 1, 3  # how `fridayd try` ends, but for 0; not 2, a command it doesn't know
TIMES = 2  # one that doesn't start is tried again: the computer may only have been busy
WITHIN_S = 240.0  # for a try: longer than it waits for itself (server/tryout.py)
TRYOUT = Path("lib/python3.12/site-packages/friday/server/tryout.py")  # in its Python: it can be tried


def how(staged: Path) -> list[str] | None:
    """The command that tries it; None for a version from before it could be, which would open instead."""
    inside = staged / "friday" if net.on_linux() else staged / "Contents" / "Resources" / "friday"
    if not (inside / "python" / TRYOUT).is_file():
        return None
    if net.on_linux():
        return [str(inside / "python" / "bin" / "python3.12"), "-P", "-m", "friday.server.main", "try"]
    with (staged / "Contents" / "Info.plist").open("rb") as said:
        return [str(staged / "Contents" / "MacOS" / plistlib.load(said)["CFBundleExecutable"]), "--try"]


def minimum_macos(staged: Path) -> str | None:
    """The macOS the app says it needs, which its feed may not have known."""
    with suppress(OSError, ValueError), (staged / "Contents" / "Info.plist").open("rb") as said:
        return plistlib.load(said).get("LSMinimumSystemVersion")
    return None


def starts(staged: Path, data: Path, cancelled: Callable[[], bool] = lambda: False) -> bool:
    """Whether it starts here, with the data in `data`; UpdateError when it couldn't be tried."""
    command = how(staged)
    if command is None:
        return True
    copies = staged.parent / "trying"  # the copy it makes of your data: in a folder that goes, however it ends
    for left in range(TIMES - 1, -1, -1):
        shutil.rmtree(copies, ignore_errors=True)
        copies.mkdir(mode=0o700)
        env = os.environ | {"FRIDAY_DATA_DIR": str(data), "FRIDAY_CONFIG": str(config_path()), "TMPDIR": str(copies)}
        try:
            code, said = once(command, env, cancelled)
        except OSError as wrong:  # not a program for this computer, say
            code, said = DOESNT_START, str(wrong)
        finally:
            shutil.rmtree(copies, ignore_errors=True)
        if code == 0:
            return True
        log.warning("%s didn't start when it was tried (%s): %s", staged, code, said.strip()[-2000:])
        if cancelled():
            raise net.UpdateError("the update was stopped")
        if code == NOT_TRIED:
            full = "No space left" in said or "disk is full" in said
            here = linux_app.computer_words("this Mac")
            wait = f"the new version couldn't be tried on {here} just now; press Update to try again"
            raise net.UpdateError(net.FULL if full else wait)
        if left:
            time.sleep(1)
    return False


def once(command: list[str], env: dict[str, str], cancelled: Callable[[], bool]) -> tuple[int, str]:
    """How it ended, and what it said. Its own group of processes, so Stop ends all of them."""
    tried = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.PIPE, text=True, errors="replace", start_new_session=True)  # fmt: skip
    until = time.monotonic() + WITHIN_S
    while True:
        with suppress(subprocess.TimeoutExpired):
            said = tried.communicate(timeout=0.2)[1]
            return tried.returncode, said
        if cancelled() or time.monotonic() > until:
            with suppress(ProcessLookupError):
                os.killpg(tried.pid, signal.SIGKILL)
            return NOT_TRIED, tried.communicate()[1]
