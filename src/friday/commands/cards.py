"""What waits in this device's Inbox, told to your other devices, and what you answered there (25 Dec, change 1). The
phone's page can't read your mail, calendars and classes: the device that does says what they suggest, as cards
(`tell_cards`). You answer one anywhere, and what it makes is there at once (commands/inbox.py); the device that read it
writes the answer down once it hears of it (`answers_heard`), so it isn't asked again and what it's read from stays tied
to what you made of it. Of two answers given apart, the later stands, and what the other one made goes."""

import json
import sqlite3
from collections.abc import Sequence
from typing import Any

from friday.api.commands import ItemRef, SeriesDeleteInput
from friday.commands import copies
from friday.commands.asked import CALENDARS, Origin, write_asked
from friday.commands.duplicates import set_aside_waiting
from friday.commands.inbox import read_here, set_aside_of, source_text
from friday.commands.items import drop, tag_in_waiting
from friday.commands.registry import Ctx
from friday.commands.series import calendar_rule, series_delete
from friday.commands.sizes import kept
from friday.commands.writer import Writer
from friday.core import numbers
from friday.core.db import one, rows
from friday.core.time import format_utc
from friday.devices.changes import ANSWER, Said, Step
from friday.planner.elsewhere import ITS_CARD
from friday.planner.store import area_names, kv_get, load_settings

SAYS = ("status", "duplicate_of", "item_id", "decided_utc")  # its answer
KEPT_MIN = 30 * 1440  # what you answered is kept as a card this long, so an Undo has it


def as_ctx(conn: sqlite3.Connection, now_utc: int, user_id: int) -> Ctx:
    return Ctx(conn, Writer(conn, user_id), now_utc, "job", user_id, load_settings(conn, user_id))


