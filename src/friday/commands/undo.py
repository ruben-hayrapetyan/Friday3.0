"""Undo (DESIGN §9.2): restore the rows a command changed, if nothing has changed them since. What a calendar has had
of the change already is told to it too (23 Dec, the audit)."""

import json
import sqlite3
from datetime import date
from typing import Any

from friday.api.commands import Changed, UndoInput
from friday.commands.calendars import read_as_undone
from friday.commands.eventwrites import queue_event_write
from friday.commands.items import back_to_its_app
from friday.commands.lastread import ITS_CALENDARS
from friday.commands.moving import move
from friday.commands.places import MAKES_IT, queue
from friday.commands.registry import Ctx, command
from friday.commands.series import end_in_calendar, ends_of, friday_made, reread_repeat, template_title
from friday.commands.taken_off import put_back
from friday.commands.underway import being_made
from friday.commands.writer import CantUndo, LaterCommands, StaleUndo
from friday.core.db import one, rows
from friday.core.items import FieldError
from friday.core.time import parse_utc, to_local
from friday.planner.hidden import CALENDAR_KINDS
from friday.planner.store import event_link, event_links, load_item


@command("undo", affects_plan=True)
def undo(ctx: Ctx, inp: UndoInput) -> Changed:
    """Undo a command. Undo is itself a command, so it can be undone."""
    logged = one(ctx.conn, "SELECT * FROM command_log WHERE user_id = ? AND id = ?", [ctx.user_id, inp.command_id])
    if logged is None:
        raise FieldError("command_id", f"There's nothing to undo (no change C{inp.command_id})")
    if logged["undone_by"] is not None:
        raise FieldError("command_id", "That was undone already")
    if not logged["undo"]:
        raise FieldError("command_id", "That change left nothing to undo")
    changes = json.loads(logged["undo"])
    # A change already sent to a calendar stays sent (its write is the calendar's history, not this command's to take
    # back): the calendar is told how it is now instead. One still waiting is simply not sent.
    sent = [c for c in changes if was_sent(ctx, c)]
    told = {c["after"]["item_id"] for c in sent}
    try:
        ctx.db.revert(
            [c for c in changes if c not in sent and not (waiting_before(c) and c["before"]["item_id"] in told)],
            LaterCommands(ctx.conn, inp.command_id, ctx.user_id),
            on_a_calendar(ctx, changes),
        )
    except CantUndo as why:
        said = in_words(ctx, why) if isinstance(why, StaleUndo) else str(why)
        raise FieldError("command_id", f"That can't be undone any more: {said}") from why
    except sqlite3.IntegrityError as why:
        raise FieldError("command_id", f"That can't be undone any more: {what_is_gone(ctx, changes)}") from why
    if any(c["table"] == "sources" for c in changes):
        # what Friday reads: its events go or come back here, and each calendar keeps its own (23 Dec: undoing a switch
        # on deleted the events made here from the calendar too)
        read_as_undone(ctx, changes)
    else:
        tell_calendars(ctx, changes, [c["after"] for c in sent], made_with_it(ctx, logged, changes))
    tell_its_app(ctx, changes)
    drop_overtaken(ctx, changes)
    # The log isn't undo data, so these two marks are kept by hand.
    ctx.conn.execute("UPDATE command_log SET undone_by = ? WHERE id = ?", [ctx.command_id, inp.command_id])
    if logged["command"] == "undo":
        target = json.loads(logged["input"])["command_id"]
        ctx.conn.execute("UPDATE command_log SET undone_by = NULL WHERE id = ?", [target])
    return Changed(message=f"Undid C{inp.command_id} ({logged['command']})")


def tell_its_app(ctx: Ctx, changes: list[dict[str, Any]]) -> None:
    """The to-do app an item came from is told, as when you open it again (or finish it) by hand (23 Dec, the audit: a
    done undone here still went out, or had gone, and the next read ticked it off here again)."""
    ticked: dict[int, tuple[bool, bool]] = {}  # each item whose being done changed: was it, was it after
    for c in changes:
        if c["table"] == "items" and c["op"] == "update" and "status" in (c.get("after") or {}):
            item, was, then = int(c["key"]["id"]), c["before"]["status"] == "done", c["after"]["status"] == "done"
            ticked[item] = (ticked.get(item, (was, then))[0], then)
    for item, (was, then) in sorted(ticked.items()):
        if was != then:
            back_to_its_app(ctx, item, "done" if was else "reopen")


