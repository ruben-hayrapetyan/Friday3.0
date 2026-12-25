"""What runs the planner's search (DESIGN §11.4): numba, which compiles the engine's own Python, or the same search in
Rust (search/), for where numba can't be: a browser, a phone (change 1, 25 Dec).

`@kernel` marks the engine's compiled functions. With numba, that's what it makes of them. With the Rust library, those
in `IN_RUST` are its own, and the rest, asked for only now and then from outside the search, stay plain Python. Both
give the same plan to the minute (tests/engine/test_rust_search.py).

numba is used unless FRIDAY_SEARCH_LIB names a Rust library, or one lies beside this file. With neither, all of it runs
as the Python it's written in, some hundred times slower.
"""

import ctypes
import functools
import os
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np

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


IN_RUST = ("init_state", "rule_totals", "run_chain", "sample_deltas", "tabu", "cheapest")


def as_c(value: Any) -> Any:
    """A number, or where an array begins; a model or a state (tuples of them) as search/src/ffi.rs reads it."""
    if isinstance(value, np.ndarray):
        if not value.flags["C_CONTIGUOUS"]:
            raise ValueError("the Rust search reads each array as one run of memory")
        return ctypes.c_void_p(value.ctypes.data)
    if isinstance(value, tuple):
        parts = list(value) if not isinstance(value[-1], tuple) else [value.log_slot.shape[0], *value[:-1], *value[-1]]
        return words(parts)
    return ctypes.c_double(value) if isinstance(value, float) else ctypes.c_int64(int(value))


def words(parts: Sequence[Any]) -> ctypes.Array:
    return (ctypes.c_int64 * len(parts))(*(p.ctypes.data if isinstance(p, np.ndarray) else int(p) for p in parts))


def in_python(f: Callable[..., Any]) -> Callable[..., Any]:
    """Run as it's written. A small whole number read from an array counts as a plain one: numpy's 16-bit ones would
    run over in a row's place in a table, which numba's don't."""

    @functools.wraps(f)
    def called(*args: Any) -> Any:
        return f(*(int(a) if isinstance(a, np.integer) else a for a in args))

    return called


def compiler() -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    if library := rust_library():
        rust = Rust(library)
        return lambda f: getattr(rust, f.__name__) if f.__name__ in IN_RUST else in_python(f)
    try:
        from numba import njit
    except ImportError:  # a page whose Rust search isn't in it: right, but slow
        return in_python

    # Without numba's reference-counting runtime, helper calls are 10–15× cheaper (research report §5).
    return njit(cache=True, nogil=True, _nrt=False)


kernel = compiler()
