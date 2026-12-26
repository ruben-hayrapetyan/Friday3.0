"""The command registry (DESIGN §9.1–9.2): every action and query is registered once; interfaces are generated.

A mutating command runs in one transaction and appends a `command_log` row with its actor, input, result and undo
data. `preview` runs it and rolls back; `preview="full"` also solves the changed state warm and returns the change
list. An idempotency key returns the stored result of an earlier run.
"""

import json
import logging
import re
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Literal, get_type_hints

from pydantic import BaseModel, ValidationError

from friday.api.types import ChangeOut, CommandResult
from friday.commands.writer import Writer
from friday.core import linux_app
from friday.core import zones as zones_module
from friday.core.dates import read_moment
from friday.core.db import SLOW_MS, begin_write, one, waited
from friday.core.items import FieldError
from friday.core.plain import without_links
from friday.core.settings import minutes_of
from friday.core.time import (
    CLOCK,
    clock_set,
    format_local,
    format_utc,
    local_midnight,
    parse_local,
    parse_utc,
    planning_date,
    span_to_utc,
    to_local,
    to_utc,
)
from friday.planner.hidden import Hidden, hidden_of
from friday.planner.service import provisional as placement
from friday.planner.snapshot import Snapshot, read_snapshot
from friday.planner.store import generation, load_item, load_settings
from friday.planner.views import change_list


@dataclass
class Ctx:
    conn: sqlite3.Connection
    db: Writer
    now_utc: int
    actor: str
    user_id: int
    settings: dict[str, Any]
    command_id: int | None = None
    notices: list[str] = field(default_factory=list)
    memo: dict[str, Any] = field(default_factory=dict)  # what one request reads once and many item views share
    # The server solves in its worker process: replan(reason) -> plan id. Without one, replan solves in-process.
    solver: Callable[[str], int | None] | None = None
    # A change that can't move anything planned says so (learned lengths are for new items only): no replan for it.
    plan_unchanged: bool = False
    # What the command's `work_out` found before the database was taken to write (Spec); None: work it out now.
    worked: Any = None

    @property
    def tz(self) -> str:
        tz = self.settings["time"].timezone
        if tz is None:
            raise FieldError("timezone", "not set yet; run `fridayd init`")
        return tz

    @property
    def zones(self) -> "zones_module.History":
        """Each zone Friday had and from when (core/zones.py), read once a request."""
        if "zones" not in self.memo:
            self.memo["zones"] = zones_module.history(self.conn, self.user_id)
        return self.memo["zones"]

    def zone_at(self, utc_min: int) -> str:
        """The zone Friday had at that moment: what happened is read where it happened (19 Dec, core/zones.py)."""
        return zones_module.zone_at(self.zones, utc_min, self.tz)

    def zone_written(self, row: dict[str, Any], moment: str | None = None) -> str:
        """The zone Friday had when a record was written, the clock it's read on: a tap where it was tapped, a meal
        logged later on the clock it was typed on (19 Dec, the eating pipeline: read in the zone of when it happened,
        one logged just after a move for a time before it came back on the old clock, five hours off). A row without
        its writing time: the zone at `moment`."""
        written = row.get("created_utc") or moment
        return self.zone_at(parse_utc(written)) if written else self.tz

    @property
    def hidden(self) -> Hidden:
        """What the calendars you hid keep out of sight (planner/hidden.py), read once a request, and again if the
        request hides or shows one."""
        key = ("hidden", self.settings["calendar_look"].toolbar)
        if key not in self.memo:
            self.memo[key] = hidden_of(self.conn, self.settings, self.user_id)
        return self.memo[key]

    @property
    def day_start(self) -> int:
        return minutes_of(self.settings["time"].day_start)

    @property
    def today(self) -> date:
        return planning_date(self.now_utc, self.tz, self.day_start)

    @property
    def now_text(self) -> str:
        return format_utc(self.now_utc)

    def utc(self, local: str, field_name: str = "time") -> str:
        """A local `2026-10-20T14:00`, or a spoken `tue 14:00` or `3pm`, as a stored UTC string."""
        return format_utc(to_utc(self.moment(local, field_name), self.tz))

    def moment(self, local: str, field_name: str = "time") -> datetime:
        """A local `2026-10-20T14:00`, or a spoken `tue 14:00` or `3pm`, as a clock time."""
        try:
            return parse_local(local)
        except ValueError:
            return self.spoken(local, field_name)

    def span(self, start: str, end: str, start_name: str = "start", end_name: str = "end") -> tuple[int, int]:
        """A start and end as UTC minutes; a pair beginning in the hour the clocks skip moves past it whole."""
        return span_to_utc(self.moment(start, start_name), self.moment(end, end_name), self.tz)

    def spoken(self, text: str, field_name: str) -> datetime:
        words = text.lower().split()
        found = read_moment(words, 0, to_local(self.now_utc, self.tz).date()) if words else None
        if found is None or found[1] is None or found[2] != len(words):
            raise FieldError(field_name, f"{text!r} is not a time like 2026-10-20T14:00 or tue 14:00")
        return local_midnight(found[0]) + timedelta(minutes=found[1])

    def local(self, stored: str | None) -> str | None:
        return format_local(to_local(parse_utc(stored), self.tz)) if stored else None