def drop_overtaken(ctx: Ctx, changes: list[dict[str, Any]]) -> None:
    """Disconnecting an app undone, the ticks that waited to go there wait again; but not one you've taken back here
    since, while there was no app to tell (24 Dec)."""
    for c in changes:
        if c["table"] != "source_writes" or c["op"] != "update":
            continue
        write = ctx.db.fetch("source_writes", c["key"]) or {}
        item = ctx.db.fetch("items", {"id": write.get("item_id")}) or {}
        if write and write["done_utc"] is None and (item.get("status") == "done") != (write["op"] == "done"):
            ctx.db.update("source_writes", c["key"], {"done_utc": ctx.now_text})


# Changed how, by which command; any other "changed" it.
HOW = {"edit": "was edited", "done": "was marked done", "drop": "was dropped", "skip": "was skipped",
       "reopen": "was opened again", "pin": "was locked", "unpin": "was unlocked"}  # fmt: skip
SETTINGS = {"rules": "your rules", "presets": "your kinds", "gcal": "your calendars", "energy": "your energy"}


def in_words(ctx: Ctx, stale: StaleUndo) -> str:
    """What was changed since, and how: "Essay was edited since. Undo that first". The command line and an assistant
    undo by number, so they're told it."""
    row, by = stale.row, stale.by
    if stale.table == "kv":  # what you said of an event, a pair of to-dos, a token: kept with no name of its own
        if by is None:
            return "the same thing was changed since"
        how = f"undo C{by.id} ({by.command}) first" if by_number(ctx) else "Undo that first"
        return f"the same thing was changed since{': ' if by_number(ctx) else '. '}{how}"
    of = ctx.db.fetch("items", {"id": row["item_id"]}) if row.get("item_id") else None
    if stale.table == "series":
        what = template_title(row)
    elif stale.table == "settings":
        what = SETTINGS.get(row["key"], "your settings")
    else:
        what = row.get("title") or row.get("name") or (of or {}).get("title") or "it"
    if by is None:
        return f"{what} changed since"
    how = HOW.get(by.command, "changed") if stale.table in ("items", "pins") else "changed"
    if by.actor.startswith("sync:"):
        app = by.actor.removeprefix("sync:")
        kinds = {r["kind"] for r in rows(ctx.conn, "SELECT kind FROM sources WHERE user_id = ? AND name = ?",
                                         [ctx.user_id, app])}  # fmt: skip
        if kinds <= {*CALENDAR_KINDS}:
            return f"{what} was changed in your calendar since"
        return f"{what} {how} in {app} since"  # a to-do app (24 Dec, the audit: "in your calendar", of a Todoist one)
    if by_number(ctx):
        return f"{what} {how} since: undo C{by.id} ({by.command}) first"
    return f"{what} {how} since. Undo that first"


def by_number(ctx: Ctx) -> bool:
    """Whether they undo by number: the command line, and an assistant."""
    return ctx.actor == "cli" or ctx.actor.startswith("mcp:")


def what_is_gone(ctx: Ctx, changes: list[dict[str, Any]]) -> str:
    """Why the database couldn't have it back: what it belongs to has gone since, or something else has its name (24
    Dec, the audit: "FOREIGN KEY constraint failed", and to try again, which never helps)."""
    back = {c["key"].get("id") for c in changes if c["table"] == "items"}
    for row in [c["before"] for c in changes if c["op"] == "delete"]:
        for of in {row.get("item_id"), row.get("parent_id")} - {None} - back:
            if ctx.db.fetch("items", {"id": of}) is None:
                return "the to-do it belongs to was removed since"
    return "something it belongs to was removed, or made again, since"


def was_sent(ctx: Ctx, change: dict[str, Any]) -> bool:
    """A change that queued a calendar write the write job, or the Mac app, has since sent, or is just sending."""
    if change["table"] != "event_writes" or change["op"] != "insert":
        return False
    now = ctx.db.fetch("event_writes", change["key"])
    return now is not None and (now["done_utc"] or now["taken_utc"]) is not None


def waiting_before(change: dict[str, Any]) -> bool:
    """A calendar write not sent yet that a change took the place of. Once the change's own was sent the calendar is
    told how it is now, so this one isn't put back (its number may be the sent one's by then: a new event aimed at
    another calendar, sent there, said "changed since")."""
    return change["table"] == "event_writes" and change["op"] == "delete"


def on_a_calendar(ctx: Ctx, changes: list[dict[str, Any]]) -> set[int]:
    """The events a calendar has too, or is just being given, those tied to it by this change aside: accepting one the
    calendar suggested made only Friday's, so undoing that takes only Friday's away and asks about it again."""
    tied = {c["after"]["item_id"] for c in changes if c["table"] == "suggestions" and c.get("after")}
    return (set(event_links(ctx.conn, ctx.user_id)) | being_made(ctx.conn, ctx.user_id)) - tied