def tell_cards(conn: sqlite3.Connection, now_utc: int, user_id: int = 1) -> None:
    """This device's suggestions as cards, for the others: written where they aren't so yet."""
    ctx, mine = as_ctx(conn, now_utc, user_id), numbers.device(conn)
    aside = {s.id for s in set_aside_of(ctx)}
    twins = kv_get(conn, "set_aside_twins", {}, user_id) or {}
    left = copies.leavers(conn, user_id)
    was = {r["id"]: r for r in rows(conn, "SELECT * FROM cards WHERE device = ?", [mine])}
    here = read_here(ctx, "pending", "superseded", repeats=True)
    shown = {
        s["id"]: s
        for s in here
        if s["id"] in aside or s["status"] == "pending" and s["id"] not in ctx.hidden.suggestions
    }
    since = format_utc(now_utc - KEPT_MIN)
    for s in rows(conn, "SELECT * FROM suggestions WHERE user_id = ? AND status IN ('accepted', 'rejected') "
                  "AND decided_utc >= ?", [user_id, since]):  # fmt: skip
        if s["id"] in was:  # as it was read when you answered it
            shown[s["id"]] = s | {"origin": was[s["id"]]["origin"]}
    batches = {s["batch"] for s in shown.values() if (s["batch"] or "").startswith("repeat:")}
    rules = {batch: calendar_rule(ctx, batch) for batch in batches}
    for card in was.keys() - shown.keys():
        conn.execute("DELETE FROM cards WHERE id = ?", [card])
    for s in shown.values():
        origin = s.get("origin")
        if origin is None:
            said = {"source": s["source"], "of": s["of"], "text": source_text(s, ctx.tz)}
            if s["status"] == "pending" and (s["batch"] or "").startswith("repeat:"):
                said |= {"rule": rules[s["batch"]]}
            said |= {"twin": str(s["id"]) in twins, "left": s["duplicate_of"] if s["duplicate_of"] in left else None}
            origin = json.dumps(said | {"size": kept(s["counted"]).size} | Origin(ctx, s).told())
        row = {k: s[k] for k in ITS_CARD} | {"device": mine, "origin": origin}
        if was.get(s["id"]) != row:
            conn.execute(f"INSERT OR REPLACE INTO cards ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                         list(row.values()))  # fmt: skip


def answers_told(conn: sqlite3.Connection) -> None:
    """What you just answered here to what was read here, on its card: said later, it would look like you answered it
    then, after what you answered elsewhere meanwhile."""
    said, there = (", ".join(f"{of}{c}" for c in SAYS) for of in ("s.", "cards."))
    mine = "FROM suggestions s WHERE s.id = cards.id"
    conn.execute(f"UPDATE cards SET ({', '.join(SAYS)}) = (SELECT {said} {mine}) "
                 f"WHERE EXISTS (SELECT 1 {mine} AND ({said}) IS NOT ({there}))")  # fmt: skip


def answers_heard(conn: sqlite3.Connection, step: Step, said: Sequence[Said], now_utc: int, user_id: int = 1) -> None:
    """What you answered elsewhere to what was read here, written down here."""
    heard = sorted({json.loads(s.key)[0] for s in said if s.tbl == "cards"})
    ctx = as_ctx(conn, now_utc, user_id)
    own = [s for n in heard if (s := ctx.db.fetch("suggestions", {"id": n})) is not None]
    for s in own:
        card = ctx.db.fetch("cards", {"id": s["id"]})
        if card is not None and card["input"] != s["input"] and s["status"] == "pending":
            ctx.db.update("suggestions", {"id": s["id"]}, {"input": card["input"]})  # a tag renamed, a kind removed
        write_down(ctx, step, s)
    if heard:  # and what's new to this device is weighed against what you have here, as if it was read here
        set_aside_waiting(conn, ctx.settings, user_id, now_utc, write_asked(ctx))


def write_down(ctx: Ctx, step: Step, suggestion: dict[str, Any]) -> None:
    said = [json.loads(h.said) for h in step.heads("cards", f"[{suggestion['id']}]").get(ANSWER, []) if h.said]
    if not said:
        return
    answers = [a for a in said if a["status"] in ("accepted", "rejected")]
    now = answers[-1] if answers else said[-1]
    of = {a["item_id"] for a in answers if a["status"] == "accepted"} - {now["item_id"]}
    for item_id in sorted(n for n in of if n is not None):
        not_made(ctx, suggestion, item_id)
    there = {k: now[k] for k in SAYS}
    for k in ("item_id", "duplicate_of"):
        if there[k] is not None and one(ctx.conn, "SELECT 1 FROM items WHERE id = ?", [there[k]]) is None:
            there[k] = None
    if there == {k: suggestion[k] for k in SAYS}:
        return
    ctx.db.update("suggestions", {"id": suggestion["id"]}, there)
    made = there["item_id"] if (there["status"], suggestion["command"]) == ("accepted", "add") else None
    if made is not None and Origin(ctx, suggestion).kind in CALENDARS:  # it may have left with its calendar before
        copies.read_from(ctx, [made], suggestion["raw_input_id"])


def not_made(ctx: Ctx, suggestion: dict[str, Any], item_id: int) -> None:
    """What an answer that doesn't stand had made goes; what it changed of yours is yours."""
    item = ctx.db.fetch("items", {"id": item_id})
    if suggestion["command"] != "add" or suggestion["duplicate_of"] or item is None:
        return
    if item["series_id"] is not None and json.loads(suggestion["input"]).get("every"):  # whatever became of one time
        series_delete(ctx, SeriesDeleteInput(id=item["series_id"]))
    elif item["status"] == "todo":
        drop(ctx, ItemRef(id=item_id))


def tags_heard(conn: sqlite3.Connection, before: dict[int, str], now_utc: int, user_id: int = 1) -> None:
    """A tag renamed elsewhere is renamed in what waits here too."""
    ctx = as_ctx(conn, now_utc, user_id)
    for n, name in area_names(conn, user_id).items():
        if before.get(n, name) != name:
            tag_in_waiting(ctx, before[n], name)
