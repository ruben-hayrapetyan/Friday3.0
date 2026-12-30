"""Calendars you hid, and what of theirs stays out of sight (14 Nov: a client set calendars to "Hide" in Setup's walk,
and their invitations still came into the Inbox). One notion, read by every place an event reaches you.

A calendar is hidden when its name is among `calendar_look.toolbar` (core/calendars.hidden_calendars): the
calendars with a Show button in the plan's header. Friday keeps reading it, and plans around its events when you
count it as busy (`busy.calendars`, a choice of its own), but nothing of it surfaces: not its events (shown in the plan
only while you switch it on under Show), not what it suggests (new events, changes, invitations), not an invitation
that came by mail too. One you then switched off, or whose link or account was removed, has no Show button any more
and stays hidden all the same (`hidden_and_off`). It's all read at the moment it's asked for, so hiding a calendar
takes its things away at once and showing it again brings them back; nothing is deleted.

Where an event came from: the latest suggestion you (or a trusted calendar) accepted for it names its source, a
Google calendar, one of the Mac's or a calendar link (ics), by the source's name; an event made here and saved to a
calendar is that calendar's (`event_writes`), before the calendar reads it back."""

import json
import sqlite3
from dataclasses import dataclass, field
from typing import Any

from friday.core.calendars import hidden_calendars
from friday.core.db import rows
from friday.core.numbers import in_order
from friday.core.time import format_utc
from friday.planner import elsewhere
from friday.planner.store import kv_get

CALENDAR_KINDS = ("gcal", "mac", "ics")  # the sources that are calendars: Google's, the Mac's and calendar links


@dataclass(frozen=True)
class Hidden:
    """What a hidden calendar keeps out of sight, as it stands now."""

    names: frozenset[str] = frozenset()  # the calendars you hid
    sources: frozenset[int] = frozenset()  # their sources (any calendar kind) by id
    events: dict[int, str] = field(default_factory=dict)  # events on them, by item id: the calendar's name
    suggestions: frozenset[int] = frozenset()  # suggestions of theirs, waiting or set aside, by id

    def __bool__(self) -> bool:
        return bool(self.names)

    def calendar(self, item_id: int | None) -> str | None:
        """The hidden calendar an event is on, or None when it shows."""
        return self.events.get(item_id) if item_id is not None else None


NOTHING = Hidden()


def calendar_ids(conn: sqlite3.Connection, user_id: int) -> dict[str, str]:
    """Each calendar Friday may write to, by id: its name (Google's and the Mac's, and your other devices')."""
    return {c.id: c.name for c in elsewhere.by_id(conn, user_id).values()} | {
        c["id"]: c.get("source_name", c["name"])
        for key in ("google_calendars", "mac_calendars")
        for c in kv_get(conn, key, [], user_id) or []
    }


def calendar_named(conn: sqlite3.Connection, user_id: int, calendar_id: str) -> str:
    return calendar_ids(conn, user_id).get(calendar_id, calendar_id)


MAX_TRIES = 5  # refusals, after which a change to a calendar isn't sent again by itself (commands/eventwrites.py)


def moving_to(conn: sqlite3.Connection, user_id: int) -> dict[int, str | None]:
    """Each event moved to another calendar and not there yet (event_calendar): that calendar's name, None for only in
    Friday. Shown at once, as where it is; one whose move was given up is where it was (23 Dec, the audit)."""
    names = calendar_ids(conn, user_id)
    found = rows(conn, "SELECT item_id, calendar_id FROM event_writes WHERE user_id = ? AND op = 'move' "
                       f"AND done_utc IS NULL AND tries < ? ORDER BY {in_order()}", [user_id, MAX_TRIES])  # fmt: skip
    return {r["item_id"]: names.get(r["calendar_id"]) if r["calendar_id"] else None for r in found}


def written_to(conn: sqlite3.Connection, user_id: int) -> dict[int, str | None]:
    """Each event made here on its way to a calendar (saved within the minute), by item id: the calendar's name.
    Google's calendars and the Mac's: your Gmail calendar is written through the Mac (28 Oct: until the Mac read it
    back it wore no calendar, so no color). Once made it's tied to its copy there, and that says where it is: one made
    and tied to none any more has left, whichever of your devices took it off and whenever that was heard of (25 Dec).
    One moved again before that is where the move takes it (`moving_to`)."""
    names = calendar_ids(conn, user_id)
    found = rows(
        conn,
        "SELECT item_id, calendar_id FROM event_writes WHERE user_id = ? AND calendar_id IS NOT NULL "
        f"AND op != 'move' AND done_utc IS NULL ORDER BY {in_order()}",
        [user_id],
    )
    return {r["item_id"]: names.get(r["calendar_id"]) for r in found}


