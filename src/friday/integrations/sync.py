"""The sync every integration shares (C96), on the Inbox's own pieces (commands/suggesting.py: an input stored once,
an edit when it changes, superseded when it goes):

- Arrival, a setting each integration shows once connected (your answer, 10 Nov): "inbox_first" (the default) puts the
  first read in the Inbox, reviewed together as one batch, then new to-dos go straight in; "straight" and "inbox" do
  the one thing always.
- Each side owns its fields (your answer): the service its title, due, notes and whether it's done; Friday the length
  (after the first read), the kind, pins and where it's planned. An edit from the service changes only its own.
- Gone from the service's open to-dos means done there: done in Friday too, by the sync, so nothing is echoed back;
  opened again there, open here again. Moved to another list there it's the same to-do (`moved`), and one still open
  there that isn't yours any more (given to a teammate, in an archived list) only leaves your plan (`still_to_do`).
- Done and reopen in Friday (and undoing either) go back (two-way connectors) through source_writes, queued in the
  command's own transaction and sent by the integrations job, one unsent for a to-do at a time: your last choice. The
  service out of reach costs no try; one it refuses MAX_TRIES times is said on the source until it's settled.
- Tokens live in secrets.toml (0600), one section per connected source; never in the database, a log or an error."""

import dataclasses
import json
import logging
import sqlite3
import threading
import tomllib
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from datetime import UTC, datetime
from typing import Any

from friday.commands import sizes
from friday.commands.ai import toml_of
from friday.commands.asked import source_said
from friday.commands.registry import run
from friday.commands.suggesting import accept_trusted, made_items, store, suggest
from friday.core import problems
from friday.core.db import begin_write, one, rows
from friday.core.guess import guess_preset
from friday.core.paths import secrets_path
from friday.core.plain import DETAILS
from friday.core.presets import in_use
from friday.core.time import format_local, format_utc, parse_utc, zone
from friday.ingest.ics import Found, Proposed
from friday.integrations.asana import Asana
from friday.integrations.base import Connector, ConnectorError, Here, Remote, Transport
from friday.integrations.canvas import Canvas
from friday.integrations.github import GitHub
from friday.integrations.google_tasks import GoogleTasks
from friday.integrations.jira import Jira
from friday.integrations.linear import Linear
from friday.integrations.microsoft import MicrosoftTodo
from friday.integrations.notion import Notion
from friday.integrations.reminders import Reminders, Things, WaitingForMac
from friday.integrations.slack import Slack
from friday.integrations.ticktick import TickTick
from friday.integrations.todoist import Todoist
from friday.integrations.trello import Trello
from friday.planner.store import kv_set
from friday.sync.google_auth import SECRETS_HELD, write_private

CONNECTORS: dict[str, type] = {
    Todoist.kind: Todoist,
    Reminders.kind: Reminders,
    Notion.kind: Notion,
    Trello.kind: Trello,
    Asana.kind: Asana,
    Linear.kind: Linear,
    Jira.kind: Jira,
    GitHub.kind: GitHub,
    Canvas.kind: Canvas,
    Things.kind: Things,
    MicrosoftTodo.kind: MicrosoftTodo,
    GoogleTasks.kind: GoogleTasks,
    TickTick.kind: TickTick,
    Slack.kind: Slack,
}
ARRIVALS = ("inbox_first", "straight", "inbox")
# A to-do app's open task overdue by under a year still comes in, late (11 Nov, your answer); older ones stay out
LATE_OK_MIN = 365 * 24 * 60
MAX_TRIES = 5
POLL_MIN = 10  # how often each integration is read, unless you ask for it now


def is_integration(kind: str) -> bool:
    return kind in CONNECTORS


def section(source_id: int) -> str:
    return f"integration_{source_id}"


def secrets() -> dict[str, dict[str, Any]]:
    path = secrets_path()
    return tomllib.loads(path.read_text()) if path.exists() else {}


def token_of(source_id: int) -> str:
    return str(secrets().get(section(source_id), {}).get("token", ""))


def keep_token(source_id: int, kind: str, token: str) -> None:
    with SECRETS_HELD:  # one change to secrets.toml at a time: two at once lost one (audit, 12 Nov)
        kept = secrets()
        kept[section(source_id)] = {"kind": kind, "token": token.strip()}
        write_private(secrets_path(), toml_of(kept))


def renew_token(source_id: int, kind: str, token: str) -> None:
    """A renewed sign-in kept again, unless it was disconnected meanwhile (23 Dec, the audit: the renewal put back
    the token of an account just removed)."""
    with SECRETS_HELD:
        if token_of(source_id):
            keep_token(source_id, kind, token)


def forget_token(source_id: int) -> None:
    with SECRETS_HELD:  # as keep_token
        kept = secrets()
        if kept.pop(section(source_id), None) is not None:
            write_private(secrets_path(), toml_of(kept))


Make = Callable[[dict[str, Any]], Connector]


# A fake service per kind, in tests (tests/integrations/kit.py); empty, connectors reach the real services.
TRANSPORTS: dict[str, Transport] = {}


