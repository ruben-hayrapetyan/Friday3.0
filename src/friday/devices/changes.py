"""Your devices in step (25 Dec, change 1): each keeps the whole week, works without the others, and gets what they
changed when it hears from them. One idea: every part of every row carries when it was said, and the latest stands. So
in whatever order the changes come, late, twice or by way of a third device, every device ends with the same week.

- A **part** is what belongs together: a to-do's start with its end, its length with how it's split. Two parts of one
  to-do changed on two devices both stay. A setting or a list Friday keeps (`kv`) is taken apart by its entries, so a
  rule added on each of two devices is two rules.
- Said on two devices that hadn't heard of each other's, a part has both, the latest standing, until it's said again by
  a device that has seen them (`apart`): that's what your Inbox asks about.
- A row that's gone is one whose part `there` says so. Changed later than it went, it's back whole.
- What a command wrote is found by triggers (`touched`) and compared with what was last said (`Step.say`), so no command
  has to know of any of this, nor does a restored backup or a migration.

What only one device has stays there: its calendars and what they brought, its AI, its log and what Undo goes by."""

import json
import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cached_property
from hashlib import blake2b
from typing import Any, NamedTuple

from friday.core import numbers
from friday.core.db import joined, one, rows
from friday.core.items import would_create_cycle

Row = dict[str, Any]
ANSWER = "answer"  # of a card: what you said to it
THERE, ONCE, REST = "there", "once", "rest"  # parts every table has: is it, what makes it that one, what's not named
QUIET = frozenset({"updated", "order"})  # said apart, nothing you'd be asked about


@dataclass(frozen=True)
class Table:
    key: tuple[str, ...] = ("id",)
    parts: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # columns not named here are its `rest`
    here: tuple[str, ...] = ()  # columns each device has its own of
    only: frozenset[str] | None = None  # of a table by key, what's kept in step
    never: frozenset[str] = frozenset()  # or what isn't
    by_entry: bool = False  # `value` is taken apart by its entries
    some: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # by key, the only entries kept in step

    def keeps(self, row: Mapping[str, Any]) -> bool:
        """Whether this row is kept in step."""
        return not self.by_entry or (row["key"] not in self.never and (self.only is None or row["key"] in self.only))

    def value(self, row: Mapping[str, Any]) -> Any:
        """What of a row's value is kept in step."""
        value = json.loads(row["value"])
        return {name: value.get(name) for name in self.some[row["key"]]} if row["key"] in self.some else value

    def own(self, row: Mapping[str, Any] | None) -> dict[str, Any]:
        """And what of it is this device's own."""
        if row is None or row.get("key") not in self.some:
            return {}
        return {name: v for name, v in json.loads(row["value"]).items() if name not in self.some[row["key"]]}


# Choices and notes of yours Friday keeps beside your settings. What it finds out by itself (what it learned, ratings,
# plans tried), each device finds.
CHOSEN = frozenset({
    "archived_projects", "asks_later", "beat_nights_yes", "breaks_declined", "brought_in", "calendars_of",
    "chroma_colors", "conflicts_answered", "device_keys", "devices", "event_categories", "event_holds",
    "event_holds_loose", "events_going", "events_kept", "events_skipped", "events_through", "events_you_go_to",
    "friction", "friday_only_events", "imported_todos", "late_accepted", "learned_durations_wanted",
    "learned_energy_wanted", "locks_kept", "not_duplicates", "ongoing_projects", "order_choices", "order_refused",
    "plan_calendars", "pointless_archived", "project_options", "project_order", "project_rest", "rule_readings",
    "rule_wins", "rules_held", "rules_learned_free", "series_calendars", "setup_done", "sleep_skipped", "step_waits",
    "steps_any_time", "suggestions_restored", "terms_accepted", "tips_closed", "to_review", "tour_offered",
    "week_notes", "went_back",
})  # fmt: skip
# Settings of one device: what runs it, and what it's connected to
OWN = frozenset({
    "claude", "engine", "gmail", "google", "ingest", "jobs", "llm", "mac_plan", "phone", "server", "shortcuts",
    "sources", "updates", "webhooks",
})  # fmt: skip

