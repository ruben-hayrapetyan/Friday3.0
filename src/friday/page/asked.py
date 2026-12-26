"""What you ask that needs plans made (What if, other ways, a dial tried), in a page. One takes seconds of searching,
which its Friday can't do and answer too, so what was asked stops where it needs a plan, the page's other worker makes
it, and it's asked again from the start with the plan there; again for each plan it needs. Nothing it did the time
before is kept (what changes your week is taken back when it stops), and it's the same moment each time, so it needs
the same plans. A change of yours meanwhile, and it's asked of the week as it is now, from the first plan. Other work
that isn't for the page's Friday to do (core/another.py) is asked for in the same way."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from friday.core.another import ANOTHER, Work

DIED = "the page's other worker ended twice while it made a plan for this ({why})"


class Unplanned(BaseException):
    """A plan is needed: what was asked goes no further. (Not an Exception: nothing on the way may take it for one.)"""

    def __init__(self, work: Work) -> None:
        self.work = work


class NotMade(Exception):
    """The other worker's plan failed: raised where the plan was needed, and said as any failure of Friday's."""


@dataclass
class Question:
    name: str
    run: Callable[[], Any]  # its answer; stops at `Unplanned`
    done: Callable[[Any], None]  # told its answer
    now: int
    plans: list[Any] = field(default_factory=list)  # made so far, in the order it needs them; or NotMade
    generation: int = -1  # the week they're of
    given: int = 0
    work: Work | None = None
    died: bool = False

    def plan(self, work: Work) -> Any:
        if self.given == len(self.plans):
            raise Unplanned(work)
        self.given += 1
        found = self.plans[self.given - 1]
        if isinstance(found, NotMade):
            raise found
        return found


class Questions:
    """Those waiting for plans, the first of them the one plans are made for."""

    def __init__(self, generation: Callable[[], int], send: Callable[[Work], None],
                 stop: Callable[[], None]) -> None:  # fmt: skip
        """`send`: a plan to make; `stop`: the one being made isn't wanted any more."""
        self.generation, self.send, self.stop = generation, send, stop
        self.waiting: list[Question] = []
        self.now: int | None = None  # the moment the one being asked is asked at

    def ask(self, question: Question) -> bool:
        """Asked now: False when it waits for a plan."""
        if self.tried(question):
            return True
        self.waiting.append(question)
        if len(self.waiting) == 1:
            self.go_on()
        return False

    def tried(self, question: Question) -> bool:
        if question.generation != (now := self.generation()):
            question.generation = now
            question.plans.clear()
        question.given, self.now = 0, question.now
        asked = ANOTHER.set(question.plan)
        try:
            said = question.run()
        except Unplanned as needs:
            question.work = needs.work
            return False
        finally:
            ANOTHER.reset(asked)
            self.now = None
        question.done(said)
        return True

    def needs(self) -> Work | None:
        return self.waiting[0].work if self.waiting else None

    def go_on(self) -> None:
        if work := self.needs():
            self.send(work)

    def heard(self, kind: str, what: Any) -> None:
        """A plan for the first, or what its search raised."""
        first = self.waiting[0]
        first.died = False
        first.plans.append(NotMade(what) if kind == "error" else what)
        if self.tried(first):
            self.waiting.pop(0)
        self.go_on()

    def worker_ended(self, why: str) -> None:
        if self.waiting[0].died:
            return self.heard("error", DIED.format(why=why))
        self.waiting[0].died = True
        self.go_on()

    def replaced(self, name: str, said: Any) -> None:
        """A newer one of that name: the older, still waiting, is told so, and no more is made for it."""
        for older in [q for q in self.waiting if q.name == name]:
            first = older is self.waiting[0]
            self.waiting.remove(older)
            older.done(said)
            if first:
                self.stop()
                self.go_on()
