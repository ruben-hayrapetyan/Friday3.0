"""Which calendar each of your events is on, said to your other devices, and which device sends a change to one (25 Dec,
change 1). A phone's page can't see your calendars: the device that has them says what they are and what's on them
(`tell`), and the others show it, plan by it and queue what you change (planner/elsewhere.py). A change is addressed to
one device, the one that has the calendar, so two computers on one Google account don't both make your event."""

import json
import sqlite3
from collections import defaultdict
from collections.abc import Collection
from typing import Any

from friday.commands.calendars import editable
from friday.commands.mail import MAIL_KINDS
from friday.commands.writer import Writer
from friday.core import numbers
from friday.core.db import one, rows
from friday.core.numbers import in_order
from friday.planner.elsewhere import CALENDARS_OF, by_id, event_key, places
from friday.planner.hidden import CALENDAR_KINDS
from friday.planner.store import kv_get, kv_set, link_here

PLANS = "plan_calendars"  # each "Friday" calendar your devices made in Google for the plan, by its id: the account it's
# in, when it was made, and whether it's over: you deleted it, or the plan is on one made before it
LISTS = {"gcal": "google_calendars", "mac": "mac_calendars"}
ANYONES = 0  # `event_writes.device` of a delete for whichever device has the event: none is known to here
# A write this device sends (`event_writes w`): its own to send, or of a Friday that's the only one
SENT_HERE = "(w.device IS NULL OR w.device = (SELECT CAST(value AS INTEGER) FROM among WHERE name = 'number'))"
# The write that makes an event on a calendar (`event_writes w`): a change to one that's there names none. Told by that
# and not by the times it was queued and tied at, which can be two devices' clocks.
MAKES_IT = "(w.op = 'save' AND w.calendar_id > '')"


def queue(db: Writer, item_id: int, op: str, now_text: str, calendar: str | None = None,
          rule: str | None = None, device: int | None = None) -> None:  # fmt: skip
    """A change to an event's calendar, for the device that has it to send: the write job, or the Mac app."""
    now_text = numbers.after_known(db.conn, db.user_id, now_text)
    row = {"item_id": item_id, "op": op, "calendar_id": calendar, "rule": rule, "queued_utc": now_text}
    whose = sender(db.conn, db.user_id, item_id, calendar) if device is None else device
    db.insert("event_writes", row | {"device": whose})


def sender(conn: sqlite3.Connection, user_id: int, item_id: int, calendar: str | None) -> int | None:
    """The device that has the event's calendar, or the one it's to be made on: this one where it has it itself."""
    if (mine := numbers.device(conn)) is None:
        return None
    if link_here(conn, user_id, item_id) is not None:
        return mine
    at = places(conn, user_id, item_id).get(item_id)
    if at is not None and at.calendar is not None:
        return at.calendar.device
    sent = f"SELECT device FROM event_writes w WHERE item_id = ? ORDER BY {in_order('w')}"
    if not calendar and (before := rows(conn, sent, [item_id])):
        return before[-1]["device"] or mine  # it's making the event, or has, and hasn't said so yet
    here = {c["id"] for key in LISTS.values() for c in kv_get(conn, key, [], user_id) or []}
    other = by_id(conn, user_id).get(calendar or "")
    return other.device if other is not None and calendar not in here else mine


def taken_over(conn: sqlite3.Connection, gone: Collection[int], user_id: int = 1) -> None:
    """Changes to your calendars that wait for a device that's `gone` from yours: this one sends those for a calendar it
    has itself, as another does that has it, and the rest are for one that nobody sees any more."""
    mine, there = numbers.device(conn), places(conn, user_id)
    here = {c["id"] for key in LISTS.values() for c in kv_get(conn, key, [], user_id) or []}
    others = by_id(conn, user_id)
    waits = "SELECT * FROM event_writes WHERE user_id = ? AND done_utc IS NULL"
    for w in [w for w in rows(conn, waits, [user_id]) if w["device"] in gone]:
        if w["calendar_id"] in here or link_here(conn, user_id, w["item_id"]) is not None:
            conn.execute("UPDATE event_writes SET device = ? WHERE id = ?", [mine, w["id"]])
        elif w["calendar_id"] not in others and ((at := there.get(w["item_id"])) is None or at.calendar is None):
            conn.execute("DELETE FROM event_writes WHERE id = ?", [w["id"]])


