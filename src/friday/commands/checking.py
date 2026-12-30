"""Checking your tasks: copies of the same task, and going over what Friday brought in again.

The same deadline on two of your calendars at once (the Mac's iCloud copy of a Google calendar, say) made two tasks
from one event. `duplicates` finds open tasks with the same words, tags that don't differ and dues within a day (a
repeat's occurrences aren't copies of each other); `duplicates_merge` keeps one of each and moves the others' time
logged, timer, steps and ties onto it; `not_duplicates` remembers that some aren't the same. `review_again` lists
every open task Friday brought in from a calendar or mail for you to go over once more; `reviewed` ticks them off,
keeping them or taking them off your list. Taking a task off never touches the calendar it came from.
"""

import json
import sqlite3
from collections import defaultdict
from itertools import combinations
from typing import Any

from friday.api.commands import Changed, ItemIds, MergeInput, ReviewedInput
from friday.api.types import Empty
from friday.api.views import DuplicateGroup, DuplicatesOut, ToReviewOut
from friday.commands.fields import item_out, require_item
from friday.commands.items import set_status, stop_timer_on
from friday.commands.project_steps import keep_rest, let_rest_go
from friday.commands.registry import Ctx, command, query
from friday.core.db import rows
from friday.core.items import FieldError
from friday.core.rows import item_from_row
from friday.core.textnorm import identity_text, norm
from friday.core.time import parse_utc
from friday.planner.elsewhere import brought_in
from friday.planner.progress import done_by_item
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
    done = done_by_item(ctx.conn, ctx.user_id)
    projects = with_steps(ctx)
    sources = made_from(ctx)
    read = reading(ctx)
    groups = []
    for words, named in by_words.items():
        sets = alike(named, apart)
        for copies in sets:
            ids = sorted(r["id"] for r in copies)
            if len(copies) < 2:
                continue
            keep = max(ids, key=lambda i: (done[i].minutes, i in projects, sources.get(i) in read, -i))
            items = [item_out(ctx, item_from_row(r), done[r["id"]]) for r in copies]
            # each set's own (23 Dec, the audit: "HW 5" twice for each of two courses had one key between them, so
            # "Keep one of each" kept one homework of the four)
            key = words if len(sets) == 1 else f"{words}:{ids[0]}"
            groups.append(DuplicateGroup(key=key, keep=keep, items=items))
    groups.sort(key=lambda g: g.key)
    return DuplicatesOut(groups=groups, sources={i.id: sources.get(i.id, "you") for g in groups for i in g.items})


def kept_apart(ctx: Ctx) -> set[frozenset[int]]:
    """Every two you said aren't the same: they stay two whatever else is alike (24 Dec, the audit: kept as whole sets,
    of three laundry loads one was done, and the other two were copies again). The key once held suggestions asked
    about anyway too, single ids, which aren't sets."""
    found = kv_get(ctx.conn, "not_duplicates", [], ctx.user_id) or []
    return {frozenset(two) for ids in found if isinstance(ids, list) for two in combinations(ids, 2)}


def with_steps(ctx: Ctx) -> set[int]:
    """The tasks made of steps: of two copies, the one you've worked out is the one to keep."""
    found = rows(ctx.conn, "SELECT DISTINCT parent_id FROM items WHERE user_id = ? AND parent_id IS NOT NULL "
                           "AND status != 'dropped'", [ctx.user_id])  # fmt: skip
    return {r["parent_id"] for r in found}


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


def alike(named: list[dict[str, Any]], apart: set[frozenset[int]]) -> list[list[dict[str, Any]]]:
    """Tasks of the same words, in sets that can each be one task (`same_one` between every two, and none you kept
    apart), oldest first."""
    sets: list[list[dict[str, Any]]] = []

    def one_task(a: dict[str, Any], b: dict[str, Any]) -> bool:
        return same_one(a, b) and frozenset((a["id"], b["id"])) not in apart

    for r in named:
        home = next((group for group in sets if all(one_task(r, other) for other in group)), None)
        if home is None:
            sets.append([r])
        else:
            home.append(r)
    return sets


