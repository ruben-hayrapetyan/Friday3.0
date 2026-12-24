"""Checking your tasks: copies of the same task, and going over what Friday brought in again.

The same deadline on two of your calendars at once (the Mac's iCloud copy of a Google calendar, say) made two tasks
from one event. `duplicates` finds open tasks with the same words, tags that don't differ and dues within a day (a
repeat's occurrences aren't copies of each other); `duplicates_merge` keeps one of each and moves the others' time
logged onto it; `not_duplicates` remembers that some aren't the same. `review_again` lists every open task Friday
brought in from a calendar or mail for you to go over once more; `reviewed` ticks them off, keeping them or taking
them off your list. Taking a task off never touches the calendar it came from.
"""

import json
from collections import defaultdict
from typing import Any

from friday.api.commands import Changed, ItemIds, MergeInput, ReviewedInput
from friday.api.types import Empty
from friday.api.views import DuplicateGroup, DuplicatesOut, ToReviewOut
from friday.commands.fields import item_out, require_item
from friday.commands.items import set_status
from friday.commands.registry import Ctx, command, query
from friday.core.db import rows
from friday.core.items import FieldError
from friday.core.rows import item_from_row
from friday.core.textnorm import identity_text, norm
from friday.core.time import parse_utc
from friday.planner.progress import minutes_by_item
from friday.planner.store import kv_get

SAME_DUE_MIN = 24 * 60  # copies of one task are due within a day of each other (Canvas's 11:59pm, a calendar's date)


@query("duplicates")
def duplicates(ctx: Ctx, inp: Empty) -> DuplicatesOut:
    """Open tasks that look like copies of each other, with the one Friday would keep."""
    rules = ctx.settings["text"].rules()
    apart = kept_apart(ctx)
    found = rows(
        ctx.conn,
        # not a project's steps: "Outline" and "Draft" are in every essay (23 Dec, the audit: offered as copies, one
        # project's step was taken off), as commands/duplicates.py leaves them out
        "SELECT * FROM items WHERE user_id = ? AND status = 'todo' AND when_kind != 'fixed' AND series_id IS NULL "
        "AND parent_id IS NULL ORDER BY id",
        [ctx.user_id],
    )
    by_words: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in found:
        words = identity_text(norm(r["title"], rules))
        if words:
            by_words[words].append(r)
    done = minutes_by_item(ctx.conn, ctx.user_id)
    sources = made_from(ctx)
    read = reading(ctx)
    groups = []
    for words, named in by_words.items():
        sets = alike(named)
        for copies in sets:
            ids = tuple(sorted(r["id"] for r in copies))
            if len(copies) < 2 or ids in apart:
                continue
            keep = max(copies, key=lambda r: (done.get(r["id"], 0), sources.get(r["id"]) in read, -r["id"]))["id"]
            items = [item_out(ctx, item_from_row(r), done.get(r["id"], 0)) for r in copies]
            # each set's own (23 Dec, the audit: "HW 5" twice for each of two courses had one key between them, so
            # "Keep one of each" kept one homework of the four)
            key = words if len(sets) == 1 else f"{words}:{ids[0]}"
            groups.append(DuplicateGroup(key=key, keep=keep, items=items))
    groups.sort(key=lambda g: g.key)
    return DuplicatesOut(groups=groups, sources={i.id: sources.get(i.id, "you") for g in groups for i in g.items})


def kept_apart(ctx: Ctx) -> set[tuple[int, ...]]:
    """The sets you said aren't the same. The key once held suggestions asked about anyway too, single ids, which
    aren't sets."""
    found = kv_get(ctx.conn, "not_duplicates", [], ctx.user_id) or []
    return {tuple(sorted(ids)) for ids in found if isinstance(ids, list)}