TABLES: dict[str, Table] = {
    "areas": Table(parts={ONCE: ("name",)}),
    "series": Table(parts={
        "until": ("active", "ends_on", "stopped_items", "ended_items"),
        "updated": ("updated_utc",),
    }),
    "items": Table(parts={
        ONCE: ("series_id", "occurrence_date", "occurrence_n"),
        "title": ("title",),
        "notes": ("notes",),
        "when": ("when_kind", "start_utc", "end_utc", "release_utc", "due_utc", "firmness", "certainty", "expires",
                 "detached"),
        "length": ("amount", "duration_units", "min_units", "ideal_units", "max_units", "target_units", "cap_units",
                   "daily_ceiling_units", "shape", "min_chunk_units", "max_chunk_units", "chunk_cost",
                   "duration_source", "your_estimate_units", "friday_estimate_units", "estimate_detail"),
        "status": ("status", "completed_utc"),
        "tags": ("area_id", "tags", "preset", "color"),
        "project": ("parent_id",),
        "updated": ("updated_utc",),
    }),
    "dependencies": Table(parts={ONCE: ("item_id", "depends_on_id")}),
    "pins": Table(),
    "progress": Table(),
    "completions": Table(),
    "timer": Table(key=("item_id",)),
    "meals": Table(),
    "naps": Table(),
    "sleep_marks": Table(),
    "day_overrides": Table(key=("date",)),
    "checkins": Table(key=("date",)),
    "reviews": Table(key=("date",)),
    "vacations": Table(),
    "vacation_ticks": Table(parts={ONCE: ("date", "item_id")}),
    "pace_periods": Table(),
    "zones": Table(),
    # Your events' calendars, which only the device that has them sees (commands/places.py): where each event is, and
    # the changes to them, with how the sending went, which that device says
    "event_places": Table(key=("item_id", "device")),
    "event_writes": Table(parts={"went": ("calendar_id", "rule", "took", "tries", "error", "taken_utc", "done_utc")}),
    # What waits in the Inbox of the device that read it, answered on any (commands/cards.py)
    "cards": Table(parts={"input": ("input",), ANSWER: ("status", "duplicate_of", "item_id", "decided_utc")}),
    # Which calendars a device reads is its own; where the events you make go is one choice
    "settings": Table(key=("key",), here=("version", "updated_utc"), never=OWN, by_entry=True,
                      some={"gcal": ("new_events_to",)}),
    "kv": Table(key=("key",), only=CHOSEN, by_entry=True),
}  # fmt: skip


class Said(NamedTuple):
    """One part of one row, as one device said it."""

    tbl: str
    key: str  # its key columns' values, as JSON
    part: str
    at_ms: int
    device: int
    said: str | None  # as JSON; None where the entry isn't there any more
    seen: dict[str, int]  # the latest it replaced, by device

    @property
    def stamp(self) -> tuple[int, int]:
        return self.at_ms, self.device

    def saw(self, other: "Said") -> bool:
        return self.seen.get(str(other.device), -1) >= other.at_ms


class Apart(NamedTuple):
    """A part said on two devices that hadn't heard of each other's: `stands` until you say."""

    tbl: str
    key: str
    part: str
    stands: Said
    others: list[Said]


def guessed(said: Said) -> bool:
    """Whether a to-do's length is one Friday gave it."""
    return said.part == "length" and json.loads(said.said or "{}").get("duration_source") in ("estimate", "preset")


def text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


# ---- a value taken apart by its entries, and put together ----


def named(value: Any) -> bool:
    names = [v.get("name") for v in value if isinstance(v, dict)]
    return len(names) == len(value) > 0 and all(isinstance(n, str) for n in names) and len(set(names)) == len(names)


def entries(value: Any) -> dict[str, str]:
    """A setting's parts: its kind, each entry, and their order. A list is taken by its entries' names, or by the
    entries themselves where they're plain and none is there twice; anything else is one part."""
    if isinstance(value, dict):
        kind, found = "dict", value
    elif isinstance(value, list) and named(value):
        kind, found = "named", {v["name"]: v for v in value}
    elif isinstance(value, list) and all(isinstance(v, str | int) for v in value) and len(set(value)) == len(value):
        kind, found = "list", {text(v): v for v in value}
    else:
        return {"kind": text("whole"), "whole": text(value)}
    return {"kind": text(kind), "order": text(list(found))} | {f"={k}": text(v) for k, v in found.items()}


def whole(parts: Mapping[str, str | None]) -> Any:
    kind = json.loads(parts.get("kind") or '"whole"')
    if kind == "whole":
        return json.loads(parts.get("whole") or "null")
    there = {name[1:]: json.loads(said) for name, said in parts.items() if name[0] == "=" and said is not None}
    order = [k for k in json.loads(parts.get("order") or "[]") if k in there]
    found = {k: there[k] for k in [*order, *sorted(there.keys() - set(order))]}
    return found if kind == "dict" else list(found.values())