@dataclass(frozen=True)
class Spec:
    name: str
    fn: Callable[[Ctx, Any], Any]
    input_type: type[BaseModel]
    output_type: Any
    mutates: bool
    affects_plan: bool
    summary: str
    logged: bool = True  # False: runs outside the registry's transaction and log (replan writes plans itself)
    alone: bool = False  # True: nothing else of Friday's runs meanwhile (server/gate.py): it goes back to a backup
    # Its slow part (seconds of planning), run before the database is taken to write and found in `ctx.worked`, so
    # other clicks don't wait for it (23 Dec, the audit: a tick made while Shove listed the must-dos on a full week
    # failed after five seconds of waiting).
    work_out: Callable[[Ctx, Any], Any] | None = None


log = logging.getLogger("friday.commands")
REGISTRY: dict[str, Spec] = {}


DATED = re.compile(r"\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b|\baudit\b")


NOT_AN_END = ("e.g.", "i.e.", " ?")  # the last a button's name ("the ? opens it")


def first_sentence(doc: str) -> str:
    """What a command does, for `friday --help` and the API's page: its description's first sentence, without the
    bracketed notes of when and why (24 Dec, the second audit: its first line, which stopped where the line did for a
    third of them)."""
    text, said, depth, quoted = " ".join(doc.strip().split("\n\n")[0].split()), "", 0, False
    note = [0]  # where each bracket still open began in `said`
    for c, after in zip(text, [*text[1:], " "], strict=True):
        said += c
        if c == '"':
            quoted = not quoted
        elif c == "(":
            depth += 1
            note.append(len(said) - 1)
        elif c == ")" and depth:
            depth -= 1
            if DATED.search(said, begun := note.pop()):
                said = said[:begun].rstrip()
        elif c in ".?!" and after == " " and not depth and not quoted and not said.endswith(NOT_AN_END):
            return said
    return said.rstrip(" ,:;") + "."


def command(
    name: str,
    *,
    mutates: bool = True,
    affects_plan: bool = False,
    logged: bool = True,
    alone: bool = False,
    work_out: Callable[[Ctx, Any], Any] | None = None,
) -> Callable:
    def register(fn: Callable) -> Callable:
        hints = get_type_hints(fn)
        said = first_sentence(fn.__doc__ or name)
        given = (mutates, affects_plan, said, logged, alone, work_out)
        REGISTRY[name] = Spec(name, fn, hints["inp"], hints["return"], *given)
        return fn

    return register


def query(name: str) -> Callable:
    return command(name, mutates=False)


