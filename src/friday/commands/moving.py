"""An event moved to another calendar (11 Dec, the user: "there is no way to easily change the clanedar of an event in
friday ... replicating the way that apple calendar has done it"): the Calendar row of an event, on the Mac's pages and
the phone. Where it goes is a calendar new events may be made on (Google's, the Mac's that take changes), or only
Friday. The write queue does the moving (eventwrites.move_there, the Mac app's `move`): within Google the event moves
whole, guests and all; within the Mac's calendars too; between them, or out to only Friday, it's deleted where it was
and made where it goes. A calendar's own repeat stays where its calendar has it (as any change to such a repeat);
Friday's own repeats move this time and the later ones, and new times follow."""

import json
import re
from collections.abc import Iterable, Iterator
from itertools import groupby
from typing import Any, Literal

from friday.api.commands import Changed, EventCalendarInput
from friday.api.types import Empty
from friday.api.views import CalendarElsewhere, CalendarTarget
from friday.commands.calendars import google_calendars, natural
from friday.commands.eventwrites import MAX_TRIES, new_event_calendars, reaches_both, writes_to
from friday.commands.fields import links, require_item
from friday.commands.lastread import what_it_has
from friday.commands.places import queue
from friday.commands.registry import Ctx, command, query
from friday.commands.series import is_external, keep_calendar
from friday.core.among import DEVICES
from friday.core.calendars import nearest_pigment
from friday.core.db import one, rows
from friday.core.items import FieldError, Item
from friday.core.numbers import in_order
from friday.planner import elsewhere
from friday.planner.hidden import calendar_named
from friday.planner.store import event_links, kv_get

ONLY_FRIDAY = "Only Friday"
SUFFIXED = re.compile(r"(.*?)\s*\(([^()]*)\)(\s*\d*)")  # "Family (Google) 2": its name, whose it is, its number
KINDS = ("google", "icloud", "exchange", "on my mac", "other", "caldav", "local")


@query("calendar_targets")
def calendar_targets(ctx: Ctx, inp: Empty) -> list[CalendarTarget]:
    """The calendars an event can be on, each once, as the Mac's event editor lists them: the writable ones; of one
    seen through Google and the Mac, the way Friday reads it, else Google's (your Gmail calendar comes in through the
    Mac, so it's the Mac's there). Then those of your other devices."""
    from friday.commands.mac import mac_calendars  # noqa: PLC0415 (mac imports the write queue, as this does)

    chosen = ctx.settings["calendar_look"].colors  # the color you gave it in Settings, as its events wear it
    targets = targets_of(google_calendars(ctx, Empty()), mac_calendars(ctx, Empty()))  # pragma: no mutate (no input)
    for device, of in others_calendars(ctx):
        there = {t.id for t in targets}
        found = targets_of(*([c for c in of if c.kind == kind] for kind in ("gcal", "mac")))
        targets += [t.model_copy(update={"device": device}) for t in found if t.id not in there]
    return [t.model_copy(update={"color": chosen.get(t.name) or t.color}) for t in targets]


def others_calendars(ctx: Ctx) -> Iterator[tuple[str, list[elsewhere.Listed]]]:
    """Each other device's calendars, under its name, in Friday's paints."""
    names = kv_get(ctx.conn, DEVICES, {}, ctx.user_id) or {}
    for device, theirs in groupby(elsewhere.listed(ctx.conn, ctx.user_id), key=lambda c: c.device):
        of = [c._replace(color=nearest_pigment(c.color), account=c.account or None) for c in theirs]
        yield names.get(str(device)) or "Another device", of


@query("calendars_elsewhere")
def calendars_elsewhere(ctx: Ctx, inp: Empty) -> list[CalendarElsewhere]:
    """The calendars your other devices read that this one doesn't, for Settings: one of the same name is the same. A
    calendar link's isn't listed, as on the device that has it."""
    here = "SELECT name FROM sources WHERE user_id = ? AND enabled = 1 AND kind IN ('gcal', 'mac')"
    seen = {s["name"] for s in rows(ctx.conn, here, [ctx.user_id])}
    out = []
    for device, of in others_calendars(ctx):
        for c in of:
            if c.on and c.kind != "ics" and c.name not in seen:
                seen.add(c.name)
                out.append(CalendarElsewhere(id=c.id, name=c.name, color=c.color, account=c.account, device=device))
    return sorted(out, key=lambda c: (c.device, natural(c.name)))


