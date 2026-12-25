"""What runs the planner's search (DESIGN §11.4): numba, which compiles the engine's own Python, or the same search in
Rust (search/), for where numba can't be: a browser, a phone (change 1, 25 Dec).

`@kernel` marks the engine's compiled functions. With numba, that's what it makes of them. With the Rust library, those
in `IN_RUST` are its own, and the rest, asked for only now and then from outside the search, stay plain Python. Both
give the same plan to the minute (tests/engine/test_rust_search.py).

numba is used unless FRIDAY_SEARCH_LIB names a Rust library, or one lies beside this file; in a page, the search that
page has (web/src/page/search.ts). With neither, all of it runs as the Python it's written in, some hundred times
slower.
"""

import ctypes
import functools
import importlib
import os
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from friday.core.in_page import in_page

IN_PIECES = "the Rust search reads each array as one run of memory"
BESIDE = Path(__file__).with_name("friday_search")  # .so, .dylib or .dll


def rust_library() -> Path | None:
    if given := os.environ.get("FRIDAY_SEARCH_LIB"):
        return Path(given)
    return next((f for s in (".so", ".dylib", ".dll") if (f := BESIDE.with_suffix(s)).exists()), None)


class Rust:
    """The search in Rust: its functions take what the numba ones take, and change the same arrays in place."""

    def __init__(self, library: Path) -> None:
        self.lib = ctypes.CDLL(str(library))

    def call(self, name: str, *args: Any) -> int | float:
        function = getattr(self.lib, f"friday_{name}")
        function.restype = ctypes.c_double if name == "run_chain" else ctypes.c_int64
        return function(*[as_c(a) for a in args])

    def init_state(self, M: Any, st: Any, owner: np.ndarray) -> None:
        self.call("init_state", M, st, owner)

    def rule_totals(self, M: Any, *arrays: np.ndarray) -> None:
        self.call("rule_totals", M, *arrays)

    def run_chain(self, M: Any, st: Any, protected: np.ndarray, weights: np.ndarray, cap: np.ndarray,
                  cumulative: np.ndarray, touched: np.ndarray, new_counts: np.ndarray, n_steps: int, T0: float,
                  T1: float, walls: int, penalty: float, seed: int, best_owner: np.ndarray, stats: np.ndarray,
                  best_info: np.ndarray, cancel: np.ndarray, enough: float) -> float:  # fmt: skip
        return self.call("run_chain", M, st, protected, weights, cap, len(cap), cumulative, touched, new_counts,
                         n_steps, float(T0), float(T1), walls, float(penalty), seed, best_owner, stats, best_info,
                         cancel, float(enough))  # fmt: skip

    def sample_deltas(self, M: Any, st: Any, protected: np.ndarray, _weights: np.ndarray, *rest: Any) -> int:
        return int(self.call("sample_deltas", M, st, protected, *rest))

    def tabu(self, M: Any, st: Any, protected: np.ndarray, weights: np.ndarray, cap: np.ndarray, *rest: Any) -> None:
        self.call("tabu", M, st, protected, weights, cap, len(cap), *rest)

    def cheapest(self, price: np.ndarray, over: np.ndarray, day: np.ndarray, most: np.ndarray, *rest: Any) -> int:
        return int(self.call("cheapest", *price.shape, len(most), np.ascontiguousarray(price), over, day, most, *rest))


PAGES = "friday_search"  # the name the page gives its search (web/src/page/search.ts), for Python to find it by


