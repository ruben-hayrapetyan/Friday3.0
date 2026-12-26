"""What stays as it is now when you go back to a backup (commands/restoring.py): read from the live database before its
rows go, and put back once the backup's are in. `main` is the live database, `old` the backup's copy beside it."""

import json
import secrets
import sqlite3
from typing import Any

from friday.commands.backups import RESTORED, YOU
from friday.commands.eventwrites import as_known, event_body, event_digest, own
from friday.commands.lastread import ITS_CALENDARS, now_has
from friday.core import numbers
from friday.core.db import one, rows
from friday.integrations import sync
from friday.planner.store import kv_get, kv_set, link_here, links_here, load_item, load_settings

Row = dict[str, Any]

# Settings as they are now: who may open Friday, and where it sends things. Going back switches none of them on again
# (None as the AI stays None).
SETTINGS = ("llm", "phone", "webhooks", "server", "updates")
KV = frozenset({
    "agent_tokens", "phones", "phone_codes", "iphone_link", "shortcuts_taken", "terms_accepted",  # yours to give
    "google_calendars", "mac_calendars", "mac_events", "mac_window", "gcal_publish",  # what your calendars have
    "calendars_of", "plan_calendars", "brought_in",  # and your other devices' (commands/places.py, brought.py)
    "ai_command", "local_models", "llm_usage", "mac_plan_problem", "publish_failing",  # this computer
    "client_reports", "problems", "server_problems", "demo", "sample_day",
})  # fmt: skip
FORGOTTEN = ("provisional", "config_stamp")  # a quick placement, and that friday.toml was read: it's read again

# Numbers held outside Friday (another window, the phone, the Mac app, a calendar): the last one given stands, as a
# row nobody's reads see (user 0), so the next to-do isn't given the number of one that went, and ticked off by a tap
# meant for that.
NUMBERED: dict[str, str] = {
    "items": "title, when_kind, amount, shape, status, created_utc, updated_utc) VALUES (:id, 0, '', 'anytime', "
    "'open', 'one_sitting', 'dropped', :now, :now)",
    "series": "template, rrule, dtstart_local, active, created_utc, updated_utc) VALUES (:id, 0, '{}', '', '', 0, "
    ":now, :now)",
    "suggestions": "command, input, status, created_utc) VALUES (:id, 0, 'add', '{}', 'superseded', :now)",
    "plans": "created_utc, generation, reason, status, stage_values, solve_seconds, report) VALUES (:id, 0, :now, 0, "
    "'went back', 'replaced', '{}', 0, '{}')",
    "command_log": "at_utc, actor, command, input, result) VALUES (:id, 0, :now, 'you', 'backup_restore', '{}', '{}')",
}


def held(conn: sqlite3.Connection, sql: str, *params: Any) -> int:
    return int(conn.execute(sql, params).fetchone()[0] or 0)


