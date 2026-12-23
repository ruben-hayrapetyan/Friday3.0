"""What the inbox sets aside because you have it already (27 Oct: "please scan for duplicates before proposing things to
me. I have gotten many requests to add duplicates").

A suggestion to add something is the same as an item you have when their titles name the same thing
(`core.sameness`), they are both events or both tasks, and their dates agree: an event at the same time (within half an
hour), a task due within a day, or either without a date. Then it isn't asked: it's set aside ("superseded", with the
item), and the inbox lists what it set aside, each to add anyway. Your items count while open, and for 120 days after
you finished, deleted or skipped them: something done isn't proposed again.

The same numbered task with another date ("PS 9" due Friday, read again due Monday) is that task moved: still asked,
as a change to it (accepting moves it). Without a number ("Attendance", every week) another date is another one.

Suggestions waiting are checked again as things come in and as you accept: one you accepted makes the same thing from
another source a duplicate, and of two waiting suggestions of the same thing the later is set aside. Instances of a
repeating event are checked too (29 Oct: 197 waiting were events you had already): an event matches only within half
an hour, so never the same series' next week. A repeating task's are not."""

import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from friday.core.db import one, rows
from friday.core.sameness import Reading, numbered, read_title, same_reading
from friday.core.time import format_utc, parse_local, parse_utc, to_utc
from friday.planner.store import kv_get

TASK_WINDOW_MIN = 24 * 60  # a task due within a day of yours is yours
EVENT_WINDOW_MIN = 30  # an event within half an hour of yours is yours
REMEMBERED_DAYS = 120  # what you finished or deleted is remembered this long
RESTORED = "suggestions_restored"  # kv: suggestions you asked about anyway ("Add anyway"), never set aside again


def restored(conn: sqlite3.Connection, user_id: int) -> set[int]:
    """The suggestions you asked about anyway. Until 29 Oct they were kept under "not_duplicates" beside the pairs of
    tasks kept apart, and a single id there broke the check for copies; those ids still count."""
    old = [x for x in kv_get(conn, "not_duplicates", [], user_id) or [] if isinstance(x, int)]
    return {*old, *(kv_get(conn, RESTORED, [], user_id) or [])}


@dataclass(frozen=True)
class Same:
    item_id: int
    update: bool  # the same numbered task with another date: asked as moving it; else it's what you have
    title: str
    open: bool  # still to do (else done, deleted or skipped)


@dataclass(frozen=True)
class Candidate:
    id: int
    title: str
    event: bool
    at: int | None
    open: bool
    reading: Reading
    skipped: bool = False  # you skipped this time of it: decided, so a repeat's copy from another calendar isn't asked

    @property
    def held(self) -> bool:
        """Whether a repeating event's instance counts it as yours: open, or skipped by you. Not one taken away
        with a repeat switched off, which a repeat switched on again brings back."""
        return self.open or self.skipped


def candidates(conn: sqlite3.Connection, settings: dict, user_id: int, now_utc: int) -> list[Candidate]:
    """Your items a suggestion may repeat: open ones, and those finished, deleted or skipped lately."""
    rules = settings["text"].rules()
    since = format_utc(now_utc - REMEMBERED_DAYS * 1440)
    found = rows(
        conn,
        "SELECT id, title, when_kind, status, due_utc, start_utc FROM items WHERE user_id = ? AND parent_id IS NULL "
        "AND (status = 'todo' OR updated_utc >= ?)",
        [user_id, since],
    )
    return [
        Candidate(
            r["id"],
            r["title"],
            r["when_kind"] == "fixed",
            parse_utc(at) if (at := r["start_utc"] if r["when_kind"] == "fixed" else r["due_utc"]) else None,
            r["status"] == "todo",
            read_title(r["title"], rules),
            r["status"] == "skipped",
        )
        for r in found
    ]


def turned_down(conn: sqlite3.Connection, settings: dict, user_id: int, now_utc: int) -> list[Candidate]:
    """Suggestions to add something that you turned down lately: the same thing read again isn't asked again, as what
    you have isn't (23 Nov: "don't ask duplicates for rejected events too (similar to how friday does this for
    accepted events)"). Remembered as long as what you finished is."""
    rules, tz = settings["text"].rules(), settings["time"].timezone
    since = format_utc(now_utc - REMEMBERED_DAYS * 1440)
    found = rows(
        conn,
        "SELECT id, input FROM suggestions WHERE user_id = ? AND status = 'rejected' AND command = 'add' "
        "AND decided_utc >= ?",
        [user_id, since],
    )
    out = []
    for r in found:
        fields = json.loads(r["input"] or "{}")
        if fields.get("title"):
            event = is_event(fields, settings)
            title = str(fields["title"])
            out.append(Candidate(r["id"], title, event, moment(fields, event, tz), False, read_title(title, rules)))
    return out


def is_event(fields: dict[str, Any], settings: dict) -> bool:
    preset = settings["presets"].get(fields.get("preset"))
    return bool(fields.get("start")) or fields.get("when") == "fixed" or (preset is not None and preset.when == "fixed")


def moment(fields: dict[str, Any], event: bool, tz: str) -> int | None:
    when = fields.get("start") if event else fields.get("due")
    try:
        return to_utc(parse_local(str(when)), tz) if when else None
    except ValueError:
        return None


