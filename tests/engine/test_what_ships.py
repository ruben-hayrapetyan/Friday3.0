"""What Friday needs to plan is what it's shipped with (25 Dec, change 1: a browser has numpy, scipy and pydantic, and
no OR-Tools, which with pandas was 102 MB of the Mac app)."""

import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WITHOUT = """
import pkgutil, sys
for gone in ("ortools", "pandas", "rapidfuzz"):
    sys.modules[gone] = None  # importing it fails, as where it isn't installed
import friday
from friday.core.settings import DEFAULTS
from friday.engine.scheduler import schedule
from friday.planner.build import scheduler_config
for found in pkgutil.walk_packages(friday.__path__, "friday."):
    if found.name not in ("friday.engine.cpsat_deadlines",) and not found.name.endswith("__main__"):
        __import__(found.name)
from tests.bench.generator import overload
from tests.engine.configs import fast
from dataclasses import replace
shipped = scheduler_config(DEFAULTS)
quick = fast(steps=2000, fallback=shipped.use_fallback)  # as it ships, in a second
result = schedule(overload(1).build(), quick)
print("late", result.stage_values["deadlines"] > 0, result.fallback)
"""


def test_everything_loads_and_an_overfull_week_is_planned_without_or_tools() -> None:
    said = subprocess.run([sys.executable, "-c", WITHOUT], capture_output=True, text=True, cwd=ROOT, check=False)
    assert said.stdout.strip() == "late True none", said.stderr[-1500:]


def test_or_tools_is_for_the_tests_alone() -> None:
    """A second opinion on how little late a week can be (tests/engine/test_cpsat_deadlines.py)."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())
    names = lambda listed: {n.split(">")[0].split("=")[0].strip() for n in listed}  # noqa: E731
    assert "ortools" not in names(project["project"]["dependencies"])
    assert "ortools" in names(project["dependency-groups"]["dev"])


def test_the_linux_check_asks_only_for_what_ships() -> None:
    """30 Dec: Friday for Linux "failed" on five fresh systems, which still looked for OR-Tools, so 0.9.2 wasn't
    prepared."""
    said = re.search(r'"\$PY" -P -c "import ([^"]+)"', (ROOT / "tests/linux/in-container.sh").read_text())
    assert said is not None
    asked = {name.strip().split(".")[0].replace("_", "-") for name in said[1].split(",")}
    locked = {p["name"]: p for p in tomllib.loads((ROOT / "uv.lock").read_text())["package"]}
    ships, next_ones = set(), {d["name"] for d in locked["friday"]["dependencies"]}
    while next_ones:
        ships |= next_ones
        next_ones = {d["name"] for n in next_ones for d in locked[n].get("dependencies", [])} - ships
    assert "ortools" not in ships and {"numba", "scipy"} <= ships
    assert asked <= ships, f"not shipped: {asked - ships}"
    assert {"numpy", "scipy", "numba", "llvmlite", "cryptography", "pydantic-core"} <= asked, "what has compiled parts"