def targets_of(google: Iterable[Any], mac: Iterable[Any]) -> list[CalendarTarget]:
    """A calendar seen through both is one; two that only share a name are two, each with its account (23 Dec, the
    audit: of "Calendar" in iCloud and in Exchange only the first was listed)."""
    googles = [c for c in google if c.writable]
    listed = [_target(c, "google") for c in googles]
    waiting = set(range(len(googles)))  # Google's not yet found on the Mac
    for c in mac:
        if not c.writable:
            continue
        n = _googles(googles, c)
        if n is None or n not in waiting:
            listed.append(_target(c, "mac"))
            continue
        waiting.remove(n)
        if c.on and not googles[n].on:  # the one Friday reads; with neither read, Google's needs no Mac app
            listed[n] = _target(c, "mac")
    return listed


def _googles(googles: list[Any], c: Any) -> int | None:
    """Google's calendar that this one of the Mac's is: the one of its name in its account. Where the Mac doesn't say
    whose it is, only the one there is by that name; of two, neither is guessed (24 Dec, the audit: with a Work in two
    accounts, both on the Mac too, there were three)."""
    alike = [n for n, g in enumerate(googles) if _bare(g) == _bare(c)]
    if c.account and c.account.lower() != "google":
        return next((n for n in alike if (googles[n].account or "").lower() == c.account.lower()), None)
    return alike[0] if len(alike) == 1 else None


def _bare(c: Any) -> str:
    """A calendar's own name: "Family (Google)", as Friday names one of two called Family, is "Family", and so is
    "Family (you@gmail.com)" in that account; "Family (Google) 2" is its second."""
    said = SUFFIXED.fullmatch(c.name)
    if said and said[2].lower() in ((c.account or "").lower(), *KINDS):
        return (said[1] + said[3]).strip().lower()  # pragma: no mutate (upper case matches the same)
    return c.name.strip().lower()  # pragma: no mutate (upper case matches the same)


def _target(c: Any, via: Literal["google", "mac"]) -> CalendarTarget:
    return CalendarTarget(id=c.id, name=c.name, via=via, account=c.account, color=c.color)


@command("event_calendar", affects_plan=True)
def event_calendar(ctx: Ctx, inp: EventCalendarInput) -> Changed:
    """Move an event to another calendar, or keep it only in Friday (`calendar` ""); a repeat of Friday's own from this
    time on."""
    item = require_item(ctx, inp.id)
    if item.when != "fixed" or item.event_kind == "shove":
        raise FieldError("id", "only an event is on a calendar")
    if item.series_id is not None and is_external(ctx, item.series_id):
        raise FieldError("id", "it repeats in your calendar; change its calendar there")
    if inp.calendar and inp.calendar not in new_event_calendars(ctx.conn, ctx.user_id):
        raise FieldError("calendar", "Friday can't save to that calendar: Settings → Calendars says which take changes")
    times = [item]
    if item.series_id is not None:  # this time and the later ones; new times follow (series_calendars)
        later = rows(ctx.conn, "SELECT id FROM items WHERE user_id = ? AND series_id = ? AND status = 'todo' "
                               "AND occurrence_date > ? ORDER BY occurrence_date",
                     [ctx.user_id, item.series_id, item.occurrence_date or ""])  # fmt: skip
        times += [require_item(ctx, r["id"]) for r in later]
        keep_calendar(ctx, item.series_id, inp.calendar)
    moved = sum(move(ctx, time, inp.calendar) for time in times)
    name = calendar_named(ctx.conn, ctx.user_id, inp.calendar) if inp.calendar else ONLY_FRIDAY
    if not moved:
        return Changed(message=f"It's in {name} already")
    return Changed(message=f"Moved to {name}" if inp.calendar else "Kept only in Friday")


# What's still to be written for an event, oldest first; one written. (SQLite reads its words in any case.)
WAITING = f"""SELECT id, op, calendar_id, tries, taken_utc FROM event_writes WHERE user_id = ? AND item_id = ?
    AND done_utc IS NULL AND op IN ('save', 'move') ORDER BY {in_order()}"""  # pragma: no mutate