def connector_for(source: dict[str, Any], transport: Transport = None) -> Connector:
    """The connector a connected source reads with: its kind's, its token, its settings."""
    config = json.loads(source["config"] or "{}")
    kind = source["kind"]
    # a signed-in service's renewed tokens are kept again (integrations/oauth.py Session)
    config["_keep"] = lambda token: renew_token(int(source["id"]), kind, token)
    config["_load"] = lambda: token_of(int(source["id"]))  # read again before renewing: another read may have
    return CONNECTORS[kind](token_of(int(source["id"])), config, transport or TRANSPORTS.get(kind))


def fields_of(r: Remote, kind: str | None = None) -> dict[str, Any]:
    """An add from a remote to-do: the kind its title says (an exam's prep), else the integration's own (`kind`, C97:
    a Task from a to-do app, a Work task from a tracker); a due that's only the day you meant, soft."""
    notes = "\n\n".join(x for x in (r.notes.strip(), r.url or "") if x)
    out: dict[str, Any] = {"title": r.title, "notes": notes or None, "preset": kind}
    if r.due:
        out["due"] = r.due if "T" in r.due else f"{r.due}T23:59"  # a whole day: due by its end
        out["firmness"] = "hard" if r.firm else "soft"
    if r.minutes:
        out["duration_min"] = r.minutes
    return {k: v for k, v in out.items() if v is not None}


def local_due(due: str | None, timezone: str | None) -> str | None:
    """A due as Friday keeps it, on your clock: a time with an offset or in UTC ("…Z", Todoist's fixed-zone times,
    Notion's every time) at the same moment in your timezone; a day, or a time already local, as it is."""
    if not due or "T" not in due or not timezone:
        return due
    try:
        moment = datetime.fromisoformat(due.replace("Z", "+00:00"))
    except ValueError:
        return due
    if moment.tzinfo is None:
        return due[:16]
    return format_local(moment.astimezone(zone(timezone)).replace(tzinfo=None))


def kind_for(r: Remote, connector: Connector, settings: dict) -> str | None:
    """The kind the title says, if it says one you use; else the integration's, if you have it."""
    kinds = in_use(settings["presets"], settings["school"])
    if guess_preset(r.title, kinds):
        return None  # `add` reads it from the title, as for anything you type
    return connector.caps.kind if connector.caps.kind in kinds else None


def said_of(r: Remote) -> str:
    """The to-do as the Inbox shows it under "From the source": what the service has, in lines, not a record."""
    lines = [r.title]
    if r.due:
        lines.append(f"Due {r.due.replace('T', ' at ')}")
    if r.minutes:
        lines.append(f"Length {r.minutes} min")
    if r.notes.strip():
        lines += ["", r.notes.strip()]
    if r.url:
        lines += ["", r.url]
    return "\n".join(lines)


def found_of(r: Remote, kind: str | None = None) -> Found:
    return Found(r.external_id, r.digest(), r.title, said_of(r), [Proposed("add", fields_of(r, kind))])


