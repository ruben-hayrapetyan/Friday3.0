"""What another device of yours changed of the events on this one's calendars, once it's heard (25 Dec, change 1; the
others queue their changes for this device to send: commands/places.py). A change that had gone, or was just going, when
the other device took it back without knowing: what was sent stays sent, as when you undo it here, and the calendar is
told how it is now (undo.tell_calendars)."""

import json
import sqlite3
from collections.abc import Collection, Iterator, Mapping
from contextlib import contextmanager
from typing import Any

from friday.commands.as_now import in_the_backup, went_back
from friday.commands.copies import come_back, leavers, left_with
from friday.commands.eventwrites import MAX_TRIES, change_body, queue_event_write
from friday.commands.moving import move
from friday.commands.places import ANYONES, LISTS, MAKES_IT, SENT_HERE, queue
from friday.commands.registry import Ctx
from friday.commands.taken_off import TAKING_IT, let_go, put_back, sent_delete, took_it, written_since
from friday.commands.undo import repeat_as_it_was
from friday.commands.unsent import DELETES
from friday.commands.writer import Writer
from friday.core import numbers
from friday.core.db import one, rows
from friday.core.numbers import in_order, place_of
from friday.core.time import format_utc
from friday.devices.changes import THERE, Said
from friday.planner.elsewhere import event_key, left_since, on_another, taken_off
from friday.planner.hidden import marks
from friday.planner.store import kv_get, link_here, links_here, load_item, load_settings

Row = dict[str, Any]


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
    about = {json.loads(s.key)[0] for s in said if s.tbl in ("items", "event_places")}
    writes = [json.loads(s.key)[0] for s in said if s.tbl == "event_writes"]
    about |= {w["item_id"] for w in rows(conn, f"SELECT item_id FROM event_writes WHERE id IN ({marks(writes)}) "
                                               "AND op = 'move'", writes)}  # fmt: skip
    links = links_here(conn, user_id)
    for n in sorted(about):
        if n in links:
            as_changed(ctx, n)
        elif made_after_it_left(ctx, n, None):
            ctx.db.update("items", {"id": n}, {"status": "todo"})
    for n in sorted({json.loads(s.key)[0] for s in said if s.tbl == "event_writes"} - {*undone}):
        made_anew(conn, n, user_id)


def told_too(conn: sqlite3.Connection, events: Collection[int], now_utc: int, user_id: int = 1) -> None:
    """Events of this device just found to be another's too: what that changes of them goes to their calendar."""
    ctx = Ctx(conn, Writer(conn, user_id), now_utc, "job", user_id, load_settings(conn, user_id))
    for n in sorted(events & links_here(conn, user_id).keys()):
        as_changed(ctx, n)


def as_it_is_now(ctx: Ctx, write: dict[str, Any]) -> None:
    """What a change taken back leaves of its event, told to the calendar."""
    item = load_item(ctx.conn, write["item_id"], ctx.user_id)
    if item is None or item.id is None:
        return
    if item.status != "todo":  # one found gone from its calendar has nothing to go from
        if write["op"] not in DELETES and item.id not in leavers(ctx.conn, ctx.user_id):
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
    """An event on a calendar here, changed or deleted on another device before it heard where it is: that device had
    no calendar to send it to, so what differs is sent from here. An event read from a calendar comes to the others
    with where it is, and what they change of it they queue themselves; but changed and changed back, they have nothing
    to send, and what differs then is a change of this device's, sent already (26 Dec). One that another computer reads
    too may be as that one has just read it there. Deleted here, and there too by a device that took it back, it's to
    be on its calendar still: only this one knows of its own delete. Nothing of a to-do goes to the calendar it was
    read from."""
    item, link = load_item(ctx.conn, item_id, ctx.user_id), link_here(ctx.conn, ctx.user_id, item_id)
    if item is not None and item.when != "fixed":
        return
    if item is not None and link is not None and (
        moved_off(ctx, item_id, link) or (item.status == "dropped" and on_another(ctx.conn, ctx.user_id, item_id)
                                          and item_id in leavers(ctx.conn, ctx.user_id))
    ):  # fmt: skip
        if item_id in leavers(ctx.conn, ctx.user_id):  # not cancelled: moved, as this one hears now
            left = ctx.db.fetch("items", {"id": item_id}) or {}
            come_back(ctx, [item_id, *left_with(ctx, left)], None)
        let_go(ctx.conn, item_id, link)
        return
    if item is None or (item.status == "todo" and put_back(ctx, item_id)):
        return
    made = one(ctx.conn, f"SELECT 1 FROM event_writes w WHERE item_id = ? AND {MAKES_IT} AND {SENT_HERE}", [item_id])
    if item.status == "todo":
        if link is not None and (there := said_last(ctx, item_id, link)) is not None:
            queue(ctx.db, item_id, "move", ctx.now_text, there, link.calendar_id)
        elif (
            (made or not read_too(ctx, item_id) or held_back(ctx, item_id))
            and not waits(ctx, item_id, ("save",))
            and change_body(ctx.conn, item, ctx.tz)
        ):
            queue_event_write(ctx, item, "save")
        return
    if made or link is not None:
        for job in rows(ctx.conn, "SELECT id FROM event_writes WHERE item_id = ? AND device = ? AND done_utc IS NULL",
                        [item_id, ANYONES]):  # fmt: skip
            ctx.db.update("event_writes", {"id": job["id"]}, {"device": numbers.device(ctx.conn)})
    if link is None or (at := (link.calendar_id, event_key(link.event_id))) in going(ctx, item_id):
        return
    if item.status == "dropped" and made_after_it_left(ctx, item_id, link):
        ctx.db.update("items", {"id": item_id}, {"status": "todo"})
    elif at[0] and deleted_elsewhere(ctx, item_id, link):
        to_go(ctx, item_id)