def run(
    conn: sqlite3.Connection,
    name: str,
    payload: dict[str, Any] | BaseModel | None = None,
    *,
    now_utc: int,
    actor: str = "you",
    user_id: int = 1,
    preview: bool | Literal["full"] = False,
    idempotency_key: str | None = None,
    provisional: bool = True,
    solver: Callable[[str], int | None] | None = None,
    zone: str | None = None,
) -> CommandResult:
    """Run one command or query, and log it: commands at info with their input, time and outcome, queries at debug.
    `provisional` adds the executor's quick placement to plan-changing commands; `zone` is the time zone its times are
    in, when it isn't Friday's now."""
    started = time.perf_counter()
    try:
        out = dispatch(
            conn, name, payload, now_utc, actor, user_id, preview, idempotency_key, provisional, solver, zone
        )
    except FieldError as error:
        log.warning("%s by %s refused: %s", name, actor, error)
        raise
    except Exception:
        log.exception("%s by %s failed", name, actor)
        raise
    spec = REGISTRY.get(name)
    ms = (time.perf_counter() - started) * 1000
    wait = waited(conn)  # of that time, how long it stood behind another write
    # held only by a command run in one transaction: one that isn't (replan) takes the lock itself, for its save, and
    # says so there; its solve, outside the lock, was called holding the database (audit, 12 Nov)
    if spec is not None and spec.mutates and spec.logged and ms - wait > SLOW_MS:
        log.warning("%s by %s held the database for %.0f ms (other writes waited)", name, actor, ms - wait)
    if spec is not None and spec.mutates and spec.logged:
        # as text: an input with dates in it (a break's days) was dumped as dates, and the log line raised (18 Nov)
        given = payload.model_dump(mode="json", exclude_none=True) if isinstance(payload, BaseModel) else payload or {}
        said = f"C{out.command_id}" if out.command_id is not None else "preview" if preview else "repeat"
        behind = f" (waited {wait:.0f} ms)" if wait >= 50 else ""
        # a link's address is its key: left out before it's cut to length (23 Dec, the audit)
        shown = without_links(json.dumps(given))[:120]
        log.info("%s by %s: %s, %.0f ms%s, %s", name, actor, said, ms, behind, shown)
    else:
        log.debug("%s by %s: %.0f ms", name, actor, ms)
    return out


# Yours alone (the audit, 8 Nov): who may open Friday, its keys and mailboxes, where the AI and webhooks send what
# they send, and what's installed. An assistant's token (actor "mcp:…") never runs these, over MCP or the HTTP API
# (`fridayd mcp` uses the latter), nor undoes them; MCP also leaves them out of its tools (server/mcp.py HIDDEN).
YOURS_ONLY = frozenset({
    "token_add", "token_remove", "phone_set", "phone_pair", "phone_forget", "ai_key_set", "ai_check", "ai_models",
    "gmail_app_set", "google_connect", "google_connect_cancel", "google_remove", "google_client_save",
    "local_model_use", "local_model_cancel", "update_start", "update_install", "update_stop", "import_personal",
    "terms_accept",
    "integration_connect", "integration_disconnect", "mail_app_set", "mail_app_forget",
    # which versions this Friday is offered (H224): yours to choose, however you join
    "update_test_join", "update_test_invite", "update_test_leave",
    "backups", "backup_look", "backup_restore",  # everything you did since goes (24 Dec)
})  # fmt: skip
YOURS_ONLY_SETTINGS = frozenset({"phone", "llm", "webhooks", "google", "gcal", "gmail", "server", "updates", "notify"})


def assistant_may(conn: sqlite3.Connection, name: str, payload: Any, actor: str, user_id: int) -> None:
    """Refuse an assistant what's yours alone, in words that say where you do it."""
    if not actor.startswith("mcp:"):
        return
    given = payload.model_dump() if isinstance(payload, BaseModel) else dict(payload or {})
    why = ""
    if name in YOURS_ONLY:
        why = name
    elif name == "settings_set" and given.get("key") in YOURS_ONLY_SETTINGS:
        why = f"the {given.get('key')} setting"
    elif name == "undo" and given.get("command_id") is not None:
        undone = undone_by(conn, given["command_id"], user_id)
        key = json.loads(undone["input"]).get("key") if undone and undone["command"] == "settings_set" else None
        if undone and (undone["command"] in YOURS_ONLY or key in YOURS_ONLY_SETTINGS):
            why = f"undoing {undone['command']}"
    if why:
        raise FieldError(
            "command",
            linux_app.computer_words(
                f"Only you can do that ({why}), not an assistant: do it in Friday's Settings on your Mac"
            ),
        )


