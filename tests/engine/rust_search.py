"""The Rust search (search/), built and called through its plain C interface, for comparing it with the numba one.

Friday plans with numba today; this is the same search for browsers and phones, where numba can't run (change 1, 25
Dec). Its functions here take what the numba ones take and change the same arrays in place, so either can stand in for
the other: `in_place_of_numba` has all of Friday's engine use them."""

import ctypes
import os
import shutil
import subprocess
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from friday.engine import construct, explain, gaps, least, repair, sampler, scheduler
from friday.engine.compile import Model
from friday.engine.kernel import State

CRATE = Path(__file__).resolve().parents[2] / "search"
ENGINE = (construct, explain, gaps, least, repair, sampler, scheduler)


@cache
def library() -> ctypes.CDLL:
    """The search, built once a run; FRIDAY_SEARCH_LIB names one built elsewhere (for a server without Rust)."""
    given = os.environ.get("FRIDAY_SEARCH_LIB")
    if given is None:
        if shutil.which("cargo") is None:
            pytest.skip("Rust isn't on this computer (cargo)")
        subprocess.run(["cargo", "build", "--release", "--offline", "--quiet"], cwd=CRATE, check=True)
        built = CRATE / "target" / "release"
        given = next(str(f) for f in built.glob("*friday_search.*") if f.suffix in (".dylib", ".so", ".dll"))
    lib = ctypes.CDLL(given)
    for name in (
        "draws",
        "init_state",
        "rule_totals",
        "propose_many",
        "run_chain",
        "sample_deltas",
        "tabu",
        "cheapest",
    ):
        getattr(lib, f"friday_{name}").restype = ctypes.c_int64
    lib.friday_run_chain.restype = ctypes.c_double
    return lib


def call(name: str, *args: Any) -> int | float:
    kept = [as_c(a) for a in args]  # each stays alive until the call is over
    return getattr(library(), f"friday_{name}")(*kept)


def as_c(value: Any) -> Any:
    """A number, or where an array begins; a model or a state as search/src/ffi.rs reads them, their parts in order."""
    if isinstance(value, Model):
        return words(value)
    if isinstance(value, State):
        return words([value.log_slot.shape[0], *value[:-1], *value.kept])
    if isinstance(value, np.ndarray):
        assert value.flags["C_CONTIGUOUS"], "the Rust search reads each array as one run of memory"
        return ctypes.c_void_p(value.ctypes.data)
    return ctypes.c_double(value) if isinstance(value, float) else ctypes.c_int64(int(value))


def words(parts: Any) -> ctypes.Array:
    return (ctypes.c_int64 * len(parts))(*(p.ctypes.data if isinstance(p, np.ndarray) else int(p) for p in parts))


def init_state(M: Model, st: State, owner: np.ndarray) -> None:
    call("init_state", M, st, owner)


def rule_totals(M: Model, *arrays: np.ndarray) -> None:
    call("rule_totals", M, *arrays)


def run_chain(M, st, protected, weights, cap, cumulative, touched, new_counts, n_steps, T0, T1, walls, *rest):  # noqa: ANN001, ANN002, ANN201
    return call("run_chain", M, st, protected, weights, cap, len(cap), cumulative, touched, new_counts, n_steps,
                float(T0), float(T1), walls, *rest)  # fmt: skip


def sample_deltas(M, st, protected, _weights, *rest):  # noqa: ANN001, ANN002, ANN201
    return call("sample_deltas", M, st, protected, *rest)


def tabu(M, st, protected, weights, cap, *rest):  # noqa: ANN001, ANN002, ANN201
    call("tabu", M, st, protected, weights, cap, len(cap), *rest)


def cheapest(price, over, day, most, *rest):  # noqa: ANN001, ANN002, ANN201
    return call("cheapest", *price.shape, len(most), np.ascontiguousarray(price), over, day, most, *rest)


def in_place_of_numba(patch: pytest.MonkeyPatch) -> list[str]:
    """Every search and every whole count of a plan by Rust, wherever the engine asks for one; returns which."""
    ours = {f.__name__: f for f in (init_state, rule_totals, run_chain, sample_deltas, tabu, cheapest)}
    where = [(module, name) for module in ENGINE for name in ours if hasattr(module, name)]
    for module, name in where:
        patch.setattr(module, name, ours[name])
    return [f"{module.__name__}.{name}" for module, name in where]
