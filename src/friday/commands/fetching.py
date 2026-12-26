"""The sync job (DESIGN §22.1–22.6): read the sources that are due, store what is new, and turn it into
suggestions. Feeds and Google calendars go through fixed rules (`ingest/ics.py`); documents and mail
(`commands/mail.py`) through the LLM (`ingest/extract.py`) within the day's budget. A trusted source's fixed
events go straight in, as `sync:<source>`, logged and undoable; so does dropping one that disappeared or that you
declined. The server's job loop runs this every minute; the simulator may too.
"""

import json
import sqlite3
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from friday.commands import ahead
from friday.commands.ai_command import AiCommand
from friday.commands.duplicates import set_aside_waiting
from friday.commands.inbox import record_spend, spend
from friday.commands.mail import MAIL_KINDS, read_mail, switched_off
from friday.commands.places import plan_calendars
from friday.commands.series import keep_calendar_rules
from friday.commands.suggesting import suggest, take, write_raw
from friday.commands.underway import ids_on_the_way
from friday.core import linux_app
from friday.core.db import one, rows
from friday.core.integrations import GcalSettings
from friday.core.plain import OFFLINE, SIGN_IN_GONE, kept, once, out_of_credit, status_of
from friday.core.settings import minutes_of, to_json
from friday.core.time import format_local, format_utc, parse_utc, planning_date, to_local
from friday.ingest import extract, ics, llm
from friday.ingest.ics import Found
from friday.integrations import canvas, outlook
from friday.planner.store import another_ai, area_names, kv_get, kv_set, load_settings, settings_version
from friday.sync import gcal, google_auth, imap_any, imap_mail

Fetch = Callable[[str], str]
FAILURES_FOR_BANNER = 3


def sync(
    conn: sqlite3.Connection,
    now_utc: int,
    user_id: int = 1,
    fetch: Fetch = ics.fetch,
    client: Any | None = None,
    folder: Path | None = None,
    google: Any | None = None,
    mail: Any | None = None,
) -> int:
    """Read what is due and extract what is new; returns how many suggestions were made. `folder` holds the
    Google token; `google` and `mail` are the Calendar and Gmail APIs (made from the token when not given)."""
    settings = load_settings(conn, user_id)
    if settings["time"].timezone is None:
        return 0
    feeds_from_config(conn, settings, user_id)
    # What you uploaded first: you're waiting on it (30 Oct: a syllabus uploaded in setup waited five minutes behind
    # a new user's first read of every calendar on the Mac).
    forced = kv_get(conn, "sync_now", None, user_id) is not None
    if forced:  # you asked, so the AI's command is asked too, though it didn't answer minutes ago
        # Only the asking seen here is over: one saved since waits for the next pass (24 Dec, the audit: "Syncing within
        # a minute" was thrown away).
        conn.execute("DELETE FROM kv WHERE user_id = ? AND key = 'sync_now'", [user_id])
        AiCommand(conn, user_id).ask_now()
    made = extract_pending(conn, settings, now_utc, user_id, client, kinds=("upload",))
    for source in rows(conn, "SELECT * FROM sources WHERE user_id = ? AND enabled = 1 AND kind = 'ics'", [user_id]):
        last = parse_utc(source["last_sync_utc"]) if source["last_sync_utc"] else None
        if forced or last is None or now_utc - last >= settings["ingest"].poll_min:
            made += as_chosen(
                conn, source["id"], user_id, lambda s, now: read_feed(conn, s, now, now_utc, user_id, fetch, client)
            )
    if forced or due(conn, "gcal", settings, now_utc, user_id):
        calendar_apis = google_auth.per_account(google, folder, google_auth.calendar)

        def calendars() -> int:
            return read_calendars(conn, settings, now_utc, user_id, calendar_apis, client, folder)

        made += guarded(conn, "gcal", now_utc, user_id, calendars) if calendar_apis else 0
    if forced or kv_get(conn, "mac_sync_now", None, user_id) is not None:
        conn.execute("DELETE FROM kv WHERE user_id = ? AND key = 'mac_sync_now'", [user_id])
        made += read_mac(conn, settings, now_utc, user_id, client)
    read_mailboxes(conn, settings, now_utc, user_id, mail, folder, forced)
    made += extract_pending(conn, settings, now_utc, user_id, client)
    # What waits is checked again each pass, read or not: something you added since may be what it proposes.
    set_aside_waiting(conn, settings, user_id, now_utc, write_raw(conn))
    return made