def undone_by(conn: sqlite3.Connection, command_id: int, user_id: int) -> dict[str, Any] | None:
    """The change an undo of `command_id` is about: of an undo, what that one undid, however many deep (23 Dec, the
    audit: an assistant undoing your undo of the phone's setting switched the phone on again)."""
    found = one(conn, "SELECT command, input FROM command_log WHERE user_id = ? AND id = ?", [user_id, command_id])
    while found is not None and found["command"] == "undo":
        earlier = json.loads(found["input"])["command_id"]  # always an earlier one, so this ends
        found = one(conn, "SELECT command, input FROM command_log WHERE user_id = ? AND id = ?", [user_id, earlier])
    return found


# What Friday on your iPhone may change (C94, C144, 9 Dec): quick add, the timer, done, moving or skipping a block,
# and the Inbox's answers, as the Mac's pages send them; planning, rules and settings stay on the Mac. Its commands
# reach the server through the Mac app's link (X-Friday-Client: phone), each with its own Idempotency-Key.
PHONE = "phone"
PHONE_COMMANDS = frozenset({
    "add", "start", "stop", "started_at", "done", "reopen", "pin", "unpin", "skip",
    "late_accept", "lock_keep", "resolve", "suggestion_accept", "suggestion_reject", "undo",
    "conflict_resolve", "break_suggestion",  # every Inbox answer (11 Dec: "i can't approve things ... in the inbox")
    # a block's card, as the Mac's (11 Dec: "all the options as in mac - like alongside, start, etc etc"): settled,
    # might not happen (edit), deleted, a repeat ended or deleted from one time on, going to an event or not
    "settle", "edit", "drop", "series_delete", "series_end", "event_choice", "event_keep", "event_calendar",
    # the Meals & sleep tab, as the Mac's Now bar taps them (11 Dec: "start and stop meals and sleep from the app")
    "meal_start", "meal_end", "meal_skip", "sleep_mark", "nap_start", "nap_end",
    # a break day's list, ticked off (17 Dec, the user: "Show + tick off"); making and editing breaks stays the Mac's
    "vacation_tick",
    # another way to plan the week, picked from the ways the Mac's planner found for the phone (17 Dec)
    "other_way_pick",
})  # fmt: skip


# What the pages behind the phone's eye change besides (26 Dec, the user, of Projects, Rules, Insights and Settings on
# the iPhone: "Behind the eye, top left"): the Mac's own pages, so all their buttons send (tests/phone/pages.py holds
# this to them). What connects the Mac to anything, and what's this computer's own, stays there.
PAGE_COMMANDS = frozenset({
    "depend", "log", "ongoing_add", "ongoing_delete", "ongoing_set", "progress", "project_archive",
    "project_delete", "project_set", "project_unarchive", "reorder", "step_waits", "template_apply", "template_save",
    "undepend",
    "ask_claude", "rule_add", "rule_edit", "rule_remove", "rule_set", "rule_win",
    "learn_apply", "learn_module", "learn_reject", "learn_reset", "week_note",
    "meal_edit", "meal_log", "meal_remove", "nap_edit", "nap_log", "nap_remove", "sleep_mark_edit", "sleep_mark_remove",
    "area_add", "area_edit", "calendar_set", "category_merge", "events_to_calendar", "kind_add", "kind_remove", "pace",
    "pace_delete", "pace_save", "repeats_import", "series_edit", "series_resume", "series_spacing", "series_stop",
    "settings_set", "vacation_add", "vacation_delete", "vacation_edit",
    "report",  # what went wrong on a page, to the log
})  # fmt: skip
SETTINGS_KEPT = frozenset({
    "claude", "gmail", "google", "ingest", "jobs", "llm", "mac_plan", "phone", "server", "shortcuts", "sources",
    "updates", "webhooks",
})  # fmt: skip


