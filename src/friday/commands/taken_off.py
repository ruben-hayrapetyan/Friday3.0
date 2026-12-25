"""Events deleted from a calendar, and those back here since: undone, opened again, or a repeat started again. One
whose delete hasn't gone out simply stays there; one whose delete has is made there again; one whose delete is just
being sent (underway) is made again once that went through."""

import sqlite3
from typing import Any

from friday.commands.places import ANYONES, queue
from friday.commands.registry import Ctx
from friday.commands.writer import Writer
from friday.core.db import one, rows
from friday.core.numbers import in_order
from friday.planner.store import event_links, load_item


def let_go(conn: sqlite3.Connection, item_id: int, link: Any) -> None:
    """The event's copy on its calendar is gone (deleted there, or never made): the item lets go of it, so a save
    makes it again as a new event, and a later reading of the calendar doesn't take the copy's absence for the event
    being cancelled."""
    raw = "SELECT id FROM raw_inputs WHERE source_id = ? AND external_id = ?"
    conn.execute(
        f"UPDATE suggestions SET status = 'superseded' WHERE item_id = ? AND status = 'accepted' "
        f"AND raw_input_id IN ({raw})",
        [item_id, link.source_id, link.event_id],
    )
    conn.execute(f"UPDATE raw_inputs SET status = 'ignored' WHERE id IN ({raw})", [link.source_id, link.event_id])


def times_of(
    conn: sqlite3.Connection, job: dict[str, Any], links: dict[int, Any] | None = None
) -> list[dict[str, Any]]:
    """The events a delete takes off their calendar, its own first: with "this and later", every later time of a
    calendar's own repeat too (a repeat of Friday's is an event a time there, each with a delete of its own)."""
    later = (
        "later.series_id = s.id AND later.occurrence_date >= i.occurrence_date" if job["op"] == "delete_from" else "0"
    )
    found = rows(
        conn,
        "SELECT later.id, later.status FROM items i "
        "LEFT JOIN series s ON s.id = i.series_id AND s.external_id IS NOT NULL "
        f"JOIN items later ON later.id = i.id OR ({later}) WHERE i.id = ? ORDER BY later.occurrence_date, later.id",
        [job["item_id"]],
    )
    links = event_links(conn, job["user_id"]) if links is None else links
    return [t | {"link": links[t["id"]]} for t in found if t["id"] in links and links[t["id"]].calendar_id]


def back_here(
    conn: sqlite3.Connection, job: dict[str, Any], links: dict[int, Any] | None = None
) -> list[dict[str, Any]]:
    """The events a delete would take that are to be there after all."""
    return [t for t in times_of(conn, job, links) if t["status"] == "todo"]


def went_through(conn: sqlite3.Connection, job: dict[str, Any], now_text: str) -> None:
    """A delete reached the calendar: each of its events that's back here since is made there again."""
    for time in back_here(conn, job):
        made_again(conn, time, job["user_id"], now_text)


def made_again(conn: sqlite3.Connection, time: dict[str, Any], user_id: int, now_text: str) -> None:
    """An event gone from its calendar, made there again as a new one by the save waiting for it, or one of its own."""
    let_go(conn, time["id"], time["link"])
    where = time["link"].calendar_id
    waiting = conn.execute(
        "UPDATE event_writes SET calendar_id = coalesce(calendar_id, ?) "
        "WHERE item_id = ? AND op = 'save' AND done_utc IS NULL",
        [where, time["id"]],
    )
    if not waiting.rowcount:
        queue(Writer(conn, user_id), time["id"], "save", now_text, where)


def without(db: Writer, job: dict[str, Any], now_text: str) -> None:
    """A delete replaced by what's left of it, now that some of its events are back: with "this and later", each time
    before the last one back by itself, and this-and-later again from the next one still gone (24 Dec, the audit: a
    time opened again before it went was deleted with the rest). One just being sent is left to go through."""
    times = times_of(db.conn, job)
    back = [n for n, t in enumerate(times) if t["status"] == "todo"]
    if not back:
        return
    gone = [(n, t["id"]) for n, t in enumerate(times) if t["status"] == "dropped"]
    left = [(item_id, "delete") for n, item_id in gone if n < back[-1]]
    left += [(item_id, "delete_from") for n, item_id in gone if n > back[-1]][:1]
    if not job["taken_utc"]:
        db.delete("event_writes", {"id": job["id"]})
    for item_id, op in left:
        if not waiting_deletes(db.conn, item_id):
            queue(db, item_id, op, now_text)


