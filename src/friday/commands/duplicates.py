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

from friday.commands import copies
from friday.commands.lastread import last_read
from friday.core.db import one, rows
from friday.core.sameness import Reading, numbered, read_title, same_reading
from friday.core.time import format_utc, parse_local, parse_utc, to_utc
from friday.planner.elsewhere import ASKED
from friday.planner.hidden import CALENDAR_KINDS, marks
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
    left: bool = False  # it went with its calendar (commands/copies.py): not yours to have again only for a calendar

    @property
    def held(self) -> bool:
        """Whether a repeating event's instance counts it as yours: open, or skipped by you. Not one taken away
        with a repeat switched off, which a repeat switched on again brings back."""
        return self.open or self.skipped


def candidates(conn: sqlite3.Connection, settings: dict, user_id: int, now_utc: int) -> list[Candidate]:
    """Your items a suggestion may repeat: open ones, and those finished, deleted or skipped lately. Not one that you
    had Friday take out with the to-do app it came from (integrations.removed_with_it), while it's out: you didn't
    delete it (24 Dec, the audit: an app connected again, all it had brought was set aside as deleted)."""
    rules, left = settings["text"].rules(), copies.leavers(conn, user_id)
    since = format_utc(now_utc - REMEMBERED_DAYS * 1440)
    found = rows(
        conn,
        "SELECT id, title, when_kind, status, due_utc, start_utc FROM items WHERE user_id = ? AND parent_id IS NULL "
        f"AND (status = 'todo' OR updated_utc >= ? OR id IN ({marks(left)})) AND NOT (status = 'dropped' AND id IN "
        "(SELECT j.value FROM sources s, json_each(s.config, '$.removed') j WHERE s.user_id = ?))",
        [user_id, since, *left, user_id],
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
            r["id"] in left,
        )
        for r in found
    ]


def yours(found: list[Candidate], calendar: bool, repeat: bool) -> list[Candidate]:
    """Which of them say you have a suggestion's thing already. For an event on a calendar, not one that only left
    with its calendar: it's back (`returning`). For a time of a repeat, only events you still have."""
    return [c for c in found if (c.held or not repeat) and not (calendar and c.left)]


def same_event(conn: sqlite3.Connection, raw_id: int, found: list[Candidate]) -> Same | None:
    """The item (of `found`) that the very same calendar event made from another of your calendars: known by its id
    there, which it keeps when it's moved or invited to, whatever you've called it here."""
    ids = copies.of_event(conn, raw_id)
    mine = [c for c in found if c.id in ids and c.event]
    best = max(mine, key=lambda c: (c.open, ids[c.id]), default=None)
    return Same(best.id, False, best.title, best.open) if best is not None else None


def returning(
    conn: sqlite3.Connection, settings: dict, user_id: int, now_utc: int, raw_id: int, fields: dict[str, Any]
) -> int | None:
    """The item an event on a calendar brings back, having left with one: what this very input made, else the same
    thing at the same time. None for a link's repeat, whose times went with it (it's made again), or anything new."""
    left = copies.leavers(conn, user_id)
    if not left or fields.get("every"):
        return None
    event, prep = is_event(fields, settings), fields.get("preset") == "Exam prep"
    for i in copies.left_from(conn, raw_id, left):
        if (i["when_kind"] == "fixed", i["preset"] == "Exam prep") == (event, prep):
            return int(i["id"])
    found = [c for c in candidates(conn, settings, user_id, now_utc) if c.left]
    same = (same_event(conn, raw_id, found) if event else None) or duplicate_of(fields, settings, found)
    return same.item_id if same is not None else None


