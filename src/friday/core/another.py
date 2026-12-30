"""Work that takes seconds, or needs a library only planning has (scipy). It's done here, or by another who does it
while Friday goes on answering: in a page, its other worker (page/asked.py)."""

from collections.abc import Callable
from contextvars import ContextVar
from functools import partial, wraps
from typing import Any

Work = Callable[[], Any]  # a function with all it's given: it can be sent

ANOTHER: ContextVar[Callable[[Work], Any] | None] = ContextVar("another", default=None)


def by_another[**P, T](does: Callable[P, T]) -> Callable[P, T]:
    """For a function of nothing but what it's given: it's `ANOTHER`'s to do where there's one."""

    @wraps(does)
    def done(*given: P.args, **named: P.kwargs) -> T:
        another = ANOTHER.get()
        return does(*given, **named) if another is None else another(partial(done, *given, **named))

    return done