def own_to_send(conn: sqlite3.Connection, device: int) -> None:
    """What waited here before this Friday was one of several is its own to send still."""
    conn.execute("UPDATE event_writes SET device = ? WHERE device IS NULL", [device])


def tell(conn: sqlite3.Connection, user_id: int = 1) -> None:
    """What this device's calendars are and what's on them, for the others: written where it isn't so yet."""
    mine = numbers.device(conn)
    sources = sources_here(conn, user_id)
    known = kv_get(conn, CALENDARS_OF, {}, user_id) or {}
    listed = calendars_here(conn, user_id, sources)
    if listed != known.get(str(mine), []):
        kv_set(conn, CALENDARS_OF, known | {str(mine): listed}, user_id)
    was = {r["item_id"]: r for r in rows(conn, "SELECT * FROM event_places WHERE device = ?", [mine])}
    now = events_here(conn, user_id, sources)
    for item_id in was.keys() - now.keys():
        conn.execute("DELETE FROM event_places WHERE item_id = ? AND device = ?", [item_id, mine])
    for item_id, at in now.items():
        row = {"user_id": user_id, "item_id": item_id, "device": mine, **at}
        if was.get(item_id) != row:
            conn.execute(f"INSERT OR REPLACE INTO event_places ({', '.join(row)}) VALUES "
                         f"({', '.join('?' * len(row))})", list(row.values()))  # fmt: skip


def plan_calendars(conn: sqlite3.Connection, user_id: int = 1) -> dict[str, dict[str, Any]]:
    """The calendars the plan is or was on, whichever device put it there: none is one of yours to read."""
    here = kv_get(conn, "gcal_publish", {}, user_id) or {}
    mine = {here["calendar"]: {"account": here.get("account"), "made": here.get("at")}} if here.get("calendar") else {}
    return mine | (kv_get(conn, PLANS, {}, user_id) or {})


def sources_here(conn: sqlite3.Connection, user_id: int) -> dict[int, dict[str, Any]]:
    """The calendars this device reads, or has read."""
    return {
        r["id"]: r | {"config": json.loads(r["config"])}
        for r in rows(
            conn,
            f"SELECT id, kind, name, config, enabled FROM sources WHERE user_id = ? AND kind IN "
            f"({', '.join('?' * len(CALENDAR_KINDS))}) ORDER BY id",
            [user_id, *CALENDAR_KINDS],
        )
    }


def its_id(source: dict[str, Any]) -> str:
    """A calendar by the id it has where it's from; a link has none but its number here."""
    return str(source["config"].get("calendar") or f"{source['kind']}:{source['id']}")


