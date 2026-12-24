"""Which events you could skip in a week with more due than fits (personal's): each upcoming event's
title rated once by the AI and kept (kv `event_ratings`), and the ones you said you go to (kv `events_going`), which
are never offered again. Triage reads both; the job loop rates new titles as they arrive."""

import json
import re
import sqlite3
from typing import Any

from friday.api.commands import (
    CategoryMergeInput,
    Changed,
    EditInput,
    EventCategoryInput,
    EventChoiceInput,
    EventGoingInput,
    EventHoldInput,
    EventKeepInput,
)
from friday.commands.categories import CHOICES, clues_for, told
from friday.commands.fields import is_whole_day, planned_itself, require_item
from friday.commands.items import edit
from friday.commands.registry import Ctx, command
from friday.commands.settings import write_setting
from friday.core.calendars import rating_key
from friday.core.db import rows, transaction
from friday.core.items import FieldError
from friday.core.time import format_utc
from friday.ingest import llm
from friday.ingest.rating import guessed, rate
from friday.planner.hidden import Hidden, hidden_of
from friday.planner.snapshot import EVENTS_GOING, EVENTS_SKIPPED, EVENTS_YOU_GO_TO, going_ids, gone_to_titles
from friday.planner.store import another_ai, kv_get, kv_set, load_settings

AHEAD_DAYS = 14


def rate_upcoming(conn: sqlite3.Connection, now_utc: int, user_id: int = 1, client: Any | None = None) -> int:
    """Rate the titles of the next two weeks' events not rated yet, and once a day those only guessed from their words
    (no AI then, or it failed: every call did while the event list went to the command as an option); returns how
    many were asked. Nothing of a calendar you hid is asked about or said (24 Dec, the audit: asked in words, the AI
    heard nothing of it, and here it was sent every title on it)."""
    settings = load_settings(conn, user_id)
    hidden = hidden_of(conn, settings, user_id)
    found = [
        r
        for r in rows(
            conn,
            "SELECT id, title, location FROM items WHERE user_id = ? AND when_kind = 'fixed' AND status = 'todo' "
            "AND start_utc >= ? AND start_utc < ? ORDER BY start_utc",
            [user_id, format_utc(now_utc), format_utc(now_utc + AHEAD_DAYS * 1440)],
        )
        if not hidden.calendar(r["id"])
    ]
    kept = kv_get(conn, "event_ratings", {}, user_id)
    today = format_utc(now_utc)[:10]
    retry = kv_get(conn, "event_ratings_retried", None, user_id) != today
    categories = [c.name for c in settings["categories"].categories]
    # Rated before it was asked for a category, or put in one since deleted: once a day, again, so its events get
    # their color.
    uncolored = lambda k: (  # noqa: E731
        retry and bool(categories) and ("category" not in kept[k] or kept[k]["category"] not in [*categories, ""])
    )
    new = sorted(
        {
            r["title"]
            for r in found
            if (k := rating_key(r["title"])) not in kept or (retry and guessed(kept[k])) or uncolored(k)
        }
    )
    if not new:
        return 0
    # what Friday knows of each, and what each category has meant for you, as clues for Claude: no extra call, the
    # same one the skip ratings make (31 Oct)
    first = {r["title"]: r for r in reversed(found)}
    kinds, unsaid = settings["categories"], only_hidden(conn, user_id, hidden)
    told_ = told(conn, user_id, kinds, [first[t] for t in new if t in first], unsaid) if categories else {}
    examples = clues_for(conn, user_id, kinds).examples(unsaid=unsaid) if categories else {}
    rated = rate(
        new,
        client if client is not None else llm.client(settings["llm"]),
        settings["llm"].small_model,
        categories,
        told_,
        examples,
        lambda: another_ai(conn, settings["llm"], user_id),
    )
    keep_ratings(conn, rated, user_id)
    if retry:
        kv_set(conn, "event_ratings_retried", today, user_id)
    return len(new)


def only_hidden(conn: sqlite3.Connection, user_id: int, hidden: Hidden) -> set[str]:
    """The titles, as keys, that only events on calendars you hid have."""
    if not hidden.events:
        return set()
    every = rows(conn, "SELECT id, title FROM items WHERE user_id = ? AND when_kind = 'fixed'", [user_id])
    away, shown = set(), set()
    for r in every:
        (away if hidden.calendar(r["id"]) else shown).add(rating_key(r["title"]))
    return away - shown


def keep_ratings(conn: sqlite3.Connection, rated: dict[str, dict], user_id: int) -> None:
    """New ratings, onto the ones there are by now: the AI may take a minute to answer, and what you changed meanwhile
    stands (23 Dec, the audit: a category merged into another while it was asked came back, written over). One put in a
    category that's gone since is left without one, to be asked about again."""
    with transaction(conn):
        there = {c.name for c in load_settings(conn, user_id)["categories"].categories} | {""}
        for key, said in rated.items():
            if "category" in said and said["category"] not in there:
                rated = rated | {key: {k: v for k, v in said.items() if k != "category"}}
        kv_set(conn, "event_ratings", (kv_get(conn, "event_ratings", {}, user_id) or {}) | rated, user_id)


