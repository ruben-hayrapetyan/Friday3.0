"""Everything Friday does side by side, and the one thing it does alone (24 Dec, the user's answer: going back to a
backup). A change you make, a page's question, the planner, the job loop, the sender and the placer each go through
here `beside` the others. Going back to a backup is `alone`: it waits for what's under way to end, and holds the rest
until it's done, so nothing reads some of its rows from before and some from after, or writes what it had worked out
from the ones that went."""

import threading
from collections.abc import Iterator
from contextlib import contextmanager

from friday.core.items import FieldError

PATIENCE_S = 20  # how long it waits for what's under way: a first reading of a calendar takes minutes
BUSY = (
    "Friday is in the middle of something (reading your calendars or mail, or making a plan). Nothing has changed: try "
    "again in a minute"
)


class Gate:
    def __init__(self) -> None:
        self.changed = threading.Condition()
        self.inside = 0
        self.closed = False

    @contextmanager
    def beside(self) -> Iterator[None]:
        with self.changed:
            self.changed.wait_for(lambda: not self.closed)
            self.inside += 1
        try:
            yield
        finally:
            with self.changed:
                self.inside -= 1
                self.changed.notify_all()

    @contextmanager
    def alone(self, patience_s: float = PATIENCE_S) -> Iterator[None]:
        with self.changed:
            if self.closed:  # another window asked for the same just now
                raise FieldError("file", BUSY)
            self.closed = True
            free = self.changed.wait_for(lambda: self.inside == 0, patience_s)
            if not free:
                self.opened()
                raise FieldError("file", BUSY)
        try:
            yield
        finally:
            with self.changed:
                self.opened()

    def opened(self) -> None:
        self.closed = False
        self.changed.notify_all()