def phone_may(conn: sqlite3.Connection, name: str, payload: Any, actor: str, user_id: int) -> None:
    """Refuse the phone what's done on the Mac, in words that say so; and an undo of anything but its own."""
    if actor != PHONE or not REGISTRY[name].mutates:
        return
    given = payload.model_dump(exclude_unset=True) if isinstance(payload, BaseModel) else dict(payload or {})
    if name not in PHONE_COMMANDS | PAGE_COMMANDS or (name == "settings_set" and given.get("key") in SETTINGS_KEPT):
        raise FieldError("command", "That's done in Friday on your Mac, not on your phone")
    if name == "undo":
        undone = conn.execute(
            "SELECT actor FROM command_log WHERE user_id = ? AND id = ?", [user_id, given.get("command_id")]
        ).fetchone()
        if undone is None or undone["actor"] != PHONE:
            raise FieldError("command_id", "Your phone undoes only what it did: undo this in Friday on your Mac")


def dispatch(
    conn: sqlite3.Connection,
    name: str,
    payload: dict[str, Any] | BaseModel | None,
    now_utc: int,
    actor: str,
    user_id: int,
    preview: bool | Literal["full"],
    idempotency_key: str | None,
    provisional: bool,
    solver: Callable[[str], int | None] | None,
    zone: str | None = None,
) -> CommandResult:
    spec = REGISTRY.get(name)
    if spec is None:
        raise FieldError("command", f"no command named {name!r}")
    inp = payload if isinstance(payload, BaseModel) else spec.input_type.model_validate(payload or {})
    assistant_may(conn, name, inp, actor, user_id)
    phone_may(conn, name, inp, actor, user_id)
    if preview and spec.mutates and not spec.logged:  # it can't be rolled back, so a preview would do it (audit)
        raise FieldError("preview", f"{name} can't be previewed: it isn't a change to your plan, so it can't be undone")
    settings = settings_in(conn, user_id, zone)
    with clock_set(settings["clock"]):  # every sentence it writes for you is on your clock
        if not spec.mutates or not spec.logged:
            ctx = Ctx(conn, Writer(conn, user_id), now_utc, actor, user_id, settings, memo=memo_in(zone), solver=solver)
            return CommandResult(command_id=None, result=dump(spec.fn(ctx, inp)))
        if idempotency_key is not None:
            earlier = conn.execute(
                "SELECT id, result FROM command_log WHERE user_id = ? AND idempotency_key = ?",
                [user_id, idempotency_key],
            ).fetchone()
            if earlier:
                return said_before(conn, spec, earlier, user_id)
        before = Ctx(conn, Writer(conn, user_id), now_utc, actor, user_id, settings, memo=memo_in(zone))
        worked = worked_out(before, spec, inp)
        return run_in_transaction(
            conn, spec, inp, settings, now_utc, actor, user_id, preview, idempotency_key, provisional, zone, worked
        )


def said_before(conn: sqlite3.Connection, spec: Spec, earlier: sqlite3.Row, user_id: int) -> CommandResult:
    """The answer to a change sent again: the first one's, in the plan as of now (23 Dec, the audit: with no plan number
    the phone took any snapshot for one that had the change, and a moved block jumped back until the next plan)."""
    made = generation(conn, user_id) if spec.affects_plan else None
    return CommandResult(command_id=earlier["id"], result=json.loads(earlier["result"]), repeated=True, generation=made)


def settings_in(conn: sqlite3.Connection, user_id: int, zone: str | None) -> dict[str, Any]:
    """Your settings, in `zone` if the change said one: the phone's, as its plan showed (23 Dec, the audit:
    a Start tapped on the plane at 8:10pm New York time was read as 8:10pm in Vienna, the Mac there before the phone's
    changes were). Its moments are kept in UTC as any, so only this command reads and says its times on that clock."""
    settings = load_settings(conn, user_id)
    if zone is None:
        return settings
    return settings | {"time": settings["time"].model_copy(update={"timezone": zone})}


def memo_in(zone: str | None) -> dict[str, Any]:
    """What a command starts out knowing: a zone said isn't worked out from where Friday has been (timer.py)."""
    return {} if zone is None else {"zones": []}


