"""Friday's sums are done on one thread (26 Dec). Its matrices are small, a few hundred across; on Linux numpy shared
each sum out among every core, and on a busy computer they waited for one another: adding a to-do with 200 timed ones to
learn from held the database for 1.9 seconds, and one test's work was 3 minutes, not 11 seconds."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

SUM = "import friday, os; import numpy as np; np.linalg.inv(np.eye(600) + 1)"
THREADS = "print(next(x.split()[1] for x in open('/proc/self/status') if x.startswith('Threads')))"


def fresh(code: str, **said: str) -> str:
    """What a Friday just started says: this one has numpy already, and passes on what Friday set."""
    env = {k: v for k, v in os.environ.items() if k != "OPENBLAS_NUM_THREADS"} | said
    ran = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    return ran.stdout.strip()


@pytest.mark.skipif(not Path("/proc/self/status").exists(), reason="counted as Linux counts them")
def test_a_sum_starts_no_threads_of_its_own() -> None:
    assert fresh(f"{SUM}; {THREADS}") == "1"


def test_its_set_before_numpy_is_there_to_read_it() -> None:
    code = "import sys, friday, os; print(os.environ.get('OPENBLAS_NUM_THREADS'), 'numpy' in sys.modules)"
    assert fresh(code) == "1 False"


def test_a_number_you_set_yourself_stands() -> None:
    assert fresh(f"{SUM}; print(os.environ['OPENBLAS_NUM_THREADS'])", OPENBLAS_NUM_THREADS="3") == "3"
