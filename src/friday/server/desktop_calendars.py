"""Friday for Linux's reader of the desktop's own calendars (Linux/calendars.py, 22 Dec), run beside the server: a
program of its own, since the desktop's library is the system's Python's, not Friday's. Started once the server
answers; ended with it (and by itself, should the server be killed); started again a while after it ends, so a desktop
that gets the library later has its calendars read without anyone starting Friday again. Its word on how the desktop
stands goes to the status (core/linux_app.py `desktop_calendars`)."""

import logging
import os
import subprocess
import threading
from pathlib import Path

from friday.core import linux_app

log = logging.getLogger("friday.linux")
PYTHON = os.environ.get("FRIDAY_SYSTEM_PYTHON", "/usr/bin/python3")
AGAIN: float = 600  # seconds
STOPS = 2  # seconds to end by itself


class DesktopCalendars:
    def __init__(self, command: list[str]) -> None:
        self.command = command
        self.child: subprocess.Popen[str] | None = None
        self.over = threading.Event()
        self.lock = threading.Lock()  # never started as it's being stopped
        threading.Thread(target=self.run, name="desktop-calendars", daemon=True).start()

    def run(self) -> None:
        while not self.over.is_set():
            try:
                self.once()
            except OSError as error:
                log.warning("the desktop's calendars aren't read: %s", error)
            self.over.wait(AGAIN)

    def once(self) -> None:
        with self.lock:
            if self.over.is_set():
                return
            self.child = subprocess.Popen(
                self.command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True, errors="replace"
            )
        assert self.child.stdout is not None
        for line in self.child.stdout:
            match line.strip():
                case "reading" | "none" | "package" | "failed" as stands:
                    linux_app.desktop_calendars = stands
                    log.info("the desktop's calendars: %s", stands)
        if self.child.wait() and not self.over.is_set():  # it broke, whatever it had said
            linux_app.desktop_calendars = "failed"
            log.warning("the desktop's calendars: their reader ended (%s)", self.child.returncode)

    def stop(self) -> None:
        with self.lock:
            self.over.set()
        if self.child is None or self.child.poll() is not None:
            return
        self.child.terminate()
        try:
            self.child.wait(STOPS)
        except subprocess.TimeoutExpired:
            self.child.kill()
            self.child.wait()


def start(port: int, folder: Path) -> DesktopCalendars | None:
    """Beside Friday for Linux, whose version has the reader, on a computer with a Python of its own; else none."""
    root = linux_app.root()
    script = (root / "current" / "calendars.py").resolve() if root else None
    if script is None or not script.is_file() or not os.access(PYTHON, os.X_OK):
        return None
    kept = folder / "linux-calendars.json"
    return DesktopCalendars(
        [PYTHON, "-I", str(script), "--port", str(port), "--state", str(kept), "--parent", str(os.getpid())]
    )