def made_with_it(ctx: Ctx, logged: dict[str, Any], changes: list[dict[str, Any]]) -> list[int]:
    """The events the undone change was made to before they were on their calendar: made there with it, so it queued no
    write of its own to undo (24 Dec, the audit: Friday said 3pm again, and Google kept 5pm for good). A change that
    came from the calendar, or that you accepted from it, is the calendar's: it's asked about again."""
    if logged["actor"].startswith("sync:") or any(c["table"] == "suggestions" for c in changes):
        return []
    wrote = {c["after"]["item_id"] for c in changes if c["table"] == "event_writes" and c["op"] == "insert"}
    changed = {c["key"]["id"] for c in changes if c["table"] == "items" and c["op"] == "update"
               and any(c["before"].get(k) != c["after"].get(k) for k in ITS_CALENDARS)}  # fmt: skip
    made = f"SELECT 1 FROM event_writes w WHERE w.item_id = ? AND {MAKES_IT} AND w.done_utc IS NOT NULL"
    return [i for i in sorted(changed - wrote) if one(ctx.conn, made, [i]) is not None]


def tell_calendars(ctx: Ctx, changes: list[dict[str, Any]], sent: list[dict[str, Any]], made_with: list[int]) -> None:
    """The calendars' copies of the events just put back here, as they are again: one Friday made there deleted, one
    deleted there made again, one moved to another calendar back on its own, one made to repeat happening once, a
    repeat ended there going on to the end it had, and any other change sent as it is now."""
    asked = {w["item_id"] for w in sent}
    gone = [c["key"]["id"] for c in ctx.db.changes if c["table"] == "items" and c["op"] == "update"
            and c["before"]["status"] == "todo" and c["after"]["status"] == "dropped"]  # fmt: skip
    for item_id in gone:
        item = load_item(ctx.conn, item_id, ctx.user_id)
        here_only = event_link(ctx.conn, ctx.user_id, item_id) is None
        if item is not None and (item_id in asked or here_only or friday_made(ctx, item_id)):
            queue_event_write(ctx, item, "delete")
    deleted = {w["item_id"] for w in sent if w["op"] in ("delete", "delete_from")}
    # Whatever is back here goes back there, whichever delete took it: one for several ("this and later"), or its own,
    # queued only once Google had made the event (24 Dec, the audit: deleted before Friday heard it was made, and
    # wanted again after that delete went, it stayed off the calendar).
    deleted |= {c["key"]["id"] for c in ctx.db.changes if c["table"] == "items" and c["op"] == "update"
                and c["before"]["status"] in ("dropped", "skipped") and c["after"]["status"] == "todo"}  # fmt: skip
    for item_id in sorted(deleted):
        put_back(ctx, item_id)
    for item_id in made_with:
        item = load_item(ctx.conn, item_id, ctx.user_id)
        if item is not None and item.status == "todo":
            queue_event_write(ctx, item, "save")
    for write in sent:
        item = load_item(ctx.conn, write["item_id"], ctx.user_id)
        if item is None or item.status != "todo" or item.when != "fixed" or write["item_id"] in deleted:
            continue
        if write["op"] in ("repeat", "end_repeat"):
            repeat_as_it_was(ctx, write["item_id"], changes)
        elif write["rule"] is not None:  # where it was before (moving.move)
            move(ctx, item, write["rule"])
        elif write["op"] == "move":  # sent by a version that didn't keep where it was
            raise FieldError("command_id", f"{item.title} is on its new calendar: move it back in its Calendar row")
        else:
            queue_event_write(ctx, item, "save")


def repeat_as_it_was(ctx: Ctx, item_id: int, changes: list[dict[str, Any]]) -> None:
    """A calendar's repeat as it was before: an event that didn't repeat ends the day it's on, one that did goes on to
    the end it had there."""
    row = ctx.db.fetch("items", {"id": item_id}) or {}
    if row["series_id"] is None:
        day = to_local(parse_utc(row["start_utc"]), ctx.tz)
        queue(ctx.db, item_id, "end_repeat", ctx.now_text, rule=f"UNTIL={day:%Y%m%d}")
        return
    key = {"id": row["series_id"]}
    was = next((c["before"] for c in changes if c["table"] == "series" and c["key"] == key and c.get("before")), None)
    if was is not None:  # the calendar's own end has been read into its rule since
        ctx.db.update("series", key, {"rrule": was["rrule"]})
    series = ctx.db.fetch("series", key) or {}
    last: date | None = ends_of(ctx, series)
    end_in_calendar(ctx, row["series_id"], last)
    reread_repeat(ctx, series["external_id"])