# A meal stays a meal: folded into another category, it isn't taken along but asked about again.
MEAL = re.compile(r"\b(breakfast|brunch|lunch|dinner|supper|meals?)\b", re.IGNORECASE)


@command("category_merge")
def category_merge(ctx: Ctx, inp: CategoryMergeInput) -> Changed:
    """One category folded into another (31 Oct: "remove campus events as a category ... classify all of them under
    social (unless they are meals)"): its words join the other's, the events Claude put in it move with them (a
    meal's is asked again), and it's gone. Undo brings it back."""
    found = ctx.settings["categories"]
    gone = next((c for c in found.categories if c.name == inp.name), None)
    into = next((c for c in found.categories if c.name == inp.into), None)
    if gone is None:
        raise FieldError("name", f"there's no category called {inp.name}")
    if into is None or into is gone:
        raise FieldError("into", f"there's no other category called {inp.into}")
    words = "|".join(p for p in (into.pattern, gone.pattern) if p.strip())
    categories = tuple(
        c.model_copy(update={"pattern": words}) if c is into else c for c in found.categories if c is not gone
    )
    rule = found.filter
    if rule is not None and gone.slug in rule.except_:
        kept_out = tuple(dict.fromkeys(into.slug if s == gone.slug else s for s in rule.except_))
        rule = rule.model_copy(update={"except_": kept_out})
    write_setting(
        ctx, "categories", found.model_copy(update={"categories": categories, "filter": rule}).model_dump(by_alias=True)
    )
    chosen = kv_get(ctx.conn, CHOICES, {}, ctx.user_id) or {}
    if gone.name in chosen.values():  # what you chose goes along, a meal too: you said so
        moved_choices = {k: into.name if c == gone.name else c for k, c in chosen.items()}
        ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": CHOICES}, {"value": json.dumps(moved_choices)})
    ratings = kv_get(ctx.conn, "event_ratings", {}, ctx.user_id) or {}
    theirs = {k: r for k, r in ratings.items() if r.get("category") == gone.name}
    moved = {k: r | {"category": into.name} for k, r in theirs.items() if not MEAL.search(k)}
    asked = {k: {f: v for f, v in r.items() if f != "category"} for k, r in theirs.items() if MEAL.search(k)}
    if theirs:
        ctx.db.upsert(
            "kv", {"user_id": ctx.user_id, "key": "event_ratings"}, {"value": json.dumps(ratings | moved | asked)}
        )
    n = len(moved)
    return Changed(message=f"{gone.name} joined {into.name}" + (f": {n} event{'s' * (n != 1)} moved" if n else ""))


@command("event_category")
def event_category(ctx: Ctx, inp: EventCategoryInput) -> Changed:
    """The category you choose for an event, for every event with its title: it comes before your words, Claude's
    and the clues', and the events most like it follow it (commands/categories.py). None lets Friday decide again;
    "" says it has none."""
    item = require_item(ctx, inp.id)
    if item.when != "fixed":
        raise FieldError("id", f"{item.title} isn't an event")
    named = {c.name for c in ctx.settings["categories"].categories}
    if inp.category and inp.category not in named:
        raise FieldError("category", f"there's no category called {inp.category}")
    chosen = dict(kv_get(ctx.conn, CHOICES, {}, ctx.user_id) or {})
    key = rating_key(item.title)
    if inp.category is None:
        chosen.pop(key, None)
    else:
        chosen[key] = inp.category
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": CHOICES}, {"value": json.dumps(chosen)})
    if inp.category is None:
        return Changed(message=f"Friday chooses {item.title}'s category again")
    if not inp.category:
        return Changed(message=f"{item.title} has no category now")
    return Changed(message=f"{item.title} is {inp.category} now, and events like it follow")


@command("event_going")
def event_going(ctx: Ctx, inp: EventGoingInput) -> Changed:
    """You go to this event: Friday only offers to skip it again for work that can't be done late."""
    # titles in a list of their own (24 Nov: kept among the free events' ids, sorting them both crashed)
    going = sorted(gone_to_titles(ctx.conn, ctx.user_id) | {rating_key(inp.title)})
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": EVENTS_YOU_GO_TO}, {"value": json.dumps(going)})
    return Changed(message=f"You're going to {inp.title}: only suggested again for work that can't be done late")


