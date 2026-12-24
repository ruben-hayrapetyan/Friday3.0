"""Connecting, setting and disconnecting integrations (C96): Todoist and the others that follow. A token is checked
with the service before anything is kept, and kept only in secrets.toml (these commands aren't logged); the first
read waits in the Inbox to be reviewed together unless you choose otherwise (the setting shows once connected);
disconnecting asks whether what it brought in stays (your answer, 10 Nov). One with lists (Notion's databases, C101)
has a switch for each; one switched off asks the same of what that list brought in."""

import json
import re
import sqlite3
import time
from typing import Any

from friday.api.commands import (
    ArrivalInput,
    Connected,
    ConnectInput,
    ConnectOutput,
    DisconnectInput,
    ListSetInput,
    ListsInput,
    SignInInput,
    SignInOut,
    TodoListOut,
    TokenPageInput,
    TokenPageOut,
)
from friday.api.types import Empty
from friday.commands.gmail_app import switch_on
from friday.commands.mail import leave_unread
from friday.commands.registry import Ctx, command, query
from friday.commands.suggesting import made_items
from friday.core.db import one, rows
from friday.core.items import FieldError
from friday.integrations import oauth, outlook, sync
from friday.integrations.base import ConnectorError
from friday.planner.store import kv_get, kv_set, load_settings


@command("integration_connect", logged=False)  # a token is never logged
def integration_connect(ctx: Ctx, inp: ConnectInput) -> ConnectOutput:
    if not sync.is_integration(inp.kind):
        raise FieldError("kind", f"Friday doesn't connect to “{inp.kind}”")
    make = sync.CONNECTORS[inp.kind]
    if make.caps.on_mac:  # one Mac has one of each: connected again, it's the one there is (23 Dec, the audit: pressed
        # twice, a second one, and what you finished was ticked by neither)
        one_there = "SELECT id FROM sources WHERE user_id = ? AND kind = ? AND enabled = 1 ORDER BY id LIMIT 1"
        have = one(ctx.conn, one_there, [ctx.user_id, inp.kind])
        if have:
            return ConnectOutput(message=f"{make.name} is connected", source=connected(ctx, have["id"]))
    wanted = getattr(make, "fields", ())
    given = {k: v.strip() for k, v in inp.fields.items() if k in wanted}
    typed_plainly(inp.token, "token")
    try:
        connector = make(inp.token, given, sync.TRANSPORTS.get(inp.kind))
        account = connector.check()
    except ConnectorError as error:
        raise FieldError("token", str(error)) from error
    given |= getattr(connector, "kept", {})  # as the connector reads them (Jira's site as its address)
    source_id = add_source(ctx.conn, ctx.user_id, inp.kind, inp.token, given, account)
    said = f"{make.name} connected ({account}): its to-dos come to your Inbox within the minute, to review together"
    if make.caps.on_mac:  # Apple Reminders: the Mac app reads them, once macOS lets it
        said = f"{make.name} connected: Friday's Mac app reads them once you allow it (macOS asks)"
    return ConnectOutput(message=said, source=connected(ctx, source_id))


def typed_plainly(secret: str, field: str) -> None:
    """A token or password that can't be one: with dots or accents in it (23 Dec, the audit: one copied while it
    showed as dots was "Something went wrong inside Friday (UnicodeEncodeError)")."""
    if not secret.strip().isascii():
        said = "has characters none of them have (dots, or an accent): show it first, then copy it again"
        raise FieldError(field, f"That {field} {said}")


def needs_token(kind: str, config: dict, source_id: int) -> bool:
    """Connected with a token of its own (not on the Mac, not riding a Google sign-in), and that token is gone (a
    disconnect undone, 24 Nov) or was refused when it was last read (run out, taken back: 23 Dec, the audit). Rows
    from before `own_token` was kept: every kind but Google Tasks has one."""
    own = config.get("own_token", kind != "google_tasks") and not sync.CONNECTORS[kind].caps.on_mac
    return bool(own) and (config.get("problem") == "token" or not sync.token_of(source_id))


