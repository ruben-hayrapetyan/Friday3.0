"""A test file whose tests build on each other (a pipeline: tests/system/test_*_pipeline.py) runs on one worker
however the suite is split: `-n 4` alone once sent test_updates_pipeline's steps to different workers, and its test_11
failed on unchanged main (4-5 Dec). pyproject's pytest options keep each file together."""

import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PIPELINE = """
import os

DONE = []


def step(n):
    assert DONE == list(range(n)), f"step {n} ran on worker {os.environ.get('PYTEST_XDIST_WORKER')} without {DONE}"
    DONE.append(n)

""" + "".join(f"\ndef test_{n:02d}():\n    step({n})\n" for n in range(8))


def test_pytest_options_keep_a_file_on_one_worker() -> None:
    options = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["pytest"]["ini_options"]["addopts"].split()
    assert "--dist" in options and options[options.index("--dist") + 1] == "loadfile"


def test_a_pipeline_split_four_ways_runs_in_order(tmp_path: Path) -> None:
    (tmp_path / "test_steps_pipeline.py").write_text(PIPELINE)
    ran = subprocess.run(
        [sys.executable, "-m", "pytest", "-c", str(ROOT / "pyproject.toml"), "--rootdir", str(tmp_path),
         "-p", "no:cacheprovider", "-n", "4", str(tmp_path / "test_steps_pipeline.py")],
        capture_output=True, text=True, timeout=120, cwd=tmp_path,
    )  # fmt: skip
    assert ran.returncode == 0, ran.stdout[-2000:] + ran.stderr[-2000:]
    assert "8 passed" in ran.stdout
