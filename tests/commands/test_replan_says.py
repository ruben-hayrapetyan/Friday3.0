"""What `replan` says came of it (23 Dec, the audit: when the planner failed, `friday replan` and an assistant were told
"A newer plan was already saved", though there was none)."""

from pathlib import Path

from friday.commands.registry import run
from tests.commands.helpers import new_app


def test_a_plan_that_couldnt_be_made_is_said_as_that(tmp_path: Path) -> None:
    app = new_app(tmp_path, horizon_days=3)
    asked: list[str] = []
    said = run(app.conn, "replan", {}, now_utc=app.now_utc, actor="me", solver=lambda reason: asked.append(reason))
    assert asked == ["replan by me"]  # answered None: the planner failed, took too long or stopped
    assert (said.result["plan_id"], said.result["status"]) == (None, "failed")
    assert said.result["message"] == (
        "Friday couldn't make a new plan just now, so the plan it had stays: the details are in Settings → "
        "Advanced → Diagnose."
    )


def test_a_plan_that_was_made_is_named(tmp_path: Path) -> None:
    app = new_app(tmp_path, horizon_days=3)
    made = app.do("replan")
    said = run(app.conn, "replan", {}, now_utc=app.now_utc, actor="me", solver=lambda reason: made["plan_id"])
    assert said.result == made and made["status"] == "current"