def sync_source(
    conn: sqlite3.Connection,
    source: dict[str, Any],
    connector: Connector,
    settings: dict,
    now_utc: int,
    user_id: int = 1,
) -> int:
    """Read one integration and bring in what's new, changed, done or opened again there; returns how much changed
    here: suggestions made or withdrawn, and to-dos ticked off, opened, let go of or put back (23 Dec, the audit: only
    those made were counted, so one ticked off there was done here with the page and the plan not told)."""
    if hasattr(connector, "load"):  # one the Mac app feeds (Apple Reminders): what it last sent
        if json.loads(source["config"] or "{}").get(REFUSED):
            return 0  # it can't read them now: what it sent before is no reading, and why stays said
        connector.load(conn, user_id)
    if hasattr(connector, "here"):  # one whose read goes by what Friday knows (Canvas's days, a day in your timezone)
        connector.here = Here(moment(now_utc), settings["time"].timezone, known_dues(conn, int(source["id"])))
    after, waited = taken_at(conn, source, connector)
    try:
        remotes = [r for r in connector.read() if not r.done]
    except WaitingForMac:
        return 0  # connected, the Mac app not heard from yet: nothing read, so nothing taken as done
    except ConnectorError as error:
        failed(conn, source, str(error), now_utc, error.problem)
        return 0
    # Its row as it is now: a command may have changed it while the service answered (23 Dec, the audit: one
    # disconnected meanwhile still brought its to-dos in, and a list switched off had its own marked done)
    now = one(conn, "SELECT * FROM sources WHERE id = ?", [source["id"]])
    if now is None or not now["enabled"]:
        return 0
    source = now
    config = json.loads(source["config"] or "{}")
    off = {name for name, on in lists_of(source).items() if not on}
    if connector.caps.lists and not hasattr(connector, "members"):  # its ids say their list ("<list>/<to-do>")
        remotes = [r for r in remotes if r.external_id.split("/", 1)[0] not in off]
    held = connector.held_back() if hasattr(connector, "held_back") else set()  # in a list you switched off
    open_now = {r.external_id for r in remotes}
    if config.get("unsure"):
        if_another_account(conn, source, open_now)
    if connector.caps.list_in_id:
        moved(conn, source, remotes, settings["time"].timezone)
    unsaid = not_said(conn, source, connector, open_now | held, off)
    if hasattr(connector, "open_there"):
        away, unanswered = still_to_do(conn, source, connector, open_now | held | unsaid)
        held, unsaid = held | away, unsaid | unanswered
        if still_on(conn, source) is None:  # disconnected while the service was asked
            return 0
    settled(conn, source, open_now, held | unsaid, after, now_utc)
    conn.execute(
        "UPDATE sources SET last_error = ?, failures = 0, last_sync_utc = ? WHERE id = ?",
        [given_up(conn, source, now_utc), format_utc(now_utc), source["id"]],
    )
    if hasattr(connector, "adopt"):  # what another source already brought (the Canvas feed's assignments)
        connector.adopt(conn, source)
    # what was let go of, read again: back first, then in step
    made = put_back(conn, source, open_now, held, now_utc, user_id, for_good=connector.caps.off_removes)
    made += opened_again(conn, source, open_now, now_utc, user_id)
    first = not config.get("synced")
    arrival = config.get("arrival", "inbox_first")
    straight = arrival == "straight" or (arrival == "inbox_first" and not first)
    batch = f"integration:{source['id']}:first" if first and not straight else None
    for r in remotes:
        # Disconnected, or a list switched on or off, while they're added: no more of them. The read that change asks
        # for goes on from here (24 Dec, the audit: the rest of a long first read still came in).
        now = still_on(conn, source)
        if now is None or lists_of(now) != lists_of(source):
            return made
        r = dataclasses.replace(r, due=local_due(r.due, settings["time"].timezone))
        f = found_of(r, kind_for(r, connector, settings))
        raw_id = store(conn, int(source["id"]), f, now_utc, user_id)
        if raw_id is None:
            continue
        if connector.caps.ai_reads:  # kept for the AI to read (commands/fetching.extract_pending), as mail waits
            continue
        before = made_items(conn, raw_id)
        proposals = f.proposals
        if before:  # an edit: only what the service owns
            said = source_said(conn, raw_id)
            proposals = [Proposed("add", changed_there(p.input, said)) for p in proposals]
        made += suggest(conn, settings, now_utc, user_id, raw_id, proposals, False, source["name"], batch,
                        late_ok_min=LATE_OK_MIN if connector.caps.late_ok else 0)  # fmt: skip
        conn.execute("UPDATE raw_inputs SET status = 'extracted', error = NULL WHERE id = ?", [raw_id])
        if straight or (before and arrival != "inbox"):
            for s in rows(conn, "SELECT id FROM suggestions WHERE raw_input_id = ? AND status = 'pending'", [raw_id]):
                accept_trusted(conn, now_utc, user_id, int(s["id"]), source["name"])
    if still_on(conn, source) is None:
        return made
    if held:
        made += let_go(conn, source, held, open_now, now_utc, user_id)
    if connector.caps.gone_is_done:
        made += done_there(conn, source, open_now, held | unsaid, now_utc, user_id,
                           lambda w: after(w) or w["id"] in waited)  # fmt: skip
    if hasattr(connector, "instructions_at"):  # asked for once this read is over (integrations/instructions.py)
        sizes.note_open(conn, int(source["id"]), connector.instructions_at(), moment(now_utc).date().isoformat())
    learned = getattr(connector, "remember", {})  # what a read learned first stays: `v | …`, the kept one's on top

    def read_well(config: dict[str, Any]) -> dict[str, Any]:
        rest = {k: v for k, v in config.items() if k not in ("problem", "unsure")}
        return rest | {k: v | (rest.get(k) or {}) for k, v in learned.items()} | {"synced": True}

    if read_well(config) != config:
        change_config(conn, int(source["id"]), read_well)
    return made


def still_on(conn: sqlite3.Connection, source: dict[str, Any]) -> dict[str, Any] | None:
    """A source's row as it is now; None once it's disconnected."""
    return one(conn, "SELECT * FROM sources WHERE id = ? AND enabled = 1", [source["id"]])


def lists_of(source: dict[str, Any]) -> dict[str, bool]:
    """Which of its lists you switched on or off."""
    return json.loads(source["config"] or "{}").get("lists") or {}


# In a source's config: the Mac app last said it couldn't read the app (macOS's no, say); its next reading ends it (24
# Dec, the audit: Friday read what was sent before instead, and the reason was gone within ten minutes)
REFUSED = "refused"


def moment(now_utc: int) -> datetime:
    return datetime.fromtimestamp(now_utc * 60, UTC)


def known_dues(conn: sqlite3.Connection, source_id: int) -> dict[str, str | None]:
    """Each to-do of a source still kept in step, by its id there, with the due last read (on your clock)."""
    out: dict[str, str | None] = {}
    for r in rows(
        conn,
        "SELECT r.external_id, s.input FROM raw_inputs r LEFT JOIN suggestions s ON s.raw_input_id = r.id "
        "WHERE r.source_id = ? AND r.status != 'ignored' ORDER BY r.id, s.id",
        [source_id],
    ):
        out[r["external_id"]] = json.loads(r["input"] or "{}").get("due", out.get(r["external_id"]))
    return out


def changed_there(now: dict[str, Any], said: dict[str, Any]) -> dict[str, Any]:
    """An edit from what the service says `now`: its title and due; its notes and whether the due is firm where it
    changed them since it was last read (`said`); and a due or notes it no longer has, taken away (23 Dec, the audit:
    a due removed there stayed here, planned toward). One it never had is no word on yours."""
    out = {k: now[k] for k in ("title", "due") if k in now}
    if "notes" in now and now["notes"] != said.get("notes"):
        out["notes"] = now["notes"]
    if "firmness" in now and now["firmness"] != said.get("firmness") and ("firmness" in said or not said.get("due")):
        out["firmness"] = now["firmness"]
    return out | {k: None for k in ("due", "notes") if said.get(k) and k not in now}