def account_of(said: str) -> str:
    """The account in what a connector's check said, without what it counted ("Acme, 3 to-do lists: choose…")."""
    return re.split(r", (?:\d+ (?:to-do )?lists?\b|with no )", said)[0]


def same_account(old: dict, account: str, given: dict[str, str]) -> bool | None:
    """Whether a source's account is the one just signed in to; None: the service doesn't say whose it is ("your
    Todoist")."""
    was, now = account_of(str(old.get("account") or "")), account_of(account)
    if (was and was != now) or any(old.get(k, v) != v for k, v in given.items() if k != "account"):
        return False
    return None if not was or now.startswith("your ") else True


def add_source(
    conn: sqlite3.Connection, user_id: int, kind: str, token: str, given: dict[str, str], account: str
) -> int:
    """A connected integration's row, its token kept in secrets.toml (none for one on the Mac), read in the minute."""
    make = sync.CONNECTORS[kind]
    # signing in again where the token was lost or refused (a disconnect undone, 24 Nov; run out or taken back, 23
    # Dec), or to one you disconnected: that same row gets the token, and what it brought stays linked to it, not to
    # a second one whose first to-dos never go back
    found = [r | {"config": json.loads(r["config"] or "{}")} for r in rows(
        conn, "SELECT id, enabled, config FROM sources WHERE user_id = ? AND kind = ? ORDER BY enabled DESC, id DESC",
        [user_id, kind])]  # fmt: skip
    for r in found:
        same = same_account(r["config"], account, given)
        if same is not False and (not r["enabled"] or needs_token(kind, r["config"], int(r["id"]))):
            return connect_again(conn, user_id, kind, token, {"account": account} | given, r, bool(same))
    taken = {r["name"] for r in rows(conn, "SELECT name FROM sources WHERE kind = ?", [kind])}
    name = next(n for n in [make.name, *(f"{make.name} {i}" for i in range(2, 99))] if n not in taken)
    arrival = getattr(make, "arrival", "inbox_first")
    cursor = conn.execute(
        "INSERT INTO sources (user_id, kind, name, config, trusted) VALUES (?, ?, ?, ?, 0)",
        [
            user_id,
            kind,
            name,
            json.dumps({"arrival": arrival, "account": account, "own_token": bool(token.strip())} | given),
        ],
    )
    source_id = int(cursor.lastrowid or 0)
    if not make.caps.on_mac:  # Apple Reminders has no token: macOS asks instead
        sync.keep_token(source_id, kind, token)
    sync.read_soon(conn, user_id)
    return source_id


def connect_again(
    conn: sqlite3.Connection, user_id: int, kind: str, token: str, given: dict[str, str], row: dict, same: bool
) -> int:
    """A source's own row, signed in to again, its choices kept. Where the service doesn't say whose account it is
    (`same` False), its next read settles it (`sync.if_another_account`)."""
    source_id, old = int(row["id"]), row["config"]
    config = {k: v for k, v in old.items() if k not in ("problem", sync.REFUSED)} | {"own_token": bool(token.strip())}
    config |= given
    if not same:
        config["unsure"] = True
    if not row["enabled"]:  # one you disconnected: as new, its first read reviewed together
        config["arrival"] = getattr(sync.CONNECTORS[kind], "arrival", "inbox_first")
        config.pop("synced", None)
        # what isn't open here any more is read afresh, not taken as seen
        for r in rows(conn, "SELECT id FROM raw_inputs WHERE source_id = ? AND status != 'ignored'", [source_id]):
            if not made_items(conn, int(r["id"])):
                conn.execute("UPDATE raw_inputs SET status = 'ignored' WHERE id = ?", [r["id"]])
    conn.execute("UPDATE sources SET config = ?, enabled = 1, last_error = NULL, failures = 0, last_sync_utc = NULL "
                 "WHERE id = ?", [json.dumps(config), source_id])  # fmt: skip
    conn.execute("UPDATE source_writes SET tries = 0 WHERE source_id = ? AND done_utc IS NULL", [source_id])
    if sync.CONNECTORS[kind].caps.on_mac:  # what the Mac app sent before you disconnected isn't what's there now
        conn.execute("DELETE FROM kv WHERE user_id = ? AND key = ?", [user_id, sync.CONNECTORS[kind].kv])
    else:
        sync.keep_token(source_id, kind, token)
    sync.read_soon(conn, user_id)
    return source_id