def duplicate_of(
    fields: dict[str, Any], settings: dict, found: list[Candidate], exclude: int | None = None
) -> Same | None:
    """The item a suggestion to add repeats, and whether it's that item moved; None when it's something new. An open
    item before one you finished, and what you have before a move."""
    title = fields.get("title")
    if not title:
        return None
    event = is_event(fields, settings)
    mine = read_title(str(title), settings["text"].rules())
    at = moment(fields, event, settings["time"].timezone)
    window = EVENT_WINDOW_MIN if event else TASK_WINDOW_MIN
    best: Same | None = None
    for c in found:
        if c.id == exclude or c.event != event or not same_reading(mine, c.reading):
            continue
        # Within the window, but a full day apart is the next day's (a routine's Lunch, every day at 2pm).
        if at is None or (c.at is not None and abs(c.at - at) <= window and abs(c.at - at) < 24 * 60):
            same = Same(c.id, False, c.title, c.open)
        elif c.at is None or (numbered(mine) and not event):
            same = Same(c.id, c.open, c.title, c.open)  # a date for it, or it moved: what you finished stays done
        else:
            continue  # the same name another time: another one
        rank = (same.open, not same.update)
        if best is None or rank > (best.open, not best.update):
            best = same
    return best


TIMES = {"due": "due_utc", "release": "release_utc", "start": "start_utc", "end": "end_utc"}


def real_changes(conn: sqlite3.Connection, item_id: int, fields: dict[str, Any], settings: dict) -> dict[str, Any]:
    """What a source's new reading changes in the item it made: its fields less those that say what the item has
    already (25 Nov, the user's Inbox: "Psych 1130 Final Portfolio", due Dec 16 at midnight, offered as a change to
    "PSYCH 1130 Final Portfolio" due Dec 15 at 11:59pm: the same title in other capitals and the same deadline a minute
    later; it looked like a duplicate). A title the same but for capitals, a time within a minute, an equal kind or
    length are no change."""
    item = one(conn, "SELECT * FROM items WHERE id = ?", [item_id])
    if item is None:
        return fields
    tz = settings["time"].timezone
    out = {}
    for key, value in fields.items():
        if key == "title" and str(value).strip().casefold() == str(item["title"] or "").strip().casefold():
            continue
        stored = item[TIMES[key]] if key in TIMES else None
        if stored and value and tz and abs(to_utc(parse_local(str(value)), tz) - parse_utc(stored)) <= 1:
            continue
        if key in item and value == item[key]:
            continue
        if value is None and not (stored if key in TIMES else item.get(key)):
            continue  # a due taken away there, that yours hasn't got (23 Dec)
        if key == "duration_min" and item["duration_units"] and value == item["duration_units"] * 15:
            continue
        out[key] = value
    return out


Write = Callable[[int, dict[str, Any]], None]


def set_aside_waiting(conn: sqlite3.Connection, settings: dict, user_id: int, now_utc: int, write: Write) -> int:
    """Check the suggestions waiting to add something again, as what you have changed: each that's now what you have
    is set aside, one that moves it says so, and of two waiting for the same thing the later goes. How many went."""
    kept = restored(conn, user_id)
    found = candidates(conn, settings, user_id, now_utc)
    waiting = rows(
        conn,
        "SELECT id, input, duplicate_of, batch FROM suggestions WHERE user_id = ? AND status = 'pending' "
        "AND command = 'add' ORDER BY id",
        [user_id],
    )
    rules, tz = settings["text"].rules(), settings["time"].timezone
    refused = turned_down(conn, settings, user_id, now_utc)
    twins = dict(kv_get(conn, "set_aside_twins", {}, user_id) or {})
    seen: list[tuple[int, Candidate]] = []
    gone = 0
    for s in waiting:
        if s["id"] in kept:
            continue
        fields = json.loads(s["input"] or "{}")
        repeat = (s["batch"] or "").startswith("repeat:")
        if repeat and not is_event(fields, settings):
            continue  # a repeating task's instances are a day apart, within a task's day: never one another's twin
        # a repeating event's against the events you still have: one switched off and on again comes back whole
        same = duplicate_of(fields, settings, [c for c in found if c.held] if repeat else found)
        if same is not None and not same.update:
            write(s["id"], {"status": "superseded", "duplicate_of": same.item_id})
            gone += 1
            continue
        if same is None and not repeat and duplicate_of(fields, settings, refused) is not None:
            write(s["id"], {"status": "rejected", "decided_utc": format_utc(now_utc)})  # you said no to it already
            gone += 1
            continue
        if same is not None and s["duplicate_of"] != same.item_id:
            write(s["id"], {"duplicate_of": same.item_id})
        if not fields.get("title"):
            continue
        event = is_event(fields, settings)
        mine = Candidate(s["id"], str(fields["title"]), event, moment(fields, event, tz), True,
                         read_title(str(fields["title"]), rules))  # fmt: skip
        earlier = duplicate_of(fields, settings, [c for _, c in seen])
        if earlier is not None and not earlier.update:
            write(s["id"], {"status": "superseded"})
            twins[str(s["id"])] = earlier.item_id  # a suggestion's id here: the one still waiting
            gone += 1
            continue
        seen.append((s["id"], mine))
    edits = "SELECT id, input FROM suggestions WHERE user_id = ? AND status = 'pending' AND command = 'edit'"
    for s in rows(conn, edits, [user_id]):
        fields = json.loads(s["input"] or "{}")
        if s["id"] not in kept and fields.get("id") and not real_changes(conn, int(fields["id"]), fields, settings):
            write(s["id"], {"status": "superseded", "duplicate_of": int(fields["id"])})  # says what you have
            gone += 1
    if twins != (kv_get(conn, "set_aside_twins", {}, user_id) or {}):
        conn.execute(
            "INSERT INTO kv (user_id, key, value) VALUES (?, 'set_aside_twins', ?) "
            "ON CONFLICT (user_id, key) DO UPDATE SET value = excluded.value",
            [user_id, json.dumps(twins)],
        )
    return gone