def calendars_here(conn: sqlite3.Connection, user_id: int, sources: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    """Every calendar this device knows of, read or not, as `elsewhere.Listed` has them."""
    said = {(kind, c["id"]): c for kind, key in LISTS.items() for c in kv_get(conn, key, [], user_id) or []}
    read = {(s["kind"], its_id(s)): s for s in sources.values()}
    out = []
    for kind, cid in sorted(said.keys() | read.keys()):
        c, source = said.get((kind, cid), {}), read.get((kind, cid), {})
        config = source.get("config", {})
        out.append({
            "id": cid, "name": source.get("name") or c.get("source_name") or c.get("name"), "kind": kind,
            "on": bool(source.get("enabled")), "hidden": bool(config.get("hidden")),
            "writable": bool(c.get("writable")), "saves": editable(config, c), "color": c.get("color"),
            "account": c.get("account"), "accounts": sorted(c.get("accounts") or []), "type": c.get("type"),
        })  # fmt: skip
    return out


def events_here(
    conn: sqlite3.Connection, user_id: int, sources: dict[int, dict[str, Any]]
) -> dict[int, dict[str, Any]]:
    """Each event this device has on a calendar: the latest suggestion accepted for it says where, as
    `store.event_links` and `hidden.event_calendars` read it, and those set aside as the same one say where else. One
    gone from its calendar is on none, and says which event it was."""
    found = rows(
        conn,
        "SELECT s.item_id, s.duplicate_of, s.status, r.source_id, r.external_id, r.received_utc, "
        "r.status = 'ignored' AND i.status <> 'todo' AS gone, "
        "json_extract(CASE WHEN json_valid(r.content) THEN r.content END, '$.has') AS has "
        "FROM suggestions s JOIN raw_inputs r ON r.id = s.raw_input_id "
        "JOIN items i ON i.id = CASE s.status WHEN 'accepted' THEN s.item_id ELSE s.duplicate_of END "
        "WHERE s.user_id = ? AND s.status IN ('accepted', 'superseded') AND i.when_kind = 'fixed' "
        f"AND r.source_id IN ({', '.join('?' * len(sources))}) ORDER BY s.id",
        [user_id, *sources],
    )
    nowhere = {"calendar": None, "event_id": None, "has": None, "found_utc": None}
    on: dict[int, dict[str, Any]] = {}
    also: dict[int, set[str]] = {}
    for r in found:
        source = sources[r["source_id"]]
        if r["status"] == "superseded":
            also.setdefault(r["duplicate_of"], set()).add(its_id(source))
        elif r["gone"]:  # it was on one here, and is on none
            on[r["item_id"]] = nowhere | {"event_id": r["external_id"]}
        else:
            on[r["item_id"]] = {"calendar": its_id(source), "event_id": r["external_id"], "has": r["has"],
                                "found_utc": r["received_utc"]}  # fmt: skip
    made = {r["item_id"] for r in rows(conn, f"SELECT DISTINCT item_id FROM event_writes w WHERE {MAKES_IT}")}
    return {
        k: {
            **on.get(k, nowhere),
            "also": json.dumps(sorted(also.get(k, ()))),
            "ours": int(k in made and on.get(k, nowhere)["calendar"] is not None),
        }
        for k in on.keys() | also.keys()
    }


# ---- a second computer that joins, on the same calendars perhaps ----


def events_read_here(conn: sqlite3.Connection, user_id: int = 1) -> dict[int, str]:
    """Each event here that's on a calendar this device reads: the event's own id there, whichever calendar it's on."""
    here = events_here(conn, user_id, sources_here(conn, user_id))
    return {item_id: event_key(at["event_id"]) for item_id, at in here.items() if at["calendar"]}


def events_told(conn: sqlite3.Connection, user_id: int = 1) -> dict[int, str]:
    """The same as the others last heard it from this device."""
    found = "SELECT item_id, event_id FROM event_places WHERE user_id = ? AND device = ? AND calendar IS NOT NULL"
    told = rows(conn, found, [user_id, numbers.device(conn)])
    return {r["item_id"]: event_key(r["event_id"]) for r in told}


def events_elsewhere(conn: sqlite3.Connection, mine: int, user_id: int = 1) -> dict[int, str]:
    """The same of those your other devices have on theirs."""
    found = "SELECT item_id, event_id FROM event_places WHERE user_id = ? AND device <> ? AND calendar IS NOT NULL"
    return {r["item_id"]: event_key(r["event_id"]) for r in rows(conn, found, [user_id, mine])}


def news(before: dict[int, str], after: dict[int, str]) -> set[str]:
    """The events of a calendar that one of yours is found to be, or another than before."""
    return {key for n, key in after.items() if before.get(n) != key}


def made_there(conn: sqlite3.Connection, new: set[str], user_id: int = 1) -> dict[int, int]:
    """Events this device read off a calendar that another of yours has as others: it put them there, and this one read
    them before it heard so. By their numbers here, those they have there: there's one of each from now on. `new`:
    the ones to look at, just heard of from there or just read here (`news`). The device that made an event keeps it
    as it is; of two that read it, each with a number of its own, the smaller number stands, on both. One event there
    that's two here (one of them deleted, say) is those two on both: only what the other doesn't have is paired, one
    you still have before one that's gone."""
    if not new:
        return {}
    mine = numbers.device(conn) or 0
    elsewhere = events_elsewhere(conn, mine, user_id)
    here = {n: at for n, at in events_here(conn, user_id, sources_here(conn, user_id)).items() if at["calendar"]}
    ours, theirs = defaultdict[str, set[int]](set), defaultdict[str, set[int]](set)
    for n, at in here.items():
        ours[event_key(at["event_id"])].add(n)
    for n, key in elsewhere.items():
        theirs[key].add(n)
    made = "SELECT 1 FROM event_places WHERE user_id = ? AND item_id = ? AND device <> ? AND ours = 1"
    out = {}
    for key in new & ours.keys():
        apart = (live_first(conn, ours[key] - theirs[key]), live_first(conn, theirs[key] - ours[key]))
        for n, there in zip(*apart, strict=False):
            by_them, by_us = one(conn, made, [user_id, there, mine]) is not None, bool(here[n]["ours"])
            if by_them > by_us or (by_them == by_us and n > there):
                out[n] = there
    return out


def live_first(conn: sqlite3.Connection, items: Collection[int]) -> list[int]:
    """Those of these events that are here, one that's still in your week before one that's gone."""
    marks = ", ".join("?" * len(items)) or "NULL"
    return [r["id"] for r in rows(conn, f"SELECT id FROM items WHERE id IN ({marks}) ORDER BY status <> 'todo', id",
                                  [*items])]  # fmt: skip


def told_apart(conn: sqlite3.Connection, user_id: int = 1) -> None:
    """Two events of one name and time on your calendar are one here, the second a copy of it (commands/copies.py).
    Where another device has that second one as an event of its own, it's that one here too."""
    ours = events_read_here(conn, user_id)
    theirs = {key: n for n, key in events_elsewhere(conn, numbers.device(conn) or 0, user_id).items() if n not in ours}
    copies = rows(
        conn,
        "SELECT s.id, s.duplicate_of, r.external_id FROM suggestions s JOIN raw_inputs r ON r.id = s.raw_input_id "
        "WHERE s.user_id = ? AND s.status = 'superseded' AND s.duplicate_of IS NOT NULL AND r.status <> 'ignored' "
        f"AND r.source_id IN ({', '.join('?' * len(sources := sources_here(conn, user_id)))}) ORDER BY s.id DESC",
        [user_id, *sources],
    )
    for copy in copies:
        n = theirs.pop(event_key(copy["external_id"] or ""), None)
        if n is not None and n != copy["duplicate_of"] and one(conn, "SELECT 1 FROM items WHERE id = ?", [n]):
            conn.execute("UPDATE suggestions SET status = 'accepted', item_id = ?, duplicate_of = NULL WHERE id = ?",
                         [n, copy["id"]])  # fmt: skip


def read_afresh(conn: sqlite3.Connection, user_id: int = 1) -> None:
    """This device joined without what it had: what it read of your calendars and to-do apps comes in again with their
    next reading, beside what the others have. Your mail doesn't: what you did with it is done. Nothing is deleted
    where it came from."""
    left = [*MAIL_KINDS, "upload"]
    of = f"SELECT id FROM sources WHERE user_id = ? AND kind NOT IN ({', '.join('?' * len(left))})"
    for table in ("raw_inputs", "source_writes"):
        conn.execute(f"DELETE FROM {table} WHERE source_id IN ({of})", [user_id, *left])
    conn.execute("UPDATE sources SET last_sync_utc = NULL, config = json_remove(config, '$.held', '$.removed', "
                 f"'$.put_away') WHERE id IN ({of})", [user_id, *left])  # fmt: skip
