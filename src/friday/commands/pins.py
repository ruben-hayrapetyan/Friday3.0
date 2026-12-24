"""Pins (DESIGN §9.3): place an item at a time, preferred or locked; or let Friday decide again."""

from friday.api.commands import Changed, EditInput, PinInput, UnpinInput
from friday.commands.fields import planned_itself, require_item
from friday.commands.items import edit
from friday.commands.registry import PHONE, Ctx, command
from friday.core.db import rows
from friday.core.items import FieldError, Item
from friday.core.time import UNIT_MIN, format_utc, parse_utc
from friday.planner.progress import done_by_item, left_of, stand


@command("pin", affects_plan=True)
def pin(ctx: Ctx, inp: PinInput) -> Changed:
    """Place an item at a time; `locked` holds it there, `preferred` asks for it. Replaces the pins it overlaps."""
    item = require_item(ctx, inp.id)
    if item.when == "fixed" or item.status != "todo":
        raise FieldError("id", "That can't be pinned: it's an event at a set time, or it's done")
    planned_itself(ctx, item, "id")
    start = parse_utc(ctx.utc(inp.start, "start"))
    if inp.end is not None:
        start, end = ctx.span(inp.start, inp.end)
    else:
        left = left_of(item, done_by_item(ctx.conn, ctx.user_id)[inp.id])
        end = start + (left if left else 60)
    if end <= start:
        raise FieldError("end", "must be after the start")
    # 24 Dec, the audit: a block dragged on the phone to an hour that was over by the time it reached the Mac was pinned
    # there, its real place let go, and it left the day it was planned on
    if end <= ctx.now_utc:
        raise FieldError("start", "That time has passed, so it stays where it was")
    replaced = [(start, end)]
    if inp.from_start and inp.from_end:
        moved_from = parse_utc(ctx.utc(inp.from_start, "from_start")), parse_utc(ctx.utc(inp.from_end, "from_end"))
        replaced.append(moved_from)
        # one edge dragged is a new length; both, the block moved, and its length is the item's own (24 Dec, the audit:
        # "Move there" on a block under way, given only what was left of it, took the time already behind it off the
        # to-do's length)
        one_edge = (start == moved_from[0]) != (end == moved_from[1])
        if ctx.actor == PHONE and inp.end is not None and one_edge:
            lengthen(ctx, item, (end - start) - (moved_from[1] - moved_from[0]))
    for old in rows(ctx.conn, "SELECT * FROM pins WHERE user_id = ? AND item_id = ?", [ctx.user_id, inp.id]):
        lo, hi = parse_utc(old["start_utc"]), parse_utc(old["end_utc"])
        if any(lo < b and a < hi for a, b in replaced):
            ctx.db.delete("pins", {"id": old["id"]})
    ctx.db.insert(
        "pins",
        {
            "item_id": inp.id,
            "start_utc": format_utc(start),
            "end_utc": format_utc(end),
            "kind": inp.kind,
            "created_utc": ctx.now_text,
        },
    )
    return Changed(
        message=f"Pinned {item.title} {ctx.local(format_utc(start))}–{ctx.local(format_utc(end))[-5:]} ({inp.kind})"
    )


def lengthen(ctx: Ctx, item: Item, by: int) -> None:
    """A block resized on the phone changes its item's length by as much as the block grew, as on the Mac, whose page
    sends the length itself before its pin (web/src/hooks/useDrop.ts lengthen); here, in the same command: one Undo
    (23 Dec, the audit: the next plan put the old length back, with no word why)."""
    # from how long it looks now, the time so far counted: past Friday's guess, 15 min more made it shorter (24 Dec)
    whole = stand(item, done_by_item(ctx.conn, ctx.user_id)[item.id or 0]).whole
    if by and whole is not None:
        edit(ctx, EditInput(id=item.id or 0, duration_min=max(UNIT_MIN, whole + by)))


@command("unpin", affects_plan=True)
def unpin(ctx: Ctx, inp: UnpinInput) -> Changed:
    """Remove an item's pins (or one of them), so Friday decides again."""
    require_item(ctx, inp.id)
    found = rows(ctx.conn, "SELECT id FROM pins WHERE user_id = ? AND item_id = ?", [ctx.user_id, inp.id])
    chosen = [r for r in found if inp.pin_id is None or r["id"] == inp.pin_id]
    if not chosen and inp.pin_id is not None:
        raise FieldError("pin_id", "That pin isn't there any more")
    if not chosen:  # let go on the Mac first, say: it's as you asked (24 Dec, the audit: an error on the phone)
        return Changed(message="Friday decides when already")
    for row in chosen:
        ctx.db.delete("pins", {"id": row["id"]})
    return Changed(message=f"Unpinned T{inp.id}")