def read_mailboxes(
    conn: sqlite3.Connection,
    settings: dict,
    now_utc: int,
    user_id: int,
    mail: Any | None,
    folder: Path | None,
    forced: bool,
) -> None:
    """Each mailbox that's due into a source of its own; one failing leaves the others, and so does one removed while
    they're read (each is asked for again just before its turn: 23 Dec, the audit, Remove was undone by the reading
    under way). "Read my Gmail" is Google's connection's alone: the others are read until you remove them (as the
    audit found, it stopped them all while their boxes said Reading)."""
    google = google_auth.per_account(mail, folder, google_auth.gmail, (google_auth.GMAIL_SCOPE,))
    on = settings["gmail"].enabled
    every = settings["ingest"].poll_min

    def wanted(account: str, kind: str = "gmail") -> bool:
        return forced or mailbox_due(conn, user_id, kind, account, now_utc, every)

    # Each Google account that lets Friday read its mail
    for account, api in google.items() if on else ():
        if not wanted(account):
            continue
        if mail is not None or folder is None or account in google_auth.tokens(folder):
            read_mail(conn, settings, now_utc, user_id, api, account)
    if mail is not None:
        return
    # Each Gmail read with an app password (8 Nov): no Google Cloud project, so anyone's.
    for address, password in imap_mail.accounts().items():
        if (on and address in google) or not wanted(address) or address not in imap_mail.accounts():
            continue
        service = imap_mail.ImapService(address, password)
        try:
            read_mail(conn, settings, now_utc, user_id, lambda s=service: s, address)
        finally:
            service.close()
    # Outlook by Microsoft's sign-in (C109), each a source of its own; renewed tokens kept again
    for box in outlook.accounts():
        if not wanted(box.address, "mail") or box.address not in {b.address for b in outlook.accounts()}:
            continue
        keep = lambda token, a=box.address: outlook.renewed(a, token)  # noqa: E731
        today = planning_date(now_utc, settings["time"].timezone, minutes_of(settings["time"].day_start))
        load = lambda a=box.address: next((b.tokens for b in outlook.accounts() if b.address == a), "")  # noqa: E731
        graph = outlook.GraphMailService(box.tokens, {"_keep": keep, "_load": load}, today=today)
        read_mail(conn, settings, now_utc, user_id, lambda s=graph: s, box.address, "mail", outlook.NAME)
    # iCloud Mail, Yahoo, Fastmail and other mail by app password (C99), each a source of its own
    for box in imap_any.accounts():
        if not wanted(box.address, "mail") or box.address not in {b.address for b in imap_any.accounts()}:
            continue
        other = imap_any.AnyImapService(box.provider, box.address, box.password, box.host)
        label = imap_any.PROVIDERS[box.provider].name
        try:
            read_mail(conn, settings, now_utc, user_id, lambda s=other: s, box.address, "mail", label)
        finally:
            other.close()


def mailbox_due(conn: sqlite3.Connection, user_id: int, kind: str, account: str, now_utc: int, every: int) -> bool:
    """Whether one mailbox is read now: never read yet, back, asked for again, or `every` minutes since. Each by its
    own source (23 Dec, the audit: other mail was read every minute, as only Gmail's sources were looked at)."""
    for source in rows(conn, "SELECT * FROM sources WHERE user_id = ? AND kind = ?", [user_id, kind]):
        config = json.loads(source["config"] or "{}")
        if config.get("account", google_auth.LEGACY) == account:
            last, back = source["last_sync_utc"], bool(config.get("account_removed"))
            return back or bool(source["enabled"] and (last is None or now_utc - parse_utc(last) >= every))
    return True


def due(conn: sqlite3.Connection, kind: str, settings: dict, now_utc: int, user_id: int) -> bool:
    found = one(  # a source switched off (or a removed account's) isn't read, so it doesn't make the rest due
        conn,
        "SELECT MIN(last_sync_utc) AS at, COUNT(*) > COUNT(last_sync_utc) AS unread FROM sources "
        "WHERE user_id = ? AND kind = ? AND enabled = 1",
        [user_id, kind],
    )
    at = found["at"] if found else None
    # one not read yet (new, or asked to read again) makes them due, though another was read a minute ago
    return at is None or bool(found and found["unread"]) or now_utc - parse_utc(at) >= settings["ingest"].poll_min


