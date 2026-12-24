"""Whether this version of Friday starts on this computer: `fridayd try`.

A new version is tried like this before it's put in (commands/updates.py, on a Mac and on Linux) and before it's
released (scripts/prepare-release.sh), by itself while the Friday you have goes on (25 Dec, the user: "there shouldn't
be a version that doesn't start on a mac unless the mac itself doesn't have up to date software"). The server is
started on a copy of your data, which it changes for itself as it would yours, on a port of its own; it has come up
once its status answers, its page is all there and the planner can compile here. It plans nothing, and reads and writes
no calendar, mail or AI: two Fridays would do that beside each other. The copy is gone afterwards.

It ends with 0 when it starts, with DOESNT_START and why when it doesn't, and with NOT_TRIED when there was no room or
no way to copy your data, which says nothing of the version."""

import errno
import http.client
import json
import re
import shutil
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import uvicorn

from friday.core import data_copy
from friday.server.app import create_app

DOESNT_START, NOT_TRIED = 1, 3  # not 2: that's a command it doesn't know
SECONDS = 90.0  # as long as the slowest first start; the app itself waits a minute at a time
ERRORS = 3  # answers in a row that are errors: it won't come right by itself


def try_here(data: Path, web: Path) -> int:
    folder = Path(tempfile.mkdtemp(prefix="friday-try-"))  # yours alone
    try:
        copy = folder / data_copy.DATABASE
        if (data / data_copy.DATABASE).is_file():
            try:
                data_copy.copy_database(data / data_copy.DATABASE, copy)
            except (OSError, sqlite3.Error) as wrong:
                return said(NOT_TRIED, f"your data couldn't be copied: {wrong}")
        try:
            wrong_with_it = comes_up(copy, web) or planner_stops()
        except OSError as wrong:
            if wrong.errno in (errno.ENOSPC, errno.EDQUOT):
                return said(NOT_TRIED, str(wrong))
            raise
        return said(DOESNT_START, wrong_with_it) if wrong_with_it else 0
    except Exception as wrong:
        return said(DOESNT_START, f"{type(wrong).__name__}: {wrong}")
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def said(code: int, why: str) -> int:
    print(f"friday: {why}", file=sys.stderr)
    return code


def comes_up(db_path: Path, web: Path) -> str | None:
    """Why the server doesn't start on this data, or None once it answers and its page is there."""
    app = create_app(db_path, background=False, web_dist=web)
    with socket.socket() as own:
        own.bind(("127.0.0.1", 0))
        port = own.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False, timeout_graceful_shutdown=1))
        running = threading.Thread(target=server.run, args=([own],), name="try", daemon=True)
        running.start()
        try:
            return no_status(port, running) or page_missing(port)
        finally:
            server.should_exit = True
            running.join(5)


def no_status(port: int, running: threading.Thread) -> str | None:
    """None once `status` says how Friday stands, which the app and the page ask first."""
    until, errors, last = time.monotonic() + SECONDS, 0, "it didn't answer"
    while time.monotonic() < until:
        if not running.is_alive():
            return "its server stopped while starting"
        try:
            code, body = ask(port, "/api/q/status", until - time.monotonic())
            if code == 200 and "ready" in json.loads(body):
                return None
            errors, last = errors + 1, f"its status answered {code}: {body[:300].decode(errors='replace')}"
            if errors == ERRORS:
                return last
        except (OSError, http.client.HTTPException, ValueError):  # not listening yet, or cut off
            pass
        time.sleep(0.1)
    return last


def page_missing(port: int) -> str | None:
    code, body = ask(port, "/", SECONDS)
    page = body.decode(errors="replace")
    if code != 200 or 'id="root"' not in page:
        return f"its page isn't there ({code})"
    for part in re.findall(r'(?:src|href)="(/assets/[^"]+)"', page):
        if (code := ask(port, part, SECONDS)[0]) != 200:
            return f"its page is missing {part} ({code})"
    return None


def ask(port: int, path: str, timeout: float) -> tuple[int, bytes]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # this computer, never through a proxy
    try:
        with opener.open(f"http://127.0.0.1:{port}{path}", timeout=max(timeout, 0.1)) as answer:
            return answer.status, answer.read()
    except urllib.error.HTTPError as refused:
        return refused.code, refused.read()


def planner_stops() -> str | None:
    """The planner is compiled on the computer it runs on, which a program has to be let do: one signed without that
    starts, shows your week, and stops at its first plan."""
    try:
        compile_something()
    except Exception as wrong:
        return f"the planner can't be compiled here: {wrong}"
    return None


def compile_something() -> None:
    import numpy as np  # noqa: PLC0415
    from numba import njit  # noqa: PLC0415

    @njit
    def total(minutes: np.ndarray) -> int:
        found = 0
        for each in minutes:
            found += each
        return found

    if total(np.arange(4, dtype=np.int64)) != 6:
        raise ArithmeticError("0 + 1 + 2 + 3 isn't 6")
