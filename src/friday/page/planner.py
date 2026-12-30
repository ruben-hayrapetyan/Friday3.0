"""Full plans in a page (change 1, 25 Dec), made when and as the server makes them (server/worker.py), with another of
the page's workers in the place of a process (web/src/page/planner.ts). Nothing here runs on by itself: the page asks
`Page.planning` to go on whenever it said there'd be something to do."""

import pickle
import time
from functools import partial
from typing import Any, Protocol

from friday.core.another import Work
from friday.planner.service import MAKING, plan_snapshot
from friday.server.worker import Supervisor, answer_to


class Other(Protocol):
    """The page's other worker: begun, which ends the one there was, and sent work."""

    def begin(self) -> None: ...

    def solve(self, job: bytes) -> None: ...


def solved(job: bytes) -> bytes:
    """In that worker: the plan of a week it was sent, or the answer to other work, or why there's none."""
    number, work = pickle.loads(job)
    return pickle.dumps((number, answer_to(work)))


class Hears(Protocol):
    def heard(self, kind: str, what: Any) -> None: ...

    def worker_ended(self, why: str) -> None: ...


class Reached:
    """That worker as the supervisor has a process's: something to send to and hear from, there or not. What it answers
    is of the work it has now, or it's dropped: a browser may still hand over what one that was ended had said."""

    exitcode = ""  # what the browser said of its end

    def __init__(self, other: Other) -> None:
        self.other, self.alive, self.sent, self.said = other, False, 0, list[Any]()
        self.busy = False
        self.answering: Hears | None = None  # whose work it's doing; None: the one Friday keeps

    def begin(self) -> None:
        self.said.clear()
        self.sent += 1  # nothing from the one before counts
        self.other.begin()
        self.alive, self.busy = True, False

    def send(self, job: tuple[Any, bool]) -> None:
        """The plan Friday keeps, of a week as it is now."""
        self.does(partial(plan_snapshot, *job))

    def does(self, work: Work, answering: Hears | None = None) -> None:
        """What's sent goes before what it's doing, which is ended: whoever sent that sends it again. `answering`:
        questions a plan is made for (page/asked.py)."""
        if self.busy:
            self.begin()
        self.sent += 1
        self.busy, self.answering = True, answering
        self.other.solve(pickle.dumps((self.sent, work)))

    def hear(self, answer: bytes) -> None:
        number, said = pickle.loads(answer)
        if number != self.sent:
            return
        self.busy = False
        if self.answering:
            self.answering.heard(*said)
        else:
            self.said.append(said)

    def poll(self, _timeout: float) -> bool:
        return bool(self.said)

    def recv(self) -> Any:
        return self.said.pop(0)

    def is_alive(self) -> bool:
        return self.alive

    def ended(self, why: str) -> None:
        self.alive, self.busy, self.exitcode = False, False, why
        if self.answering:
            self.begin()
            self.answering.worker_ended(why)


class PagesSupervisor(Supervisor):
    def __init__(self, other: Other, *given: Any) -> None:
        self.reached = Reached(other)
        super().__init__(*given)
        self.spawn()

    def own(self) -> None:
        """A page has no process, no thread and nothing two of its workers both see."""

    def spawn(self) -> None:
        self.reached.begin()
        self.pipe = self.process = self.reached  # type: ignore[assignment]

    def cut_short(self) -> None:
        """Nothing reaches a worker while it works, so the one making a plan nobody wants is ended: the next turn finds
        it gone, as a process that died, and begins another."""
        self.reached.alive = False

    def lent(self) -> Reached:
        """The worker, for what you asked: a plan it was making is put off, and made after."""
        if self.job is not None and not self.job.cancelled:
            self.request(0, self.job.warm, self.job.reason)
        self.job = None
        if not self.reached.alive:
            self.spawn()
        return self.reached

    def idle(self) -> bool:
        return self.job is None and self.due is None and self.reached.alive and not self.reached.busy

    def begins(self) -> None:
        """Nothing to tell the one about to solve: it was begun afresh if there was."""

    def solve_now(self, reason: str, generation: int, timeout_s: float = 300) -> int:
        """Begun, not waited for: the page would stand still, and the plan comes to it by itself."""
        self.request(0, reason=reason)
        return MAKING

    def more_in(self) -> float | None:
        """In how many seconds there's something to do; None when there isn't until you change something or the worker
        answers."""
        if not self.reached.alive:
            return 0
        return None if self.due is None else max(0.0, self.due - time.monotonic())