def as_chosen(
    conn: sqlite3.Connection, source_id: int, user_id: int, read: Callable[[dict[str, Any], dict[str, Any]], int]
) -> int:
    """One calendar read by what you've chosen for it now, not when the sync began: a first reading takes minutes, which
    is when its kind and all-day events are set. Changed while it's read itself, what it brought that you haven't
    answered is read again at the next pass (24 Dec, the audit: kept as read the old way, it never changed again)."""
    on = "SELECT * FROM sources WHERE id = ? AND enabled = 1"
    source, settings = one(conn, on, [source_id]), load_settings(conn, user_id)
    if source is None:
        return 0
    made = read(source, settings)
    now = one(conn, on, [source_id])
    if now is not None and chosen(now, load_settings(conn, user_id)) != chosen(source, settings):
        conn.execute(
            "UPDATE raw_inputs SET content_hash = '' WHERE source_id = ? AND NOT EXISTS (SELECT 1 FROM suggestions s "
            "WHERE s.raw_input_id = raw_inputs.id AND s.status IN ('accepted', 'rejected'))",
            [source_id],
        )
        kv_set(conn, "sync_now", True, user_id)
    return made


def chosen(source: dict[str, Any], settings: dict[str, Any]) -> tuple[Any, ...]:
    """What decides how a calendar's events are read."""
    config = json.loads(source["config"] or "{}")
    patterns = [config.get(k) for k in ("kind", "due_pattern", "class_pattern")]
    return source["trusted"], patterns, settings["gcal"].include_all_day, settings["ingest"], settings["presets"]


WHO = {
    "gmail": "Gmail",
    "mail": "Your mail",
    "gcal": "Google Calendar",
    "mac": "Your Mac's calendars",  # said through `whose`
    "canvas": "Canvas",
}


def whose(kind: str) -> str:
    """What can't be read, as its error says it."""
    return linux_app.computer_words(WHO.get(kind, "It"))


def guarded(conn: sqlite3.Connection, kind: str, now_utc: int, user_id: int, read: Callable[[], int]) -> int:
    """Google being down (or the token revoked) shows on its sources and leaves the others to go on."""
    try:
        return read()
    except Exception as error:
        conn.execute(
            "UPDATE sources SET last_error = ?, failures = failures + 1, last_sync_utc = ? "
            "WHERE user_id = ? AND kind = ?",
            [kept(error, whose(kind)), format_utc(now_utc), user_id, kind],
        )
        return 0


def read_calendars(
    conn: sqlite3.Connection,
    settings: dict,
    now_utc: int,
    user_id: int,
    apis: dict[str, google_auth.Api],
    client: Any | None = None,
    folder: Path | None = None,
) -> int:
    """The calendars you switched on (`gcal.read` only picks the first ones), each through its own account, from
    yesterday as far ahead as the allocator plans: a paper due in five weeks on Canvas is paced from now, not found
    two weeks before it's due."""
    connected = google_auth.tokens(folder) if folder is not None else {}
    listed, services, broken = list_calendars(conn, apis, user_id, folder)
    if connected:  # an account removed while they were listed stays removed (23 Dec, the audit)
        gone = connected.keys() - google_auth.tokens(folder).keys()
        listed = [c for c in listed if c.get("account", google_auth.LEGACY) not in gone]
    kv_set(conn, "google_calendars", listed, user_id)
    seed_calendars(conn, settings["gcal"], listed, user_id, now_utc)
    owners = {c["id"]: c.get("account", google_auth.LEGACY) for c in listed}
    alerts = {c["id"]: c.get("alert") for c in listed}  # each calendar's default alert, for events that don't say
    tz, since = settings["time"].timezone, now_utc - 24 * 60
    until = now_utc + settings["time"].allocator_weeks * 7 * 24 * 60

    def read_one(source: dict[str, Any], settings: dict[str, Any]) -> int:
        config = json.loads(source["config"])
        way = event_reading(settings, config.get("kind"), settings["gcal"].include_all_day)

        def read(calendar_id: str | None = config.get("calendar"), way: ics.Reading = way) -> list[Found]:
            if calendar_id not in owners:
                raise LookupError("no longer in your Google account")
            if owners[calendar_id] in broken:  # its account can't be read now (an expired sign-in, say)
                raise broken[owners[calendar_id]]
            account = google_auth.which(services, owners[calendar_id])
            if account is None:
                raise LookupError(f"{owners[calendar_id]} isn't connected any more")
            google = services[account]
            events = gcal.events(google, calendar_id, gcal.rfc3339(since), gcal.rfc3339(until))
            just_made = ids_on_the_way(conn, user_id)
            events = [e for e in events if e["id"] not in just_made]
            series = {e.get("recurringEventId", "") for e in events} - {""}
            rules = gcal.repeat_rules(google, calendar_id, series)
            keep_calendar_rules(conn, user_id, {k: str(v) for k, v in rules.items() if v}, format_utc(now_utc))
            found = (
                ics.google_event(e, tz, way, rules.get(e.get("recurringEventId", "")), alerts.get(calendar_id))
                for e in events
            )
            return [f for f in found if f is not None]

        made = take(conn, source, read, settings, now_utc, user_id, until, client, since)
        calendar_id = config.get("calendar")
        readable = calendar_id in owners and owners[calendar_id] not in broken
        if readable and ahead.due(conn, user_id, source["id"], now_utc):
            account = google_auth.which(services, owners[calendar_id])
            year_utc = now_utc + ahead.AHEAD_WEEKS * 7 * 24 * 60
            year = gcal.rfc3339(year_utc)
            try:  # past Friday's weeks: a year time by time, then as the calendar keeps it (commands/ahead.py)
                if account is None:
                    raise LookupError("no account")
                far = gcal.events(services[account], calendar_id, gcal.rfc3339(until), year)
                kept = gcal.series(services[account], calendar_id, year)
            except Exception:  # noqa: BLE001 (the sync goes on; the year ahead is read again next hour)
                far = kept = None
            if far is not None and kept is not None:
                later, found = ahead.from_google(kept, tz, way, format_local(to_local(year_utc, tz))[:16])
                ahead.keep(conn, user_id, source["id"], ahead.read_ahead(far, tz, way) + later, format_utc(now_utc),
                           found, tz)  # fmt: skip
        return made

    on = rows(conn, "SELECT id FROM sources WHERE user_id = ? AND kind = 'gcal' AND enabled = 1", [user_id])
    return sum(as_chosen(conn, s["id"], user_id, read_one) for s in on)


