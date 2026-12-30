"""`item.done`, posted to your webhooks (DESIGN §22.8) however a task was finished: read off what the command changed,
not off which command it was (23 Dec, the audit: only `done` posted it, so one ticked off with the timer's check, in the
Review, with its project or in Todoist was done with nothing told). And what you finished or opened again on another
device of yours, told to what only this one is connected to (26 Dec, change 1: a phone's page has no apps of yours)."""

import json
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager

from friday.api.commands import ItemResult
from friday.commands.as_now import went_back
from friday.commands.fields import item_out
from friday.commands.registry import Ctx, dump
from friday.commands.writer import Writer
from friday.core.db import rows
from friday.devices.changes import Said
from friday.integrations.sync import queue_write
from friday.notify import webhooks
from friday.planner.hidden import marks
from friday.planner.store import load_item, load_settings


def tell_done(ctx: Ctx) -> None:
    """Each item the command just saved marked done, as `done` answers it: {"item": …}."""
    tell_webhooks(ctx, [
        c["key"]["id"]
        for c in ctx.db.changes
        if c["table"] == "items" and c["op"] == "update" and c["before"]["status"] != "done" == c["after"]["status"]
    ])  # fmt: skip


def tell_done_elsewhere(conn: sqlite3.Connection, ticked: Iterable[int], now_utc: int, user_id: int = 1) -> None:
    """What `done_elsewhere` found finished, once it's saved."""
    tell_webhooks(Ctx(conn, Writer(conn, user_id), now_utc, "job", user_id, load_settings(conn, user_id)), ticked)


@contextmanager
def done_elsewhere(
    conn: sqlite3.Connection, said: list[Said], now_utc: int, user_id: int = 1
) -> Iterator[list[int]]:  # fmt: skip
    """Around hearing it, `said`: a to-do finished or opened again on another device is so in the app it came from too,
    where this one has that connected. Gives, once it's heard, the ones that were finished. Going back to a backup
    there says nothing to your apps, as here."""
    items = sorted({json.loads(s.key)[0] for s in said if (s.tbl, s.part) == ("items", "status")})
    status = f"SELECT id, status FROM items WHERE id IN ({marks(items)}) ORDER BY id"
    were, last = {r["id"]: r["status"] for r in rows(conn, status, items)}, went_back(conn, user_id)
    finished: list[int] = []
    yield finished
    if went_back(conn, user_id) != last:
        return
    for r in rows(conn, status, items):
        was, now = were.get(r["id"]), r["status"]
        if (was, now) in {("todo", "done"), ("done", "todo")}:
            queue_write(conn, r["id"], "done" if now == "done" else "reopen", "you", now_utc, user_id, elsewhere=True)
        if now == "done" and was not in ("done", None):
            finished.append(r["id"])


def tell_webhooks(ctx: Ctx, ticked: Iterable[int]) -> None:
    hooks = ctx.settings["webhooks"]
    if not any("item.done" in h.events for h in hooks):
        return
    for item_id in dict.fromkeys(ticked):
        item = load_item(ctx.conn, item_id, ctx.user_id)
        if item is not None and item.status == "done":
            webhooks.fire(hooks, "item.done", dump(ItemResult(item=item_out(ctx, item))))