def turned_down(conn: sqlite3.Connection, settings: dict, user_id: int, now_utc: int) -> list[Candidate]:
    """Suggestions to add something that you turned down lately: the same thing read again isn't asked again, as what
    you have isn't (23 Nov: "don't ask duplicates for rejected events too (similar to how friday does this for
    accepted events)"). Remembered as long as what you finished is."""
    rules, tz = settings["text"].rules(), settings["time"].timezone
    since = format_utc(now_utc - REMEMBERED_DAYS * 1440)
    found = rows(
        conn,
        f"SELECT id, input FROM {ASKED} WHERE user_id = ? AND status = 'rejected' AND command = 'add' "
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
    if "every" in out:  # a repeat's rule counts from its times: said with them, the same or not
        out |= {key: value for key, value in fields.items() if key in TIMES}
    return out


Write = Callable[[int, dict[str, Any]], None]


def withdraw_settled(conn: sqlite3.Connection, user_id: int, write: Write) -> int:
    """A question about changing or dropping something you have since done or deleted goes (23 Dec, the audit: "Gone"
    was still asked of finished work, and Drop it deleted it). A calendar link's repeat is asked about by one of its
    times, and is open while any of it is."""
    settled = rows(
        conn,
        f"SELECT s.id FROM {ASKED} s JOIN items i ON i.id = json_extract(s.input, '$.id') "
        "LEFT JOIN raw_inputs r ON r.id = s.raw_input_id LEFT JOIN sources src ON src.id = r.source_id "
        "WHERE s.user_id = ? AND s.status = 'pending' AND s.command IN ('edit', 'drop') AND i.status != 'todo' "
        "AND NOT (coalesce(src.kind, json_extract(s.origin, '$.kind'), '') = 'ics' AND EXISTS "
        "(SELECT 1 FROM items o WHERE o.series_id = i.series_id AND o.status = 'todo'))",
        [user_id],
    )
    for s in settled:
        write(s["id"], {"status": "superseded"})
    return len(settled)


def set_aside_waiting(conn: sqlite3.Connection, settings: dict, user_id: int, now_utc: int, write: Write) -> int:
    """Check the suggestions waiting to add something again, as what you have changed: each that's now what you have
    is set aside, one that moves it says so, and of two waiting for the same thing (or the same change to one of yours)
    the later goes. How many went.
    Of one another device of yours read, what only that one knows is left to it: that it's an event back on its
    calendar, and which of two waiting goes."""
    kept = restored(conn, user_id)
    found = candidates(conn, settings, user_id, now_utc)
    waiting = rows(
        conn,
        "SELECT s.id, s.input, s.duplicate_of, s.batch, coalesce(src.kind, json_extract(s.origin, '$.kind')) AS kind, "
        "s.origin IS NOT NULL AS elsewhere, json_extract(s.origin, '$.back') IS NOT NULL AS back "
        f"FROM {ASKED} s LEFT JOIN raw_inputs r "
        "ON r.id = s.raw_input_id LEFT JOIN sources src ON src.id = r.source_id WHERE s.user_id = ? "
        "AND s.status = 'pending' AND s.command = 'add' ORDER BY s.id",
        [user_id],
    )
    rules, tz = settings["text"].rules(), settings["time"].timezone
    refused = turned_down(conn, settings, user_id, now_utc)
    twins = dict(kv_get(conn, "set_aside_twins", {}, user_id) or {})
    seen: list[tuple[int, Candidate]] = []
    gone = 0
    for s in waiting:
        if s["id"] in kept or s["back"]:
            continue
        fields = json.loads(s["input"] or "{}")
        repeat = (s["batch"] or "").startswith("repeat:")
        if repeat and not is_event(fields, settings):
            continue  # a repeating task's instances are a day apart, within a task's day: never one another's twin
        # a repeating event's against the events you still have: one switched off and on again comes back whole
        same = duplicate_of(fields, settings, yours(found, s["kind"] in CALENDAR_KINDS, repeat))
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
        if earlier is not None and not earlier.update and not s["elsewhere"]:
            write(s["id"], {"status": "superseded"})
            twins[str(s["id"])] = earlier.item_id  # a suggestion's id here: the one still waiting
            gone += 1
            continue
        seen.append((s["id"], mine))
    gone += withdraw_settled(conn, user_id, write)
    changes = (
        f"SELECT id, command, input, origin IS NOT NULL AS elsewhere FROM {ASKED} WHERE user_id = ? "
        "AND status = 'pending' AND command IN ('edit', 'drop') ORDER BY id"
    )
    asked: dict[tuple[str, int, str], int] = {}  # what's asked of which of yours: the first that asks it
    for s in rows(conn, changes, [user_id]):
        fields = json.loads(s["input"] or "{}")
        if s["id"] in kept or not fields.get("id"):
            continue
        item_id, change = int(fields["id"]), None
        if s["command"] == "edit":
            if fields.get("title") == (last_read(conn, item_id) or {}).get("title"):
                fields.pop("title", None)  # what it's asked about by, not a new name
            change = real_changes(conn, item_id, fields, settings)
        earlier = asked.setdefault((s["command"], item_id, json.dumps(change, sort_keys=True, default=str)), s["id"])
        if s["elsewhere"]:
            continue
        if s["command"] == "edit" and not change:
            write(s["id"], {"status": "superseded", "duplicate_of": item_id})  # says what you have
            gone += 1
        elif earlier != s["id"]:  # two computers read the calendar it's on
            write(s["id"], {"status": "superseded"})
            twins[str(s["id"])] = earlier
            gone += 1
    if twins != (kv_get(conn, "set_aside_twins", {}, user_id) or {}):
        conn.execute(
            "INSERT INTO kv (user_id, key, value) VALUES (?, 'set_aside_twins', ?) "
            "ON CONFLICT (user_id, key) DO UPDATE SET value = excluded.value",
            [user_id, json.dumps(twins)],
        )
    return gone