class Now:
    def __init__(self, conn: sqlite3.Connection, user_id: int):
        self.conn, self.user_id = conn, user_id
        marks = ", ".join("?" * len(SETTINGS))
        self.settings = rows(conn, f"SELECT * FROM main.settings WHERE key IN ({marks})", SETTINGS)
        self.kv = [r for r in rows(conn, "SELECT * FROM main.kv") if stays(r["key"])]
        self.version = held(conn, "SELECT max(version) FROM main.settings")
        self.generation = kv_get(conn, "generation", 0, user_id)
        self.last = {table: held(conn, f"SELECT max(id) FROM main.{table}") for table in NUMBERED}
        self.write = held(conn, "SELECT max(seq) FROM main.sqlite_sequence WHERE name = 'event_writes'")
        self.sources = {r["id"]: r for r in rows(conn, "SELECT * FROM main.sources")}
        # Changes on their way to a calendar or a to-do app when the backup was made, as they've gone since. The same
        # change by more than its number: the file may be another Friday's.
        self.writes = rows(
            conn,
            "SELECT w.* FROM main.event_writes w JOIN old.event_writes o USING (id, item_id, op, queued_utc) "
            "JOIN main.items i ON i.id = w.item_id JOIN old.items was ON was.id = o.item_id "
            "AND was.created_utc = i.created_utc WHERE o.done_utc IS NULL",
        )
        self.places = rows(conn, "SELECT * FROM main.event_places")
        self.sent = rows(
            conn,
            "SELECT w.* FROM main.source_writes w JOIN old.source_writes o USING (id, source_id, external_id, op, "
            "created_utc) WHERE o.done_utc IS NULL",
        )
        self.ties = {w["item_id"]: self.tie(w["item_id"]) for w in self.writes if w["done_utc"]}
        self.by_phone = rows(
            conn,
            "SELECT * FROM main.command_log WHERE actor = 'phone' AND idempotency_key IS NOT NULL AND idempotency_key "
            "NOT IN (SELECT idempotency_key FROM old.command_log WHERE idempotency_key IS NOT NULL) ORDER BY id",
        )
        self.went: Row | None = kv_get(conn, RESTORED, None, user_id)
        if self.went is not None:  # anything of yours since you last went back
            you = ", ".join("?" * len(YOU))
            self.went["since"] = held(
                conn,
                f"SELECT count(*) FROM main.command_log WHERE user_id = ? AND id > ? AND actor IN ({you})",
                user_id,
                self.went["log"],
                *YOU,
            )

    def tie(self, item_id: int) -> Row | None:
        """What ties an event to its copy on a calendar: the copy's input, and the suggestion that says it's this."""
        link = link_here(self.conn, self.user_id, item_id)
        if link is None:
            return None
        its = "source_id = ? AND external_id = ?"
        raw = one(self.conn, f"SELECT * FROM main.raw_inputs WHERE {its}", [link.source_id, link.event_id])
        return {"raw": raw, "suggestion": one(
            self.conn, "SELECT * FROM main.suggestions WHERE item_id = ? AND raw_input_id = ? AND status = 'accepted' "
            "ORDER BY id DESC", [item_id, raw["id"] if raw else None])}  # fmt: skip

    def put_back(self, now_text: str) -> None:
        self.settings_and_facts()
        self.calendars()
        self.integrations()
        # what your calendars, mail and to-do apps have now comes in within a minute
        kv_set(self.conn, "sync_now", now_text, self.user_id)
        sync.read_soon(self.conn, self.user_id)
        self.numbers(now_text)
        if numbers.device(self.conn):  # your other devices leave their calendars alone too (`in_the_backup`)
            kv_set(self.conn, "went_back", secrets.token_hex(8), self.user_id)
        for r in self.by_phone:  # said again by the phone, a change it made since is one it made, not one to make
            new = insert(self.conn, "command_log", r | {"id": None, "undo": None, "undone_by": None})
            self.conn.execute("UPDATE main.command_log SET undone_by = id WHERE id = ?", [new])
        self.conn.execute(
            "UPDATE main.notifications SET item_id = NULL WHERE item_id NOT IN (SELECT id FROM main.items)"
        )

    def settings_and_facts(self) -> None:
        conn = self.conn
        for key in SETTINGS:
            conn.execute("DELETE FROM main.settings WHERE key = ?", [key])
        for r in self.settings:
            insert(conn, "settings", r)
        # one row numbered past both: whoever remembers a version (a window, the word clues) sees that it changed
        version = max(self.version, held(conn, "SELECT max(version) FROM main.settings")) + 1
        conn.execute(
            f"UPDATE main.settings SET version = ? WHERE rowid = (SELECT rowid FROM main.settings WHERE user_id = ? "
            f"ORDER BY key IN {SETTINGS} DESC, version LIMIT 1)",
            [version, self.user_id],
        )
        for r in rows(conn, "SELECT user_id, key FROM main.kv"):
            if stays(r["key"]) or r["key"] in FORGOTTEN:
                conn.execute("DELETE FROM main.kv WHERE user_id = ? AND key = ?", [r["user_id"], r["key"]])
        for r in self.kv:
            insert(conn, "kv", r)
        if (published := kv_get(conn, "gcal_publish", None, self.user_id)) is not None:
            published.pop("plan", None)  # the calendar Friday's plan is on stays; the plan on it is another now
            kv_set(conn, "gcal_publish", published, self.user_id)
        # past both, so every plan and page made of either is known to be from before
        both = max(self.generation, kv_get(conn, "generation", 0, self.user_id))
        kv_set(conn, "generation", both + 1, self.user_id)

    def calendars(self) -> None:
        """A change waiting when the backup was made, sent since, isn't sent again; and an event made on a calendar by
        one is tied to its copy there, or the next reading would take the copy for another event. What Friday last knew
        that copy to say is the event as it is in the backup: what's different there now was changed since, and the
        next reading takes it (moved to 8pm since, it stayed at 6pm here: a test's find, 24 Dec)."""
        zone = load_settings(self.conn, self.user_id)["time"].timezone or "UTC"
        for w in self.writes:
            replace(self.conn, "event_writes", w)
        for item_id, tie in self.ties.items():
            if not tie or not tie["raw"] or not tie["suggestion"] or self.tie(item_id) is not None:
                continue
            raw, source = tie["raw"], self.sources[tie["raw"]["source_id"]]
            if one(self.conn, "SELECT 1 FROM main.sources WHERE id = ?", [source["id"]]) is None:
                insert(self.conn, "sources", source)  # a calendar only written to has had one since then
            known = one(self.conn, "SELECT id FROM main.raw_inputs WHERE source_id = ? AND external_id = ?",
                        [raw["source_id"], raw["external_id"]])  # fmt: skip
            item = load_item(self.conn, item_id, self.user_id)
            said = event_body(item, zone)
            read = {"content": event_digest(said)[0], "content_hash": "", "title": item.title}
            raw_id = known["id"] if known else insert(self.conn, "raw_inputs", raw | {"id": None} | read)
            fields = own(item) | {"when": "fixed", "times": {side: said[side] for side in ("start", "end")}}
            fields = json.loads(tie["suggestion"]["input"] or "{}") | fields
            tied = {"id": None, "raw_input_id": raw_id, "input": json.dumps(fields)}
            insert(self.conn, "suggestions", tie["suggestion"] | tied)
        # Which calendar an event is on is for the device that has it to say, and it has said so since the backup
        self.conn.execute("DELETE FROM main.event_places")
        for r in self.places:
            if one(self.conn, "SELECT 1 FROM main.items WHERE id = ?", [r["item_id"]]) is not None:
                insert(self.conn, "event_places", r)

    def integrations(self) -> None:
        """What was sent to a to-do app since isn't sent again. And each connected app's key is kept by its number, in a
        file of this computer's: one from another Friday's backup never gets the key of what has its number here."""
        for w in self.sent:
            replace(self.conn, "source_writes", w)
        kept = sync.secrets()
        numbers = [int(k.removeprefix("integration_")) for k in kept if k.startswith("integration_")]
        for r in rows(self.conn, "SELECT * FROM main.sources ORDER BY id"):
            if not sync.is_integration(r["kind"]) or same(
                r, self.sources.get(r["id"]), kept.get(sync.section(r["id"]))
            ):
                continue
            free = max(*numbers, *self.sources, held(self.conn, "SELECT max(id) FROM main.sources")) + 1
            for table in ("raw_inputs", "source_writes"):
                self.conn.execute(f"UPDATE main.{table} SET source_id = ? WHERE source_id = ?", [free, r["id"]])
            self.conn.execute("UPDATE main.sources SET id = ? WHERE id = ?", [free, r["id"]])

    def numbers(self, now_text: str) -> None:
        for table, columns in NUMBERED.items():
            last = self.last[table]
            if table in numbers.NUMBERED and numbers.device(self.conn):
                continue  # it keeps what it has given by itself (core/numbers.py)
            if last > held(self.conn, f"SELECT max(id) FROM main.{table}"):
                self.conn.execute(f"INSERT INTO main.{table} (id, user_id, {columns}", {"id": last, "now": now_text})
        last = max(self.write, held(self.conn, "SELECT max(seq) FROM old.sqlite_sequence WHERE name = 'event_writes'"))
        self.conn.execute("DELETE FROM main.sqlite_sequence WHERE name = 'event_writes'")
        self.conn.execute("INSERT INTO main.sqlite_sequence (name, seq) VALUES ('event_writes', ?)", [last])