@command("duplicates_merge", affects_plan=True)
def duplicates_merge(ctx: Ctx, inp: MergeInput) -> Changed:
    """Keep one copy of each, with the others' time logged, timer and steps moved onto it; the others leave your list.
    Ones you said aren't the same are left as they are."""
    gone = 0
    apart = kept_apart(ctx)
    for group in inp.groups:
        if group.keep in group.drop:
            raise FieldError("keep", f"T{group.keep} can't be both kept and removed")
        for item_id in (group.keep, *group.drop):  # one deleted since the page was read is said, not a crash
            require_item(ctx, item_id)
        taken = [group.keep]
        for item_id in group.drop:
            if any(frozenset((item_id, other)) in apart for other in taken):
                continue
            taken.append(item_id)
            copies = rows(ctx.conn, "SELECT * FROM items WHERE id IN (?, ?)", [group.keep, item_id])
            if not all(same_one(copies[0], r) for r in copies):
                raise FieldError("drop", f"T{item_id} isn't a copy of T{group.keep}: another tag, or due another day")
            move_timer(ctx, item_id, group.keep)
            move_steps(ctx, item_id, group.keep)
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
        keep_rest(ctx, group.keep)
    return Changed(message=f"Removed {gone} cop{'y' if gone == 1 else 'ies'}; one of each kept")


def move_timer(ctx: Ctx, item_id: int, keep: int) -> None:
    """You're on the copy going: from now on you're on the one kept (24 Dec, the audit: the timer went on on the one
    taken off your list, and the hour worked was never the kept one's). Both timed, this one's stops, its time kept."""
    key = {"user_id": ctx.user_id, "item_id": item_id}
    timer = ctx.db.fetch("timer", key)
    if timer is None:
        return
    if ctx.db.fetch("timer", key | {"item_id": keep}) is not None:
        stop_timer_on(ctx, item_id)
        return
    ctx.db.delete("timer", key)
    ctx.db.insert("timer", {"item_id": keep, "start_utc": timer["start_utc"]})


def move_steps(ctx: Ctx, item_id: int, keep: int) -> None:
    """The steps of the copy going are the kept one's, the finished ones too (24 Dec, the audit: they stayed planned,
    in a project no longer there, beside the whole of the one kept). Its "More on" step goes: the kept one has its
    own (`keep_rest`)."""
    let_rest_go(ctx, item_id)
    for r in rows(ctx.conn, "SELECT id FROM items WHERE parent_id = ? AND status != 'dropped' AND id != ?",
                  [item_id, keep]):  # fmt: skip
        ctx.db.update("items", {"id": r["id"]}, {"parent_id": keep, "updated_utc": ctx.now_text})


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
    done = done_by_item(ctx.conn, ctx.user_id)
    sources = made_from(ctx)
    items = [item_out(ctx, item_from_row(r), done[r["id"]]) for r in found]
    return ToReviewOut(items=items, sources={i.id: sources.get(i.id, "you") for i in items}, started=bool(items))


@command("reviewed", affects_plan=True)
def reviewed(ctx: Ctx, inp: ReviewedInput) -> Changed:
    """Gone over: kept as they are, or taken off your list."""
    ids = kv_get(ctx.conn, "to_review", [], ctx.user_id)
    left = [i for i in ids if i not in inp.ids]
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "to_review"}, {"value": json.dumps(left)})
    if not inp.keep:
        for item_id in inp.ids:
            stop_timer_on(ctx, item_id)
            set_status(ctx, item_id, "dropped")
    n = len(inp.ids)
    return Changed(message=f"{'Kept' if inp.keep else 'Removed'} {n} task{'' if n == 1 else 's'}")


def made_from(ctx: Ctx) -> dict[int, str]:
    """Each item a calendar, a feed or mail brought in, here or on another device of yours, by the source's name."""
    return made_from_elsewhere(ctx) | made_from_here(ctx.conn, ctx.user_id)


def made_from_elsewhere(ctx: Ctx) -> dict[int, str]:
    return {n: of["from"] for n, of in brought_in(ctx.conn, ctx.user_id).items() if "from" in of}


def made_from_here(conn: sqlite3.Connection, user_id: int) -> dict[int, str]:
    found = rows(
        conn,
        "SELECT s.item_id, src.name FROM suggestions s JOIN raw_inputs r ON r.id = s.raw_input_id "
        "JOIN sources src ON src.id = r.source_id WHERE s.user_id = ? AND s.item_id IS NOT NULL "
        "AND s.status = 'accepted' ORDER BY s.id",
        [user_id],
    )
    return {r["item_id"]: r["name"] for r in found}


def reading(ctx: Ctx) -> set[str]:
    on = rows(ctx.conn, "SELECT name FROM sources WHERE user_id = ? AND enabled = 1", [ctx.user_id])
    return {r["name"] for r in on} | {*made_from_elsewhere(ctx).values()}