def read_mac(conn: sqlite3.Connection, settings: dict, now_utc: int, user_id: int, client: Any | None = None) -> int:
    """The Mac's calendars you switched on, from what the Mac app last posted (`mac_sync`): read as Google's are, in
    the window it posted, so an event gone from it is suggested dropped."""
    listed = {c["id"] for c in kv_get(conn, "mac_calendars", [], user_id)}
    window = kv_get(conn, "mac_window", None, user_id)
    if window is None:
        return 0
    tz = settings["time"].timezone

    def read_one(source: dict[str, Any], settings: dict[str, Any]) -> int:
        config = json.loads(source["config"])
        way = event_reading(settings, config.get("kind"), settings["gcal"].include_all_day)

        def read(calendar_id: str | None = config.get("calendar"), way: ics.Reading = way) -> list[Found]:
            if calendar_id not in listed:
                raise LookupError(linux_app.computer_words("no longer on your Mac"))
            # as it is now, not as the sync began: what the Mac app made or moved since is in it (23 Dec, the audit)
            mine = kv_get(conn, "mac_events", {}, user_id).get(calendar_id, [])
            rules = {
                e["recurringEventId"]: e["recurrence"]
                for e in mine
                if e.get("recurringEventId") and e.get("recurrence")
            }
            keep_calendar_rules(conn, user_id, rules, format_utc(now_utc))
            found = (ics.google_event(e, tz, way, e.get("recurrence")) for e in mine)
            return [f for f in found if f is not None]

        return take(conn, source, read, settings, now_utc, user_id, window["until"], client, window.get("since"))

    on = rows(conn, "SELECT id FROM sources WHERE user_id = ? AND kind = 'mac' AND enabled = 1", [user_id])
    return sum(as_chosen(conn, s["id"], user_id, read_one) for s in on)


def list_calendars(
    conn: sqlite3.Connection, apis: dict[str, google_auth.Api], user_id: int, folder: Path | None
) -> tuple[list[dict], dict[str, Any], dict[str, Exception]]:
    """Every account's calendars, each once, with the account it's read through; the accounts' APIs; and why
    each account that couldn't be listed couldn't. That one's calendars stay as last listed, so they aren't taken
    for gone, and fail with the reason when read."""
    before = kv_get(conn, "google_calendars", [], user_id)
    found: list[dict] = []
    services: dict[str, Any] = {}
    broken: dict[str, Exception] = {}
    for account, api in apis.items():
        try:
            service = api()
            listed = gcal.calendars(service)
        except Exception as error:
            broken[account] = error
            found += [c for c in before if c.get("account", google_auth.LEGACY) == account]
            continue
        if account == google_auth.LEGACY:  # the token from before Friday kept several: its primary calendar names it
            account = next((c["id"] for c in listed if c["primary"]), google_auth.LEGACY)
            if folder is not None:
                google_auth.adopt(folder, account)
        services[account] = service
        found += [c | {"account": account} for c in listed]
    # Friday's own published "Friday" calendar is its plan, not one of yours: listed, it was read back as events and
    # offered for new ones, which the next publish deleted (audit, 8 Nov).
    published = plan_calendars(conn, user_id)
    found = [c for c in found if c.get("id") not in published]
    return named(merged(found)), services, broken


