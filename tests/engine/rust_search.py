"""The Rust search (search/) built for the tests, and put in numba's place in the engine they run in."""

import os
import shutil
import subprocess
from functools import cache
from pathlib import Path

import pytest

from friday.engine import construct, explain, gaps, least, repair, sampler, scheduler
from friday.engine.native import IN_RUST, Rust

CRATE = Path(__file__).resolve().parents[2] / "search"
ENGINE = (construct, explain, gaps, least, repair, sampler, scheduler)


@cache
def library() -> Path:
    """Built once a run; FRIDAY_SEARCH_BUILT names one built elsewhere (for a server without Rust). FRIDAY_SEARCH_LIB
    is another thing: Friday itself plans by that one, so there'd be nothing left to compare it with."""
    if given := os.environ.get("FRIDAY_SEARCH_BUILT"):
        return Path(given)
    if shutil.which("cargo") is None:
        pytest.skip("Rust isn't on this computer (cargo)", allow_module_level=True)
    subprocess.run(["cargo", "build", "--release", "--offline", "--quiet"], cwd=CRATE, check=True)
    built = (CRATE / "target" / "release").glob("*friday_search.*")
    return next(f for f in built if f.suffix in (".dylib", ".so", ".dll"))


@cache
def rust() -> Rust:
    return Rust(library())


def in_place_of_numba(patch: pytest.MonkeyPatch, by: Rust | None = None) -> list[str]:
    """Every search and every whole count of a plan by Rust, wherever the engine asks for one; returns which."""
    where = [(module, name) for module in ENGINE for name in IN_RUST if hasattr(module, name)]
    for module, name in where:
        patch.setattr(module, name, getattr(by or rust(), name))
    return [f"{module.__name__}.{name}" for module, name in where]
