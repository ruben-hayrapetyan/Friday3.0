"""Publishing the plan to Google Calendar (DESIGN §22.3): the current plan's blocks from now to the end of the
horizon become the events of a "Friday" calendar, at most once every `gcal.publish_debounce_s`, and only when the
plan changed. Fixed items aren't blocks, so what came from Google is never copied back. The server's job loop runs
this every minute; kv `gcal_publish` keeps the calendar id, the account it's in (the first connected, unless it was
made in another that's still there) and what was published last. Two computers of yours keep one such calendar between
them (25 Dec, change 1): the first made of those they have (kv `plan_calendars`), and the other's is emptied.
"""

import sqlite3
from collections.abc import Callable, Iterator, Mapping
from datetime import timedelta
from pathlib import Path
from typing import Any

from friday.commands.owners import named, owners
from friday.commands.places import PLANS, plan_calendars
from friday.commands.registry import Ctx
from friday.commands.writer import Writer
from friday.core import vacations as breaks
from friday.core.db import rows
from friday.core.numbers import device
from friday.core.settings import minutes_of
from friday.core.time import format_utc, parse_utc, planning_date
from friday.core.vacations import on_a_break
from friday.planner.prepare import block_key
from friday.planner.store import current_plan, kv_get, kv_set, load_settings
from friday.sync import gcal, google_auth


def publish_plan(
    conn: sqlite3.Connection, now_utc: int, user_id: int = 1, folder: Path | None = None, google: Any | None = None
) -> bool:
    """Publish when it is due; returns whether it did."""
    settings = load_settings(conn, user_id)
    wanted, saved = settings["gcal"], current_plan(conn, user_id)
    if not wanted.publish or saved is None:
        return False
    state = kv_get(conn, "gcal_publish", {}, user_id) or {}
    known = {k: v for k, v in plan_calendars(conn, user_id).items() if not v.get("over")}
    if state.get("plan") == saved["id"] and len(known) < 2:
        return False
    if state.get("at") and (now_utc - parse_utc(state["at"])) * 60 < wanted.publish_debounce_s:
        return False
    apis = google_auth.per_account(google, folder, google_auth.calendar)
    if state.get("plan") == saved["id"] and next(in_order_made(known, apis), ("",))[0] in ("", state["calendar"]):
        return False  # it's there; another device's is in an account that isn't connected here
    where = the_calendar(conn, user_id, apis, state, settings["time"].timezone, now_utc)
    if where is None:
        return False
    service, account, calendar = where
    # Known before anything goes into it: a publish cut off part way starts again in this calendar (23 Dec, the audit:
    # each try, a minute apart, made another "Friday", as only a finished publish was remembered).
    state = state | {"calendar": calendar, "account": account}
    kv_set(conn, "gcal_publish", state, user_id)
    until = now_utc + settings["time"].horizon_days * 24 * 60
    whose = owners(Ctx(conn, Writer(conn, user_id), now_utc, "job", user_id, settings))
    gcal.publish(
        service,
        calendar,
        blocks(
            conn, saved["id"], now_utc, until, settings["notify"].app_url, on_a_break(conn, user_id, settings), whose
        )
        + break_blocks(conn, user_id, settings, now_utc, until),
        gcal.rfc3339(now_utc),
        at_once=device(conn) is not None,
    )
    kv_set(conn, "gcal_publish", state | {"plan": saved["id"], "at": format_utc(now_utc)}, user_id)
    return True


def in_order_made(known: dict[str, dict[str, Any]], apis: dict[str, google_auth.Api]) -> Iterator[tuple[str, str]]:
    """The calendars the plan can go to from here, the first made first, each with the account it's changed through."""
    for calendar, of in sorted(known.items(), key=lambda c: (c[1]["made"] or "", c[0])):
        account = None if of.get("over") else google_auth.which(apis, of["account"])
        if account is not None:
            yield calendar, account