def merged(listed: list[dict]) -> list[dict]:
    """Each calendar once, though several accounts list it (one shared with your other account, say): read through
    the first account that may change it, else the first that has it. `accounts` keeps them all, to fall back on
    when one is removed."""
    by_id: dict[str, dict] = {}
    for c in listed:
        seen = by_id.get(c["id"])
        if seen is None:
            by_id[c["id"]] = c | {"accounts": [c["account"]]}
            continue
        better = c if c.get("writable") and not seen.get("writable") else seen
        by_id[c["id"]] = better | {"accounts": [*seen["accounts"], c["account"]]}
    return list(by_id.values())


def named(listed: list[dict]) -> list[dict]:
    """Each calendar's name in Friday (its source's): its own, or with its account's address when an earlier
    account has one by that name ("Holidays in United States (me@cornell.edu)"), numbered when one account has
    two. The first account's keep their own names, so adding another renames nothing you had."""
    taken: dict[str, str] = {}  # a name given → the account it was given in
    out = []
    for c in listed:
        name = c["name"]
        if name in taken and taken[name] != c["account"] and c["account"]:
            name = f"{name} ({c['account']})"
        base, n = name, 1
        while name in taken:
            n += 1
            name = f"{base} {n}"
        taken[name] = c["account"]
        out.append(c | {"source_name": name})
    return out


def seed_calendars(
    conn: sqlite3.Connection, wanted: GcalSettings, listed: list[dict], user_id: int, now_utc: int
) -> None:
    """A calendar `gcal.read` names becomes a source the first time it is seen; after that, Settings decides. One
    that was read until its account was removed is read again once the account is back."""
    found = rows(conn, "SELECT config FROM sources WHERE user_id = ? AND kind = 'gcal'", [user_id])
    have = {json.loads(r["config"]).get("calendar") for r in found}
    for c in listed:
        name = c.get("source_name", c["name"])
        conn.execute(  # a calendar renamed in Google, or first named "primary", goes by its name
            "UPDATE OR IGNORE sources SET name = ? WHERE user_id = ? AND kind = 'gcal' "
            "AND json_extract(config, '$.calendar') = ?",
            [name, user_id, c["id"]],
        )
        back = one(
            conn,
            "SELECT id, name, config FROM sources WHERE user_id = ? AND kind = 'gcal' "
            "AND json_extract(config, '$.calendar') = ? AND json_extract(config, '$.account_removed')",
            [user_id, c["id"]],
        )
        if back is not None:
            if json.loads(back["config"]).get("hidden"):
                hide_again(conn, back["name"], user_id, now_utc)
            conn.execute(
                "UPDATE sources SET enabled = 1, config = json_remove(config, '$.account_removed', '$.hidden') "
                "WHERE id = ?",
                [back["id"]],
            )
        named = [n for n in wanted.read if n in (c["id"], c["name"]) or (n == "primary" and c["primary"])]
        if named and c["id"] not in have:
            conn.execute(
                "INSERT OR IGNORE INTO sources (user_id, kind, name, config, trusted) VALUES (?, 'gcal', ?, ?, ?)",
                [user_id, name, json.dumps({"calendar": c["id"]}), int(bool(set(named) & set(wanted.trusted)))],
            )


def hide_again(conn: sqlite3.Connection, name: str, user_id: int, now_utc: int) -> None:
    """A calendar kept as hidden while it was off, its Show button back as Friday reads it again: what switching it on
    does (commands/calendars.py back_on_show)."""
    look = load_settings(conn, user_id)["calendar_look"]
    if name in look.toolbar:
        return
    value = json.dumps(to_json("calendar_look", look) | {"toolbar": [*look.toolbar, name]})
    conn.execute(
        "INSERT INTO settings (user_id, key, value, version, updated_utc) VALUES (?, 'calendar_look', ?, ?, ?) "
        "ON CONFLICT (user_id, key) DO UPDATE SET value = excluded.value, version = excluded.version, "
        "updated_utc = excluded.updated_utc",
        [user_id, value, settings_version(conn, user_id) + 1, format_utc(now_utc)],
    )


def event_reading(
    settings: dict, kind: str | None, all_day: bool, due: str | None = None, lesson: str | None = None
) -> ics.Reading:
    """A calendar's way of reading events: the kind it names (if that kind still exists), else ingest's patterns."""
    patterns, presets = settings["ingest"], settings["presets"]
    fixed = frozenset(name for name, p in presets.items() if p.when == "fixed")
    return ics.reading(
        due or patterns.due_pattern,
        patterns.exam_pattern,
        lesson or patterns.class_pattern,
        kind=kind if kind in presets else None,
        fixed_kinds=fixed,
        all_day=all_day,
    )