def calendar_names(conn: sqlite3.Connection, user_id: int, read: bool = True) -> set[str]:
    """Every calendar Friday reads, by name: Google's, the Mac's and calendar links; or those it knows and doesn't read
    (switched off, or only saved to)."""
    marks = ", ".join("?" * len(CALENDAR_KINDS))
    found = rows(
        conn,
        f"SELECT name, max(enabled) AS read FROM sources WHERE user_id = ? AND kind IN ({marks}) GROUP BY name",
        [user_id, *CALENDAR_KINDS],
    )
    on = {r["name"]: bool(r["read"]) for r in found if r["name"]}
    for c in elsewhere.listed(conn, user_id):
        on[c.name] = on.get(c.name, False) or c.on
    return {name for name, is_read in on.items() if is_read == read}


def event_calendars(conn: sqlite3.Connection, user_id: int) -> dict[int, str]:
    """Each event's calendar by item id, every kind of calendar: the source of the latest suggestion accepted for it,
    else the calendar it's being saved to."""
    found = rows(
        conn,
        "SELECT s.item_id, src.name FROM suggestions s JOIN raw_inputs r ON r.id = s.raw_input_id "
        "JOIN sources src ON src.id = r.source_id JOIN items i ON i.id = s.item_id WHERE s.user_id = ? "
        f"AND s.status = 'accepted' AND i.when_kind = 'fixed' AND src.kind IN ({', '.join('?' * len(CALENDAR_KINDS))}) "
        "ORDER BY s.id",
        [user_id, *CALENDAR_KINDS],
    )
    there = {k: at.calendar.name for k, at in elsewhere.places(conn, user_id).items() if at.calendar is not None}
    linked = there | {r["item_id"]: r["name"] for r in found}
    moving = moving_to(conn, user_id)  # where a move takes it: there at once (out of a hidden calendar, say)
    shown = {k: v for k, v in written_to(conn, user_id).items() if v} | linked
    return {k: v for k, v in (shown | moving).items() if v}


def also_on(conn: sqlite3.Connection, user_id: int) -> dict[int, set[str]]:
    """The other calendars an event is on, by item id: those that sent the same event, set aside as what you had (two
    holiday calendars both with Thanksgiving: one event, on both)."""
    found = rows(
        conn,
        "SELECT s.duplicate_of, src.name FROM suggestions s JOIN raw_inputs r ON r.id = s.raw_input_id "
        f"JOIN sources src ON src.id = r.source_id WHERE s.user_id = ? AND s.duplicate_of IS NOT NULL "
        f"AND s.status = 'superseded' AND src.kind IN ({', '.join('?' * len(CALENDAR_KINDS))})",
        [user_id, *CALENDAR_KINDS],
    )
    out = {k: {c.name for c in at.also} for k, at in elsewhere.places(conn, user_id).items() if at.also}
    for r in found:
        out.setdefault(r["duplicate_of"], set()).add(r["name"])
    return out


def hidden_and_off(conn: sqlite3.Connection, user_id: int) -> frozenset[str]:
    """The calendars you hid that Friday no longer reads (`hidden` in their config: commands/calendars.leave_show,
    migration 053): what they'd already put on your calendar stays out of sight (22 Dec, the review: leaving Show
    brought back their past). One read again, or another of that name, is hidden only if its Show button says so."""
    found = rows(
        conn,
        f"SELECT name, enabled, json_extract(config, '$.hidden') AS hidden FROM sources WHERE user_id = ? "
        f"AND kind IN ({', '.join('?' * len(CALENDAR_KINDS))})",
        [user_id, *CALENDAR_KINDS],
    )
    others = elsewhere.listed(conn, user_id)
    hidden = {r["name"] for r in found if r["hidden"]} | {c.name for c in others if c.hidden}
    return frozenset(hidden - {r["name"] for r in found if r["enabled"]} - {c.name for c in others if c.on})


