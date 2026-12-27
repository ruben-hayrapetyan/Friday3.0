"""Alex's lived-in sample (sim/history.py), as the demo and the browser tests open it."""

from datetime import datetime
from pathlib import Path

import pytest

from friday.commands.registry import run
from friday.core.time import to_utc
from friday.sim.history import ZONE, open_lived_in
from friday.sim.students import ALEX


@pytest.fixture(autouse=True)
def steady(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FRIDAY_FIXED_EFFORT", "1")


@pytest.mark.parametrize("at", ["2026-11-27T14:00", "2027-01-19T14:20", "2027-02-03T00:20", "2027-02-23T14:20"])
def test_the_inbox_always_has_two_days_to_compare(tmp_path: Path, at: str) -> None:
    """27 Nov: lived up to Friday 27 Nov at 2pm, Alex's answers looked too noisy for Friday to ask more, so the sample
    had no day to compare and the browser tests on the Inbox's questions failed on that date whatever the code. 25 Dec:
    it had one, and the test that picks one and skips the next found no next: on some dates Alex's answers agree so
    well that Friday asks once."""
    now = to_utc(datetime.fromisoformat(at), ZONE.key)
    conn = open_lived_in(tmp_path / "friday.db", ALEX, now)
    asked = run(conn, "questions", {}, now_utc=now).result["comparisons"]
    assert len(asked) >= 2
    shown = [str((c["a"], c["b"])) for c in asked]
    assert len(set(shown)) == len(shown), "the same two versions asked about twice"
