"""The one question about a length, in the Inbox when its range decides whether something is late (24 Dec, change 7,
as the user approved it drawn: "How long is Lab 6? Anywhere from 2 to 7 hours. At 7 it isn't done by Friday, 5pm.").
What the plan found is in its report (planner/range_matters.py). Asked once for each to-do, one at a time; left alone,
or "Not sure", the most likely length stays planned."""

import json
from typing import Any

from friday.api.commands import EditInput
from friday.commands.conflicts import Clash, Option, unanswered
from friday.commands.registry import Ctx
from friday.core.dates import moment_words
from friday.core.items import Item
from friday.core.time import UNIT_MIN, parse_utc, to_local
from friday.planner.build import spare_of
from friday.planner.cushion import PICKED
from friday.planner.progress import minutes_by_item
from friday.planner.store import load_item

UNSURE = "unsure"


def length_question(ctx: Ctx, report: dict[str, Any]) -> list[Clash]:
    """The soonest due not answered yet, as the plan saw it: none once its length or its due is another."""
    done = minutes_by_item(ctx.conn, ctx.user_id)
    asked = [
        question(ctx, item, found, done.get(item.id or 0, 0))
        for found in report.get("range_matters", [])
        if (item := load_item(ctx.conn, found["item_id"], ctx.user_id)) is not None
        and item.status == "todo"
        and item.due_utc is not None
        and parse_utc(item.due_utc) == found["due_utc"]
        and spare_of(item, done.get(item.id or 0, 0) // UNIT_MIN)
    ]
    return unanswered(ctx, asked)[:1]


def question(ctx: Ctx, item: Item, found: dict[str, Any], done: int) -> Clash:
    from friday.commands.decisions import spoken  # noqa: PLC0415 (decisions asks this)

    least, most = (item.estimate_detail or {})["range"]
    likely = (item.duration_units or 0) * UNIT_MIN
    lengths = [m for m in dict.fromkeys([least, likely, most]) if m > done] or [most]
    due = moment_words(to_local(found["due_utc"], ctx.tz))
    late = f"it isn't done by {due}." if found["itself"] else "not everything due by then is on time."
    return Clash(
        key=f"length:{item.id}",
        title=f"How long is {item.title}?",
        detail=f"Anywhere from {spoken(lengths[0] / 60)} to {spoken(most / 60)}. At {spoken(most / 60)} {late}",
        update="learned",
        about="asked",  # once for each to-do, whatever its range becomes
        options=(
            *(Option(str(m), f"About {spoken(m / 60)}", "") for m in lengths),
            Option(UNSURE, "Not sure", ""),
        ),
        apply=lambda ctx_, option: answer(ctx_, item, option),
    )


def answer(ctx: Ctx, item: Item, option: str) -> str:
    from friday.commands.decisions import spoken  # noqa: PLC0415
    from friday.commands.items import edit  # noqa: PLC0415 (items plans, and a plan asks this)

    if option == UNSURE:
        return f"Planned at {spoken((item.duration_units or 0) * UNIT_MIN / 60)}, as early as it fits"
    edit(ctx, EditInput(id=item.id or 0, duration_min=int(option)))
    # yours, and planned as picked: the margin for how your own guesses run isn't added to a length of Friday's
    detail = (item.estimate_detail or {}) | {PICKED: -(-int(option) // UNIT_MIN)}
    ctx.db.update("items", {"id": item.id}, {"estimate_detail": json.dumps(detail)})
    return f"{item.title} is {spoken(int(option) / 60)} now, yours"