def moved_off(ctx: Ctx, item_id: int, link: Any) -> bool:
    """Whether another device of yours moved the event off the calendar it's read from here, since it was."""
    found = one(ctx.conn, "SELECT received_utc FROM raw_inputs WHERE source_id = ? AND external_id = ?",
                [link.source_id, link.event_id])  # fmt: skip
    off = taken_off(ctx.conn, ctx.user_id, item_id).get(item_id, {})
    when = found["received_utc"] if found else None
    return left_since(off, link.calendar_id, numbers.device(ctx.conn), link.event_id, when)


def held_back(ctx: Ctx, item_id: int) -> bool:
    """Whether the last change this device was to send of an event never went, as it was deleted just then: it says
    nothing of what it sent (`eventwrites.send`)."""
    sent = (
        f"SELECT rule FROM event_writes w WHERE item_id = ? AND op = 'save' AND done_utc IS NOT NULL AND {SENT_HERE} "
    )
    last = rows(ctx.conn, f"{sent} ORDER BY {in_order('w')}", [item_id])
    return bool(last) and last[-1]["rule"] is None


def read_too(ctx: Ctx, item_id: int) -> bool:
    """Whether another of your devices has the event on a calendar itself."""
    there = "SELECT 1 FROM event_places WHERE item_id = ? AND device <> ? AND calendar IS NOT NULL"
    return one(ctx.conn, there, [item_id, numbers.device(ctx.conn)]) is not None


def going(ctx: Ctx, item_id: int) -> set[tuple[str | None, str]]:
    """Where an event is on your other devices' calendars, as they have it, of those that are about to delete it."""
    return {
        (p["calendar"], event_key(p["event_id"]))
        for p in rows(
            ctx.conn,
            "SELECT calendar, event_id FROM event_places p WHERE item_id = ? AND device <> ? AND calendar IS NOT NULL "
            f"AND EXISTS (SELECT 1 FROM event_writes w WHERE w.item_id = p.item_id AND w.device = p.device "
            f"AND w.op IN ({marks(DELETES)}) AND w.done_utc IS NULL)",
            [item_id, numbers.device(ctx.conn), *DELETES],
        )
    }


def deleted_elsewhere(ctx: Ctx, item_id: int, link: Any) -> bool:
    """Whether an event you deleted is on a calendar here all the same: the delete was of what it was before, on
    another device or on this one (moved or made again since), or the one here wasn't known to it. An event that went
    without a delete stays there, as with a project put away."""
    deletes = rows(ctx.conn, f"SELECT * FROM event_writes w WHERE item_id = ? AND op IN ({marks(DELETES)}) "
                             f"ORDER BY {in_order('w')}", [item_id, *DELETES])  # fmt: skip
    return bool(deletes) and not any(d["done_utc"] and took_it(d, link) for d in deletes)


