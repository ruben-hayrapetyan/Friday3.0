"""24 Dec, the audit: "gym right after class" goes after the last class you're going to that day. With the 3pm one
skipped ("its time is free"), gym still waited for it, at 4:15pm, instead of after the 10 o'clock."""

from pathlib import Path

import pytest

from friday.core.time import format_local, parse_utc, to_local
from friday.planner.service import replan
from friday.planner.store import current_plan
from tests.commands.helpers import TZ, new_app


@pytest.mark.parametrize("choice, starts", [("skip", "11:15"), ("through", "16:15"), ("going", "16:15")])
def test_a_class_youre_skipping_isnt_waited_for(tmp_path: Path, choice: str, starts: str) -> None:
    app = new_app(tmp_path)
    times = [("10:00", "11:00"), ("15:00", "16:00")]
    made = [
        app.do("add", title="Chem class", preset="Class", start=f"2026-10-19T{a}", end=f"2026-10-19T{b}")["item"]["id"]
        for a, b in times
    ]
    app.do("rule_add", text="gym right after class", strength="Strongly")
    gym = app.do("add", title="Gym", preset="Errand", duration_min=60, due="2026-10-19T22:00")["item"]["id"]
    if choice != "going":
        app.do("event_choice", id=made[1], choice=choice)
    replan(app.conn, app.now_utc)
    [(began,)] = app.conn.execute(
        "SELECT start_utc FROM blocks WHERE plan_id = ? AND item_id = ?", [current_plan(app.conn)["id"], gym]
    ).fetchall()
    assert format_local(to_local(parse_utc(began), TZ))[11:16] == starts