def hidden_of(conn: sqlite3.Connection, settings: dict[str, Any], user_id: int) -> Hidden:
    """What the calendars you hid keep out of sight now; NOTHING when you hid none (nothing more is read)."""
    names = hidden_calendars(settings["calendar_look"]) | hidden_and_off(conn, user_id)
    if not names:
        return NOTHING
    marks = ", ".join("?" * len(CALENDAR_KINDS))
    sources = frozenset(
        r["id"]
        for r in rows(
            conn, f"SELECT id, name FROM sources WHERE user_id = ? AND kind IN ({marks})", [user_id, *CALENDAR_KINDS]
        )  # fmt: skip
        if r["name"] in names
    )
    # hidden only when every calendar it's on is (27 Nov, a user's notes: Thanksgiving, on two holiday calendars, kept
    # by the first, and gone when that one was hidden though the other was shown)
    others, on = also_on(conn, user_id), event_calendars(conn, user_id)
    events = {k: name for k, name in on.items() if name in names and others.get(k, set()) <= names}
    # a repeat's other times are the calendar's too, but for those on one of their own (24 Dec, the audit: moved from a
    # hidden calendar to one you see, "from this one on", every time stayed hidden, as the first was still there)
    every = {k: name for k, name in with_their_repeats(conn, events).items() if k in events or k not in on}
    return Hidden(names, sources, every, hidden_suggestions(conn, user_id, sources, events))


def with_their_repeats(conn: sqlite3.Connection, events: dict[int, str]) -> dict[int, str]:
    """The events, and every other time of a repeat one of them belongs to (a repeating event imported from the
    calendar): its weeks are the calendar's too."""
    series = series_of(conn, events)
    if not series:
        return events
    found = rows(conn, f"SELECT id, series_id FROM items WHERE when_kind = 'fixed' AND series_id IN ({marks(series)})",
                 sorted(series))  # fmt: skip
    return {r["id"]: series[r["series_id"]] for r in found} | events


def series_of(conn: sqlite3.Connection, events: dict[int, str]) -> dict[int, str]:
    """The repeats these events belong to, by series id: the calendar's name."""
    if not events:
        return {}
    found = rows(conn, f"SELECT id, series_id FROM items WHERE series_id IS NOT NULL AND id IN ({marks(events)})",
                 sorted(events))  # fmt: skip
    return {r["series_id"]: events[r["id"]] for r in found}


def hidden_series(conn: sqlite3.Connection, hidden: Hidden, now_utc: int) -> frozenset[int]:
    """The repeats a hidden calendar's events belong to (an imported repeating event), by series id: those with no time
    still to come that you see."""
    series = series_of(conn, hidden.events)
    if not series:
        return frozenset()
    ahead = rows(conn, f"SELECT id, series_id FROM items WHERE when_kind = 'fixed' AND status = 'todo' AND end_utc > ? "
                       f"AND series_id IN ({marks(series)})", [format_utc(now_utc), *sorted(series)])  # fmt: skip
    return frozenset(series) - {r["series_id"] for r in ahead if r["id"] not in hidden.events}


def marks(ids: Any) -> str:
    return ", ".join("?" * len(ids))


def hidden_suggestions(
    conn: sqlite3.Connection, user_id: int, sources: frozenset[int], events: dict[int, str]
) -> frozenset[int]:
    """The suggestions waiting or set aside that belong to a hidden calendar: what it sent (new events, changes,
    invitations, the times of a repeat); a change, from anywhere, to one of its events; and one from mail (or anywhere
    else) for the same thing as one of its own, which the Inbox set aside as a twin (duplicates.set_aside_waiting): an
    invitation mailed to you and put on the calendar too is the calendar's."""
    found = rows(
        conn,
        "SELECT s.id, s.command, s.input, s.duplicate_of, r.source_id FROM suggestions s "
        "LEFT JOIN raw_inputs r ON r.id = s.raw_input_id WHERE s.user_id = ? AND s.status IN ('pending', 'superseded')",
        [user_id],
    )
    out = set()
    for s in found:
        target = json.loads(s["input"] or "{}").get("id") if s["command"] in ("edit", "drop") else None
        if s["source_id"] in sources or target in events or s["duplicate_of"] in events:
            out.add(s["id"])
    twins = kv_get(conn, "set_aside_twins", {}, user_id) or {}  # a later suggestion's id: the earlier one waiting
    for later, earlier in twins.items():
        if int(later) in out or earlier in out:
            out |= {int(later), earlier}
    return frozenset(out)