def waiting_deletes(conn: sqlite3.Connection, item_id: int) -> list[dict[str, Any]]:
    """An event's own deletes that haven't begun to go out."""
    return rows(
        conn,
        "SELECT * FROM event_writes WHERE item_id = ? AND op IN ('delete', 'delete_from') AND done_utc IS NULL "
        "AND taken_utc IS NULL",
        [item_id],
    )


# The deletes that take an event: its own or, in a calendar's own repeat, "this and later" of an earlier time.
TAKING_IT = """SELECT w.* FROM event_writes w JOIN items its ON its.id = w.item_id JOIN items i ON i.id = ?
    LEFT JOIN series s ON s.id = i.series_id AND s.external_id IS NOT NULL
    WHERE w.user_id = ? AND w.op IN ('delete', 'delete_from') AND (its.id = i.id
    OR (w.op = 'delete_from' AND its.series_id = s.id AND its.occurrence_date <= i.occurrence_date))"""


def sent_delete(conn: sqlite3.Connection, item_id: int, user_id: int) -> str | None:
    """Whether a delete that went took the event off its calendar ("gone"), or one just being sent does ("going"),
    with nothing written for the event since: its own, or an earlier time's of its repeat with "this and later" (10
    Nov: that undo was refused once it had reached the calendar)."""
    sent = f"{TAKING_IT} AND (w.done_utc IS NOT NULL OR w.taken_utc IS NOT NULL) ORDER BY {in_order('w')}"
    delete = next(iter(rows(conn, sent, [item_id, user_id])[::-1]), None)
    if delete is None or written_since(conn, item_id, delete):
        return None
    return "gone" if delete["done_utc"] else "going"


def written_since(conn: sqlite3.Connection, item_id: int, delete: dict[str, Any], which: str = "1") -> bool:
    """Whether a change was written for an event after that delete, of those `which` says."""
    since = (
        f"SELECT 1 FROM event_writes w, event_writes gone WHERE w.item_id = ? AND w.op != 'repeat' AND gone.id = ? "
        f"AND ({in_order('w')}) > ({in_order('gone')}) AND {which}"
    )
    return one(conn, since, [item_id, delete["id"]]) is not None


def put_back(ctx: Ctx, item_id: int) -> bool:
    """An event whose delete reached its calendar, back on that calendar (C68's open list, 9 Nov: undone or opened
    again, it stayed only in Friday). Made there as a new event, as Friday has it: Google may take a change to an
    event it deleted without bringing it back, so the deleted one isn't patched. Its guests and anything Friday
    doesn't read (a video link, attachments) aren't on the new one; times of a repeat deleted with "this and later"
    come back each as an event of its own, not one repeat. Says whether it queued it."""
    item = load_item(ctx.conn, item_id, ctx.user_id)
    link = event_links(ctx.conn, ctx.user_id).get(item_id)
    for job in rows(ctx.conn, "SELECT id FROM event_writes WHERE item_id = ? AND device = ? AND done_utc IS NULL",
                    [item_id, ANYONES]):  # fmt: skip
        ctx.db.delete("event_writes", {"id": job["id"]})
    if item is None or item.status != "todo" or link is None or not link.calendar_id:
        return False
    # deleted while Google couldn't be reached, say: a delete still waiting isn't wanted any more, not of this one
    for job in rows(ctx.conn, f"{TAKING_IT} AND w.done_utc IS NULL", [item_id, ctx.user_id]):
        without(ctx.db, job, ctx.now_text)
    delete = sent_delete(ctx.conn, item_id, ctx.user_id)
    if delete is None:
        return False
    if delete == "gone":
        let_go(ctx.conn, item_id, link)
    queue(ctx.db, item_id, "save", ctx.now_text, link.calendar_id)
    return True