def went_back(conn: sqlite3.Connection, user_id: int) -> str | None:
    """Which time you went back to a backup last, on whichever device."""
    return kv_get(conn, "went_back", None, user_id)


def in_the_backup(conn: sqlite3.Connection, were: dict[int, Row], user_id: int, now_text: str) -> None:
    """You went back on another device: the events on this one's calendars (`were`, before it was heard) are as they
    were in the backup, and those calendars aren't touched. As when you go back here (`Now.calendars`): what a calendar
    has that's different now was changed since, and the next reading takes it; one that's gone here comes in anew. One
    you changed after going back has a change waiting: the calendar gets it as it is here now."""
    links = links_here(conn, user_id)
    for item_id, was in were.items():
        item, link = load_item(conn, item_id, user_id), links.get(item_id) or was["link"]
        raw = one(conn, "SELECT * FROM raw_inputs WHERE source_id = ? AND external_id = ?",
                  [link.source_id, link.event_id])  # fmt: skip
        if raw is None or item is not None and all(getattr(item, k) == was[k] for k in ("status", *ITS_CALENDARS)):
            continue
        if one(conn, "SELECT 1 FROM event_writes WHERE item_id = ? AND done_utc IS NULL", [item_id]) is not None:
            continue
        if item is None or item.status in ("dropped", "skipped"):
            conn.execute("DELETE FROM raw_inputs WHERE id = ?", [raw["id"]])  # its suggestions go with it
            continue
        said = event_body(item, load_settings(conn, user_id)["time"].timezone or "UTC")
        content = event_digest(as_known(raw["content"], said, own(item), True))[0]
        conn.execute("UPDATE raw_inputs SET content = ?, content_hash = '', title = ?, status = 'extracted' "
                     "WHERE id = ?", [content, item.title, raw["id"]])  # fmt: skip
        now_has(conn, item_id, own(item) | {"times": {side: said[side] for side in ("start", "end")}})
    kv_set(conn, "sync_now", now_text, user_id)


def stays(key: str) -> bool:
    return key in KV or key.startswith("update_")


def same(source: Row, now: Row | None, key: dict[str, Any] | None) -> bool:
    """Whether the key kept under this number is this app's own."""
    if now is None:
        return key is None or key.get("kind") == source["kind"]
    account, its = (json.loads(r["config"] or "{}").get("account") for r in (source, now))
    return now["kind"] == source["kind"] and account == its


def insert(conn: sqlite3.Connection, table: str, row: Row) -> int:
    marks = ", ".join("?" * len(row))
    made = conn.execute(f"INSERT INTO main.{table} ({', '.join(row)}) VALUES ({marks})", list(row.values()))
    return int(made.lastrowid or 0)


def replace(conn: sqlite3.Connection, table: str, row: Row) -> None:
    conn.execute(f"DELETE FROM main.{table} WHERE id = ?", [row["id"]])
    insert(conn, table, row)