def same_one(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Whether two tasks of the same words can be one task: their tags don't differ (one without a tag can be either:
    a calendar's copy often has none) and they're due within a day of each other, or one has no due. "HW 12" for
    CHEM 2090 due Monday and for MATH 1920 due Tuesday are two (20 Nov, a user's notes: "different tags and due dates
    would generally imply these are different")."""
    if a["area_id"] is not None and b["area_id"] is not None and a["area_id"] != b["area_id"]:
        return False
    if a["due_utc"] and b["due_utc"]:
        return abs(parse_utc(a["due_utc"]) - parse_utc(b["due_utc"])) < SAME_DUE_MIN
    return True


def alike(named: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Tasks of the same words, in sets that can each be one task (`same_one` between every two), oldest first."""
    sets: list[list[dict[str, Any]]] = []
    for r in named:
        home = next((group for group in sets if all(same_one(r, other) for other in group)), None)
        if home is None:
            sets.append([r])
        else:
            home.append(r)
    return sets


@command("duplicates_merge", affects_plan=True)
def duplicates_merge(ctx: Ctx, inp: MergeInput) -> Changed:
    """Keep one copy of each, with the time logged on the others moved onto it; the others leave your list.
    A set you said aren't the same is left as it is."""
    gone = 0
    apart = kept_apart(ctx)
    for group in inp.groups:
        if group.keep in group.drop:
            raise FieldError("keep", f"T{group.keep} can't be both kept and removed")
        for item_id in (group.keep, *group.drop):  # one deleted since the page was read is said, not a crash
            require_item(ctx, item_id)
        if tuple(sorted([group.keep, *group.drop])) in apart:
            continue
        for item_id in group.drop:
            copies = rows(ctx.conn, "SELECT * FROM items WHERE id IN (?, ?)", [group.keep, item_id])
            if not all(same_one(copies[0], r) for r in copies):
                raise FieldError("drop", f"T{item_id} isn't a copy of T{group.keep}: another tag, or due another day")
            for r in rows(ctx.conn, "SELECT id FROM progress WHERE item_id = ?", [item_id]):
                ctx.db.update("progress", {"id": r["id"]}, {"item_id": group.keep})
            # Its ties move to the kept copy, unless the kept one has that tie already or it would tie it to itself.
            for r in rows(ctx.conn, "SELECT id, depends_on_id FROM dependencies WHERE item_id = ?", [item_id]):
                if tied(ctx, group.keep, r["depends_on_id"]):
                    ctx.db.delete("dependencies", {"id": r["id"]})
                else:
                    ctx.db.update("dependencies", {"id": r["id"]}, {"item_id": group.keep})
            for r in rows(ctx.conn, "SELECT id, item_id FROM dependencies WHERE depends_on_id = ?", [item_id]):
                if tied(ctx, r["item_id"], group.keep):
                    ctx.db.delete("dependencies", {"id": r["id"]})
                else:
                    ctx.db.update("dependencies", {"id": r["id"]}, {"depends_on_id": group.keep})
            for r in rows(ctx.conn, "SELECT id FROM pins WHERE item_id = ?", [item_id]):
                ctx.db.delete("pins", {"id": r["id"]})
            set_status(ctx, item_id, "dropped")  # not `drop`: the calendar it came from keeps its event
            gone += 1
    return Changed(message=f"Removed {gone} cop{'y' if gone == 1 else 'ies'}; one of each kept")


def tied(ctx: Ctx, item_id: int, depends_on_id: int) -> bool:
    """Whether `item_id` already waits on `depends_on_id`, or they're the same item (nothing waits on itself)."""
    if item_id == depends_on_id:
        return True
    found = ctx.conn.execute(
        "SELECT 1 FROM dependencies WHERE item_id = ? AND depends_on_id = ?", [item_id, depends_on_id]
    ).fetchone()
    return found is not None


@command("not_duplicates")
def not_duplicates(ctx: Ctx, inp: ItemIds) -> Changed:
    """These look alike but aren't the same: stop asking."""
    apart = kv_get(ctx.conn, "not_duplicates", [], ctx.user_id) + [sorted(inp.ids)]
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "not_duplicates"}, {"value": json.dumps(apart)})
    return Changed(message="Kept apart")


@command("review_again")
def review_again(ctx: Ctx, inp: Empty) -> Changed:
    """Every open task Friday brought in from a calendar or mail, to go over again; until you do, they stay planned."""
    sources = made_from(ctx)
    ids = [
        r["id"]
        for r in rows(
            ctx.conn,
            "SELECT id FROM items WHERE user_id = ? AND status = 'todo' AND when_kind != 'fixed' ORDER BY id",
            [ctx.user_id],
        )
        if r["id"] in sources
    ]
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "to_review"}, {"value": json.dumps(ids)})
    return Changed(message=f"{len(ids)} task{'' if len(ids) == 1 else 's'} to go over")


@query("to_review")
def to_review(ctx: Ctx, inp: Empty) -> ToReviewOut:
    """What's left to go over, soonest due first."""
    ids = kv_get(ctx.conn, "to_review", None, ctx.user_id)
    if ids is None:
        return ToReviewOut(items=[], sources={}, started=False)
    marks = ", ".join("?" * len(ids)) or "NULL"
    found = rows(
        ctx.conn,
        f"SELECT * FROM items WHERE id IN ({marks}) AND status = 'todo' ORDER BY due_utc IS NULL, due_utc, id",
        ids,
    )
    done = minutes_by_item(ctx.conn, ctx.user_id)
    sources = made_from(ctx)
    items = [item_out(ctx, item_from_row(r), done.get(r["id"], 0)) for r in found]
    return ToReviewOut(items=items, sources={i.id: sources.get(i.id, "you") for i in items}, started=bool(items))


@command("reviewed", affects_plan=True)
def reviewed(ctx: Ctx, inp: ReviewedInput) -> Changed:
    """Gone over: kept as they are, or taken off your list."""
    ids = kv_get(ctx.conn, "to_review", [], ctx.user_id)
    left = [i for i in ids if i not in inp.ids]
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "to_review"}, {"value": json.dumps(left)})
    if not inp.keep:
        for item_id in inp.ids:
            set_status(ctx, item_id, "dropped")
    n = len(inp.ids)
    return Changed(message=f"{'Kept' if inp.keep else 'Removed'} {n} task{'' if n == 1 else 's'}")


def made_from(ctx: Ctx) -> dict[int, str]:
    """Each item a calendar, a feed or mail brought in, by the source's name."""
    found = rows(
        ctx.conn,
        "SELECT s.item_id, src.name FROM suggestions s JOIN raw_inputs r ON r.id = s.raw_input_id "
        "JOIN sources src ON src.id = r.source_id WHERE s.user_id = ? AND s.item_id IS NOT NULL "
        "AND s.status = 'accepted' ORDER BY s.id",
        [ctx.user_id],
    )
    return {r["item_id"]: r["name"] for r in found}


def reading(ctx: Ctx) -> set[str]:
    return {
        r["name"] for r in rows(ctx.conn, "SELECT name FROM sources WHERE user_id = ? AND enabled = 1", [ctx.user_id])
    }