def stays_behind(ctx: Ctx, item: Item) -> tuple[str | None, list[str]]:
    """What an event's calendar has of it that Friday can't take to another service's, in words, and the calendars it
    goes to whole: Google's that one account of yours may change with it, and the Mac's in its own account (24 Dec, the
    user's answer: an event's guests and its call were gone without a word)."""
    link = links(ctx).get(item.id or 0) if item.when == "fixed" else None
    if link is None or link.calendar_id is None:
        return None, []
    if link.elsewhere is not None and link.elsewhere.calendar is not None:
        has = json.loads(link.elsewhere.has or "{}")
        device = link.elsewhere.calendar.device
        listed = {c.id: c._asdict() for c in elsewhere.listed(ctx.conn, ctx.user_id)
                  if (c.device, c.kind) == (device, link.kind)}  # fmt: skip
    else:
        raw = one(ctx.conn, "SELECT content FROM raw_inputs WHERE source_id = ? AND external_id = ?",
                  [link.source_id, link.event_id])  # fmt: skip
        has = what_it_has(raw["content"] if raw else None)
        kept = "google_calendars" if link.kind == "gcal" else "mac_calendars"
        listed = {c["id"]: c for c in kv_get(ctx.conn, kept, [], ctx.user_id) or []}
    if not has:
        return None, []
    here = link.calendar_id
    mine = listed.get(here, {})

    def whole(c: dict[str, Any]) -> bool:
        if link.kind == "gcal":
            return c["id"] == here or reaches_both(listed, here, c["id"]) is not None
        return c["id"] == here or (c.get("account"), c.get("type")) == (mine.get("account"), mine.get("type"))

    return said_to_stay(has), [cid for cid, c in listed.items() if whole(c)]


def said_to_stay(has: dict[str, Any]) -> str:
    """ "Its 3 guests and video call stay behind"."""
    counted = [(has.get("guests", 0), "guest"), (has.get("files", 0), "attachment"), (has.get("call", 0), "video call")]
    parts = [word if n == 1 else f"{n} {word}s" for n, word in counted if n]
    joined = " and ".join(p for p in (", ".join(parts[:-1]), parts[-1]) if p)
    return f"Its {joined} {'stays' if sum(n for n, _ in counted) == 1 else 'stay'} behind"


def move(ctx: Ctx, item: Item, calendar: str) -> bool:
    """One event to `calendar` ("" only Friday): whether anything changed. One on a calendar goes through the write
    queue; one only in Friday (or on its way to a calendar) is simply aimed elsewhere; one moved back where it is
    before it went stays there. A move the calendar refused didn't happen: it can be asked for again (23 Dec). From
    where one being sent just now puts it, it's moved behind that (24 Dec, the audit: undone just then, the event stayed
    on the calendar it was going to). Where it was is kept as the write's `rule`, so an undo knows where to put it back
    once it's gone ("", only Friday)."""
    assert item.id is not None
    link = event_links(ctx.conn, ctx.user_id).get(item.id)
    waiting = rows(ctx.conn, WAITING, [ctx.user_id, item.id])
    on_the_way = [w for w in waiting if w["tries"] < MAX_TRIES and (w["op"] == "move" or link is None)]
    now = on_the_way[-1]["calendar_id"] if on_the_way else link.calendar_id if link is not None else ""
    going = [w for w in waiting if w["taken_utc"]]
    waiting = [w for w in waiting if not w["taken_utc"]]
    if (now or "") == calendar:
        for w in waiting:
            if w["op"] == "move" and w not in on_the_way:
                # you've left it where it is: nothing more to say of that
                ctx.db.delete("event_writes", {"id": w["id"]})
        return False
    kept_here = kv_get(ctx.conn, "friday_only_events", [], ctx.user_id)  # pragma: no mutate (a null reads as none)
    only = [i for i in kept_here or [] if i != item.id]
    if link is None:  # only in Friday, or still to be made somewhere: made where it's going now, if anywhere
        for w in waiting:
            ctx.db.delete("event_writes", {"id": w["id"]})
        if going:
            queue(ctx.db, item.id, "move", ctx.now_text, calendar, now or "")
        elif calendar:
            queue(ctx.db, item.id, "save", ctx.now_text, calendar, now or "")
        else:
            only.append(item.id)
    else:
        if not writes_to(ctx.conn, ctx.user_id, link):
            raise FieldError("calendar", f"{link.calendar} doesn't take changes from Friday: switch on Save changes "
                                         "in Settings → Calendars to move its events")  # fmt: skip
        for w in waiting:
            if w["op"] == "move":
                ctx.db.delete("event_writes", {"id": w["id"]})  # moved again: only the last
        if calendar != link.calendar_id or any(w["op"] == "move" for w in going):  # else it stays where it is
            queue(ctx.db, item.id, "move", ctx.now_text, calendar, now or "")
    kept = json.dumps(only)
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "friday_only_events"}, {"value": kept})  # pragma: no mutate
    return True
