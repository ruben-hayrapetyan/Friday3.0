"""Keeps a computer's own Friday in step with your other devices (25 Dec, change 1): hears what they say, tells them
what changed here, and does what Settings → Devices asks for. In a page that's web/src/page/post.ts; the steps are the
same (server/post.py), done here by server/carrier.py.

Two threads, only once there are others: one waits for letters, the other tells. What the steps do between two of their
questions they do one at a time, as in a page; while a letter is waited for, nothing else is held up."""

import logging
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from typing import Any

import httpx

from friday.core.db import connect
from friday.devices.where import origin
from friday.server.carrier import Carrier
from friday.server.events import Hub
from friday.server.link import Link
from friday.server.post import LONGEST_S, Post, Steps
from friday.server.worker import Supervisor

log = logging.getLogger("friday.devices")
SOON_S = 0.3  # what you change in one go is told in one letter
AT_MOST_S = 1.0  # between two questions to a postbox that doesn't wait


class Stopped(Exception):
    """Friday is closing."""


def way_to(at: str) -> httpx.Client:
    return httpx.Client(base_url=origin(at))


class InStep:
    def __init__(self, db_path: Any, hub: Hub, supervisor: Supervisor | None, at: str,
                 beside: Callable[[], AbstractContextManager[None]], erase: Callable[[str], None]) -> None:  # fmt: skip
        self.db_path, self.at, self.beside = db_path, at, beside
        self.post = Post(Link(hub, supervisor), self.connection, erase)
        self.way = way_to(at)
        self.carrier = Carrier(self.way, self.one_at_a_time)
        self.lock = threading.Lock()  # what the steps do here
        self.turn = threading.Lock()  # one letter on its way at a time: two would say the same twice
        self.stopping, self.changed = threading.Event(), threading.Event()
        self.woken = threading.Event()  # there may be others to listen to now, where there were none
        self.threads: list[threading.Thread] = []
        hub.also.append(self.changed.set)

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        with self.beside():
            conn = connect(self.db_path)
            try:
                yield conn
            finally:
                conn.close()

    @contextmanager
    def one_at_a_time(self) -> Iterator[None]:
        with self.lock:
            if self.stopping.is_set():
                raise Stopped
            yield

    def start(self) -> None:
        """Begins once there are others to be in step with, now or when you add one."""
        with self.connection() as conn:
            alone = self.post.link.keys(conn) is None
        if alone or self.threads:
            return
        self.threads = [threading.Thread(target=does, name=f"friday-devices-{does.__name__}", daemon=True)
                        for does in (self.listen, self.tell)]  # fmt: skip
        for thread in self.threads:
            thread.start()

    def stop(self) -> None:
        """At once: a letter that's waited for isn't waited for any longer, and one on its way is sent again."""
        self.stopping.set()
        self.changed.set()
        self.woken.set()
        self.way.close()
        with self.lock:  # what's being written is written
            pass

    def listen(self) -> None:
        while not self.stopping.is_set():
            since = time.monotonic()
            again = self.done(lambda: self.carrier.run(self.post.hear()), LONGEST_S)
            self.changed.set()  # what couldn't be told before
            self.woken.wait(max(again, AT_MOST_S - (time.monotonic() - since)))
            self.woken.clear()

    def tell(self) -> None:
        while not self.stopping.is_set():
            self.changed.wait()
            self.stopping.wait(SOON_S)
            self.changed.clear()
            self.done(lambda: self.run(self.post.send()), None)

    def done[T](self, does: Callable[[], T], otherwise: T) -> T:
        try:
            return does()
        except Stopped:
            return otherwise
        except Exception:  # said in the log; the next time may do
            if not self.stopping.is_set():
                log.exception("devices")
            return otherwise

    def run[T](self, steps: Steps[T]) -> T:
        with self.turn:
            return self.carrier.run(steps)

    # ---- Settings → Devices ----

    def devices(self) -> dict[str, Any]:
        return self.post.devices()

    def asked(self, name: str, given: dict[str, Any]) -> dict[str, Any]:
        if name == "invite":  # the page a phone can open: this one is on this computer alone
            given = given | {"at": self.at}
        said = self.run(self.post.asked(name, given))
        self.start()
        self.woken.set()
        return said
