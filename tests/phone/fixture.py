"""A real snapshot for the iPhone app's own tests (iPhone/Tests/snapshot.json): a scratch Friday on Monday 19 Oct 2026
at 9am, New York, with a class, an essay being timed, an event after midnight and a report that will be late, as
`phone_snapshot` says it. tests/phone/test_fixture.py checks it still has the shape the server makes; when that
changes, make it again:

    PYTHONPATH=src:. uv run python -m tests.phone.fixture
"""

import json
import sys
import tempfile
from pathlib import Path

FIXTURE = Path(__file__).parents[2] / "iPhone" / "Tests" / "snapshot.json"


def make(folder: Path) -> dict:
    from friday.planner.service import replan
    from tests.commands.helpers import new_app

    app = new_app(folder)  # Mon 19 Oct 2026, 9am, New York, the day turning at 4am
    essay = app.do("add", title="History essay", duration_min=120, due="2026-10-21T23:00")["item"]["id"]
    app.do("add", title="Chem lab", start="2026-10-19T13:00", end="2026-10-19T15:00")
    app.do("add", title="Late show", start="2026-10-20T00:30", end="2026-10-20T02:00")  # Monday's night, not Tuesday
    app.do("add", title="Huge report", duration_min=60 * 60, due="2026-10-20T09:00", firmness="hard")
    app.do("add", title="Call the bank", duration_min=15)
    replan(app.conn, app.now_utc)
    app.do("start", id=essay)
    return app.do("phone_snapshot")


def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        FIXTURE.write_text(json.dumps(make(Path(folder)), indent=1, sort_keys=True) + "\n")
    print(f"wrote {FIXTURE}", file=sys.stderr)


if __name__ == "__main__":
    main()
