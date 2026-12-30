"""A page plans any week exactly as your Mac does, though its Python counts in 32 bits where the Mac's counts in 64 (25
Dec: a week with three to-dos in a row couldn't be planned there at all, and nothing here could have said so). Weeks of
every kind are planned by this computer's Python and by the one a page has, run by Node with the search it has, and
come out the same: every block, every cost. Skipped where that Python isn't (web/get-pyodide.sh) or Node or Rust."""

import json
import pickle
import shutil
import subprocess
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from friday.core.db import connect
from friday.core.time import parse_utc
from friday.page.start import start
from friday.planner.snapshot import take_snapshot
from tests.engine import rust_search
from tests.engine.configs import fast
from tests.engine.made_up import made_up_week
from tests.page.planned import planned

ROOT = Path(__file__).resolve().parents[2]
WASM = "wasm32-unknown-unknown"
PARTS, EACH = 4, 12
NOW = parse_utc("2026-12-25T15:00Z")
TYPED = ("essay due sun 5pm ~6h", "problem set due mon 11:59pm ~4h", "read chapter 4 due tue ~90m",
         "gym tomorrow 5-6pm", "lab report due wed noon ~5h", "call home ~15m", "chem final thursday 9am-11am",
         "study for chem due thu 9am ~8h", "laundry due sat ~45m", "slides due mon 10am ~3h")  # fmt: skip


@pytest.fixture(scope="module")
def search() -> Path:
    """The page's search, built as its build does (web/in-page.ts)."""
    if not (ROOT / "web/pyodide/pyodide.mjs").exists() or not shutil.which("node") or not shutil.which("cargo"):
        pytest.skip("needs the browser's Python (web/get-pyodide.sh), Node and Rust")
    crate = ROOT / "search"
    build = ["cargo", "build", "--release", "--offline", "--quiet", "--target", WASM]
    ran = subprocess.run(build, cwd=crate, capture_output=True, text=True)
    if "target may not be installed" in ran.stderr:
        pytest.skip("needs Rust's own files for a page's search: rustup target add " + WASM)
    assert ran.returncode == 0, ran.stderr
    return crate / "target" / WASM / "release" / "friday_search.wasm"


@pytest.mark.parametrize("part", range(PARTS))
def test_made_up_weeks(part: int, search: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = replace(fast(steps=4_000, fallback=False), repair_steps=4_000)
    weeks = [(f"week {n}", made_up_week(n), config) for n in range(part * EACH, (part + 1) * EACH)]
    come_out_the_same(weeks, search, tmp_path, monkeypatch)


def test_a_week_as_friday_keeps_it(search: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """From what you typed to its plan, with the tries Friday itself makes."""
    friday = start(str(tmp_path / "friday.db"), lambda *_: None, clock=lambda: NOW)
    for text in TYPED:
        status, said = friday.answer("POST", "/api/c/add", json.dumps({"text": text}), {})
        assert status == 200, said
    with closing(connect(tmp_path / "friday.db")) as conn:
        week = take_snapshot(conn, NOW, 1)
    come_out_the_same([("typed", week, None)], search, tmp_path, monkeypatch)


def come_out_the_same(weeks: list, search: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    given = tmp_path / "weeks.pickle"
    given.write_bytes(pickle.dumps(weeks))
    there = subprocess.run(
        ["node", ROOT / "web/scripts/plan-there.mjs", search, given], capture_output=True, text=True, timeout=600
    )
    assert there.returncode == 0, there.stderr[-3000:]
    rust_search.in_place_of_numba(monkeypatch)
    here = json.loads(planned(given.read_bytes()))
    differ: dict[str, Any] = {n: (here[n], said) for n, said in json.loads(there.stdout).items() if said != here[n]}
    raised = [f"{n}: {said['raised']}" for n, (_, said) in differ.items() if "raised" in said]
    assert not raised, f"{len(raised)} of {len(weeks)} raised there; the first, {raised[0]}"
    assert not differ
    assert not [n for n, said in here.items() if "raised" in said], "every week can be planned"