# ---- the tables ----


def one_there_can_be(row: Row) -> Row:
    """A to-do whose dates and length were said apart, as one Friday could have made (core/items.validate): work with no
    end has no due date, and an amount to reach needs the days it's for."""
    if row["when_kind"] == "fixed":
        return row
    if row["amount"] == "open":
        return row | {"due_utc": None, "firmness": "none"}
    if row["amount"] == "target" and None in (row["release_utc"], row["due_utc"]):
        return row | {"amount": "fixed", "duration_units": row["target_units"], "target_units": None}
    return row


def looped(edges: Mapping[int, tuple[int, int]]) -> list[int]:
    """The edges that are part of a loop."""
    to = defaultdict(set)
    for a, b in edges.values():
        to[a].add(b)
    return [at for at, (a, b) in edges.items() if would_create_cycle(to, a, b)]


class Column(NamedTuple):
    name: str
    default: Any


class Step:
    """One device's side of it, over its database."""

    def __init__(self, conn: sqlite3.Connection, user_id: int = 1) -> None:
        self.conn, self.user_id = conn, user_id
        self.known: dict[tuple[str, str], dict[str, list[Said]]] | None = None  # `heads`, while it writes rows

    @cached_property
    def device(self) -> int:
        mine = numbers.device(self.conn)
        assert mine is not None, "this Friday has no number among devices"
        return mine

    @cached_property
    def columns(self) -> dict[str, list[Column]]:
        out = {}
        for name, table in TABLES.items():
            info = [r for r in rows(self.conn, f"PRAGMA table_info({name})")
                    if r["name"] not in ("user_id", *table.key, *table.here)]  # fmt: skip
            out[name] = [
                Column(r["name"], self.conn.execute(f"SELECT {r['dflt_value'] or 'NULL'}").fetchone()[0]) for r in info
            ]
        return out

    @cached_property
    def needs(self) -> dict[str, set[str]]:
        """The parts a row can't be written without: a to-do's, when all that was heard of it yet is that it's done."""
        out = {}
        for name, table in TABLES.items():
            must = {r["name"] for r in rows(self.conn, f"PRAGMA table_info({name})")
                    if r["notnull"] and r["dflt_value"] is None}  # fmt: skip
            out[name] = {"kind"} if table.by_entry else {
                self.part_of[name, c.name] for c in self.columns[name] if c.name in must}  # fmt: skip
        return out

    @cached_property
    def part_of(self) -> dict[tuple[str, str], str]:
        listed = {(t, c): part for t, table in TABLES.items() for part, cols in table.parts.items() for c in cols}
        return {(t, c.name): listed.get((t, c.name), REST) for t, cols in self.columns.items() for c in cols}

    @cached_property
    def points(self) -> dict[str, list[tuple[str, str, bool]]]:
        """For each table, its columns that name a row of another: which, whose, and whether it's nothing without."""
        out: dict[str, list[tuple[str, str, bool]]] = {}
        for name in TABLES:
            must = {r["name"] for r in rows(self.conn, f"PRAGMA table_info({name})") if r["notnull"]}
            out[name] = [(f["from"], f["table"], f["from"] in must)
                         for f in rows(self.conn, f"PRAGMA foreign_key_list({name})")
                         if f["table"] in TABLES]  # fmt: skip
        return out

    # ---- rows and their parts ----

    def where(self, tbl: str, key: str) -> tuple[str, list[Any]]:
        columns = TABLES[tbl].key
        return " AND ".join(["user_id = ?", *(f"{c} = ?" for c in columns)]), [self.user_id, *json.loads(key)]

    def row(self, tbl: str, key: str) -> Row | None:
        clause, params = self.where(tbl, key)
        return one(self.conn, f"SELECT * FROM {tbl} WHERE {clause}", params)

    def parts(self, tbl: str, row: Mapping[str, Any]) -> dict[str, str]:
        if TABLES[tbl].by_entry:
            return entries(TABLES[tbl].value(row))
        found: dict[str, Row] = defaultdict(dict)
        for column in self.columns[tbl]:
            found[self.part_of[tbl, column.name]][column.name] = row[column.name]
        return {part: text(values) for part, values in found.items()}

    def heads(self, tbl: str, key: str) -> dict[str, list[Said]]:
        """What's said of a row, by part, the latest last. A length you gave is after any Friday guessed: it looks at
        its guesses again at night, on a device that may not have heard of yours yet."""
        if self.known is not None and (tbl, key) in self.known:
            return self.known[tbl, key]
        found: dict[str, list[Said]] = defaultdict(list)
        for r in self.conn.execute(
            "SELECT tbl, key, part, at_ms, device, said, seen FROM in_step WHERE tbl = ? AND key = ? "
            "ORDER BY at_ms, device", [tbl, key]):  # fmt: skip
            found[r["part"]].append(Said(*r[:6], json.loads(r["seen"])))
        if tbl == "items" and len(found.get("length", ())) > 1:
            found["length"].sort(key=guessed, reverse=True)
        if self.known is not None:
            self.known[tbl, key] = found
        return found

    def stands(self, tbl: str, key: str) -> dict[str, str | None]:
        return {part: said[-1].said for part, said in self.heads(tbl, key).items()}

    def there(self, tbl: str, key: str) -> bool:
        """Whether a row is there by what's said: all of it was heard, and what it's nothing without is there too."""
        parts = self.stands(tbl, key)
        if parts.get(THERE) != "1" or not self.needs[tbl] <= parts.keys():
            return False
        return all(self.there(whose, text([at])) for _, whose, at in self.names(tbl, key, parts, needed=True))

    def names(self, tbl: str, key: str, parts: Mapping[str, str | None],
              needed: bool) -> Iterator[tuple[str, str, Any]]:  # fmt: skip
        """The rows this one names, those it's nothing without or the others: by which column, whose, and which."""
        keyed = dict(zip(TABLES[tbl].key, json.loads(key), strict=True))
        for column, whose, must in self.points[tbl]:
            if must != needed:
                continue
            said = parts.get(self.part_of.get((tbl, column), "")) if column not in keyed else None
            at = keyed.get(column, json.loads(said).get(column) if said else None)
            if at is not None or needed:
                yield column, whose, at

    def as_said(self, tbl: str, key: str) -> Row | None:
        """The row by what's said of it, on every device the same; None when it isn't there."""
        if not self.there(tbl, key):
            return None
        parts = self.stands(tbl, key)
        if TABLES[tbl].by_entry:
            own = TABLES[tbl].own(self.row(tbl, key))
            return {"key": json.loads(key)[0], "value": json.dumps(own | whole(parts) if own else whole(parts))}
        row = {c.name: c.default for c in self.columns[tbl]}
        for part, said in parts.items():
            if part != THERE and said is not None:
                row |= {c: v for c, v in json.loads(said).items() if c in row}
        for column, whose, at in list(self.names(tbl, key, parts, needed=False)):
            if not self.there(whose, text([at])):
                row[column] = None
        if tbl == "items":
            row = one_there_can_be(row)
        before = self.same_as(tbl, key, parts.get(ONCE))
        if not before:
            return row
        return row | {"name": f"{row['name']} {len(before) + 1}"} if tbl == "areas" else None

    def same_as(self, tbl: str, key: str, once: str | None) -> list[str]:
        """The rows before this one that are the same thing: a tag of the same name made on two devices, renamed there
        since, or one repeat's one time."""
        if once is None or None in json.loads(once).values():
            return []
        first = json.loads(key)
        return [k for k in sorted(self.saying(tbl, once))
                if json.loads(k) < first and self.stands(tbl, k)[ONCE] == once and self.there(tbl, k)]  # fmt: skip

    # ---- what's said here ----

    def next(self, name: str, at_least: int = 0) -> int:
        kept = one(self.conn, "SELECT last FROM numbered WHERE tbl = ?", [name])
        last = max(at_least, (kept["last"] if kept else 0) + 1)
        self.keep(name, last)
        return last

    def keep(self, name: str, last: int) -> None:
        self.conn.execute("INSERT INTO numbered (tbl, last) VALUES (?, ?) ON CONFLICT (tbl) DO UPDATE SET "
                          "last = max(last, excluded.last)", [name, last])  # fmt: skip

    def digest(self) -> int:
        """One number for all that's said here: the same on two devices when they've heard the same."""
        return self.last("digest")

    def mark(self, said: Said) -> None:
        """Into the digest, or out of it again, in whatever order."""
        of = int.from_bytes(blake2b(text(said[:5]).encode(), digest_size=8).digest()) >> 2
        self.conn.execute("INSERT INTO numbered (tbl, last) VALUES ('digest', ?) ON CONFLICT (tbl) DO UPDATE SET "
                          "last = (last | excluded.last) - (last & excluded.last)", [of])  # fmt: skip

    def last_by(self) -> int | None:
        """The device that spoke last of all."""
        found = one(self.conn, "SELECT device FROM in_step ORDER BY at_ms DESC, device DESC LIMIT 1")
        return found["device"] if found else None

    def put(self, said: Said, instead_of: Sequence[Said]) -> None:
        for old in instead_of:
            self.conn.execute("DELETE FROM in_step WHERE tbl = ? AND key = ? AND part = ? AND at_ms = ? AND device = ?",
                              [*old[:5]])  # fmt: skip
        self.conn.execute(
            "INSERT INTO in_step (tbl, key, part, at_ms, device, said, seen, arrived) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [*said[:6], json.dumps(said.seen), self.next("arrived")],
        )
        for one_ in (*instead_of, said):
            self.mark(one_)
        self.conn.execute(
            "UPDATE in_step SET apart = (SELECT count(DISTINCT coalesce(said, '')) > 1 FROM in_step s WHERE s.tbl = "
            "in_step.tbl AND s.key = in_step.key AND s.part = in_step.part) WHERE tbl = ? AND key = ? AND part = ?",
            [*said[:3]],
        )

    def say_part(self, tbl: str, key: str, part: str, said: str | None, at_ms: int, heads: list[Said]) -> None:
        seen: dict[str, int] = {}
        for head in heads:
            for device, at in [*head.seen.items(), (str(head.device), head.at_ms)]:
                seen[device] = max(at, seen.get(device, 0))
        self.put(Said(tbl, key, part, at_ms, self.device, said, seen), heads)

    def say(self, now_ms: int) -> int:
        """What was written here since the last time, said: as of now, or just after the latest anyone said, so a device
        whose clock is behind isn't taken for one that spoke earlier. How many parts."""
        with joined(self.conn):
            found = self.conn.execute("SELECT tbl, key FROM touched ORDER BY tbl, key").fetchall()
            if not found:
                return 0
            at_ms, said = self.next("at_ms", now_ms), 0
            for tbl, key in found:
                said += self.say_row(tbl, key, at_ms)
            self.conn.execute("DELETE FROM touched")
            return said

    def say_row(self, tbl: str, key: str, at_ms: int) -> int:
        row, was, heads = self.row(tbl, key), self.as_said(tbl, key), self.heads(tbl, key)
        if row is None:
            if was is not None:
                self.say_part(tbl, key, THERE, "0", at_ms, heads[THERE])
            return int(was is not None)
        before, now = self.parts(tbl, was) if was else {}, self.parts(tbl, row)
        changed = {part for part in before.keys() | now.keys() if before.get(part) != now.get(part)}
        if TABLES[tbl].by_entry:  # one that had gone, made anew: what was in it then isn't in it now
            changed |= {p for p, said in heads.items() if p != THERE and said and said[-1].said} - now.keys()
        for part in sorted(changed):
            said = now.get(part)
            if said is not None and not TABLES[tbl].by_entry and heads[part] and heads[part][-1].said:
                known = json.loads(said)  # a newer Friday's columns are kept as it said them
                said = text({c: v for c, v in json.loads(heads[part][-1].said or "{}").items()} | known)
            self.say_part(tbl, key, part, said, at_ms, heads[part])
        if changed or was is None:
            self.say_part(tbl, key, THERE, "1", at_ms, heads[THERE])
        return len(changed)

    # ---- what the others say ----

    def mine_since(self, arrived: int) -> tuple[list[Said], int]:
        """What this device said since `arrived`, for the others, and up to where that is."""
        return self.told("device = ? AND arrived > ?", [self.device, arrived]), self.last("arrived")

    def everything(self) -> list[Said]:
        """All that's said, for a device that joins."""
        return self.told("1", [])

    def told(self, which: str, params: list[Any]) -> list[Said]:
        found = self.conn.execute("SELECT tbl, key, part, at_ms, device, said, seen FROM in_step "
                                  f"WHERE {which} ORDER BY arrived", params)  # fmt: skip
        return [Said(*r[:6], json.loads(r["seen"])) for r in found]

    def last(self, name: str) -> int:
        kept = one(self.conn, "SELECT last FROM numbered WHERE tbl = ?", [name])
        return kept["last"] if kept else 0

    def hear(self, told: Iterable[Said], now_ms: int) -> int:
        """What another device said, joined to what's here. How many rows of this week changed by it."""
        with joined(self.conn):
            self.say(now_ms)  # what's written here and not yet said would be taken for what it writes
            of_a_row = defaultdict[tuple[str, str], list[Said]](list)
            for said in told:
                if said.tbl in TABLES:
                    of_a_row[said.tbl, said.key].append(said)
            heard = {at for at, parts in of_a_row.items() if self.take(at, parts)}
            changed = self.write(heard)
            self.conn.execute("DELETE FROM touched")
            if any(tbl in ("items", "dependencies") for tbl, _ in heard) and self.unloop():
                self.say(now_ms)
            return changed

    def unloop(self) -> bool:
        """Waits, or projects in projects, that go round only by joining what was said on two devices: the one said
        first goes. Whether any did."""
        gone = False
        for tbl, part, edges, cut in (
            ("dependencies", ONCE, "SELECT id, item_id, depends_on_id FROM dependencies", "DELETE FROM dependencies"),
            ("items", "project", "SELECT id, id, parent_id FROM items WHERE parent_id IS NOT NULL",
             "UPDATE items SET parent_id = NULL"),
        ):  # fmt: skip
            there = {row[0]: (row[1], row[2]) for row in self.conn.execute(edges)}
            while round_ := looped(there):
                first = min(round_, key=lambda at: (self.heads(tbl, text([at]))[part][-1].stamp, at))
                self.conn.execute(f"{cut} WHERE id = ?", [first])
                del there[first]
                gone = True
        return gone

    def take(self, at: tuple[str, str], told: Iterable[Said]) -> bool:
        """What's said of one row. Whether any of it is new here."""
        heads, new = self.heads(*at), False
        for said in told:
            there = heads[said.part]
            if any(head.stamp == said.stamp or head.saw(said) for head in there):
                continue
            self.keep("at_ms", said.at_ms)
            self.put(said, [head for head in there if said.saw(head)])
            heads[said.part] = [*(head for head in there if not said.saw(head)), said]
            new = True
        return new

    def write(self, heard: set[tuple[str, str]]) -> int:
        """The rows as they're now said, and those that come or go with them."""
        self.known = {}  # nothing's said meanwhile
        try:
            return self.write_all(heard)
        finally:
            self.known = None

    def write_all(self, heard: set[tuple[str, str]]) -> int:
        self.conn.execute("PRAGMA defer_foreign_keys = ON")
        todo, done = set(heard), dict[tuple[str, str], tuple[Row | None, Row | None]]()
        while todo:
            come_or_gone: dict[str, set[Any]] = defaultdict(set)
            more: set[tuple[str, str]] = set()
            for tbl, key in todo:
                was, now = self.row(tbl, key), self.as_said(tbl, key)
                done[tbl, key] = was, now
                if (was is None) != (now is None) and TABLES[tbl].key == ("id",):
                    come_or_gone[tbl].add(json.loads(key)[0])
                more |= {(tbl, k) for k in self.twins(tbl, key, was)}
            todo = (more | self.that_name(come_or_gone)) - done.keys()
        changes = {at: (was, now) for at, (was, now) in done.items() if self.differs(was, now)}
        for (tbl, key), (was, now) in changes.items():
            if now is None:
                self.take_out(tbl, key)
            elif was is not None and any(was[c] != now[c] for c in TABLES[tbl].parts.get(ONCE, ())):
                self.set_free(tbl, key)
        for (tbl, key), (_, now) in changes.items():
            if now is not None:
                self.write_row(tbl, key, now)
        return len(changes)

    def differs(self, was: Row | None, now: Row | None) -> bool:
        if was is None or now is None:
            nothing = was is None or ("value" in was and TABLES["settings"].own(was) == json.loads(was["value"]))
            return now is not None or not nothing
        if "value" in now:
            unsaid = dict.fromkeys(TABLES["settings"].some.get(now["key"], ()))  # as good as said to be nothing
            old, new = json.loads(was["value"]), json.loads(now["value"])
            return unsaid | old != unsaid | new if unsaid else old != new
        return any(was[c] != v for c, v in now.items())

    def set_free(self, tbl: str, key: str) -> None:
        """What a row is alone in having, let go of before others are written: two tags may have changed names, and a
        repeat moved by a day has each time take the next one's date."""
        clause, params = self.where(tbl, key)
        if tbl == "areas":
            self.conn.execute(f"UPDATE areas SET name = ? WHERE {clause}", [f"\x00{key}", *params])
        elif tbl == "items":
            self.conn.execute(f"UPDATE items SET occurrence_date = NULL WHERE {clause}", params)
        else:  # nothing names these: made again as it's now said
            self.conn.execute(f"DELETE FROM {tbl} WHERE {clause}", params)

    def write_row(self, tbl: str, key: str, now: Row) -> None:
        clause, params = self.where(tbl, key)
        if tbl == "settings":
            newest = self.conn.execute("SELECT coalesce(max(version), 0) + 1 FROM settings").fetchone()[0]
            now = now | {"version": newest, "updated_utc": self.conn.execute(
                "SELECT strftime('%Y-%m-%dT%H:%MZ', 'now')").fetchone()[0]}  # fmt: skip
        there = self.conn.execute(f"UPDATE {tbl} SET {', '.join(f'{c} = ?' for c in now)} WHERE {clause}",
                                  [*now.values(), *params]).rowcount  # fmt: skip
        if not there:
            whole_row = {"user_id": self.user_id} | dict(zip(TABLES[tbl].key, json.loads(key), strict=True)) | now
            self.conn.execute(f"INSERT INTO {tbl} ({', '.join(whole_row)}) VALUES ({', '.join('?' * len(whole_row))})",
                              list(whole_row.values()))  # fmt: skip

    def clear(self, tbl: str) -> None:
        """This device's own rows of a table gone, before it hears another's."""
        for r in rows(self.conn, f"SELECT * FROM {tbl} WHERE user_id = ?", [self.user_id]):
            if TABLES[tbl].keeps(r):
                self.take_out(tbl, text([r[c] for c in TABLES[tbl].key]))

    def take_out(self, tbl: str, key: str) -> None:
        """A row gone, but for what of it is this device's own."""
        clause, params = self.where(tbl, key)
        if own := TABLES[tbl].own(self.row(tbl, key)):
            self.conn.execute(f"UPDATE {tbl} SET value = ? WHERE {clause}", [json.dumps(own), *params])
        else:
            self.conn.execute(f"DELETE FROM {tbl} WHERE {clause}", params)

    def twins(self, tbl: str, key: str, was: Row | None) -> set[str]:
        """The rows that are the same thing as this one is, or was: whether they're there hangs on it."""
        if ONCE not in TABLES[tbl].parts:
            return set()
        onces = {self.stands(tbl, key).get(ONCE), self.parts(tbl, was)[ONCE] if was else None} - {None}
        return {k for once in onces if None not in json.loads(str(once)).values() for k in self.saying(tbl, str(once))}

    def saying(self, tbl: str, once: str) -> set[str]:
        """The rows said to be that thing. (Asked for DISTINCT ones, SQLite reads the whole table instead.)"""
        found = "SELECT key FROM in_step WHERE tbl = ? AND part = 'once' AND said = ?"
        return {key for (key,) in self.conn.execute(found, [tbl, once])}

    def that_name(self, come_or_gone: Mapping[str, set[Any]]) -> set[tuple[str, str]]:
        """The rows naming one that came or went: a pin comes with its to-do, and goes with it."""
        found = set()
        for tbl, columns in self.points.items():
            for column, whose, _ in columns:
                if not come_or_gone.get(whose):
                    continue
                if (tbl, column) in self.part_of:
                    named_there = self.conn.execute(
                        "SELECT key, json_extract(said, ?) FROM in_step WHERE tbl = ? AND part = ? "
                        "AND said IS NOT NULL", [f"$.{column}", tbl, self.part_of[tbl, column]]).fetchall()  # fmt: skip
                else:  # a timer's to-do is its key
                    named_there = [(k, json.loads(k)[0]) for (k,) in self.conn.execute(
                        "SELECT DISTINCT key FROM in_step WHERE tbl = ?", [tbl])]  # fmt: skip
                found |= {(tbl, key) for key, at in named_there if at in come_or_gone[whose]}
        return found

    # ---- said on two devices ----

    def apart(self) -> list[Apart]:
        """What was said on two devices apart, and not since: the latest stands until you say (your Inbox asks)."""
        out = []
        for tbl, key, part in self.conn.execute(
            "SELECT DISTINCT tbl, key, part FROM in_step WHERE apart = 1 ORDER BY tbl, key, part"
        ).fetchall():
            if part not in QUIET and (part == THERE or self.there(tbl, key)):
                *others, stands = self.heads(tbl, key)[part]
                out.append(Apart(tbl, key, part, stands, others))
        return out

    def twice(self, tbl: str, part: str) -> list[Apart]:
        """What was said apart of rows still there, alike or not."""
        found = self.conn.execute("SELECT key FROM in_step WHERE tbl = ? AND part = ? GROUP BY key HAVING count(*) > 1 "
                                  "ORDER BY key", [tbl, part]).fetchall()  # fmt: skip
        out = []
        for (key,) in found:
            if self.there(tbl, key):
                *others, stands = self.heads(tbl, key)[part]
                out.append(Apart(tbl, key, part, stands, others))
        return out

    def decide(self, tbl: str, key: str, part: str, said: str | None, now_ms: int) -> None:
        """You said which: it stands on every device, and nothing is asked again."""
        with joined(self.conn):
            self.say(now_ms)
            self.say_part(tbl, key, part, said, self.next("at_ms", now_ms), self.heads(tbl, key)[part])
            self.write({(tbl, key)})
            self.conn.execute("DELETE FROM touched")

    # ---- the triggers ----

    def joined(self) -> bool:
        """Whether this Friday is one of several: until then nothing it does is noted."""
        return one(self.conn, "SELECT 1 FROM sqlite_master WHERE type = 'trigger'") is not None

    def unwatch(self) -> None:
        """Nothing is noted from now on, nor asked about: what was said stays, to know by what's new since."""
        with joined(self.conn):
            for name in TRIGGERS:
                self.conn.execute(f"DROP TRIGGER IF EXISTS {name}")
            self.conn.execute("DELETE FROM touched")
            self.conn.execute("UPDATE in_step SET apart = 0 WHERE apart")

    def forget(self) -> None:
        """As before it was one of several: nothing noted, nothing said. Its rows are as they were."""
        with joined(self.conn):
            self.unwatch()
            self.conn.execute("DELETE FROM in_step")
            tables = ", ".join("?" * len(numbers.NUMBERED))
            self.conn.execute(f"DELETE FROM numbered WHERE tbl NOT IN ({tables})", [*numbers.NUMBERED])

    def watch(self) -> None:
        """Notes from now on which rows are written. A table made anew since (a migration that rebuilds one drops its
        triggers) is looked over whole."""
        with joined(self.conn):
            there = {r[0] for r in self.conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'")}
            for tbl in TABLES:
                missing = {name: made for name, made in TRIGGERS.items() if made.tbl == tbl and name not in there}
                for made in missing.values():
                    self.conn.execute(made.sql)
                if missing:
                    self.conn.execute(noted(tbl, tbl, f"FROM {tbl}"))


class Trigger(NamedTuple):
    tbl: str
    sql: str


def noted(tbl: str, side: str, source: str = "") -> str:
    """Notes a row, by its columns as `side` gives them, as written: once, and only one that's kept in step."""
    table = TABLES[tbl]
    key = f"json_array({', '.join(f'{side}.{c}' for c in table.key)})"
    which = [f"{side}.user_id = 1"]
    if table.only is not None:
        which.append(f"{side}.key IN ({', '.join(repr(k) for k in sorted(table.only))})")
    if table.never:
        which.append(f"{side}.key NOT IN ({', '.join(repr(k) for k in sorted(table.never))})")
    new = f"NOT EXISTS (SELECT 1 FROM touched t WHERE t.tbl = '{tbl}' AND t.key = {key})"
    return f"INSERT INTO touched (tbl, key) SELECT '{tbl}', {key} {source} WHERE {' AND '.join([*which, new])}"


def trigger(tbl: str, what: str, sides: tuple[str, ...]) -> Trigger:
    body = " ".join(f"{noted(tbl, side)};" for side in sides)
    return Trigger(tbl, f"CREATE TRIGGER touched_{tbl}_{what} AFTER {what.upper()} ON {tbl} BEGIN {body} END")


# Every trigger a Friday has: a backup with another isn't Friday's (commands/backups.checked)
TRIGGERS = {
    f"touched_{tbl}_{what}": trigger(tbl, what, sides) for tbl in TABLES
    for what, sides in (("insert", ("NEW",)), ("update", ("OLD", "NEW")), ("delete", ("OLD",)))
}  # fmt: skip