@command("event_hold", affects_plan=True)
def event_hold(ctx: Ctx, inp: EventHoldInput) -> Changed:
    """An event whose time is for a task: the planner puts the task there, from the start for as long as it has
    left, and keeps other work off all of it (planner/holds.py). No task makes it an event like any other again.
    27 Oct: "A4dd" is when you write "CS A4 Design Doc"."""
    event = require_item(ctx, inp.id)
    if event.when != "fixed":
        raise FieldError("id", f"{event.title} isn't an event")
    holds = {str(k): v for k, v in (kv_get(ctx.conn, "event_holds", {}, ctx.user_id) or {}).items()}
    if inp.task_id is None:
        holds.pop(str(event.id), None)
        said = f"{event.title} is an event like any other again"
    else:
        task = require_item(ctx, inp.task_id)
        if task.when == "fixed" or task.status != "todo":
            raise FieldError("task_id", f"{task.title} isn't a task to do")
        planned_itself(ctx, task, "task_id")
        holds[str(event.id)] = task.id
        said = f"{event.title}'s time is for {task.title}"
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "event_holds"}, {"value": json.dumps(holds)})
    # Said again (or let go), it holds as firmly as at first: no longer loosened by a lock that made work late.
    loose = [e for e in kv_get(ctx.conn, "event_holds_loose", [], ctx.user_id) or [] if e != event.id]
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "event_holds_loose"}, {"value": json.dumps(loose)})
    return Changed(message=said)


def keep(ctx: Ctx, event_id: int, going: bool) -> None:
    """An optional event you're going to this time, or not said to be any more."""
    was = set(kv_get(ctx.conn, "events_kept", [], ctx.user_id))
    now = was | {event_id} if going else was - {event_id}
    if now != was:
        ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "events_kept"}, {"value": json.dumps(sorted(now))})


@command("event_choice", affects_plan=True)
def event_choice(ctx: Ctx, inp: EventChoiceInput) -> Changed:
    """What you'll do in an event's time (12 Nov: "the work through it button should not be the same as the skip
    button"): go, and work keeps off it; work through it, there but working, so Friday plans work in its time and the
    event is drawn as it is; or skip it, not going, crossed out with its time free. Going or skipping lets go of a
    to-do its time was for."""
    event = require_item(ctx, inp.id)
    if event.when != "fixed":
        raise FieldError("id", f"{event.title} isn't an event")
    # an all-day event that takes no time from work goes on taking none: its whole day isn't what you said (24 Dec, the
    # audit: a birthday skipped, then gone to, kept the day's work off it). One that did is remembered while you skip
    # it: going, it keeps its day again (24 Dec, the user's answer: only Undo could take skipping it back)
    whole = is_whole_day(ctx, event)
    skipped = set(kv_get(ctx.conn, EVENTS_SKIPPED, [], ctx.user_id) or [])
    keeps = event.blocks_time or not whole or event.id in skipped
    now_skipped = skipped | {event.id} if inp.choice == "skip" and whole and keeps else skipped - {event.id}
    if now_skipped != skipped:
        value = {"value": json.dumps(sorted(now_skipped))}
        ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": EVENTS_SKIPPED}, value)
    through = [e for e in kv_get(ctx.conn, "events_through", [], ctx.user_id) or [] if e != event.id]
    if inp.choice == "through":
        through.append(event.id)
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "events_through"}, {"value": json.dumps(sorted(through))})
    if inp.choice != "through":
        holds = {str(k): v for k, v in (kv_get(ctx.conn, "event_holds", {}, ctx.user_id) or {}).items()}
        if holds.pop(str(event.id), None) is not None:
            ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "event_holds"}, {"value": json.dumps(holds)})
    # titles saved among these ids before 24 Nov move to their own list first, so rewriting the ids keeps them
    titles = gone_to_titles(ctx.conn, ctx.user_id)
    if titles != set(kv_get(ctx.conn, EVENTS_YOU_GO_TO, [], ctx.user_id) or []):
        ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": EVENTS_YOU_GO_TO}, {"value": json.dumps(sorted(titles))})
    going = [e for e in going_ids(ctx.conn, ctx.user_id) if e != event.id]
    if inp.choice == "going" and event.free and keeps:
        going.append(event.id)  # marked free in its calendar: going makes it take your time, in Friday only
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": EVENTS_GOING}, {"value": json.dumps(sorted(going))})
    # Going keeps an optional event (gym), the others let it go: in this change, so one undo takes it all back (23 Dec,
    # the audit: the card sent `event_keep` beside it, and ⌘Z undid only the last)
    keep(ctx, event.id, inp.choice == "going")
    blocks = inp.choice == "going" and keeps
    if event.blocks_time != blocks:
        edit(ctx, EditInput(id=event.id, blocks_time=blocks))  # as Edit would: its calendar told, one time alone
    said = {
        "going": f"Going to {event.title}: work keeps off it" if keeps else f"Going to {event.title}",
        "through": f"Working through {event.title}: Friday can plan work in its time",
        "skip": f"Skipping {event.title}: its time is free",
    }
    return Changed(message=said[inp.choice])


@command("event_keep", affects_plan=True)
def event_keep(ctx: Ctx, inp: EventKeepInput) -> Changed:
    """Go to an optional event this time (gym on Thursday): work keeps off it as off any event. `going` false
    leaves it to Friday again, to give to work when work needs it."""
    item = require_item(ctx, inp.id)
    keep(ctx, item.id, inp.going)
    said = f"Going to {item.title}: work keeps off it" if inp.going else f"{item.title}: Friday decides"
    return Changed(message=said)
