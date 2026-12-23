"""Your plan as a calendar on this Mac (C96, your choice: the plan as an iCloud calendar; C113). Friday's Mac app
keeps a "Friday" calendar in your iCloud account equal to the plan, from now to the end of the horizon, so your iPhone
(and anything else that shows iCloud calendars) shows it, as Google's "Friday" calendar does for Google (DESIGN
§22.3). It asks for the plan every minute and changes the calendar only when the plan has changed; switched off, it
removes the calendar it made. Friday never reads that calendar back (the Mac app leaves it out of `mac_sync`), so the
plan never becomes busy time."""

import json
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from friday.api.commands import Changed, MacPlanBlock, MacPlanOut, MacPlanReport
from friday.api.types import Empty
from friday.commands.google import blocks, break_blocks
from friday.commands.owners import owners
from friday.commands.registry import Ctx, command, query
from friday.core.vacations import on_a_break
from friday.planner.store import current_plan, kv_get

PROBLEM = "mac_plan_problem"  # kv: why there's no calendar, as the Mac app last said


@command("mac_plan_report", logged=False)  # a reading, like the phone link's: nothing to undo
def mac_plan_report(ctx: Ctx, inp: MacPlanReport) -> Changed:
    """Why the Mac app can't keep the "Friday" calendar, or that it can: Settings → Integrations says it by the switch
    (23 Dec, the audit: the switch said On, no calendar came, and nothing said why)."""
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": PROBLEM}, {"value": json.dumps(inp.problem)})
    return Changed(message="Noted")


@query("mac_plan")
def mac_plan(ctx: Ctx, inp: Empty) -> MacPlanOut:
    """Whether the Mac app should keep the "Friday" calendar, and the plan's blocks for it."""
    if not ctx.settings["mac_plan"]:
        return MacPlanOut(wanted=False)
    problem = kv_get(ctx.conn, PROBLEM, None, ctx.user_id)
    saved = current_plan(ctx.conn, ctx.user_id)
    if saved is None:
        return MacPlanOut(wanted=True, problem=problem)
    until = ctx.now_utc + ctx.settings["time"].horizon_days * 24 * 60
    on_break = on_a_break(ctx.conn, ctx.user_id, ctx.settings)
    found = blocks(ctx.conn, saved["id"], ctx.now_utc, until, None, on_break, owners(ctx))
    found += break_blocks(ctx.conn, ctx.user_id, ctx.settings, ctx.now_utc, until)
    zone = ZoneInfo(ctx.tz)

    def midnight(day: str) -> str:  # a break's day as the Mac's all-day event takes it: that day's midnight, here
        return datetime.combine(date.fromisoformat(day), time(0), zone).isoformat()

    return MacPlanOut(
        wanted=True,
        problem=problem,
        plan=saved["id"],
        blocks=[
            MacPlanBlock(
                key=b.key,
                title=b.title,
                tentative=b.tentative,
                all_day=b.all_day,
                start=midnight(b.start) if b.all_day else b.start,
                end=midnight(b.end) if b.all_day else b.end,
            )
            for b in found
        ],  # fmt: skip
    )