def feeds_from_config(conn: sqlite3.Connection, settings: dict[str, Any], user_id: int) -> None:
    """Feeds listed in settings (`friday.toml`'s `[[sources]]`) exist as sources, matched by name."""
    for feed in settings["sources"]:
        config = json.dumps({"url": feed.url, "due_pattern": feed.due_pattern, "class_pattern": feed.class_pattern})
        conn.execute(
            "INSERT INTO sources (user_id, kind, name, config, trusted) VALUES (?, 'ics', ?, ?, ?) "
            "ON CONFLICT (user_id, kind, name) DO UPDATE SET config = excluded.config, trusted = excluded.trusted",
            [user_id, feed.name, config, int(feed.trusted)],
        )


def read_feed(
    conn: sqlite3.Connection, source: dict, settings: dict, now_utc: int, user_id: int, fetch: Fetch, client: Any
) -> int:
    config = json.loads(source["config"])

    def read() -> list[Found]:
        # A shift app's link names its kind (integrations/links.py: your shifts are Events); others read by their words
        # its all-day events come in as Google's do (15 Nov: a link's holidays were always left out)
        all_day = settings["gcal"].include_all_day
        read = event_reading(
            settings, config.get("kind"), all_day, config.get("due_pattern"), config.get("class_pattern")
        )
        found = ics.parse_feed(fetch(config["url"]), settings["time"].timezone, read)
        if canvas.takes_over(conn, source):  # C107: the Canvas API brings its assignments; the feed, its events
            canvas.let_go(conn, source)
            found = [f for f in found if not f.external_id.startswith("event-assignment-")]
        return found

    made = take(conn, source, read, settings, now_utc, user_id, None, client)
    # Kept by a Friday from before 24 Dec with its description, an assignment's instructions: gone from the link, it
    # isn't written again without it (commands/suggesting.py store)
    conn.execute("UPDATE raw_inputs SET content = '' WHERE source_id = ? AND status = 'ignored' AND "
                 "(content LIKE '%DESCRIPTION%' OR content LIKE '%X-ALT-DESC%')", [source["id"]])  # fmt: skip
    return made


# The AI answered: what kept an upload or a mailbox's messages waiting is over. (One that can't be reached has
# failures, and keeps its own reason until it's read.)
ANSWERS = "UPDATE sources SET last_error = NULL WHERE id = ? AND failures = 0"