def change_config(conn: sqlite3.Connection, source_id: int, change: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
    """A source's config changed as it is now: a command (a choice made in its box) may have changed it meanwhile."""
    begin_write(conn, "integrations")
    try:
        now = one(conn, "SELECT config FROM sources WHERE id = ?", [source_id])
        config = change(json.loads((now or {}).get("config") or "{}"))
        conn.execute("UPDATE sources SET config = ? WHERE id = ?", [json.dumps(config), source_id])
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def failed(
    conn: sqlite3.Connection, source: dict[str, Any], said: str, now_utc: int, problem: str | None = None
) -> None:
    """A read that failed, said on its box; a refused token (`problem`) is kept as one, so the box asks for it again."""
    conn.execute(
        "UPDATE sources SET last_error = ?, failures = failures + 1, last_sync_utc = ? WHERE id = ?",
        [said, format_utc(now_utc), source["id"]],
    )
    if problem == "token":
        change_config(conn, int(source["id"]), lambda config: config | {"problem": "token"})


def if_another_account(conn: sqlite3.Connection, source: dict[str, Any], open_now: set[str]) -> None:
    """Connected again with a service that doesn't say whose account it is (Todoist): the same one still has something
    of what it brought. With nothing of it, it's taken as another's: those to-dos aren't kept in step any more, or all
    of them would be marked done."""
    if not open_now & known_dues(conn, int(source["id"])).keys():
        conn.execute("UPDATE raw_inputs SET status = 'ignored' WHERE source_id = ? AND status != 'ignored'",
                     [source["id"]])  # fmt: skip


def moved(conn: sqlite3.Connection, source: dict[str, Any], remotes: list[Remote], timezone: str | None) -> None:
    """A to-do moved to another list there is the one Friday has, under the id it has now: known by its own part of the
    id, or, from a service that gives a moved one a new id, as the only one there with its title and due (24 Dec, the
    audit: filing a task in TickTick, Google Tasks or To Do ticked it off here for good). What waits to go to it goes
    there too, as with reminders back under other ids (commands/reminders.py renamed)."""
    kept = rows(conn, "SELECT external_id, title, status FROM raw_inputs WHERE source_id = ?", [source["id"]])
    have, there = {r["external_id"] for r in kept}, {r.external_id for r in remotes}
    new = [r for r in remotes if r.external_id not in have]
    gone = [r for r in kept if r["external_id"] not in there]
    if not new or not gone:
        return
    dues = known_dues(conn, int(source["id"]))
    due_there = {
        r.external_id: fields_of(dataclasses.replace(r, due=local_due(r.due, timezone))).get("due") for r in new
    }
    now = only_pairs([(own_id(r["external_id"]), r["external_id"]) for r in gone],
                     [(own_id(r.external_id), r.external_id) for r in new])  # fmt: skip
    now |= only_pairs(
        [((r["title"], dues[i]), i) for r in gone if (i := r["external_id"]) in dues and i not in now],
        [((r.title, due_there[i]), i) for r in new if (i := r.external_id) not in now.values()],
    )
    for old, to in now.items():
        for table in ("raw_inputs", "source_writes"):
            conn.execute(f"UPDATE {table} SET external_id = ? WHERE source_id = ? AND external_id = ?",
                         [to, source["id"], old])  # fmt: skip


def own_id(external_id: str) -> str:
    """A to-do's own part of "<list>/<to-do>"."""
    return external_id.split("/", 1)[-1]


def only_pairs(old: list[tuple[Any, str]], new: list[tuple[Any, str]]) -> dict[str, str]:
    """Each old id with the new one of the same key, where each side has only one with it."""
    same: dict[Any, tuple[list[str], list[str]]] = {}
    for side, found in enumerate((old, new)):
        for key, external_id in found:
            same.setdefault(key, ([], []))[side].append(external_id)
    return {a[0]: b[0] for a, b in same.values() if len(a) == len(b) == 1}


def still_to_do(
    conn: sqlite3.Connection, source: dict[str, Any], connector: Any, seen: set[str]
) -> tuple[set[str], set[str]]:
    """Of the to-dos open here that this read doesn't show (`seen`: accounted for already), those open there all the
    same, no longer yours or where Friday reads; and those the service couldn't say of just now, asked again at the next
    read. Each is asked for once: said, it's done or let go of (24 Dec, the audit: an issue given to a teammate, or a
    card you were taken off, was recorded as finished by you)."""
    missing = [
        r for r in rows(conn, "SELECT id, external_id, content FROM raw_inputs WHERE source_id = ? AND "
                        "status != 'ignored' ORDER BY id", [source["id"]])
        if r["external_id"] not in seen and made_items(conn, int(r["id"]))
    ]  # fmt: skip
    away: set[str] = set()
    unanswered: set[str] = set()
    busy = False  # no use asking of the others just now
    for r in missing:
        try:
            if busy:
                unanswered.add(r["external_id"])
            elif connector.open_there(r["external_id"], r["content"] or ""):
                away.add(r["external_id"])
        except ConnectorError as error:
            log.info("%s couldn't say whether a to-do is still open: %s", source["name"], error)
            unanswered.add(r["external_id"])
            busy = error.problem in ("down", "rate", "token")
    return away, unanswered


def not_said(
    conn: sqlite3.Connection, source: dict[str, Any], connector: Connector, open_now: set[str], off: set[str]
) -> set[str]:
    """What this source brought, missing from the read without having been done: in a list you switched off, or what
    the connector says it couldn't have seen."""
    missing = known_dues(conn, int(source["id"])).keys() - open_now
    unsaid = {i for i in missing if i.split("/", 1)[0] in off}
    return unsaid | (connector.unsaid(missing - unsaid) if hasattr(connector, "unsaid") else set())


def taken_at(
    conn: sqlite3.Connection, source: dict[str, Any], connector: Connector
) -> tuple[Callable[[dict], bool], set[int]]:
    """Whether something queued to go there came after this read's answer was taken, so the read can't know of it; and
    what was waiting to go as the read began, which may go while it's under way."""
    waiting = {int(w["id"]) for w in rows(
        conn, "SELECT id FROM source_writes WHERE source_id = ? AND done_utc IS NULL", [source["id"]]
    )}  # fmt: skip
    if connector.caps.on_mac:  # the Mac app's reading, taken when it sent it; it says when it made each change
        sent = str((getattr(connector, "sent", None) or {}).get("at") or "")
        return (lambda w: max(w["created_utc"], w["done_utc"] or "") > sent), waiting
    last = one(conn, "SELECT MAX(id) AS id FROM source_writes")
    began = int((last or {}).get("id") or 0)
    return (lambda w: w["id"] > began), waiting


def settled(
    conn: sqlite3.Connection, source: dict[str, Any], open_now: set[str], unsaid: set[str],
    after: Callable[[dict], bool], now_utc: int,
) -> None:  # fmt: skip
    """What waits to go back and is so there already (you ticked it there yourself): nothing left to send or say."""
    for w in rows(conn, "SELECT * FROM source_writes WHERE source_id = ? AND done_utc IS NULL", [source["id"]]):
        if after(w) or w["external_id"] in unsaid:
            continue
        if (w["op"] == "done") != (w["external_id"] in open_now):
            conn.execute("UPDATE source_writes SET done_utc = ?, error = NULL WHERE id = ? AND done_utc IS NULL",
                         [format_utc(now_utc), w["id"]])  # fmt: skip


def given_up(conn: sqlite3.Connection, source: dict[str, Any], now_utc: int) -> str | None:
    """The words for what couldn't go back: refused MAX_TRIES times, or failing for a day; None with nothing to say.
    They stay until it's settled (23 Dec, the audit: the next good read took them away)."""
    w = one(
        conn,
        "SELECT * FROM source_writes WHERE source_id = ? AND done_utc IS NULL AND error IS NOT NULL "
        "AND (tries >= ? OR created_utc < ?) ORDER BY id DESC LIMIT 1",
        [source["id"], MAX_TRIES, format_utc(now_utc - 24 * 60)],
    )
    if w is None:
        return None
    if CONNECTORS[source["kind"]].caps.on_mac:
        return f"Couldn't change a to-do in {CONNECTORS[source['kind']].name}: {w['error']}"
    return f"Couldn't mark it {'done' if w['op'] == 'done' else 'open'} in {source['name']}: {w['error']}"


DONE_THERE = "done there"  # an input's note: the to-do was finished here because it was finished there
MOVED_THERE = "moved there"  # an input's note: its to-do goes on under another id there, which another input keeps


def goes_on(conn: sqlite3.Connection, raw_id: int, item_id: int, open_now: set[str]) -> bool:
    """Whether an item is known from another to-do of the same source too, one still open there: under a new id since it
    was moved, or two alike there that are one here. Then it isn't over because this one is."""
    found = rows(
        conn,
        "SELECT o.external_id FROM raw_inputs r JOIN raw_inputs o ON o.source_id = r.source_id AND o.id != r.id "
        "JOIN suggestions s ON s.raw_input_id = o.id WHERE r.id = ? AND ((s.status = 'accepted' AND s.item_id = ?) "
        "OR (s.status = 'superseded' AND s.duplicate_of = ?))",
        [raw_id, item_id, item_id],
    )
    return any(r["external_id"] in open_now for r in found)


def done_there(
    conn: sqlite3.Connection, source: dict[str, Any], open_now: set[str], unsaid: set[str], now_utc: int, user_id: int,
    after: Callable[[dict], bool],
) -> int:  # fmt: skip
    """To-dos no longer open there were done (or deleted) there: their suggestions withdrawn, their items done here.
    `unsaid`: this read can't say, or they were let go of. One you opened again since the read began (`after`), or whose
    reopen hasn't gone there yet, stays open: what was read is older than what you said. So does one that `goes_on`
    there. Returns how much changed here."""
    changed = 0
    for r in rows(
        conn, "SELECT id, external_id FROM raw_inputs WHERE source_id = ? AND status != 'ignored'", [source["id"]]
    ):
        if r["external_id"] in open_now or r["external_id"] in unsaid:
            continue
        said = one(conn, "SELECT * FROM source_writes WHERE source_id = ? AND external_id = ? ORDER BY id DESC LIMIT 1",
                   [source["id"], r["external_id"]])  # fmt: skip
        if said and said["op"] == "reopen" and (said["done_utc"] is None or after(said)):
            continue
        found = made_items(conn, int(r["id"]))
        items = [i for i in found if not goes_on(conn, int(r["id"]), i["id"], open_now)]
        for item in items:  # done here first: quit, or failed, in between, it's found done there again next time
            run(conn, "done", {"id": item["id"]}, now_utc=now_utc, actor=f"sync:{source['name']}", user_id=user_id,
                provisional=False)  # fmt: skip
            changed += 1
        changed += withdraw(conn, r["id"], DONE_THERE if items else MOVED_THERE if found else None)
    return changed


def opened_again(
    conn: sqlite3.Connection, source: dict[str, Any], open_now: set[str], now_utc: int, user_id: int
) -> int:
    """What the service finished here, open there again (unticked, or a completed one restored): open here again, the
    same to-do (23 Dec, the audit: it stayed done for good). One you finished yourself is yours. Returns how many."""
    opened = 0
    for r in rows(
        conn, "SELECT id, external_id FROM raw_inputs WHERE source_id = ? AND status = 'ignored' AND error = ?",
        [source["id"], DONE_THERE],
    ):  # fmt: skip
        if r["external_id"] not in open_now:
            continue
        for item in made_items(conn, int(r["id"]), status="done"):
            run(conn, "reopen", {"id": item["id"]}, now_utc=now_utc, actor=f"sync:{source['name']}", user_id=user_id,
                provisional=False)  # fmt: skip
            opened += 1
        conn.execute("UPDATE raw_inputs SET error = NULL WHERE id = ?", [r["id"]])
    return opened


def withdraw(conn: sqlite3.Connection, raw_id: int, note: str | None = None) -> int:
    """An input no longer to be read, with a `note` of why: its suggestions still waiting withdrawn; returns how
    many."""
    gone = conn.execute(
        "UPDATE suggestions SET status = 'superseded' WHERE raw_input_id = ? AND status = 'pending'", [raw_id]
    ).rowcount
    conn.execute("UPDATE raw_inputs SET status = 'ignored', error = ? WHERE id = ?", [note, raw_id])
    return gone


# In a source's config: the items Friday took out because their list was off or they weren't yours any more, to put back
HELD = "held"


def held_of(config: dict[str, Any]) -> set[int]:
    return {int(i) for i in config.get(HELD) or []}


def with_held(config: dict[str, Any], held: set[int]) -> dict[str, Any]:
    return {k: v for k, v in config.items() if k != HELD} | ({HELD: sorted(held)} if held else {})


def hold(conn: sqlite3.Connection, source_id: int, add: set[int], remove: set[int]) -> None:
    """Change the items held out, on the source's config as it is now."""
    change_config(conn, source_id, lambda config: with_held(config, (held_of(config) | add) - remove))


def brought_from(conn: sqlite3.Connection, source_id: int, items: set[int]) -> list[tuple[int, str]]:
    """Each of these items with the remote id of the to-do it was brought in from."""
    if not items:
        return []
    found = rows(
        conn,
        "SELECT DISTINCT s.item_id, r.external_id FROM suggestions s JOIN raw_inputs r ON r.id = s.raw_input_id "
        f"WHERE r.source_id = ? AND s.status = 'accepted' AND s.item_id IN ({', '.join('?' * len(items))})",
        [source_id, *sorted(items)],
    )
    return [(int(r["item_id"]), str(r["external_id"])) for r in found]


def let_go(
    conn: sqlite3.Connection, source: dict[str, Any], held: set[str], open_now: set[str], now_utc: int, user_id: int
) -> int:
    """Still open there but in a list you switched off (one moved into it there, say), or someone else's now: out of
    Friday, not done, so nothing goes back; held, to be put back once it's read again. Returns how many went,
    suggestions too."""
    gone: set[int] = set()
    withdrawn = 0
    for r in rows(
        conn, "SELECT id, external_id FROM raw_inputs WHERE source_id = ? AND status != 'ignored'", [source["id"]]
    ):
        if r["external_id"] not in held:
            continue
        items = brought(conn, int(r["id"]))  # only what it brought in: never a to-do of yours it matched
        going = [i for i in items if not goes_on(conn, int(r["id"]), i, open_now)]
        hold(conn, int(source["id"]), set(going), set())  # first, so one taken out is always one to put back
        for item in going:
            run(conn, "drop", {"id": item}, now_utc=now_utc, actor=f"sync:{source['name']}", user_id=user_id,
                provisional=False)  # fmt: skip
            gone.add(item)
        withdrawn += withdraw(conn, r["id"], MOVED_THERE if items and not going else None)
    return withdrawn + len(gone)


def put_back(
    conn: sqlite3.Connection, source: dict[str, Any], read: set[str], off: set[str], now_utc: int, user_id: int,
    for_good: bool = False,
) -> int:  # fmt: skip
    """What was let go of (dropped, not by you), read again: open once more, so the read that follows puts it in step
    (a new add would be set aside as the same as the one dropped). Its list switched on, the to-do moved back to one
    that's on, or yours again. `for_good`, from an app that shows what's open in the lists that are off too (`off`):
    one no longer open anywhere there is let go of for good, done or deleted meanwhile. Returns how many were opened
    again."""
    now = one(conn, "SELECT config FROM sources WHERE id = ?", [source["id"]])
    held = held_of(json.loads((now or {}).get("config") or "{}"))
    if not held:
        return 0
    whence = dict(brought_from(conn, int(source["id"]), held))
    back = {item for item, external in whence.items() if external in read}
    opened = 0
    for item in back:
        if (one(conn, "SELECT status FROM items WHERE id = ?", [item]) or {}).get("status") == "dropped":
            run(conn, "reopen", {"id": item}, now_utc=now_utc, actor=f"sync:{source['name']}", user_id=user_id,
                provisional=False)  # fmt: skip
            opened += 1
    over = {item for item in held if item not in whence or (for_good and whence[item] not in read | off)}
    if back or over:
        hold(conn, int(source["id"]), set(), back | over)
    return opened


def brought(conn: sqlite3.Connection, raw_id: int) -> list[int]:
    """The open items an input brought into Friday (accepted from it), as Disconnect's Remove them takes out."""
    return [
        int(r["item_id"])
        for r in rows(
            conn,
            "SELECT DISTINCT s.item_id FROM suggestions s JOIN items i ON i.id = s.item_id "
            "WHERE s.raw_input_id = ? AND s.status = 'accepted' AND i.status = 'todo'",
            [raw_id],
        )
    ]


def origins(conn: sqlite3.Connection, item_id: int) -> list[dict[str, Any]]:
    """Each connected integration an item is known from, with its id there: the one that brought it, and one whose own
    turned out to be a to-do you had (`made_items`' rule, the other way about)."""
    found = rows(
        conn,
        "SELECT DISTINCT so.id AS source_id, so.kind, r.external_id FROM suggestions s "
        "JOIN raw_inputs r ON r.id = s.raw_input_id JOIN sources so ON so.id = r.source_id "
        "WHERE so.enabled = 1 AND coalesce(r.error, '') != ? AND ((s.status = 'accepted' AND s.item_id = ?) "
        "OR (s.status = 'superseded' AND s.duplicate_of = ?)) ORDER BY so.id, r.id",
        [MOVED_THERE, item_id, item_id],
    )
    return [f for f in found if is_integration(f["kind"])]


def queue_write(
    conn: sqlite3.Connection, item_id: int, op: str, actor: str, now_utc: int, user_id: int, elsewhere: bool = False
) -> None:
    """Done or reopened in Friday: the same there, sent soon. Never what the sync itself did (it came from there).
    One waits for a to-do at a time, your last choice: an earlier one unsent is let go of (23 Dec, the audit: a done
    that failed was tried again after the reopen that followed it had gone). Let go of before it was ever tried, it
    changed nothing there, and going back needs nothing sent (opening again isn't harmless: Notion's status would go
    back to To-do). What the Mac app sends may be on its way already, so that's always sent. Said `elsewhere`, on
    another device of yours, it can have been a while, and that device may have sent it itself or have read it there:
    the app is read first, and what's so there by now isn't sent (`settled`)."""
    if actor.startswith("sync:"):
        return
    for came in origins(conn, item_id):
        caps = CONNECTORS[came["kind"]].caps
        if not caps.two_way:
            continue
        there = [came["source_id"], came["external_id"]]
        unsent = one(conn, "SELECT * FROM source_writes WHERE source_id = ? AND external_id = ? AND done_utc IS NULL "
                     "ORDER BY id DESC LIMIT 1", there)  # fmt: skip
        conn.execute("UPDATE source_writes SET done_utc = ? WHERE source_id = ? AND external_id = ? "
                     "AND done_utc IS NULL", [format_utc(now_utc), *there])  # fmt: skip
        if unsent and unsent["op"] != op and not unsent["tries"] and not unsent["error"] and not caps.on_mac:
            continue
        conn.execute(
            "INSERT INTO source_writes (user_id, source_id, external_id, item_id, op, created_utc) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [user_id, *there, item_id, op, format_utc(now_utc)],
        )
        if elsewhere:
            read_soon(conn, user_id)
        else:
            WAKE.set()


log = logging.getLogger("friday.integrations")
# Set when you ask for a read (connected, a list switched, Sync now, the Mac app's reminders): the job loop reads at
# once rather than at its next pass, so a first read, or a list switched back on, isn't up to a minute and a half away
READ_NOW = threading.Event()


def read_soon(conn: sqlite3.Connection, user_id: int) -> None:
    """Every integration read now, by the job loop, once this command has committed."""
    kv_set(conn, "integrations_now", True, user_id)
    READ_NOW.set()


WAKE = threading.Event()  # set when something is queued to go back: the sender sends it at once (your "yes", C97)
SETTLE_S = 0.5  # the command that queued it commits first; one undone at once leaves nothing to send (queue_write)


class Sender:
    """Sends done and reopen back the moment they're queued, not at the integrations job's minute (which still sends
    anything this missed). Its own thread and connection; a failure is kept for the retry, never raised."""

    def __init__(
        self,
        db_path: Any,
        clock: Callable[[], int],
        beside: Callable[[], AbstractContextManager[None]] = nullcontext,  # server/gate.py
    ):
        self.db_path, self.clock, self.beside = db_path, clock, beside
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self.loop, name="friday-integrations-sender", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.stopping.set()
        WAKE.set()
        self.thread.join(1)

    def loop(self) -> None:
        from friday.core.db import connect

        conn = connect(self.db_path)
        while not self.stopping.is_set():
            if not WAKE.wait(5):
                continue
            WAKE.clear()
            if self.stopping.wait(SETTLE_S):
                break
            try:
                with self.beside():
                    send_writes(conn, self.clock())
            except Exception:  # a bad write mustn't stop the sender; the job's minute tries again
                log.exception("sending to integrations")
        conn.close()


SENDING = threading.Lock()  # the sender and the integrations job send one at a time


def send_writes(
    conn: sqlite3.Connection, now_utc: int, make: Callable[[dict[str, Any]], Connector] = connector_for
) -> int:
    """What waits to go back, oldest first, each to its integration; a failure is kept and retried, then said. One
    sending at a time: the sender and the job's minute each read what waits on their own connection, and one still
    sending a done when the other began sent it again, after a reopen made meanwhile (done there, open here)."""
    with SENDING:
        return send_waiting(conn, now_utc, make)


def send_waiting(conn: sqlite3.Connection, now_utc: int, make: Callable[[dict[str, Any]], Connector]) -> int:
    sent = 0
    for w in rows(
        conn,
        "SELECT w.*, s.kind, s.config, s.name FROM source_writes w JOIN sources s ON s.id = w.source_id "
        "WHERE w.done_utc IS NULL AND w.tries < ? AND s.enabled = 1 ORDER BY w.id",
        [MAX_TRIES],
    ):
        if CONNECTORS[w["kind"]].caps.on_mac:
            continue  # the Mac app sends these (reminder_writes)
        # Taken before it's sent: an Undo meanwhile sees it may have gone, and one it let go of already isn't sent
        if not conn.execute("UPDATE source_writes SET tries = tries + 1 WHERE id = ? AND done_utc IS NULL",
                            [w["id"]]).rowcount:  # fmt: skip
            continue
        source = {"id": w["source_id"], "kind": w["kind"], "config": w["config"], "name": w["name"]}
        try:
            make(source).write(w["external_id"], w["op"])
        except Exception as error:  # one that can't go mustn't hold up the others, whatever it raised
            said = str(error)
            if not isinstance(error, ConnectorError):
                log.exception("sending to %s", w["name"])
                said = f"Friday couldn't send it ({type(error).__name__})"
            # The service out of reach, or asking to slow down, is no word on this one: it waits, however long (23
            # Dec, the audit: five minutes offline used up its tries, and a done was never sent)
            waits = isinstance(error, ConnectorError) and error.problem in ("down", "rate")
            conn.execute("UPDATE source_writes SET tries = tries - ?, error = ? WHERE id = ?", [waits, said, w["id"]])
            if (words := given_up(conn, source, now_utc)) is not None:
                conn.execute("UPDATE sources SET last_error = ? WHERE id = ?", [words, w["source_id"]])
            continue
        conn.execute("UPDATE source_writes SET done_utc = ?, error = NULL WHERE id = ?", [format_utc(now_utc), w["id"]])
        sent += 1
    return sent


def due_now(source: dict[str, Any], now_utc: int, asked: bool) -> bool:
    """Read now: asked to (Sync now, just connected), or POLL_MIN since the last read."""
    if asked or not source["last_sync_utc"]:
        return True
    return now_utc - parse_utc(source["last_sync_utc"]) >= POLL_MIN


def sync_all(
    conn: sqlite3.Connection,
    settings: dict,
    now_utc: int,
    user_id: int = 1,
    asked: bool = False,
    make: Callable[[dict[str, Any]], Connector] = connector_for,
) -> int:
    """Every connected integration that's due, then what waits to go back; returns how much the reads changed here."""
    made = 0
    for s in rows(conn, "SELECT id FROM sources WHERE user_id = ? AND enabled = 1", [user_id]):
        # as it is now, not as it was before the ones ahead of it were read: a list switched off meanwhile
        source = one(conn, "SELECT * FROM sources WHERE id = ? AND enabled = 1", [s["id"]])
        if not (source and is_integration(source["kind"]) and due_now(source, now_utc, asked)):
            continue
        # One that can't be read (its token gone, a bug on an answer) is said on its own box; it raised out of the
        # whole sync, and every integration after it, and all that waits to go back, waited behind it.
        try:
            made += sync_source(conn, source, make(source), settings, now_utc, user_id)
        except ConnectorError as error:
            failed(conn, source, str(error), now_utc, error.problem)
            if DETAILS in str(error):  # the words point to Diagnose: what's behind them is there
                cause = error.__cause__ or error.__context__
                problems.note(conn, user_id, now_utc, source["name"], str(error).split(";")[0],
                              problems.detail_of(cause) if cause else str(error))  # fmt: skip
        except Exception as error:
            log.exception("reading %s", source["name"])
            failed(conn, source, f"Friday couldn't read {source['name']} ({type(error).__name__}): it tries again "
                   "shortly; if this stays, the details are in Settings → Advanced → Diagnose", now_utc)  # fmt: skip
            # the details the words point to (3 Dec: they went only to the server's log, and Diagnose wasn't there)
            problems.note(conn, user_id, now_utc, source["name"], f"Friday couldn't read {source['name']}",
                          problems.detail_of(error))  # fmt: skip
    send_writes(conn, now_utc, make)
    return made