def made_after_it_left(ctx: Ctx, item_id: int, link: Any | None) -> bool:
    """Whether an event is gone here only because another device of yours found it gone from its calendar, before it
    heard that you had moved it off there, or changed it here and it was made there again: it's in your week."""
    mine, raw = numbers.device(ctx.conn), "SELECT status FROM raw_inputs WHERE source_id = ? AND external_id = ?"
    if link is None:
        item = ctx.db.fetch("items", {"id": item_id})
        if item is None or item["status"] != "dropped" or item["when_kind"] != "fixed":
            return False
    elif (one(ctx.conn, raw, [link.source_id, link.event_id]) or {"status": "ignored"})["status"] == "ignored":
        return False  # the one made again has gone too
    off = "SELECT * FROM event_places WHERE item_id = ? AND device <> ? AND calendar IS NULL AND event_id IS NOT NULL"
    lost = {p["device"] for p in rows(ctx.conn, off, [item_id, mine])
            if link is None or event_key(p["event_id"]) != event_key(link.event_id)}  # fmt: skip
    writes = rows(ctx.conn, f"SELECT w.* FROM event_writes w WHERE item_id = ? AND (op = 'move' OR {MAKES_IT} OR op IN "
                            f"({marks(DELETES)})) ORDER BY {in_order('w')}", [item_id, *DELETES])  # fmt: skip
    if not lost - {w["device"] for w in writes if w["op"] in DELETES} or not writes:
        return False
    return writes[-1]["op"] not in DELETES and writes[-1]["device"] == mine and writes[-1]["done_utc"] is not None


def said_last(ctx: Ctx, item_id: int, link: Any) -> str | None:
    """An event this device and another each put on a calendar, neither having heard of the other's: it's on the one
    you said last, by its id, where that's theirs and Friday can move it there from here. Kept in Friday alone there
    (""), as it was made anew here: this one's goes (26 Dec)."""
    puts = rows(
        ctx.conn,
        f"SELECT w.op, w.calendar_id, w.device, w.done_utc, p.calendar FROM event_writes w LEFT JOIN event_places p "
        f"ON p.item_id = w.item_id AND p.device = w.device WHERE w.item_id = ? AND (w.op = 'move' OR {MAKES_IT}) "
        f"ORDER BY {in_order('w')}",
        [item_id],
    )
    mine = numbers.device(ctx.conn)
    if not any(w["device"] == mine and w["op"] == "save" and w["done_utc"] for w in puts):
        return None
    last = puts[-1]
    if last["device"] != mine and last["op"] == "move" and last["calendar_id"] == "" and last["done_utc"]:
        return ""
    if last["device"] == mine or last["op"] != "save" or not last["done_utc"] or not last["calendar"]:
        return None
    here = {c["id"] for key in LISTS.values() for c in kv_get(ctx.conn, key, [], ctx.user_id) or []}
    return None if last["calendar"] == link.calendar_id or last["calendar"] not in here else last["calendar"]


def on_its_way(conn: sqlite3.Connection, events: Collection[int], tz: str, user_id: int = 1) -> dict[int, Row]:
    """What you changed of these events here that their calendar hasn't got yet, or that you deleted them from it: it
    stands when one of them turns out to be another device's event too, as it goes to the calendar they share."""
    links, left = links_here(conn, user_id), leavers(conn, user_id)
    out: dict[int, Row] = {}
    for n in events:
        item, link = load_item(conn, n, user_id), links.get(n)
        if item is None or link is None:
            continue
        waiting = {
            w["op"] for w in rows(conn, "SELECT op FROM event_writes WHERE item_id = ? AND done_utc IS NULL", [n])
        }
        if item.status == "dropped" and n not in left and (
            waiting & {*DELETES} or sent_delete(conn, n, user_id, link) == "gone"
        ):  # fmt: skip
            out[n] = {"status": "dropped", "completed_utc": None}
        elif item.status == "todo" and "save" in waiting:
            body = change_body(conn, item, tz)
            out[n] = {c: getattr(item, c) for c, part in COLUMNS.items() if part in body}
    return out


def found_again(conn: sqlite3.Connection, pairs: Mapping[int, int], tz: str, user_id: int = 1) -> dict[int, Row]:
    """`on_its_way` of events here that turn out to be others', by whose number is which; and one that had left with
    its calendar, and is on it again as the other made it there, is back."""
    stands, left = on_its_way(conn, pairs.keys(), tz, user_id), leavers(conn, user_id)
    return stands | {n: stands.get(n, {}) | {"status": "todo"} for n, theirs in pairs.items() if theirs in left}


COLUMNS = {"title": "summary", "location": "location", "alert_min": "reminders", "start_utc": "start", "end_utc": "end"}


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
    if write is None or not write["calendar_id"] or (link := link_here(conn, user_id, write["item_id"])) is None:
        return
    gone = f"{TAKING_IT} AND w.done_utc IS NOT NULL ORDER BY {in_order('w')}"
    if not (deletes := rows(conn, gone, [write["item_id"], user_id])) or not took_it(deletes[-1], link):
        return
    if not written_since(conn, write["item_id"], deletes[-1], "w.done_utc IS NOT NULL"):
        let_go(conn, write["item_id"], link)