LOOPBACK = re.compile(r"^http://(127\.0\.0\.1|localhost):\d{2,5}$")


@command("integration_sign_in", logged=False)  # nothing to undo: the service's page opens, nothing changes yet
def integration_sign_in(ctx: Ctx, inp: SignInInput) -> SignInOut:
    """The service's own sign-in page, for one connected by signing in (Microsoft, TickTick, Slack): open it, allow
    Friday, and the page sends you back here (/oauth/callback), which connects it."""
    make = signs_in().get(inp.kind)
    provider = getattr(make, "provider", None)
    if provider is None:
        raise FieldError("kind", f"{inp.kind} isn't connected by signing in")
    if not LOOPBACK.match(inp.origin):
        raise FieldError("origin", "Sign in from Friday on this Mac")
    wanted = getattr(make, "fields", ())
    given = {k: v.strip() for k, v in inp.fields.items() if k in wanted} | {"_user": str(ctx.user_id)}
    try:
        return SignInOut(url=oauth.begin(provider, f"{inp.origin}/oauth/callback", given))
    except ConnectorError as error:
        raise FieldError("kind", str(error)) from error


def signs_in() -> dict[str, Any]:
    """What's connected by signing in, by kind: integrations (Microsoft To Do…) and mailboxes (Outlook)."""
    return {k: c for k, c in sync.CONNECTORS.items() if hasattr(c, "provider")} | {
        outlook.OUTLOOK.kind: outlook.GraphMailService
    }