def extract_pending(
    conn: sqlite3.Connection,
    settings: dict,
    now_utc: int,
    user_id: int,
    client: Any | None,
    kinds: tuple[str, ...] = ("upload", "gmail", "mail", "slack"),
) -> int:
    """Documents, mail and Slack's mentions waiting to be read (of these kinds of source), while the day's budget
    lasts."""
    pending = rows(
        conn,
        "SELECT r.*, s.kind, s.name AS source, s.trusted FROM raw_inputs r JOIN sources s ON s.id = r.source_id "
        f"WHERE r.user_id = ? AND r.status = 'new' AND s.kind IN ({', '.join('?' for _ in kinds)}) ORDER BY r.id",
        [user_id, *kinds],
    )
    command = AiCommand(conn, user_id)
    if kinds == ("upload",):  # what the command failed on waits behind everything else (commands/ai_command.py)
        pending = [r for r in pending if not command.failed_before(r["id"])]
    if not pending:
        return 0
    settings = settings | {"llm": load_settings(conn, user_id)["llm"]}  # the AI as you have it now
    if client is None and not (pending := without_mail_held(conn, pending, settings["llm"])):
        return 0
    if now_utc < command.next:
        # each good reading of a mailbox takes its error away; why its mail waits is said until it doesn't (24 Dec, the
        # audit: signed out, the AI was named for ten minutes of each hour). One that can't be reached says that.
        for source_id in {r["source_id"] for r in pending} if command.why else ():
            conn.execute("UPDATE sources SET last_error = ? WHERE id = ? AND failures = 0", [command.why, source_id])
        return 0
    # mail has a reader of its own where Google's agy reads the rest (24 Dec): the key behind it
    apart = client is None and llm.on_show(settings["llm"])
    client = client or llm.client(settings["llm"])
    if client is None:
        # None is your choice, not the mailbox's trouble: its box says what waits, and where to choose one (24 Dec)
        waiting = {(r["source_id"], r["kind"]) for r in pending} if settings["llm"].provider != "none" else ()
        for source_id, kind in waiting:
            why = f"{llm.missing(settings['llm'], mail=kind in MAIL_KINDS)}, so this waits unread"
            conn.execute("UPDATE sources SET last_error = ? WHERE id = ?", [why, source_id])
        return 0
    readers = {False: client, True: llm.client(settings["llm"], mail=True) if apart else client}
    down: set[bool] = set()  # which of the two isn't answering: what it would read waits, the other's goes on
    tz, budget = settings["time"].timezone, settings["llm"]
    today = planning_date(now_utc, tz, minutes_of(settings["time"].day_start))
    areas, presets = list(area_names(conn, user_id).values()), list(settings["presets"])
    made = 0
    for r in command.in_line(pending):
        by = apart and r["kind"] in MAIL_KINDS
        if by in down or not command.waits(r["id"]):  # its mailbox was removed, or it was, while others were read
            continue
        if another_ai(conn, budget, user_id):  # None chosen since, or another: the rest aren't this one's to read
            break
        used = spend(conn, user_id, today.isoformat())
        if used["calls"] >= budget.daily_calls or used["tokens"] >= budget.daily_tokens:
            break  # the rest wait for tomorrow; each says so (`inbox.waits_for`), and the AI's card its budget
        try:
            proposals, syllabus, tokens = extract.extract(
                readers[by],
                budget.model,
                r["content"] + thread_note(conn, r),
                r["media_type"],
                today,
                tz,
                areas,
                presets,
                settings["notes"],
            )
        except Exception as error:
            why = kept(error, "The AI")
            own = isinstance(error, llm.CommandFailed) and command.failed_on(r["id"], now_utc, why)
            if provider_down(error) and not own:  # every input would fail the same way; they wait, the source shows why
                if status_of(error) in (401, 403):  # where the key came from is what to check
                    where = llm.key_source(settings["llm"].provider)[1]
                    fix = "Check or replace it in Settings → Integrations → AI."
                    why = f"The AI refused the key from {where} ({status_of(error)}). {fix}"
                conn.execute("UPDATE sources SET last_error = ? WHERE id = ?", [why, r["source_id"]])
                down.add(by)
                continue
            failed = once(why)  # nothing tries it again by itself: "Read again" does
            conn.execute("UPDATE raw_inputs SET status = 'failed', error = ? WHERE id = ?", [failed, r["id"]])
            if own:
                down.add(by)  # the command isn't asked again for a while
                continue
            conn.execute(ANSWERS, [r["source_id"]])
            continue
        command.answered()
        record_spend(conn, user_id, today.isoformat(), tokens)
        if not command.waits(r["id"]):  # removed while the AI had it: nothing of it is suggested
            continue
        conn.execute(ANSWERS, [r["source_id"]])
        batch = f"{r['title'] or 'document'} {uuid.uuid4().hex[:6]}" if syllabus else None
        made += suggest(conn, settings, now_utc, user_id, r["id"], proposals, bool(r["trusted"]), r["source"], batch)
        conn.execute("UPDATE raw_inputs SET status = 'extracted' WHERE id = ?", [r["id"]])
    return made


def without_mail_held(conn: sqlite3.Connection, pending: list[dict], ai: Any) -> list[dict]:
    """What waits, without the mail when the AI you chose isn't handed any (`llm.no_mail`): that waits until you choose
    another way, and its mailbox says so, unless it can't be reached, which it says first."""
    why = llm.no_mail(ai)
    if why is None:
        return pending
    for box in {r["source_id"] for r in pending if r["kind"] in MAIL_KINDS}:
        conn.execute("UPDATE sources SET last_error = ? WHERE id = ? AND failures = 0",
                     [f"{why}. Until then your mail waits unread", box])  # fmt: skip
    return [r for r in pending if r["kind"] not in MAIL_KINDS]


def thread_note(conn: sqlite3.Connection, r: dict) -> str:
    """What earlier messages of a mail thread already gave, so the AI doesn't propose it again in other words."""
    if not r["thread_id"] or r["media_type"] != "text/plain":
        return ""
    found = rows(
        conn,
        "SELECT json_extract(s.input, '$.title') AS title FROM suggestions s "
        "JOIN raw_inputs i ON i.id = s.raw_input_id WHERE i.source_id = ? AND i.thread_id = ? AND i.id != ? "
        "AND s.command = 'add' "
        "AND s.status IN ('pending', 'accepted')",
        [r["source_id"], r["thread_id"], r["id"]],
    )
    titles = [f["title"] for f in found if f["title"]]
    if not titles:
        return ""
    return (
        "\n\n[Friday already has these from earlier in this thread; propose only what is new, and nothing that "
        f"says one of these again: {'; '.join(titles)}]"
    )