def the_calendar(
    conn: sqlite3.Connection,
    user_id: int,
    apis: dict[str, google_auth.Api],
    state: dict[str, Any],
    tz: str,
    now_utc: int,
) -> tuple[Any, str, str] | None:
    """Where the plan goes: the first made of the "Friday" calendars your devices have, in an account connected here,
    else one made now, in the account it was in. The API that changes it, the account and its id; None with none."""
    known = plan_calendars(conn, user_id)
    found = None
    for calendar, account in in_order_made(known, apis):
        if (service := apis[account]()) is None:
            continue
        if gcal.has_calendar(service, calendar):
            found = service, account, calendar
            break
        known[calendar] = known[calendar] | {"over": True}  # you deleted it
    if found is None:
        account = google_auth.which(apis, state.get("account"))
        account = next(iter(apis), None) if account is None else account  # its account was removed: the first's now
        service = apis[account]() if account is not None else None
        if account is None or service is None:
            return None
        found = service, account, gcal.own_calendar(service, tz)
        known[found[2]] = {"account": account, "made": format_utc(now_utc)}
    before = state.get("calendar")
    if before != found[2] and (account := dict(in_order_made(known, apis)).get(before)) is not None:
        # another device's was made first: this one's is over
        gcal.empty(apis[account](), before, gcal.rfc3339(now_utc))
        known[before] = known[before] | {"over": True}
    if known != kv_get(conn, PLANS, {}, user_id):
        kv_set(conn, PLANS, known, user_id)
    return found


def mode_said(v: breaks.Vacation) -> str:
    """ "Off: nothing to do." or "Light: about 2h of work a day.", as the break's event says it."""
    if v.mode == "off":
        return "Off: nothing to do."
    hours, minutes = divmod(v.work_min, 60)
    amount = f"{hours}h {minutes}m" if hours and minutes else f"{hours}h" if hours else f"{minutes}m"
    return f"Light: about {amount} of work a day."


def break_blocks(conn: sqlite3.Connection, user_id: int, settings: Any, now_utc: int, until: int) -> list[gcal.Block]:
    """Each break from today to the end of the horizon as one all-day event on Friday's calendar (19 Nov, your choice
    "One event on Friday's calendar"): from today if it's under way, through its last day (the end is the day after,
    as calendars count it). Its key is the break's, so a break changed is its event changed."""
    tz, day_start = settings["time"].timezone, minutes_of(settings["time"].day_start)
    if tz is None:
        return []
    today, last = planning_date(now_utc, tz, day_start), planning_date(until, tz, day_start)
    return [
        gcal.Block(key=f"break:{v.id}", title=v.name, start=max(v.first, today).isoformat(),
                   end=(v.last + timedelta(days=1)).isoformat(), tentative=False, link=mode_said(v), all_day=True)
        for v in breaks.load(conn, user_id, settings["breaks"])
        if v.last >= today and v.first <= last
    ]  # fmt: skip


def blocks(
    conn: sqlite3.Connection,
    plan_id: int,
    now_utc: int,
    until: int,
    app_url: str | None,
    on_break: Callable[[str], bool] = lambda _start: False,
    whose: Mapping[int, str] | None = None,
) -> list[gcal.Block]:
    """The plan's blocks for a calendar of it (Google's "Friday", the Mac's), but none on a break day: those days are a
    list, not times (core/vacations.py; 18 Nov, they went back onto the phone as times). Named as Friday shows them,
    with the project or exam each is for (`whose`; 23 Dec, the audit: a phone's calendar read just "Prep")."""
    found = rows(
        conn,
        "SELECT b.item_id, b.start_utc, b.end_utc, b.tentative, i.title FROM blocks b JOIN items i ON i.id = b.item_id "
        "WHERE b.plan_id = ? AND b.end_utc > ? AND b.start_utc < ? ORDER BY b.start_utc",
        [plan_id, format_utc(now_utc), format_utc(until)],
    )
    return [
        gcal.Block(
            key=block_key(r["item_id"], parse_utc(r["start_utc"])),
            title=named(r["title"], (whose or {}).get(r["item_id"])),
            start=gcal.rfc3339(parse_utc(r["start_utc"])),
            end=gcal.rfc3339(parse_utc(r["end_utc"])),
            tentative=bool(r["tentative"]),
            link=f"{app_url.rstrip('/')}/#/" if app_url else None,
        )
        for r in found
        if not on_break(r["start_utc"])
    ]
