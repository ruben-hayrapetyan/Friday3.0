"""Your plan as a calendar on this Mac (C113): off until you switch it on; on, the plan's blocks from now to the end of
the horizon, each with the key that keeps its event, and which plan they are, so the Mac app changes the calendar
only when the plan changed."""

from pathlib import Path

from friday.commands.registry import run
from friday.planner.service import replan
from tests.commands.helpers import new_app

OFF = {"wanted": False, "name": "Friday", "plan": None, "blocks": [], "problem": None}
REFUSED = "macOS didn't let Friday use your calendars: System Settings → Privacy & Security → Calendars → Friday"


def test_off_until_switched_on_then_the_plans_blocks(tmp_path: Path) -> None:
    app = new_app(tmp_path)
    assert app.do("mac_plan") == OFF
    app.do("settings_set", key="mac_plan", value=True)
    assert app.do("mac_plan")["wanted"] is True and app.do("mac_plan")["blocks"] == []  # no plan yet
    app.do("add", text="essay due wed 17:00 ~3h")
    replan(app.conn, app.now_utc)
    out = app.do("mac_plan")
    assert out["plan"] is not None and out["blocks"], out
    first = out["blocks"][0]
    assert first["title"] == "essay" and first["start"].endswith("Z") and first["start"] < first["end"]
    assert len({b["key"] for b in out["blocks"]}) == len(out["blocks"])  # one event per block


def test_why_the_calendar_isnt_there_is_said_while_its_wanted(tmp_path: Path) -> None:
    """23 Dec, the audit: with this Mac's calendars not allowed the switch said On, no calendar came, and nothing said
    why. The Mac app says so now, and again nothing once it's made."""
    app = new_app(tmp_path)
    app.do("settings_set", key="mac_plan", value=True)
    assert app.do("mac_plan")["problem"] is None
    app.do("mac_plan_report", problem=REFUSED)
    assert app.do("mac_plan")["problem"] == REFUSED
    assert run(app.conn, "mac_plan", {}, now_utc=app.now_utc, user_id=2).result["problem"] is None  # only yours
    app.do("mac_plan_report")
    assert app.do("mac_plan")["problem"] is None
    app.do("mac_plan_report", problem=REFUSED)
    app.do("settings_set", key="mac_plan", value=False)
    assert app.do("mac_plan") == OFF  # nothing's wanted, so nothing's wrong
    assert not [r for r in app.table("command_log") if r["command"] == "mac_plan_report"], "a reading: nothing to undo"
