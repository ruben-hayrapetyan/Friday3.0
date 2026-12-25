"""API item fields ↔ stored items: local times to UTC, minutes to units, area names to ids, presets applied."""

import math
from collections.abc import Container, Iterable, Mapping
from datetime import date, timedelta
from typing import Any, Literal

from friday.api.types import ItemFields, ItemOut
from friday.commands.categories import place
from friday.commands.eventwrites import writes_to
from friday.commands.owners import owner_of
from friday.commands.registry import Ctx
from friday.core import steps
from friday.core.calendars import event_key, is_filtered, left_out, nearest_pigment
from friday.core.db import one, rows
from friday.core.guess import fallback_kind, kind_there
from friday.core.items import FieldError, Item, apply_preset, validate, with_defaults
from friday.core.paints import next_paint
from friday.core.presets import kind_called
from friday.core.rows import item_to_row
from friday.core.textnorm import plain_words
from friday.core.time import UNIT_MIN, event_local, format_utc, parse_utc
from friday.planner.cushion import cushion, your_guess
from friday.planner.elsewhere import by_id
from friday.planner.hidden import moving_to, written_to
from friday.planner.progress import NOTHING, Done, left_after, stand
from friday.planner.snapshot import EVENTS_SKIPPED, going_ids, with_steps
from friday.planner.store import EventLink, area_names, event_links, kv_get, load_item

UNIT_FIELDS = {
    "duration_min": "duration_units",
    "min_min": "min_units",
    "ideal_min": "ideal_units",
    "max_min": "max_units",
    "target_min": "target_units",
    "cap_min": "cap_units",
    "daily_ceiling_min": "daily_ceiling_units",
    "min_chunk_min": "min_chunk_units",
    "max_chunk_min": "max_chunk_units",
}
TIME_FIELDS = {"start": "start_utc", "end": "end_utc", "release": "release_utc", "due": "due_utc"}


def given_fields(fields: ItemFields) -> dict[str, Any]:
    """The item fields a request set (null included, so an edit can clear a due time)."""
    return {k: v for k, v in fields.model_dump(exclude_unset=True).items() if k in ItemFields.model_fields}


def with_alert(given: dict[str, Any]) -> dict[str, Any]:
    """A new event alerts, as a calendar's does unless you say (21 Dec, approved: UI/goals-4-2/notifications.html):
    10 minutes before; an all-day one the day before at 9am, 15 hours before its midnight. One whose alert is given
    keeps it, none included (an event read from a calendar brings its own)."""
    start, end = given.get("start"), given.get("end")
    if not (start and end) or "alert_min" in given:
        return given
    whole = start.endswith("T00:00") and end.endswith("T00:00") and end > start
    return given | {"alert_min": 15 * 60 if whole else 10}


def all_day_is_free(given: dict[str, Any]) -> dict[str, Any]:
    """A new event from midnight to midnight is a day's label, like a birthday, not a day you're busy (7 Nov: Remy's
    Birthday, added without saying, blocked all of Tuesday and nothing was planned on it). Calendars' all-day
    events already come in this way and the event editor says so itself; an edit keeps what the event was.

    Midnight to 11:59pm is that whole day too, and ends at the next midnight as one (8 Nov: the AI, asked for
    birthdays, gave some that way, and they took their days)."""
    start, end = given.get("start"), given.get("end")
    if start and end and start.endswith("T00:00") and end == start[:10] + "T23:59":
        given = given | {"end": (date.fromisoformat(start[:10]) + timedelta(days=1)).isoformat() + "T00:00"}
        end = given["end"]
    whole = bool(start and end and start.endswith("T00:00") and end.endswith("T00:00") and end > start)
    return given | {"blocks_time": False} if whole and given.get("blocks_time") is None else given


