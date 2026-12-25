"""What another device of yours changed of the events on this one's calendars, once it's heard (25 Dec, change 1; the
others queue their changes for this device to send: commands/places.py). A change that had gone, or was just going, when
the other device took it back without knowing: what was sent stays sent, as when you undo it here, and the calendar is
told how it is now (undo.tell_calendars)."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from friday.commands.as_now import in_the_backup, went_back
from friday.commands.eventwrites import MAX_TRIES, change_body, queue_event_write
from friday.commands.moving import move
from friday.commands.places import ANYONES, SENT_HERE
from friday.commands.registry import Ctx
from friday.commands.series import friday_made
from friday.commands.taken_off import TAKING_IT, let_go, put_back, written_since
from friday.commands.undo import repeat_as_it_was
from friday.commands.unsent import DELETES
from friday.commands.writer import Writer
from friday.core import numbers
from friday.core.db import one, rows
from friday.core.numbers import in_order, place_of
from friday.core.time import format_utc
from friday.devices.changes import THERE, Said
from friday.planner.hidden import marks
from friday.planner.store import links_here, load_item, load_settings


@contextmanager
def calendars_told(conn: sqlite3.Connection, said: list[Said], now_utc: int, user_id: int = 1) -> Iterator[None]:
    """Around hearing it, `said`: events that are gone, and changes to them made or taken back."""
    links = links_here(conn, user_id)
    items, undone = (
        sorted({json.loads(s.key)[0] for s in said if (s.tbl, s.part, s.said) == (tbl, THERE, "0")})
        for tbl in ("items", "event_writes")
    )
    were = {n: one(conn, "SELECT * FROM items WHERE id = ?", [n]) for n in items if n in links}
    ties = {n: rows(conn, "SELECT id FROM suggestions WHERE item_id = ?", [n]) for n in were}
    went = [w for n in undone if (w := one(conn, f"SELECT * FROM event_writes w WHERE id = ? AND {SENT_HERE} AND "
                                           "(done_utc IS NOT NULL OR taken_utc IS NOT NULL)", [n]))]  # fmt: skip
    being_made = {w["item_id"] for w in went if not w["done_utc"]}
    were |= {n: one(conn, "SELECT * FROM items WHERE id = ?", [n]) for n in items if n in being_made - links.keys()}
    # an event gone takes every change to it along: those the other device hadn't heard of stay too
    others = [w for n in were for w in rows(conn, "SELECT * FROM event_writes WHERE item_id = ?", [n])
              if w["id"] not in undone]  # fmt: skip
    heard = {json.loads(s.key)[0] for s in said if s.tbl == "items"} & links.keys()
    before = {n: rows(conn, "SELECT * FROM items WHERE id = ?", [n])[0] | {"link": links[n]} for n in heard}
    last = went_back(conn, user_id)
    yield
    if went_back(conn, user_id) != last:
        in_the_backup(conn, before, user_id, format_utc(now_utc))
        return
    ctx = Ctx(conn, Writer(conn, user_id), now_utc, "job", user_id, load_settings(conn, user_id))
    gone = [n for n, was in were.items() if was and load_item(conn, n, user_id) is None]
    for n in gone:  # on a calendar here, it goes from there first: dropped till then, as when you delete it here
        ctx.db.insert("items", were[n] | {"status": "dropped", "parent_id": None})
        for tie in ties.get(n, []):
            conn.execute("UPDATE suggestions SET item_id = ? WHERE id = ?", [n, tie["id"]])
    for write in [*went, *others]:
        there = ctx.db.fetch("items", {"id": write["item_id"]}) is not None
        if there and ctx.db.fetch("event_writes", {"id": write["id"]}) is None:
            ctx.db.insert("event_writes", write)
    for write in sorted(went, key=place_of):
        as_it_is_now(ctx, write)
    for n in gone:
        to_go(ctx, n)
    for n in sorted({json.loads(s.key)[0] for s in said if s.tbl == "items"} & links_here(conn, user_id).keys()):
        as_changed(ctx, n)
    for n in sorted({json.loads(s.key)[0] for s in said if s.tbl == "event_writes"} - {*undone}):
        made_anew(conn, n, user_id)


def as_it_is_now(ctx: Ctx, write: dict[str, Any]) -> None:
    """What a change taken back leaves of its event, told to the calendar."""
    item = load_item(ctx.conn, write["item_id"], ctx.user_id)
    if item is None or item.id is None:
        return
    if item.status != "todo":
        if write["op"] not in DELETES:
            to_go(ctx, item.id)
    elif write["op"] in DELETES:
        put_back(ctx, item.id)
    elif write["op"] in ("repeat", "end_repeat"):
        repeat_as_it_was(ctx, item.id, [])
    elif write["op"] == "move" or write["calendar_id"]:
        where = aimed(ctx, item.id)
        if where is None or where["op"] == "save":
            if where is not None:  # it was to be made there; made elsewhere meanwhile, it's moved
                ctx.db.delete("event_writes", {"id": where["id"]})
            move(ctx, item, where["calendar_id"] if where is not None else write["rule"] or "")
    else:
        queue_event_write(ctx, item, "save")


def as_changed(ctx: Ctx, item_id: int) -> None:
    """An event Friday made on a calendar here, changed or deleted on another device before it heard so: that device
    had no calendar to send it to, so what differs is sent from here. An event read from a calendar comes to the others
    with where it is, and what they change of it they queue themselves."""
    item = load_item(ctx.conn, item_id, ctx.user_id)
    if item is None or not friday_made(ctx, item_id):
        return
    if item.status != "todo":
        for job in rows(ctx.conn, "SELECT id FROM event_writes WHERE item_id = ? AND device = ? AND done_utc IS NULL",
                        [item_id, ANYONES]):  # fmt: skip
            ctx.db.update("event_writes", {"id": job["id"]}, {"device": numbers.device(ctx.conn)})
        return
    if not (put_back(ctx, item_id) or waits(ctx, item_id, ("save",))) and change_body(ctx.conn, item, ctx.tz):
        queue_event_write(ctx, item, "save")


def to_go(ctx: Ctx, item_id: int) -> None:
    """An event gone here is to go from its calendar, once."""
    item = load_item(ctx.conn, item_id, ctx.user_id)
    if item is not None and not waits(ctx, item_id, DELETES):
        queue_event_write(ctx, item, "delete")


def waits(ctx: Ctx, item_id: int, ops: tuple[str, ...]) -> bool:
    waiting = f"SELECT 1 FROM event_writes WHERE item_id = ? AND done_utc IS NULL AND op IN ({marks(ops)})"
    return one(ctx.conn, waiting, [item_id, *ops]) is not None


def aimed(ctx: Ctx, item_id: int) -> dict[str, Any] | None:
    """The change still waiting that says which calendar an event is to be on."""
    found = rows(
        ctx.conn,
        "SELECT * FROM event_writes w WHERE item_id = ? AND op IN ('save', 'move') AND calendar_id IS NOT NULL "
        f"AND done_utc IS NULL AND taken_utc IS NULL AND tries < ? ORDER BY {in_order('w')}",
        [item_id, MAX_TRIES],
    )
    return found[-1] if found else None


def made_anew(conn: sqlite3.Connection, write_id: int, user_id: int) -> None:
    """An event deleted from its calendar and brought back on another device is made there as a new one: what ties it to
    the deleted one here is let go (`put_back` does so on the device that has the calendar)."""
    waiting = f"SELECT * FROM event_writes w WHERE id = ? AND {SENT_HERE} AND done_utc IS NULL AND op = 'save'"
    write = one(conn, waiting, [write_id])
    if write is None or not write["calendar_id"] or (link := links_here(conn, user_id).get(write["item_id"])) is None:
        return
    gone = f"{TAKING_IT} AND w.done_utc IS NOT NULL ORDER BY {in_order('w')}"
    if (deletes := rows(conn, gone, [write["item_id"], user_id])) and not written_since(
        conn, write["item_id"], deletes[-1], "w.done_utc IS NOT NULL"
    ):
        let_go(conn, write["item_id"], link)