WORK_OUT_TRIES = 3  # a plan that changes while it's worked out: again for the new one, then as it is


def worked_out(ctx: Ctx, spec: Spec, inp: BaseModel) -> tuple[int, Any] | None:
    """What a command works out before it writes, and the plan generation it's for: again when the plan changed
    meanwhile."""
    if spec.work_out is None:
        return None
    for _ in range(WORK_OUT_TRIES):
        at = generation(ctx.conn, ctx.user_id)
        found = spec.work_out(ctx, inp)
        if generation(ctx.conn, ctx.user_id) == at:
            break
    return at, found


def run_in_transaction(
    conn: sqlite3.Connection,
    spec: Spec,
    inp: BaseModel,
    settings: dict[str, Any],
    now_utc: int,
    actor: str,
    user_id: int,
    preview: bool | Literal["full"],
    idempotency_key: str | None,
    provisional: bool,
    zone: str | None,
    worked: tuple[int, Any] | None = None,
) -> CommandResult:
    begin_write(conn, spec.name)
    try:
        # Looked for again under the lock: a retry sent while the first was still running found nothing before, and
        # the key's second row was a database error (audit, 12 Nov).
        earlier = None if preview or idempotency_key is None else conn.execute(
            "SELECT id, result FROM command_log WHERE user_id = ? AND idempotency_key = ?", [user_id, idempotency_key]
        ).fetchone()  # fmt: skip
        if earlier:
            conn.execute("ROLLBACK")
            return said_before(conn, spec, earlier, user_id)
        # Read again now that no one else can write (23 Dec, the audit: two rules switched off one after the other while
        # a plan was being saved both said Saved, and one was on again: each wrote the whole list as it was before it
        # waited). The clock its sentences use too; `dispatch` puts back the one before.
        settings = settings_in(conn, user_id, zone)
        CLOCK.set(settings["clock"])
        before = read_snapshot(conn, now_utc, user_id) if preview == "full" else None  # what it's compared with
        command_id = log_start(conn, spec, inp, now_utc, actor, user_id, None if preview else idempotency_key)
        ctx = Ctx(conn, Writer(conn, user_id), now_utc, actor, user_id, settings, command_id, memo=memo_in(zone))
        if worked is not None and worked[0] == generation(conn, user_id):  # else it's for a plan you no longer have
            ctx.worked = worked[1]
        written = conn.total_changes
        result = dump(spec.fn(ctx, inp))
        made = None
        placing = None
        # Only a change that wrote something can change the plan (22 Nov: "Adjust new estimates automatically" with
        # nothing learned yet wrote nothing, and Friday replanned anyway).
        if spec.affects_plan and not ctx.plan_unchanged and conn.total_changes > written:
            bump_generation(conn, user_id)
            made = generation(conn, user_id)
            placing = (made, changed_items(ctx.db.changes), moved_from(ctx, inp))
        ghosts = None
        if placing is not None and provisional:
            ghosts = placement(conn, now_utc, user_id, placing[1], placing[2])
        if preview:
            snapshot = read_snapshot(conn, now_utc, user_id) if preview == "full" else None
            conn.execute("ROLLBACK")
            changes = full_preview(ctx, before, snapshot) if before and snapshot else None
            return CommandResult(command_id=None, result=result, provisional=ghosts, preview=True, changes=changes)
        conn.execute(
            "UPDATE command_log SET result = ?, undo = ? WHERE id = ?",
            [json.dumps(result), ctx.db.undo_data(), command_id],
        )
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:  # a full preview's solve fails after its rollback: its own error, not "no transaction"
            conn.execute("ROLLBACK")
        raise
    if spec.name != "undo":  # what's done again by taking back a change was told when it was first done
        from friday.commands.telling import tell_done  # noqa: PLC0415 (it reads items by this module)

        try:
            tell_done(ctx)
        except Exception:  # the change is saved: said as done, not as failed
            log.exception("telling what %s finished", spec.name)
    out = CommandResult(command_id=command_id, result=result, provisional=ghosts, generation=made)
    out._placing = placing
    return out


