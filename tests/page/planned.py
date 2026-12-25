"""What the planner makes of weeks it's given, said so that two Pythons can be compared: run here, and in the Python a
page has (test_same_plans.py). Only what a page has too may be imported."""

import json
import pickle
import traceback
from typing import Any

from friday.engine.scheduler import schedule
from friday.planner.service import plan_snapshot


def planned(weeks: bytes) -> str:
    """JSON: for each (name, problem, config), its blocks' slots and what each stage of the plan costs, or what it
    raised; for (name, snapshot, None), the plan Friday makes of that week, as it keeps it."""
    said: dict[str, Any] = {}
    for name, problem, config in pickle.loads(weeks):
        try:
            if config is None:
                plan = plan_snapshot(problem, False)
                blocks = [[b.item_id, b.start_utc, b.end_utc, b.cost] for b in plan.blocks]
                said[name] = {"blocks": blocks, "costs": plan.stage_values}
                continue
            result = schedule(problem, config)
            slots = {key: sorted(int(s) for s in at) for key, at in sorted(result.plan.items()) if at}
            said[name] = {"slots": slots, "costs": {k: int(v) for k, v in result.stage_values.items()}}
        except Exception:
            said[name] = {"raised": traceback.format_exc()}
    return json.dumps(said)
