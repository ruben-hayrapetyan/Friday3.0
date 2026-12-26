"""A page's Friday has no scipy (web/src/page/python.ts): only its other worker has. Here it's installed, so what asked
for it in the page's own Friday passed these tests, and failed in a page (26 Dec: "What gives" for a week too full, the
questions for your Inbox, a review with an answer in it)."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

import pytest

import friday.engine.linear
import friday.learn.state
from friday.page import planner
from friday.page.absent import NotInAPage

NO_OTHER = {"tests.page.test_serve", "tests.page.test_same_plans"}  # there the page plans by itself
OTHERS = ContextVar("others", default=False)  # whether it's the other worker's turn


@contextmanager
def with_scipy() -> Iterator[None]:
    """As that worker is, or a server."""
    was = OTHERS.set(True)
    try:
        yield
    finally:
        OTHERS.reset(was)


@pytest.fixture(autouse=True)
def only_the_other_worker_has_scipy(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    if request.module.__name__ in NO_OTHER:
        return
    answer_to = planner.answer_to

    def others_turn(work: Callable[[], Any]) -> Any:
        with with_scipy():
            return answer_to(work)

    def there(does: Callable[..., Any]) -> Callable[..., Any]:
        def called(*given: Any, **named: Any) -> Any:
            if not OTHERS.get():
                raise NotInAPage
            return does(*given, **named)

        return called

    monkeypatch.setattr(planner, "answer_to", others_turn)
    monkeypatch.setattr(friday.engine.linear, "milp", there(friday.engine.linear.milp))
    monkeypatch.setattr(friday.learn.state, "minimize", there(friday.learn.state.minimize))
