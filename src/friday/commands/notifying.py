"""What the Mac and each iPhone tell you (21 Dec, approved: UI/goals-4-2/notifications.html; the user then chose
"Only Friday's own"): an event kept only in Friday alerts as its Alert says, and one on a calendar alerts from that
calendar's own app, where Friday keeps its alert in step, so never twice; an alert you set here on a calendar Friday
doesn't save to is Friday's to ring; and what's waiting in the Inbox, which each device tells of once (it keeps what
it told)."""

import json
from datetime import datetime
from zoneinfo import ZoneInfo

from friday.api.commands import RangeInput
from friday.api.types import Empty
from friday.api.views import EventAlert, InboxWaiting, ItemOut, NotificationsOut
from friday.commands.eventwrites import realerted
from friday.commands.fields import links
from friday.commands.queries import plan, status
from friday.commands.registry import Ctx, query
from friday.core.db import rows
from friday.core.time import format_utc, parse_local, to_utc
from friday.planner.elsewhere import ASKED
from friday.planner.store import load_item

AHEAD_DAYS = 14  # how far ahead the devices are told: they hear again well before then
MOST = 60  # an iPhone keeps at most 64 waiting


@query("notifications")
def notifications(ctx: Ctx, inp: Empty) -> NotificationsOut:
    """What your Mac and iPhone tell you: Friday's own events at their alerts, nearest first, and what's waiting in the
    Inbox."""
    return notifications_of(ctx)


def notifications_of(ctx: Ctx) -> NotificationsOut:
    return NotificationsOut(
        inbox=ctx.settings["notify"].inbox, clock=ctx.settings["clock"], events=event_alerts(ctx), waiting=waiting(ctx)
    )


def event_alerts(ctx: Ctx) -> list[EventAlert]:
    """The plan's events whose alert is Friday's to ring (`rung_here`), still ahead, for two weeks: the moment is the
    event's own, less its minutes, said on your clock now."""
    until = ctx.now_utc + AHEAD_DAYS * 24 * 60
    span = RangeInput(start=ctx.local(format_utc(ctx.now_utc)), end=ctx.local(format_utc(until)))
    zone = ZoneInfo(ctx.tz)
    out = []
    for e in plan(ctx, span).fixed:
        if e.alert_min is None or not e.start or e.status != "todo" or not rung_here(ctx, e):
            continue
        at = to_utc(parse_local(e.start), ctx.tz) - e.alert_min
        if at <= ctx.now_utc:
            continue
        moment = datetime.fromtimestamp(at * 60, zone).isoformat()
        whole = bool(e.end) and e.start.endswith("T00:00") and (e.end or "").endswith("T00:00")
        out.append(EventAlert(id=e.id, title=e.title, start=e.start, at=moment, all_day=whole, location=e.location))
    return sorted(out, key=lambda a: datetime.fromisoformat(a.at))[:MOST]


def rung_here(ctx: Ctx, e: ItemOut) -> bool:
    """Whether an event's alert is Friday's to ring: not one you're not going to or a break pauses (23 Dec, the last
    audit); one kept only in Friday; or one whose alert you set here on a calendar that never hears of it."""
    if e.left_out in ("skipped", "paused"):
        return False
    if not e.calendar:
        return True
    link = links(ctx).get(e.id)
    if e.saves_to_calendar or link is not None and link.elsewhere is not None:
        return False  # on another device's calendar: whose alert it is, only that one can tell, and it rings it
    item = load_item(ctx.conn, e.id, ctx.user_id)
    return item is not None and realerted(ctx.conn, item)


def waiting(ctx: Ctx) -> list[InboxWaiting]:
    """What's waiting in the Inbox: the decisions only you can make, and the suggestions to accept (not a repeating
    calendar event's times, which wait in Settings, nor a hidden calendar's), as the Inbox counts them."""
    said = status(ctx, Empty())  # pragma: no mutate (the status takes no input)
    out = [InboxWaiting(key=f"decision:{d.key}", title=d.title) for d in said.decisions]
    for r in rows(
        ctx.conn,
        f"SELECT id, input FROM {ASKED} WHERE user_id = ? AND status = 'pending' "
        "AND (batch IS NULL OR batch NOT LIKE 'repeat:%') ORDER BY id",
        [ctx.user_id],
    ):
        if r["id"] in ctx.hidden.suggestions:
            continue
        title = json.loads(r["input"] or "{}").get("title") or "Something to look at"
        out.append(InboxWaiting(key=f"suggestion:{r['id']}", title=title))
    return out