def signed_in(conn: sqlite3.Connection, state: str, code: str | None, error: str | None) -> tuple[bool, str]:
    """The service sent your browser back (GET /oauth/callback): connected, or why not, in words for the page."""
    if error or not code:
        with oauth.LOCK:
            pending = oauth.PENDING.pop(state, None)
        name = pending.provider.name if pending else "The service"
        return False, f"{name} didn't connect: {'you said no' if error == 'access_denied' else error or 'no answer'}"
    try:
        pending, token = oauth.finish(state, code)
        kind = pending.provider.kind
        given = {k: v for k, v in pending.fields.items() if not k.startswith("_")}
        connector = signs_in()[kind](token, given, sync.TRANSPORTS.get(kind))
        account = connector.check()
    except ConnectorError as error:
        return False, str(error)
    user_id = int(pending.fields.get("_user", 1))
    if getattr(connector, "mail", False):  # a mailbox (Outlook): read as the others are, a mail source of its own
        outlook.keep(account, token)
        if not load_settings(conn, user_id)["gmail"].enabled:  # the mail settings every mailbox shares
            gmail = load_settings(conn, user_id)["gmail"].model_dump() | {"enabled": True}
            run(conn, "settings_set", {"key": "gmail", "value": gmail}, now_utc=int(time.time() // 60),
                actor="you", user_id=user_id, provisional=False)  # fmt: skip
        switch_on(conn, user_id, "mail", account)
        kv_set(conn, "sync_now", True, user_id)
        conn.commit()
        return True, f"Friday reads {account}'s new mail from now on. You can close this tab and go back to Friday."
    add_source(conn, user_id, kind, token, given | getattr(connector, "kept", {}), account)
    conn.commit()
    return (
        True,
        f"Friday is connected to {pending.provider.name} ({account}). You can close this tab and go back to Friday.",
    )


@command("integration_set")
def integration_set(ctx: Ctx, inp: ArrivalInput) -> Connected:
    source = require(ctx, inp.id)
    config = json.loads(source["config"] or "{}") | {"arrival": inp.arrival}
    ctx.db.update("sources", {"id": inp.id}, {"config": json.dumps(config)})
    return connected(ctx, inp.id)


@command("integration_disconnect", affects_plan=True)
def integration_disconnect(ctx: Ctx, inp: DisconnectInput) -> Connected:
    source = require(ctx, inp.id)
    config = json.loads(source["config"] or "{}")
    if not inp.keep:
        from friday.api.commands import ItemRef
        from friday.commands.items import drop  # in this command's own transaction, so one undo brings them back

        gone = made(ctx, inp.id)
        for item in gone:
            drop(ctx, ItemRef(id=item))
        config = removed_with_it(config, gone)
    # what it still offers in the Inbox goes with it, kept or removed (23 Dec, the audit: it stayed, from nowhere)
    let_go(ctx, rows(ctx.conn, "SELECT DISTINCT r.id FROM raw_inputs r JOIN suggestions s ON s.raw_input_id = r.id "
                     "WHERE r.source_id = ? AND s.status = 'pending'", [inp.id]))  # fmt: skip
    ctx.db.update("sources", {"id": inp.id}, {"enabled": 0, "config": json.dumps(config)})
    leave_unread(ctx, inp.id, "Disconnected before this was read")
    # what waited to go there won't; an undo has it wait again (24 Dec, the audit: a tick made offline never went)
    for w in rows(ctx.conn, "SELECT id FROM source_writes WHERE source_id = ? AND done_utc IS NULL", [inp.id]):
        ctx.db.update("source_writes", {"id": w["id"]}, {"done_utc": ctx.now_text})
    sync.forget_token(int(source["id"]))
    return connected(ctx, inp.id)


def removed_with_it(config: dict[str, Any], items: list[int]) -> dict[str, Any]:
    """A source's config with the items you had Friday take out as it, or one of its lists, went: not things you
    deleted, so brought in again they're offered again (duplicates.candidates)."""
    return config | {"removed": sorted({*(config.get("removed") or []), *items})} if items else config


@query("integration_token_page")
def integration_token_page(ctx: Ctx, inp: TokenPageInput) -> TokenPageOut:
    """Where the service gives you a token for this copy of Friday (Trello's Allow page carries Friday's app key)."""
    if not sync.is_integration(inp.kind) and inp.kind not in signs_in():
        raise FieldError("kind", f"Friday doesn't connect to “{inp.kind}”")
    make = signs_in().get(inp.kind) or sync.CONNECTORS[inp.kind]
    page = getattr(make, "token_page", None)
    url = page() if page else None
    provider = getattr(make, "provider", None)
    return TokenPageOut(url=url, ready=provider.ready() if provider else not page or url is not None)


@query("integration_lists")
def integration_lists(ctx: Ctx, inp: ListsInput) -> list[TodoListOut]:
    """The service's to-do lists, asked of it now, each with whether it's read and what it brought in (Apple
    Reminders': as the Mac app last sent them)."""
    source = require(ctx, inp.id)
    connector = reading(ctx, source)
    if not connector.caps.lists:
        raise FieldError("id", f"{source['name']} has no lists to choose from")
    try:
        found = connector.lists()
    except ConnectorError as error:
        raise FieldError("id", str(error)) from error
    return [TodoListOut(id=t.id, name=t.name, on=connector.on(t), team=t.team,
                        made=len(made(ctx, inp.id, t.id, members(connector, t.id)))) for t in found]  # fmt: skip


@command("integration_list_set", affects_plan=True)
def integration_list_set(ctx: Ctx, inp: ListSetInput) -> Connected:
    """Read one of its lists, or not. Off, its to-dos are no longer kept in step: kept as they are, or dropped.
    Apple Reminders' are always dropped (your answer, 13 Nov), and back at once when the list is switched on again
    (those still open in it), then in step with Reminders at its next read."""
    from friday.api.commands import ItemRef
    from friday.commands.items import drop, set_status

    source = require(ctx, inp.id)
    caps = sync.CONNECTORS[source["kind"]].caps
    if not caps.lists:
        raise FieldError("id", f"{source['name']} has no lists to choose from")
    connector = reading(ctx, source) if caps.on_mac else None  # Notion's lists needn't be asked of Notion here
    config = json.loads(source["config"] or "{}")
    config["lists"] = (config.get("lists") or {}) | {inp.list: inp.on}
    held = sync.held_of(config)
    within = members(connector, inp.list)
    if connector is not None and caps.off_removes:  # its name too: the same list back under a new id keeps your choice
        name = next((t.name for t in connector.lists() if t.id == inp.list), None)
        if name is not None:
            config["list_names"] = (config.get("list_names") or {}) | {inp.list: name}
    if inp.on and not caps.off_removes:
        # Kept in step again, so what was finished there meanwhile is finished here (24 Dec, the audit: it stayed
        # planned for good). Not part of an undo: with its list off, the sync leaves it alone.
        for r in of_list(ctx, inp.id, inp.list, within, "= 'ignored'"):
            if made_items(ctx.conn, int(r["id"])):
                ctx.conn.execute("UPDATE raw_inputs SET status = 'extracted' WHERE id = ?", [r["id"]])
    if inp.on and caps.off_removes:
        back = [i for i, external in sync.brought_from(ctx.conn, inp.id, held) if external in (within or set())]
        for item in back:
            if require_status(ctx, item) == "dropped":
                set_status(ctx, item, "todo")
        held -= set(back)
    if not inp.on:
        if not inp.keep or caps.off_removes:
            gone = made(ctx, inp.id, inp.list, within)
            for item in gone:
                drop(ctx, ItemRef(id=item))
            if caps.off_removes:
                held |= set(gone)
            else:
                config = removed_with_it(config, gone)
        # let go: not taken as done when it isn't read (read again, switched back on, it's in step again)
        let_go(ctx, of_list(ctx, inp.id, inp.list, within))
    ctx.db.update("sources", {"id": inp.id}, {"config": json.dumps(sync.with_held(config, held))})
    sync.read_soon(ctx.conn, ctx.user_id)
    return connected(ctx, inp.id)


def let_go(ctx: Ctx, inputs: list[dict]) -> None:
    """These no longer kept in step, their suggestions out of the Inbox; an undo brings them back."""
    for r in inputs:
        for pending in rows(ctx.conn, "SELECT id FROM suggestions WHERE raw_input_id = ? AND status = 'pending'",
                            [r["id"]]):  # fmt: skip
            ctx.db.update("suggestions", {"id": pending["id"]}, {"status": "superseded"})
        ctx.db.update("raw_inputs", {"id": r["id"]}, {"status": "ignored"})


def require_status(ctx: Ctx, item_id: int) -> str | None:
    found = one(ctx.conn, "SELECT status FROM items WHERE id = ? AND user_id = ?", [item_id, ctx.user_id])
    return found["status"] if found else None


def reading(ctx: Ctx, source: dict) -> Any:
    """The source's connector, with what the Mac app last sent loaded for one it feeds (Apple Reminders)."""
    connector = sync.connector_for(source)
    if hasattr(connector, "load"):
        connector.load(ctx.conn, ctx.user_id)
    return connector


def members(connector: Any, list_id: str) -> set[str] | None:
    """The to-dos in one of its lists, by id, for a service whose ids don't say their list (Reminders); None: they
    do ("<list>/<to-do>", Notion's)."""
    return connector.members(list_id) if connector is not None and hasattr(connector, "members") else None


def in_list(list_id: str | None, within: set[str] | None) -> tuple[str, list[Any]]:
    """SQL (on raw_inputs as r) for the to-dos of one list, and its values."""
    if within is not None:
        return f" AND r.external_id IN ({', '.join('?' * len(within))})", sorted(within)
    return " AND r.external_id LIKE ?", [f"{list_id}/%" if list_id else "%"]


def of_list(
    ctx: Ctx, source_id: int, list_id: str, within: set[str] | None, status: str = "!= 'ignored'"
) -> list[dict]:
    """What one of its lists brought, still kept in step (or, `status`, no longer)."""
    where, values = in_list(list_id, within)
    return rows(ctx.conn, f"SELECT r.id FROM raw_inputs r WHERE r.source_id = ? AND r.status {status}{where}",
                [source_id, *values])  # fmt: skip


@query("integrations")
def integrations(ctx: Ctx, inp: Empty) -> list[Connected]:
    """Integrations connected now."""
    found = rows(ctx.conn, "SELECT id, kind FROM sources WHERE user_id = ? AND enabled = 1", [ctx.user_id])
    return [connected(ctx, int(r["id"])) for r in found if sync.is_integration(r["kind"])]


def require(ctx: Ctx, source_id: int) -> dict:
    found = one(ctx.conn, "SELECT * FROM sources WHERE id = ? AND user_id = ?", [source_id, ctx.user_id])
    if not found or not sync.is_integration(found["kind"]):
        raise FieldError("id", "That integration isn't connected")
    return found


def made(ctx: Ctx, source_id: int, in_list_id: str | None = None, within: set[str] | None = None) -> list[int]:
    """The open items it brought in (from one of its lists: by its ids' prefix, or `within`, the ids in it)."""
    where, values = in_list(in_list_id, within)
    return [
        int(r["id"])
        for r in rows(
            ctx.conn,
            "SELECT DISTINCT i.id FROM raw_inputs r JOIN suggestions s ON s.raw_input_id = r.id "
            f"JOIN items i ON i.id = s.item_id WHERE r.source_id = ? AND s.status = 'accepted' AND i.status = 'todo'"
            f"{where}",
            [source_id, *values],
        )
    ]


def connected(ctx: Ctx, source_id: int) -> Connected:
    s = one(ctx.conn, "SELECT * FROM sources WHERE id = ?", [source_id])
    assert s is not None
    config = json.loads(s["config"] or "{}")
    make = sync.CONNECTORS[s["kind"]]
    # one the Mac app reads: when it last did, not when Friday looked at that (24 Dec, the audit: "Read 9:10" of what
    # was read before macOS stopped it)
    sent = kv_get(ctx.conn, make.kv, None, ctx.user_id) if make.caps.on_mac else None
    read = (sent or {}).get("at") if make.caps.on_mac else s["last_sync_utc"]
    return Connected(
        id=source_id,
        kind=s["kind"],
        name=s["name"],
        arrival=config.get("arrival", "inbox_first"),
        two_way=make.caps.two_way,
        last_sync=ctx.local(read) if read else None,
        last_error=s["last_error"],
        made=len(made(ctx, source_id)),
        waiting=waiting(ctx, source_id),
        lists=make.caps.lists,
        off_removes=make.caps.off_removes,
        reading=not config.get("synced") and not s["last_error"],
        signs_in=hasattr(make, "provider"),
        # a disconnect forgets the token and Undo can't bring a secret back (24 Nov), or the service refused it: the
        # row asks to sign in again
        needs_sign_in=needs_token(s["kind"], config, source_id),
    )


def waiting(ctx: Ctx, source_id: int) -> int:
    found = one(
        ctx.conn,
        "SELECT COUNT(*) AS n FROM suggestions s JOIN raw_inputs r ON r.id = s.raw_input_id "
        "WHERE r.source_id = ? AND s.status = 'pending'",
        [source_id],
    )
    return int(found["n"]) if found else 0