def as_tried(name: str, payload: dict[str, Any]) -> dict[str, Any]:
    """A change's input as it's tried, or kept from What if. A shove's question is asked before it's tried
    (commands/whatif.py whatif_shove, 24 Dec); one tried without an answer, with nothing to ask or by your AI, is made
    as "Shove anyway", and what it makes late is what the try says (23 Dec, the audit: asking, it cleared nothing, and
    that read as "Fits: nothing gets later" and was kept as nothing)."""
    asks = name == "shove" and payload.get("decision", "ask") == "ask"
    return payload | {"decision": "shove_anyway"} if asks else payload


def tried[T](
    conn: sqlite3.Connection,
    name: str,
    payload: dict[str, Any],
    look: Callable[[sqlite3.Connection], T],
    *,
    now_utc: int,
    user_id: int = 1,
) -> T:
    """What `look` finds with a command applied that is then undone: the command and the look share one transaction,
    always rolled back (Do I have time for this?, `commands/fitting.py`). Nothing is logged or kept."""
    spec = REGISTRY.get(name)
    if spec is None or not spec.mutates or not spec.logged:
        raise FieldError("command", f"{name!r} isn't a change Friday can try")
    inp = spec.input_type.model_validate(as_tried(name, payload))
    settings = load_settings(conn, user_id)
    conn.execute("BEGIN IMMEDIATE")
    try:
        command_id = log_start(conn, spec, inp, now_utc, "you", user_id, None)
        spec.fn(Ctx(conn, Writer(conn, user_id), now_utc, "you", user_id, settings, command_id), inp)
        if spec.affects_plan:
            bump_generation(conn, user_id)
        return look(conn)
    finally:
        conn.execute("ROLLBACK")


@dataclass
class Tried:
    """One change of several tried together: why it was refused, else the items it made and those it changed."""

    error: str | None = None
    created: list[int] = field(default_factory=list)
    changed: list[int] = field(default_factory=list)


def tried_many[T, S](
    conn: sqlite3.Connection,
    changes: list[tuple[str, dict[str, Any]]],
    look: Callable[[sqlite3.Connection, list[Tried]], T],
    *,
    now_utc: int,
    user_id: int = 1,
    each: Callable[[sqlite3.Connection], S] | None = None,
    resolve: Callable[[dict[str, Any], list["Tried"]], dict[str, Any]] | None = None,
) -> tuple[T, list[S]]:
    """`tried` for several changes in order, in one transaction always rolled back (What if, `commands/whatif.py`).
    Each is kept apart: one refused (a moved event that no longer exists, say) is taken back alone and the rest
    still apply. A rule or setting tried counts for the changes after it. `each` looks after every change; `resolve`
    puts what earlier changes made into a change's input (What if's placeholders)."""
    settings = load_settings(conn, user_id)
    conn.execute("BEGIN IMMEDIATE")
    try:
        done: list[Tried] = []
        seen: list[S] = []
        for n, (name, payload) in enumerate(changes):
            spec = REGISTRY.get(name)
            if spec is None or not spec.mutates or not spec.logged:
                done.append(Tried(error=f"{name!r} isn't a change Friday can try"))
            else:
                conn.execute(f"SAVEPOINT tried_{n}")
                try:
                    given = as_tried(name, payload)
                    inp = spec.input_type.model_validate(resolve(given, done) if resolve else given)
                    writer = Writer(conn, user_id)
                    command_id = log_start(conn, spec, inp, now_utc, "you", user_id, None)
                    spec.fn(Ctx(conn, writer, now_utc, "you", user_id, settings, command_id), inp)
                    if spec.affects_plan:
                        bump_generation(conn, user_id)
                    items = [c for c in writer.changes if c["table"] == "items"]
                    made = [int(c["key"]["id"]) for c in items if c["op"] == "insert"]
                    touched = sorted({int(c["key"]["id"]) for c in items if c["op"] != "insert"} - set(made))
                    done.append(Tried(created=made, changed=touched))
                    conn.execute(f"RELEASE tried_{n}")
                except (FieldError, ValidationError, ValueError) as error:
                    conn.execute(f"ROLLBACK TO tried_{n}")
                    conn.execute(f"RELEASE tried_{n}")
                    done.append(Tried(error=str(error)))
                settings = load_settings(conn, user_id)
            if each is not None:
                seen.append(each(conn))
        return look(conn, done), seen
    finally:
        conn.execute("ROLLBACK")