def to_item_values(ctx: Ctx, given: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, value in given.items():
        if name in UNIT_FIELDS:
            out[UNIT_FIELDS[name]] = math.ceil(value / UNIT_MIN) if value is not None else None
        elif name in TIME_FIELDS:
            out[TIME_FIELDS[name]] = ctx.utc(value, name) if value else None
        elif name == "area":
            out["area_id"] = area_id(ctx, value) if value else None
        elif name == "preset":
            out["preset"] = preset_name(ctx, value) if value else None
        else:
            out[name] = value
    if given.get("start") and given.get("end"):
        start, end = ctx.span(given["start"], given["end"])
        out["start_utc"], out["end_utc"] = format_utc(start), format_utc(end)
    return out


def preset_name(ctx: Ctx, typed: str) -> str:
    found = kind_called(typed, ctx.settings["presets"])
    if found is None:
        raise FieldError("preset", f"no preset named {typed!r}")
    return found


def kind_to_make(ctx: Ctx, kind: str) -> str:
    """The kind Friday makes a thing as, or the nearest you have if you deleted it."""
    return kind_there(kind, ctx.settings["presets"])


def area_id(ctx: Ctx, name: str) -> int:
    """The area with this name (compared as plain words, so #cs1110 finds CS 1110), created when new."""
    wanted = "".join(plain_words(name))
    for found_id, found_name in area_names(ctx.conn, ctx.user_id).items():
        if "".join(plain_words(found_name)) == wanted:
            return found_id
    return ctx.db.insert("areas", {"name": name, "color": paint_for_new(ctx)})


def paint_for_new(ctx: Ctx) -> str:
    """A new tag's color, dealt once and kept (core/paints.next_paint)."""
    found = rows(ctx.conn, "SELECT name, color FROM areas WHERE user_id = ? ORDER BY name", [ctx.user_id])
    return next_paint((r["name"], r["color"]) for r in found)


def inferred_preset(values: dict[str, Any], presets: Container[str] = (), school: bool = True,
                    year: int | None = None, tags: Iterable[str] = ()) -> str:  # fmt: skip
    if values.get("start_utc"):
        return "Event"
    if values.get("certainty") == "tentative":
        return kind_there("Maybe", presets)
    if values.get("amount") == "open":
        return kind_there("Side project", presets)
    return fallback_kind(str(values.get("title") or ""), bool(values.get("due_utc")), presets, school, year, tags)


def new_item(ctx: Ctx, values: dict[str, Any]) -> Item:
    """An item from given values over its preset's defaults, validated."""
    preset = values.get("preset") or inferred_preset(
        values,
        ctx.settings["presets"],
        ctx.settings["school"],
        ctx.today.year,
        area_names(ctx.conn, ctx.user_id).values(),
    )
    defaults = ctx.settings["presets"][preset].model_dump(exclude_none=True)
    # "PS 3" with no due date yet is still a problem set, just not a deadline: guessed, or the kind of the section it
    # was added in (28 Oct: an assignment added with no due date was refused, "a hard deadline needs a due time").
    if not values.get("due_utc") and defaults.get("firmness") == "hard":
        defaults["firmness"] = "none"
    item = with_defaults(Item(**apply_preset(values | {"preset": preset}, defaults)))
    if item.when == "fixed" and item.event_kind is None:
        item.event_kind = "other"
    validate(item)
    return item


def insert_item(ctx: Ctx, item: Item) -> int:
    row = item_to_row(item) | {"created_utc": ctx.now_text, "updated_utc": ctx.now_text}
    row.pop("id")
    return ctx.db.insert("items", row)


def fading_late(item: Item, settings: dict[str, Any]) -> bool:
    """Whether work matters less the longer it's overdue (3 Nov): its kind or title in `fading_late`, and not
    pointless once late, which never plans it after its due at all."""
    if item.when == "fixed" or item.due_utc is None or pointless_late(item, settings):
        return False
    return bool(settings["fading_late"].covers(item.preset, item.title))


def pointless_late(item: Item, settings: dict[str, Any]) -> bool:
    """Whether work is never planned after its due: your say on the item, else the kinds and titles in settings."""
    if item.when == "fixed" or item.due_utc is None:
        return False
    if item.expires is not None:
        return item.expires
    return bool(settings["pointless_late"].covers(item.preset, item.title))


def item_cushion(ctx: Ctx, item: Item, area: str | None) -> float:
    """The learned cushion on your estimate, when it's a guess of yours."""
    if not your_guess(item):
        return 1.0
    memo = ctx.memo.setdefault("cushions", {})
    return round(cushion(ctx.conn, area, item.preset, ctx.now_utc, ctx.settings, ctx.user_id, memo), 2)


def links(ctx: Ctx) -> dict[int, EventLink]:
    if "event_links" not in ctx.memo:
        ctx.memo["event_links"] = event_links(ctx.conn, ctx.user_id)
    found: dict[int, EventLink] = ctx.memo["event_links"]
    return found


def saves(ctx: Ctx, link: EventLink) -> bool:
    key = f"writes_to:{link.source_id}:{link.calendar_id if link.elsewhere else ''}"
    if key not in ctx.memo:
        ctx.memo[key] = writes_to(ctx.conn, ctx.user_id, link)
    return bool(ctx.memo[key])


def calendar_colors(ctx: Ctx) -> dict[str, str]:
    """Each calendar's own color, as a paint, by name: Google's and the Mac's (the Mac's win, as you see them)."""
    if "calendar_colors" not in ctx.memo:
        others = by_id(ctx.conn, ctx.user_id).values()
        found = {c.name: paint for c in others if (paint := nearest_pigment(c.color))}
        for key in ("google_calendars", "mac_calendars"):
            for c in kv_get(ctx.conn, key, [], ctx.user_id) or []:
                paint = nearest_pigment(c.get("color"))
                if paint:
                    found[c.get("source_name", c["name"])] = paint
                    found[c["name"]] = paint
        ctx.memo["calendar_colors"] = found
    return ctx.memo["calendar_colors"]


def own_color(ctx: Ctx, calendar: str) -> str | None:
    """A calendar's color when you chose none in Settings: its own, in Google or on the Mac (26 Oct: you chose none,
    so no event wore its calendar's color)."""
    return calendar_colors(ctx).get(calendar)


def going_to(ctx: Ctx, item_id: int | None) -> str | None:
    """The calendar an event you made here is on its way to (saved within the minute), by name."""
    if item_id is None:
        return None
    if "going_to" not in ctx.memo:
        ctx.memo["going_to"] = written_to(ctx.conn, ctx.user_id)
    return ctx.memo["going_to"].get(item_id)


def held_task(ctx: Ctx, event_id: int | None, event: Item | None = None) -> dict[str, Any] | None:
    """The task an event's time is for (`event_hold`), while it's still to do, with what the plan did with it: its
    time inside the event (`here`), else its first planned time anywhere (`elsewhere`). The event says that, not a
    promise (23 Nov: "Planned here first" while the plan had it the next afternoon)."""
    if "event_holds" not in ctx.memo:
        ctx.memo["event_holds"] = kv_get(ctx.conn, "event_holds", {}, ctx.user_id) or {}
    task_id = ctx.memo["event_holds"].get(str(event_id))
    if task_id is None:
        return None
    found = one(ctx.conn, "SELECT id, title, status, due_utc FROM items WHERE id = ? AND user_id = ?",
                [task_id, ctx.user_id])  # fmt: skip
    if found is None or found["status"] != "todo":
        return None
    if "event_holds_loose" not in ctx.memo:
        ctx.memo["event_holds_loose"] = set(kv_get(ctx.conn, "event_holds_loose", [], ctx.user_id) or [])
    out = {"id": found["id"], "title": found["title"], "loose": event_id in ctx.memo["event_holds_loose"]}
    if event is None or not event.start_utc or not event.end_utc:
        return out
    # due before the event starts: its time can't be here, and the panel says why (24 Nov, the user's LING 1100: "Work
    # through it" held a to-do due before the class, and the panel only said it was planned elsewhere)
    if found["due_utc"] and parse_utc(found["due_utc"]) <= parse_utc(event.start_utc):
        out["due_before"] = True
    if "plan_id" not in ctx.memo:
        plan = one(ctx.conn, "SELECT id FROM plans WHERE user_id = ? AND status = 'current'", [ctx.user_id])
        ctx.memo["plan_id"] = plan["id"] if plan else None
    times = rows(
        ctx.conn,
        "SELECT start_utc, end_utc FROM blocks WHERE plan_id = ? AND item_id = ? AND end_utc > ? ORDER BY start_utc",
        [ctx.memo["plan_id"], found["id"], format_utc(ctx.now_utc)],
    )
    # the task's time inside the event, clipped to it: a block from 9:00 isn't "here" before a 9:05 class starts
    inside = [
        (max(t["start_utc"], event.start_utc), min(t["end_utc"], event.end_utc))
        for t in times
        if t["start_utc"] < event.end_utc and t["end_utc"] > event.start_utc
    ]
    inside = [(a, b) for a, b in inside if parse_utc(b) - parse_utc(a) >= UNIT_MIN]  # more than a sliver of it
    if inside:
        return out | {"here": [ctx.local(inside[0][0]), ctx.local(inside[-1][1])]}
    out["elsewhere"] = ctx.local(times[0]["start_utc"]) if times else None
    waits = unfinished_by(ctx, found["id"], event.start_utc, ctx.memo["plan_id"])
    return out | ({"waits": waits} if waits else {})


def unfinished_by(ctx: Ctx, task_id: int, start_utc: str, plan_id: int | None) -> str | None:
    """What a task waits for that the plan hasn't done by `start_utc`: the step above it (core/steps.py, the plan's own
    rule: open steps only) or a to-do it waits on, the first such, by name. 1 Dec, a tester's LING 1100: the class was
    for Final Presentations, which waits for Rubric; Rubric took the class's time and the panel said only "Not planned
    here: Friday has it Mon 9:15pm"."""
    task = one(ctx.conn, "SELECT parent_id FROM items WHERE id = ? AND user_id = ?", [task_id, ctx.user_id])
    before: list[int] = []
    if task is not None and task["parent_id"] is not None:
        open_steps = {
            r["id"]: r["created_utc"]
            for r in rows(
                ctx.conn,
                "SELECT id, created_utc FROM items WHERE parent_id = ? AND user_id = ? AND status = 'todo' "
                "AND when_kind != 'fixed'",
                [task["parent_id"], ctx.user_id],
            )
        }
        given = (kv_get(ctx.conn, "project_order", {}, ctx.user_id) or {}).get(str(task["parent_id"]), [])
        rest = kv_get(ctx.conn, "project_rest", {}, ctx.user_id) or {}
        alone = set(kv_get(ctx.conn, "steps_any_time", [], ctx.user_id) or []) | {v for v in rest.values() if v}
        chosen = steps.read(kv_get(ctx.conn, steps.KEY, {}, ctx.user_id))
        before += steps.waits_of(steps.listed(open_steps, given), chosen, alone).get(task_id, [])
    before += [d for d in waiting_on(ctx).get(task_id, []) if d not in before]
    for other in before:
        last = one(
            ctx.conn,
            "SELECT MAX(b.end_utc) AS last, i.title FROM items i "
            "LEFT JOIN blocks b ON b.item_id = i.id AND b.plan_id = ? WHERE i.id = ? AND i.user_id = ?",
            [plan_id, other, ctx.user_id],
        )
        if last is not None and (last["last"] is None or last["last"] > start_utc):
            return str(last["title"])
    return None


def shown_calendar(ctx: Ctx, item_id: int, calendar: str | None) -> str | None:
    """The calendar an event is shown as: its own, or, that one hidden, another it's on that shows (27 Nov, a user's
    notes: Thanksgiving, shown through one holiday calendar, wore the hidden one's name and green)."""
    from friday.core.calendars import hidden_calendars
    from friday.planner.hidden import also_on

    hidden = hidden_calendars(ctx.settings["calendar_look"])
    if not calendar or calendar not in hidden:
        return calendar
    if "also_on" not in ctx.memo:
        ctx.memo["also_on"] = also_on(ctx.conn, ctx.user_id)
    shown = sorted(ctx.memo["also_on"].get(item_id, set()) - set(hidden))
    return shown[0] if shown else calendar


def calendar_repeat(ctx: Ctx, series_id: int | None) -> bool:
    """Whether a time is one of a calendar's own repeats (made there, read in), not one Friday made."""
    if series_id is None:
        return False
    if "calendar_repeats" not in ctx.memo:
        ctx.memo["calendar_repeats"] = {
            r[0]
            for r in ctx.conn.execute(
                "SELECT id FROM series WHERE user_id = ? AND external_id IS NOT NULL", [ctx.user_id]
            )
        }
    return series_id in ctx.memo["calendar_repeats"]


def event_facts(ctx: Ctx, item: Item) -> dict[str, Any]:
    """An event's calendar, category and whether it counts as busy."""
    if item.when != "fixed":
        return {}
    link = links(ctx).get(item.id or 0)
    if "moving_to" not in ctx.memo:
        ctx.memo["moving_to"] = moving_to(ctx.conn, ctx.user_id)
    moving = ctx.memo["moving_to"]
    now = moving[item.id] if item.id in moving else link.calendar if link else going_to(ctx, item.id)
    calendar = shown_calendar(ctx, item.id or 0, now)
    placed = place(ctx, item.id, item.title, calendar, item.location)
    category = placed.category
    reason = left_out(item.title, calendar, item.free, ctx.settings["categories"], ctx.settings["busy"])
    # one you said you're not going to (30 Oct: "when i click an event (like salsa) it should give me the option to
    # skip"): on your calendar still, its time Friday's to plan; an all-day one never blocked time, but for one that
    # kept its day from work, which you skip (24 Dec, the user's answer: its card and the calendar said nothing of it)
    all_day = is_whole_day(ctx, item)
    if "events_skipped" not in ctx.memo:
        ctx.memo["events_skipped"] = set(kv_get(ctx.conn, EVENTS_SKIPPED, [], ctx.user_id) or [])
    skipped_day = all_day and not item.blocks_time and item.id in ctx.memo["events_skipped"]
    if reason == "free":
        # Marked free in its calendar: worked through until you choose (16 Nov, a client's note: free events had none
        # of the three choices); going, it takes your time as a busy one does; skipped, it's crossed out.
        if "events_going" not in ctx.memo:
            ctx.memo["events_going"] = going_ids(ctx.conn, ctx.user_id)
        if item.id in ctx.memo["events_going"] and item.blocks_time:
            reason = None
        elif skipped_day or (not item.blocks_time and not all_day):
            reason = None  # said below: skipped or worked through, as you chose
    if not reason and not item.blocks_time and not all_day:
        # skipped, or worked through: there, but its time is work's (event_choice, 12 Nov), drawn as it is
        if "events_through" not in ctx.memo:
            ctx.memo["events_through"] = set(kv_get(ctx.conn, "events_through", [], ctx.user_id) or [])
        reason = "through" if item.id in ctx.memo["events_through"] else "skipped"
    if not reason and skipped_day:
        reason = "skipped"
    if "chroma_colors" not in ctx.memo:
        ctx.memo["chroma_colors"] = kv_get(ctx.conn, "chroma_colors", {}, ctx.user_id) or {}
    return {
        "chroma_color": ctx.memo["chroma_colors"].get(event_key(link.event_id)) if link else None,
        "calendar": calendar,
        "calendar_color": (ctx.settings["calendar_look"].colors.get(calendar) or own_color(ctx, calendar))
        if calendar
        else None,
        # read from a calendar that takes changes; or on its way to one (made or moved here, not read back yet): the
        # save waiting carries every change (11 Dec: a moved event's Calendar row locked until the calendar read it)
        "saves_to_calendar": saves(ctx, link) if link else now is not None,
        "calendar_repeat": calendar_repeat(ctx, item.series_id),
        "category": category.name if category else None,
        "category_color": category.color if category else None,
        "category_by": placed.by,
        "category_like": placed.like,
        "category_hint": placed.hint,
        "holds": held_task(ctx, item.id, item),
        "blocks_time": item.blocks_time,
        "left_out": reason,
        "filtered": is_filtered(item.title, ctx.settings["categories"]),
        "hidden_calendar": ctx.hidden.calendar(item.id),
    }


def length_by(ctx: Ctx, item: Item) -> Literal["you", "friday"] | None:
    """Whose length it is: one you gave, or Friday's to decide; None for what has no one length (an event, a goal). A
    repeat made before 22 Dec didn't keep whose: one that isn't its kind's usual was typed."""
    if item.when == "fixed" or item.amount != "fixed":
        return None
    if item.duration_source is None:
        kind = ctx.settings["presets"].get(item.preset or "")
        return "friday" if item.duration_units in (None, kind.duration_units if kind else None) else "you"
    return "you" if item.duration_source == "you" else "friday"


def times_of(ctx: Ctx, item: Item) -> tuple[str | None, str | None]:
    """An event's start and end on your clock; neither for a to-do."""
    if item.start_utc and item.end_utc:
        return event_local(parse_utc(item.start_utc), parse_utc(item.end_utc), ctx.tz)
    return ctx.local(item.start_utc), ctx.local(item.end_utc)


def is_whole_day(ctx: Ctx, item: Item) -> bool:
    start, end = times_of(ctx, item)
    return bool(start and end and start.endswith("T00:00") and end.endswith("T00:00"))


def item_out(ctx: Ctx, item: Item, done: Done = NOTHING) -> ItemOut:
    area = area_names(ctx.conn, ctx.user_id).get(item.area_id) if item.area_id else None
    start, end = times_of(ctx, item)
    now = stand(item, done)
    units = item.duration_units
    return ItemOut(
        id=item.id or 0,
        title=item.title,
        of=owner_of(ctx, item),
        preset=item.preset,
        area=area,
        tags=item.tags,
        parent_id=item.parent_id,
        when=item.when,
        start=start,
        end=end,
        release=ctx.local(item.release_utc),
        due=ctx.local(item.due_utc),
        amount=item.amount,
        duration_min=now.whole if now.whole is not None or units is None else units * UNIT_MIN,
        firmness=item.firmness,
        importance=item.importance,
        energy=item.energy,
        shape=item.shape,
        color=item.color,
        notes=item.notes,
        long_term=item.long_term,
        background=item.background,
        expires=item.expires,
        pointless_late=pointless_late(item, ctx.settings),
        fading_late=fading_late(item, ctx.settings),
        cushion=item_cushion(ctx, item, area),
        certainty=item.certainty,
        event_kind=item.event_kind,
        status=item.status,
        series_id=item.series_id,
        occurrence_date=item.occurrence_date,
        done_min=now.done,
        remaining_min=now.left if item.when != "fixed" else None,
        share=now.share,
        timed_min=now.timed,
        length_range=[now.least, now.most] if now.least and now.most else None,
        left_after=left_after(item, done),
        estimate=item.estimate_detail,
        guess_min=item.friday_estimate_units * UNIT_MIN if item.friday_estimate_units else None,
        length_by=length_by(ctx, item),
        buffer_before_min=item.buffer_before_min,
        buffer_after_min=item.buffer_after_min,
        location=item.location or None,
        alert_min=item.alert_min,
        **event_facts(ctx, item),
    )


def check_title(given: Mapping[str, Any]) -> None:
    """Something new has a title: nothing said at all was a crash, not a word (audit, 8 Nov; a repeat's, 23 Dec)."""
    if not str(given.get("title") or "").strip():
        raise FieldError("title", "give it a title: what is it?")


def check_parent(ctx: Ctx, item_id: int | None, parent_id: int | None) -> None:
    """A parent exists, isn't fixed, and isn't the item or one of its descendants (§6.5)."""
    seen = set()
    at = parent_id
    while at is not None and at not in seen:
        if at == item_id:
            raise FieldError("parent_id", f"{called(ctx, item_id)} can't be inside itself or what's inside it")
        parent = load_item(ctx.conn, at, ctx.user_id)
        if parent is None:
            raise FieldError("parent_id", f"Item T{at} isn't there any more: it may have been deleted")
        if at == parent_id and parent.when == "fixed":
            raise FieldError("parent_id", f"{called(ctx, at)} is an event at a set time, so it can't hold other items")
        seen.add(at)
        at = parent.parent_id


def waiting_on(ctx: Ctx) -> dict[int, list[int]]:
    """Each item's unfinished items it depends on: the `items` query's and `projects`' steps' `waiting_on`."""
    waiting: dict[int, list[int]] = {}
    for r in rows(
        ctx.conn,
        "SELECT d.item_id, d.depends_on_id FROM dependencies d JOIN items o ON o.id = d.depends_on_id "
        "WHERE o.user_id = ? AND o.status = 'todo' ORDER BY d.depends_on_id",
        [ctx.user_id],
    ):
        waiting.setdefault(r["item_id"], []).append(r["depends_on_id"])
    return waiting


def require_item(ctx: Ctx, item_id: int) -> Item:
    item = load_item(ctx.conn, item_id, ctx.user_id)
    if item is None:
        gone = "isn't there any more: it may have been deleted. Reload the page"
        raise FieldError("id", f"That item (T{item_id}) {gone}")
    return item


def planned_itself(ctx: Ctx, item: Item, name: str) -> Item:
    """`item`, to be given a time: not a project with steps in it, which is planned by them (24 Dec: an hour locked for
    one held nothing)."""
    if item.id in with_steps(ctx.conn, ctx.user_id):
        raise FieldError(name, f"{item.title} is planned by its steps: pick one of them instead")
    return item


def called(ctx: Ctx, item_id: int) -> str:
    """An item as an error names it (8 Nov: "T5 waiting for T7 would make a loop"): its title, with its id for the
    command line and agents."""
    item = load_item(ctx.conn, item_id, ctx.user_id)
    return f"“{item.title}” (T{item_id})" if item is not None else f"item T{item_id}"


def update_item(ctx: Ctx, before: Item, after: Item) -> None:
    old, new = item_to_row(before), item_to_row(after)
    changes = {k: v for k, v in new.items() if old.get(k) != v}
    if changes:
        ctx.db.update("items", {"id": before.id}, changes | {"updated_utc": ctx.now_text})
