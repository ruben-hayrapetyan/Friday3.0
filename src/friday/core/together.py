"""Work done side by side: on threads where a program can have them, one after another in a browser (change 1)."""

import sys
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor


def can_have_threads(platform: str) -> bool:
    return platform not in ("emscripten", "wasi")  # Python in a web page, and in WebAssembly elsewhere


THREADS = can_have_threads(sys.platform)


def side_by_side[T, R](do: Callable[[T], R], things: Iterable[T], at_once: int) -> list[R]:
    """`do` for each, at most `at_once` at a time; the answers in the order asked."""
    waiting = list(things)
    threads = min(at_once, len(waiting)) if THREADS else 1
    if threads <= 1:
        return [do(thing) for thing in waiting]
    with ThreadPoolExecutor(threads) as pool:
        return list(pool.map(do, waiting))