def full_preview(ctx: "Ctx", before: Snapshot, snapshot: Snapshot) -> ChangeOut:
    """Solve a snapshot taken before the rollback, outside the transaction so the solve holds no write lock, and say
    what it changes against the plan as it would be now without the command: your saved plan while it is fresh,
    else the week planned now as a replan would (What if's `without`), the change's solve starting from it.

    18 Nov (a client's notes): Push for today "moved" add scripts from Sun 17:00 to Mon 19:30 and DLI reading into
    Tue 1 Dec. The solve was compared with the saved plan however old: one made before the day turned over had a
    horizon a day shorter, and work leaning as late as its pacing allows spread into the new day. A pace that changes
    nothing said the same, so the preview showed the day passing as the pace's doing."""
    from friday.commands.owners import named, owner_of  # noqa: PLC0415 (command modules, made with this registry)
    from friday.commands.whatif import planned_from, without  # noqa: PLC0415

    conn = ctx.conn
    was = without(ctx, before)
    plan = planned_from(was, snapshot)  # blocks begun before now kept: dropped, yesterday's practice came back late
    rule_totals = was.report.get("rule_totals", {})
    titles = {item.id: item.title for item in snapshot.items}

    def title(item_id: int) -> str:
        # An item the previewed command dropped is in the database again after the rollback, not in the snapshot; one
        # it makes is only in the snapshot. Said with whose it is, as everywhere (commands/owners.py).
        found = load_item(conn, item_id, snapshot.user_id)
        name = titles.get(item_id) or (found.title if found else f"T{item_id}")
        return named(name, owner_of(ctx, found)) if found else name

    return change_list(plan.report, rule_totals, ctx.tz, title, was.report.get("late_hours", {}))


def log_start(
    conn: sqlite3.Connection,
    spec: Spec,
    inp: BaseModel,
    now_utc: int,
    actor: str,
    user_id: int,
    idempotency_key: str | None,
) -> int:
    cursor = conn.execute(
        "INSERT INTO command_log (user_id, at_utc, actor, command, input, result, idempotency_key) "
        "VALUES (?, ?, ?, ?, ?, '{}', ?)",
        [user_id, format_utc(now_utc), actor, spec.name, inp.model_dump_json(exclude_none=True), idempotency_key],
    )
    return int(cursor.lastrowid or 0)


def changed_items(changes: list[dict[str, Any]]) -> set[int]:
    """Items a command touched directly or through their pins, progress, dependencies or timer."""
    out = set()
    for change in changes:
        row = change.get("after") or change.get("before") or {}
        if change["table"] == "items":
            out.add(change["key"]["id"])
        elif "item_id" in row:
            out.add(row["item_id"])
    return out


def moved_from(ctx: Ctx, inp: BaseModel) -> dict[int, list[tuple[int, int]]]:
    """The block a change moved an item from (a dragged block's `from_start`–`from_end`), which the quick placement
    leaves empty."""
    item, start, end = (getattr(inp, k, None) for k in ("id", "from_start", "from_end"))
    if not isinstance(item, int) or not isinstance(start, str) or not isinstance(end, str):
        return {}
    return {item: [(parse_utc(ctx.utc(start, "from_start")), parse_utc(ctx.utc(end, "from_end")))]}


def bump_generation(conn: sqlite3.Connection, user_id: int) -> None:
    # Not undo data: the generation only ever counts up, and an undo raises it again.
    conn.execute(
        "INSERT INTO kv (user_id, key, value) VALUES (?, 'generation', '1') "
        "ON CONFLICT (user_id, key) DO UPDATE SET value = CAST(CAST(value AS INTEGER) + 1 AS TEXT)",
        [user_id],
    )


def dump(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, list):
        return [dump(v) for v in value]
    return value