def provider_down(error: Exception) -> bool:
    """A bad key, a rate limit or an outage, rather than something about this one input."""
    status = getattr(error, "status_code", None)
    unreachable = type(error).__name__ in ("APIConnectionError", "APITimeoutError")
    about_model = status in (400, 404) and "model" in str(error)  # a retired model, or a request it won't take
    if isinstance(error, llm.CommandFailed):  # its limit reached, signed out, too slow (23 Dec, the audit)
        return True
    unpaid = out_of_credit(status, str(error))  # it reads the mail once the account is topped up
    return unreachable or about_model or unpaid or status in (401, 403, 429) or (status or 0) >= 500


def gone_calendars(conn: sqlite3.Connection, user_id: int) -> list[tuple[str, bool]]:
    """The calendars Friday reads that their account no longer lists (id, whether the Mac's): deleted, or their
    account signed out, so they're no longer read (12 Dec, the user: "Stop reading it on its own"). A list that's empty
    says nothing (calendars not shared with Friday look the same), so nothing is gone then."""
    gone = []
    for kind, key in (("mac", "mac_calendars"), ("gcal", "google_calendars")):
        listed = {c["id"] for c in kv_get(conn, key, [], user_id)}
        if not listed:
            continue
        for source in rows(conn, "SELECT config FROM sources WHERE user_id = ? AND kind = ? AND enabled = 1",
                           [user_id, kind]):  # fmt: skip
            calendar = json.loads(source["config"]).get("calendar")
            if calendar and calendar not in listed:
                gone.append((calendar, kind == "mac"))
    return gone


def returned_calendars(conn: sqlite3.Connection, user_id: int) -> list[tuple[str, bool]]:
    """The calendars Friday stopped reading by itself (`gone_calendars`) that their account lists again (id, whether
    the Mac's): read again by itself (23 Dec, the audit: signed out of iCloud and in again, or missing from one of the
    Mac's lists, they stayed off without a word). One you switched off yourself stays off (`went_away` is only for
    Friday's own stop)."""
    back = []
    for kind, key in (("mac", "mac_calendars"), ("gcal", "google_calendars")):
        listed = {c["id"] for c in kv_get(conn, key, [], user_id)}
        for source in rows(conn, "SELECT config FROM sources WHERE user_id = ? AND kind = ? AND enabled = 0",
                           [user_id, kind]):  # fmt: skip
            config = json.loads(source["config"])
            if config.get("went_away") and config.get("calendar") in listed:
                back.append((config["calendar"], kind == "mac"))
    return back


def failing_sources(conn: sqlite3.Connection, user_id: int) -> list[str]:
    """Sources still read that failed often enough in a row for a banner, in words that say what to do (2 Nov: the
    banner read "RefreshError: ('invalid_grant: Token has been expired or revoked.', …)"); with no internet, one line
    for all. One you stopped reading isn't said (12 Dec: switched off, it was still "can't be read"), nor Gmail while
    "Read my Gmail" is off (24 Dec, the audit)."""
    settings = load_settings(conn, user_id)
    found = rows(
        conn,
        "SELECT kind, name, config, last_error FROM sources WHERE user_id = ? AND enabled = 1 AND failures >= ? "
        "ORDER BY id",
        [user_id, FAILURES_FOR_BANNER],
    )
    found = [r for r in found if not switched_off(r, settings)]
    away = [r["name"] for r in found if is_offline(r["last_error"])]
    said = [
        f"{r['name']} can't be read: {why(r['last_error'], r['kind'] in GOOGLES)}"
        for r in found
        if not is_offline(r["last_error"])
    ]
    return ([offline_words(away)] if away else []) + said


def is_offline(error: str | None) -> bool:
    return bool(error and OFFLINE.search(error) and not SIGN_IN_GONE.search(error))


def offline_words(names: list[str]) -> str:
    """'Friday can't reach the internet, so Gmail and canvas weren't read. …'"""
    listed = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
    was = "wasn't" if len(names) == 1 else "weren't"
    return (
        f"Friday can't reach the internet, so {listed} {was} read. It keeps "
        "planning with what it has and reads again once you're back online."
    )


GOOGLES = ("gmail", "gcal", "google_tasks")  # sources read with Google's sign-in


def why(error: str | None, googles: bool = True) -> str:
    if googles and error and SIGN_IN_GONE.search(error):
        return "Google's sign-in for it expired or was taken back. Connect it again in Settings → Integrations."
    if is_offline(error):
        return "Friday can't reach the internet. It reads again once you're back online."
    return error or "it failed, with no reason given"