class InAPage(Rust):
    """The search as WebAssembly, in a memory of its own: what a call works on goes over in one block, each array at an
    even eight, and what it may change comes back. `page.room(size)` says where the block will be, `page.run` takes it
    there, calls and brings it back."""

    def __init__(self, page: Any) -> None:
        self.page = page

    def call(self, name: str, *args: Any) -> float:
        there: dict[tuple[int, int], int] = {}  # where each array is in the block: once, if it's given twice
        arrays: list[tuple[int, np.ndarray, bool]] = []
        inside: list[tuple[np.ndarray, int]] = []  # words that say where another array is
        size = 0

        def place(a: np.ndarray, changes: bool) -> int:
            nonlocal size
            if not a.flags["C_CONTIGUOUS"]:
                raise ValueError(IN_PIECES)
            if (key := (a.ctypes.data, a.nbytes)) not in there:
                there[key], size = size, size + -(-a.nbytes // 8) * 8
                arrays.append((there[key], a, changes and a.flags["WRITEABLE"]))
            return there[key]

        kinds, values = "", []
        for a in args:
            if isinstance(a, np.ndarray):
                kinds, value = kinds + "p", place(a, True)
            elif isinstance(a, tuple):
                parts, state = parts_of(a), isinstance(a[-1], tuple)
                said = np.zeros(len(parts), np.int64)
                for n, part in enumerate(parts):
                    said[n] = place(part, state) if isinstance(part, np.ndarray) else int(part)
                    if isinstance(part, np.ndarray):
                        inside.append((said, n))
                kinds, value = kinds + "p", place(said, False)
            else:
                kinds, value = kinds + ("f" if isinstance(a, float) else "i"), a if isinstance(a, float) else int(a)
            values.append(value)
        begins = self.page.room(size)
        for said, n in inside:
            said[n] += begins
        block = np.zeros(size, np.uint8)
        for at, a, _ in arrays:
            block[at : at + a.nbytes] = bytes_of(a)
        result = self.page.run(f"friday_{name}", kinds, values, block)
        for at, a, changes in arrays:
            if changes:
                bytes_of(a)[:] = block[at : at + a.nbytes]
        return result


def bytes_of(a: np.ndarray) -> np.ndarray:
    return a.reshape(-1).view(np.uint8)


IN_RUST = ("init_state", "rule_totals", "run_chain", "sample_deltas", "tabu", "cheapest")


def as_c(value: Any) -> Any:
    """A number, or where an array begins; a model or a state (tuples of them) as search/src/ffi.rs reads it."""
    if isinstance(value, np.ndarray):
        if not value.flags["C_CONTIGUOUS"]:
            raise ValueError(IN_PIECES)
        return ctypes.c_void_p(value.ctypes.data)
    if isinstance(value, tuple):
        return words(parts_of(value))
    return ctypes.c_double(value) if isinstance(value, float) else ctypes.c_int64(int(value))


def parts_of(value: Any) -> list[Any]:
    """A model's or a state's numbers and arrays, in the order search/src/ffi.rs reads them."""
    return list(value) if not isinstance(value[-1], tuple) else [value.log_slot.shape[0], *value[:-1], *value[-1]]


def words(parts: Sequence[Any]) -> ctypes.Array:
    return (ctypes.c_int64 * len(parts))(*(p.ctypes.data if isinstance(p, np.ndarray) else int(p) for p in parts))


def in_python(f: Callable[..., Any]) -> Callable[..., Any]:
    """Run as it's written. A small whole number read from an array counts as a plain one: numpy's 16-bit ones would
    run over in a row's place in a table, which numba's don't."""

    @functools.wraps(f)
    def called(*args: Any) -> Any:
        return f(*(int(a) if isinstance(a, np.integer) else a for a in args))

    return called


def rust_here() -> Rust | None:
    if in_page():
        try:
            return InAPage(importlib.import_module(PAGES))
        except ImportError:  # the page's own Friday: another plans (web/src/page/planner.ts)
            return None
    library = rust_library()
    return Rust(library) if library else None


def compiler() -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    if rust := rust_here():
        return lambda f: getattr(rust, f.__name__) if f.__name__ in IN_RUST else in_python(f)
    try:
        from numba import njit
    except ImportError:  # right, but slow
        return in_python

    # Without numba's reference-counting runtime, helper calls are 10–15× cheaper (research report §5).
    return njit(cache=True, nogil=True, _nrt=False)


kernel = compiler()
