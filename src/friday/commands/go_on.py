"""Letting what waits behind work with no room go on without it, from the Inbox's question about that work."""

from friday.api.commands import Changed, GoOnWithoutInput, StepWaitsInput
from friday.commands.fields import require_item
from friday.commands.horizon import any_time_steps, step_waits
from friday.commands.registry import Ctx, command
from friday.core.db import rows
from friday.core.items import FieldError
from friday.core.steps import KEY as STEP_WAITS
from friday.core.steps import listed, waits_of
from friday.core.steps import read as read_waits
from friday.planner.store import kv_get


@command("go_on_without", affects_plan=True)
def go_on_without(ctx: Ctx, inp: GoOnWithoutInput) -> Changed:
    """Take work out of what each to-do waiting directly on it waits for: a project's steps, and waits you set.
    Each keeps its other waits, so what waits further down still follows the one above it (23 Dec, the audit: "Let them
    go on without it" freed the first step named, said "They go on without it", and the rest still waited; for a wait
    you'd set, it was refused)."""
    item = require_item(ctx, inp.id)
    freed = steps_after(ctx, inp.id, item.parent_id)
    for step, waits in freed:
        step_waits(ctx, StepWaitsInput(id=step, after=[w for w in waits if w != inp.id]))
    tied = rows(
        ctx.conn,
        "SELECT d.id, d.item_id, i.parent_id FROM dependencies d JOIN items i ON i.id = d.item_id "
        "WHERE d.user_id = ? AND d.depends_on_id = ? AND i.status = 'todo'",
        [ctx.user_id, inp.id],
    )
    # between two steps of one project, the order says what waits (planner/build.py `same_project`)
    yours = [w for w in tied if w["parent_id"] is None or w["parent_id"] != item.parent_id]
    for wait in yours:
        ctx.db.delete("dependencies", {"id": wait["id"]})
    ids = sorted({step for step, _ in freed} | {wait["item_id"] for wait in yours})
    if not ids:
        raise FieldError("id", f"no to-do waits for “{item.title}” itself: its kind, or a rule of yours, holds them")
    names = [require_item(ctx, i).title for i in ids]
    who = names[0] if len(names) == 1 else f"{len(names)} to-dos"
    return Changed(message=f"{who} {'goes' if len(names) == 1 else 'go'} on without {item.title}")


def steps_after(ctx: Ctx, late: int, project: int | None) -> list[tuple[int, list[int]]]:
    """The open steps of its project that wait for it, with all each waits for, as the plan has them."""
    if project is None:
        return []
    found = rows(
        ctx.conn,
        "SELECT id, created_utc FROM items WHERE user_id = ? AND parent_id = ? AND status = 'todo'",
        [ctx.user_id, project],
    )
    given = (kv_get(ctx.conn, "project_order", {}, ctx.user_id) or {}).get(str(project), [])
    chosen = read_waits(kv_get(ctx.conn, STEP_WAITS, {}, ctx.user_id))
    waits = waits_of(listed({r["id"]: r["created_utc"] for r in found}, given), chosen, any_time_steps(ctx))
    return [(step, on) for step, on in waits.items() if late in on]
