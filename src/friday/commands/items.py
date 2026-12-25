"""Items, dependencies and areas: add, edit, drop, reopen, done, depend, undepend, area_add, area_edit."""

import dataclasses
import json
import math
import re
from collections.abc import Iterable, Mapping
from datetime import date
from typing import Any

from friday.api.commands import (
    AddInput,
    AddOutput,
    AreaEditInput,
    AreaInput,
    AreaOut,
    Changed,
    DependInput,
    DoneInput,
    EditInput,
    ItemDone,
    ItemRef,
    ItemResult,
    OccurrenceChange,
)
from friday.commands.asked import write_asked
from friday.commands.estimates import LENGTHS, as_guessed, decided, fitted_chunk, friday_guess, item_guess, read_as
from friday.commands.eventwrites import queue_event_write
from friday.commands.fields import (
    all_day_is_free,
    check_parent,
    check_title,
    given_fields,
    insert_item,
    item_out,
    new_item,
    paint_for_new,
    preset_name,
    require_item,
    to_item_values,
    update_item,
    with_alert,
)
from friday.commands.project_steps import DESCENDANTS, keep_rest, last_step_finished, project_reopened_by, rest_renamed
from friday.commands.registry import Ctx, command
from friday.commands.series import (
    TIME_KEYS,
    added_repeat,
    as_made,
    calendar_of,
    create_series,
    load_series,
    own_day,
    refuse_external,
    retimed,
    timing_on,
    without_times,
)
from friday.commands.series_days import move_from, moves_day
from friday.commands.settings import write_setting
from friday.commands.taken_off import put_back
from friday.commands.timer import done_said, stop_timer, stop_when_done, tapped_seconds, write_progress
from friday.core.db import one, rows
from friday.core.guess import course_of, fallback_kind, guess_preset, kind_there, tag_in
from friday.core.items import (
    FieldError,
    Item,
    amount_units,
    apply_preset,
    validate,
    with_defaults,
    with_its_most,
    would_create_cycle,
)
from friday.core.presets import in_use, kind_called
from friday.core.quickadd import parse
from friday.core.rows import item_from_row
from friday.core.textnorm import identity_text, norm, plain_words
from friday.core.time import UNIT_MIN, format_utc, to_local
from friday.estimate.durations import Guess, bias_ratio, history
from friday.estimate.size import size_of
from friday.planner.elsewhere import ASKED
from friday.planner.prep import is_exam
from friday.planner.progress import Done, actual_minutes, done_by_item, fridays, progress_rows, stand
from friday.planner.store import area_names, kv_get

PARSED_TIMES = {"start_local": "start", "end_local": "end", "release_local": "release", "due_local": "due"}
PARSED_UNITS = {
    "duration_units": "duration_min",
    "min_units": "min_min",
    "ideal_units": "ideal_min",
    "max_units": "max_min",
}


@command("add", affects_plan=True)
def add(ctx: Ctx, inp: AddInput, zone: str | None = None, instructions: Mapping[str, float] | None = None) -> AddOutput:
    """Create an item from fields or from a quick-add line."""
    # `instructions`: the size those of one from Canvas say (24 Dec, change 7; commands/sizes.py)
    # the phone's words from when they were typed, never later than now (23 Dec, the audit: "tomorrow 3pm", typed with
    # the Mac shut, was the day after the Mac was opened)
    typed = min(ctx.now_utc, int(tapped_seconds(ctx, inp.at) // 60)) if inp.at else ctx.now_utc
    given, warnings, repeat, kind_typed = from_text(ctx, inp.text, typed) if inp.text else ({}, [], {}, False)
    if zone is not None:  # a calendar link's repeat, made in another time zone than yours (commands/feeds.py)
        repeat["zone"] = zone
    given = with_alert(all_day_is_free(given | given_fields(inp)))
    if given.get("duration_min", 0) is None:  # "Friday decides", over a length in the words too: as if you'd given none
        given.pop("duration_min")  # (22 Dec: it was made with no length at all, and never planned)
    check_title(given)
    # a step whose words name no kind is its project's kind of step, as a template's steps are: typed into a Project it
    # was guessed as a loose to-do, an Errand (29 Nov, the user: "why do projects fall under errands and not like
    # assignments"). A time or a kind its words name (an event, lunch, quiz prep) is kept.
    # So is one typed as such ("Pick up scissors /errand": 24 Dec, the audit, it was made an Assignment).
    chosen = kind_typed or inp.preset is not None
    if given.get("parent_id") is not None and not chosen and (kind := step_kind(ctx, int(given["parent_id"]))):
        # an Errand is what a loose to-do with no due falls back to; a dated one is a Task, as before (C97)
        undated = not given.get("due") and not given.get("start")
        loose = (None, kind_there("Errand", ctx.settings["presets"]))
        fallback = given.get("preset") == "Errand" or (given.get("preset") in loose and undated)
        if fallback and not named_kind(ctx, str(given.get("title"))):
            given["preset"] = kind
    given = exact_length(ctx, with_guesses(ctx, given))
    if given.get("parent_id") is not None and inp.preset is None and given.get("preset") == "Project":
        # A step whose words say "project" ("Email project partner") is a step, not a project of its own with a
        # project's ten hours (17 Nov, the sweep); a sub-project is one you make a Project yourself.
        given.pop("preset")
    after, before = repeat.pop("after", []) + inp.after, repeat.pop("before", []) + inp.before
    if inp.every:  # the picker's repeat over one typed in the text ("Run every tue" with Every day chosen)
        repeat["every"] = inp.every
        repeat.pop("rrule", None)
    if (inp.every or inp.due) and (given.get("due") or not given.get("release")):
        repeat.pop("dtstart_local", None)  # the first day of the words' own repeat or due, not of the one picked
    given, repeat = weekly_target(ctx, given, repeat)
    if inp.per_window:
        repeat["per_window"] = inp.per_window
    if inp.exceptions and not ("every" in repeat or "rrule" in repeat):
        raise FieldError("exceptions", "only a repeat has times that differ")
    if "every" in repeat or "rrule" in repeat:
        series_id, made = create_series(ctx, given, repeat, calendar=inp.calendar)
        warnings += [said for change in inp.exceptions if (said := excepted(ctx, series_id, change))]
        title, repeats = added_repeat(ctx, series_id)
        return AddOutput(series_id=series_id, title=title, repeats=repeats, occurrences=made, warnings=warnings)
    values = to_item_values(ctx, given)
    values |= estimated_length(ctx, values, given, warnings, instructions)
    item = due_is_a_deadline(new_item(ctx, values), values)
    check_parent(ctx, None, item.parent_id)
    item_id = insert_item(ctx, item)
    if item.parent_id is not None:
        keep_rest(ctx, item.parent_id)  # a new step takes from the project's "More on" step
        reopen_project_of(ctx, item_id)
    if inp.calendar == "" and item.when == "fixed":  # kept only in Friday, even after a default calendar is chosen
        mine = kv_get(ctx.conn, "friday_only_events", [], ctx.user_id) or []
        ctx.db.upsert(
            "kv", {"user_id": ctx.user_id, "key": "friday_only_events"}, {"value": json.dumps([*mine, item_id])}
        )
    queue_event_write(ctx, require_item(ctx, item_id), "save", target=inp.calendar)
    for other in after:
        add_dependency(ctx, item_id, resolve_ref(ctx, other, warnings), 1.0, 0)
    for other in before:
        add_dependency(ctx, resolve_ref(ctx, other, warnings), item_id, 1.0, 0)
    return AddOutput(item=item_out(ctx, require_item(ctx, item_id)), warnings=warnings)


def excepted(ctx: Ctx, series_id: int, change: OccurrenceChange) -> str | None:
    """One time of a new repeat made different: skipped, or its own place, times or title (an edit of that occurrence
    alone, as any). What couldn't be done, said back; nothing when it was."""
    found = one(
        ctx.conn,
        "SELECT id FROM items WHERE series_id = ? AND occurrence_date = ? AND status = 'todo'",
        [series_id, change.date],
    )
    if found is None:
        return f"It doesn't happen on {change.date}, so nothing changed that day"
    if change.skip:
        ctx.db.update("items", {"id": found["id"]}, {"status": "skipped", "updated_utc": ctx.now_text})
        return None
    fields = change.model_dump(exclude={"date", "skip"}, exclude_none=True)
    if fields:
        edit(ctx, EditInput(id=found["id"], **fields))
    return None


def with_guesses(ctx: Ctx, given: dict[str, Any]) -> dict[str, Any]:
    """A kind and a tag read from the title when you gave neither; events are left alone. A tag of "" is No tag, picked:
    none, whatever the title names (25 Dec: the tag taken off in the add box came back)."""
    no_tag = given.get("area") == ""
    if no_tag:
        given = given | {"area": None}
    title = given.get("title") or ""
    if not title or given.get("when") == "fixed" or given.get("start"):
        return given
    out = dict(given)
    if not out.get("preset"):
        guessed = guess_preset(title, in_use(ctx.settings["presets"], ctx.settings["school"]))
        if guessed:
            out["preset"] = guessed
    if not out.get("area") and not no_tag and (tag := tag_said(ctx, title)):
        out["area"] = tag
    return out


def tag_said(ctx: Ctx, title: str) -> str | None:
    """The tag a title says without a #: a course's code, or one of your tags by its name alone."""
    tags = list(area_names(ctx.conn, ctx.user_id).values())
    return course_of(title, ctx.today.year, tags) or tag_in(title, tags)


def named_kind(ctx: Ctx, title: str) -> str | None:
    """The kind a title's words name ("quiz prep", "reading"), as quick-add and `with_guesses` read them."""
    return guess_preset(title, in_use(ctx.settings["presets"], ctx.settings["school"]))


def step_kind(ctx: Ctx, parent_id: int) -> str | None:
    """The kind of a Project's steps: schoolwork, Assignments, as its templates' are (a plain Task when Friday isn't
    for school). Any other parent's steps are guessed as before."""
    parent = one(ctx.conn, "SELECT preset FROM items WHERE id = ? AND user_id = ?", [parent_id, ctx.user_id])
    if parent is None or parent["preset"] != "Project":
        return None
    wanted = "Assignment" if ctx.settings["school"] else "Task"
    return wanted if wanted in ctx.settings["presets"] else None


def exact_length(ctx: Ctx, given: dict[str, Any]) -> dict[str, Any]:
    """One length for a kind that stretches ("lunch every day 15m", where Routine is 30–45 minutes) is exactly that
    long, not the kind's usual range."""
    preset = ctx.settings["presets"].get(preset_name(ctx, given["preset"])) if given.get("preset") else None
    amount = given.get("amount", preset.amount if preset else None)
    length = given.get("duration_min")
    if amount != "elastic" or not length or any(k in given for k in ("min_min", "ideal_min", "max_min")):
        return given
    rest = {k: v for k, v in given.items() if k != "duration_min"}
    return rest | {"amount": "elastic", "min_min": length, "ideal_min": length, "max_min": length}


def weekly_target(ctx: Ctx, given: dict[str, Any], repeat: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """A target with no window ("MCAT practice /goal ~6h") is that much every week, its length the target."""
    preset = ctx.settings["presets"].get(preset_name(ctx, given["preset"])) if given.get("preset") else None
    target = given.get("amount", preset.amount if preset else None) == "target"
    if not target or given.get("due") or "every" in repeat or "rrule" in repeat:
        return given, repeat
    if given.get("duration_min") and not given.get("target_min"):
        given = {k: v for k, v in given.items() if k != "duration_min"} | {"target_min": given["duration_min"]}
    return given, repeat | {"every": "week"}


def from_text(ctx: Ctx, text: str, typed: int) -> tuple[dict[str, Any], list[str], dict[str, Any], bool]:
    """Quick-add fields in API form, the parser's warnings, the repeat and dependency parts, and whether its kind was
    typed ("/errand") or guessed from its words; "tomorrow" and "3pm" from when it was `typed` (UTC minutes)."""
    now_local = to_local(typed, ctx.tz)
    result = parse(
        text,
        now_local,
        ctx.day_start,
        area_names(ctx.conn, ctx.user_id).values(),
        in_use(ctx.settings["presets"], ctx.settings["school"]),
        lambda title: find_item(ctx, title),
    )
    fields = dict(result.fields)
    repeat = {k: fields.pop(k) for k in ("rrule", "per_window", "dtstart_local", "after", "before") if k in fields}
    given: dict[str, Any] = {}
    for name, value in fields.items():
        if name in PARSED_TIMES:
            given[PARSED_TIMES[name]] = value
        elif name in PARSED_UNITS:
            given[PARSED_UNITS[name]] = value * UNIT_MIN
        else:
            given[name] = value
    if "start" in given:
        given["when"] = "fixed"
    return given, list(result.warnings), repeat, any(s.kind == "preset" for s in result.spans)


def find_item(ctx: Ctx, title: str) -> int | None:
    wanted = identity_text(norm(title, ctx.settings["text"].rules()))
    newest = "SELECT id, title FROM items WHERE user_id = ? AND status = 'todo' ORDER BY created_utc DESC, id DESC"
    for row in rows(ctx.conn, newest, [ctx.user_id]):
        if identity_text(norm(row["title"], ctx.settings["text"].rules())) == wanted:
            return int(row["id"])
    return None


def resolve_ref(ctx: Ctx, ref: int | str, warnings: list[str]) -> int:
    if isinstance(ref, int):
        return ref
    found = find_item(ctx, ref)
    if found is None:
        raise FieldError("after", f"no item called {ref!r}")
    return found


def estimated_length(
    ctx: Ctx,
    values: dict[str, Any],
    given: dict[str, Any],
    warnings: list[str],
    instructions: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    """Friday's guess for every new fixed-amount flexible item; it sets the length only when none was given."""
    if values.get("start_utc") or values.get("amount", "fixed") != "fixed":
        return {}
    settings = ctx.settings["estimate"]
    area = area_names(ctx.conn, ctx.user_id).get(values.get("area_id")) if values.get("area_id") else None
    title, notes = values.get("title", ""), values.get("notes") or ""
    guess = friday_guess(ctx, title, area, values.get("preset"), notes, instructions)
    if "duration_min" in given:
        out = {"friday_estimate_units": guess.minutes // UNIT_MIN, "estimate_detail": guess.detail} if guess else {}
        out |= {"duration_source": "you", "your_estimate_units": values["duration_units"]}
        past = history(
            ctx.conn, area, values.get("preset"), ctx.now_utc, settings.window_days, ctx.user_id, ctx.settings
        )
        ratio = bias_ratio(past, settings)
        if ratio is not None:
            suggested = math.ceil(values["duration_units"] * ratio) * UNIT_MIN
            where = f" for {area}" if area else ""
            warnings.append(f"your estimates{where} run ×{ratio:.2f}: maybe {suggested} min")
        return out
    return as_guessed(guess) if guess else {"duration_source": "preset"}


def friday_decides(ctx: Ctx, item: Item, changed: Item, given: dict[str, Any]) -> Item:
    """The length of an edited to-do, when it's Friday's to decide: you said so (a length of null), or it was already
    Friday's guess and what it's read from changed: its words (not its number), its size (24 Dec: "problems 1-16", in
    its title or its notes), its tag or its kind."""
    if given.get("duration_min") is not None or changed.when == "fixed" or changed.amount != "fixed":
        return changed  # yours, or it has no one length now (a Side project is open-ended)
    if "duration_min" not in given:
        if item.duration_source == "you" or item.duration_units != item.friday_estimate_units:
            return changed
        areas = area_names(ctx.conn, ctx.user_id)

        def read(i: Item) -> tuple[Any, ...]:
            words = read_as(ctx, i.title, areas.get(i.area_id) if i.area_id else None)
            return i.preset, i.area_id, words, size_of(i.title, i.notes or "")

        if read(changed) == read(item):
            return changed
    if guess := item_guess(ctx, changed):
        return dataclasses.replace(changed, **as_guessed(guess))
    # nothing to go on: it keeps the length it had, rather than none and never be planned
    return dataclasses.replace(changed, duration_units=changed.duration_units or item.duration_units)


def guessed_minutes(ctx: Ctx, fields: dict[str, Any], instructions: Mapping[str, float] | None = None) -> int | None:
    """The length Friday would give a suggested task that has none: the Inbox shows it ("1h 30m, Friday's guess") so it
    isn't accepted unseen. `instructions`: the size they say, where it has any (commands/sizes.py)."""
    guess = guess_before_adding(ctx, fields, instructions)
    return guess.minutes if guess else None


def guess_before_adding(
    ctx: Ctx, fields: dict[str, Any], instructions: Mapping[str, float] | None = None
) -> Guess | None:
    """How long Friday would say a to-do not added yet takes, made the way `add` makes it but without adding anything
    (no new tag): in the Inbox, and in the add box as you type (24 Dec, change 7). None with a length or a time of its
    own, and for what has no one length."""
    if fields.get("duration_min") or fields.get("start") or fields.get("when") == "fixed":
        return None
    said = {k: fields[k] for k in ("title", "preset", "due", "notes") if fields.get(k)}
    if fields.get("area") is not None:  # "", No tag picked, too
        said["area"] = fields["area"]
    given = with_guesses(ctx, said)
    presets = ctx.settings["presets"]
    title = str(given.get("title") or "")
    tags = area_names(ctx.conn, ctx.user_id).values()
    typed = str(
        given.get("preset")
        or fallback_kind(title, bool(given.get("due")), presets, ctx.settings["school"], ctx.today.year, tags)
    )
    preset = kind_called(typed, presets)
    kind = presets.get(preset) if preset else None
    if kind is None or (kind.amount or "fixed") != "fixed":
        return None
    wanted = "".join(plain_words(str(given.get("area") or "")))
    area = next((n for n in area_names(ctx.conn, ctx.user_id).values() if "".join(plain_words(n)) == wanted), None)
    title, notes = str(given.get("title") or ""), str(given.get("notes") or "")
    return friday_guess(ctx, title, area, preset, notes, instructions)


# What a to-do's kind decides (DEFAULT_PRESETS' fields, less an event's): each changes with the kind while it's still
# the old kind's. When and how much go together: a length means something else once a to-do is open-ended or a target.
KIND_SETTINGS = ("shape", "min_chunk_units", "chunk_cost", "firmness", "importance", "neglect_carry", "energy",
                 "certainty")  # fmt: skip
KIND_AMOUNT = ("when", "amount")
KIND_LENGTHS = ("duration_units", "min_units", "ideal_units", "max_units", "target_units", "cap_units",
                "daily_ceiling_units")  # fmt: skip


def kind_made(ctx: Ctx, item: Item, preset: str | None) -> Item | None:
    """A to-do as this kind makes it on the item's dates, as add makes one: a kind's deadline only with a due, a due a
    deadline on any kind. A kind Friday doesn't have is a to-do's plain defaults; an event's kind is None."""
    kind = ctx.settings["presets"].get(preset or "")
    if kind is not None and kind.when == "fixed":
        return None
    dates = {"title": item.title, "due_utc": item.due_utc, "release_utc": item.release_utc}
    made = with_defaults(Item(**apply_preset(dates, kind.model_dump(exclude_none=True) if kind else {})))
    if made.firmness == "hard" and not item.due_utc:
        made.firmness = "none"
    return due_is_a_deadline(made, {})


def of_kind(ctx: Ctx, item: Item, preset: str, values: dict[str, Any]) -> Item:
    """The to-do made this kind (1 Dec, the user: "why is my projects in my errands?", then "Yes, but keep my own
    edits"): a setting still at the old kind's value takes the new kind's; one that differs is yours and stays, and so
    does a length you typed. When and how much change only if the to-do's dates can hold them (a Side project has no
    due, a Goal needs a window). An event keeps its time; edit gives it its kind's time around it."""
    old, new = kind_made(ctx, item, item.preset), kind_made(ctx, item, preset)
    if item.when == "fixed" or old is None or new is None:
        return item

    def kinds(field: str) -> bool:
        now = getattr(item, field)
        if field == "min_chunk_units":  # a kind's smallest piece is cut to a short to-do's length when it's added
            return now in (old.min_chunk_units, min(old.min_chunk_units, amount_units(item) or old.min_chunk_units))
        return bool(now == getattr(old, field))

    def moved(names: tuple[str, ...]) -> dict[str, Any]:
        return {f: getattr(new, f) for f in names if f not in values and kinds(f)}

    settings, amount = moved(KIND_SETTINGS), moved(KIND_AMOUNT)
    same = moved(tuple(f for f in KIND_LENGTHS if f != "duration_units" or item.duration_source != "you"))
    if amount.get("amount", item.amount) != item.amount:  # open-ended or a target: the new kind's lengths, all of them
        first = settings | amount | {f: getattr(new, f) for f in KIND_LENGTHS if f not in values}
    else:
        first = settings | amount | same
    # what the to-do's dates can't hold stays: its when and how much, then (last) everything
    for tried in (first, settings | (same if new.amount == item.amount else {}), {}):
        made = with_defaults(dataclasses.replace(item, **tried))
        if "firmness" in tried:  # the kind's deadline on the amount it ends with: a due is one on any fixed to-do
            made = due_is_a_deadline(made, values)
        try:
            validate(dataclasses.replace(made, **values))
        except FieldError:
            continue
        return made
    return item


def due_is_a_deadline(item: Item, values: dict[str, Any]) -> Item:
    """A due you give is a deadline: on a kind that usually has none (a form to send), and on one that had no due
    yet ("PS 3" added before its date was out, or brought over from your to-do list without one, then given one).
    Edited in, it had stayed "none", and Friday planned CS A4 as if it could wait forever."""
    if item.due_utc and item.amount == "fixed" and item.firmness == "none" and "firmness" not in values:
        return dataclasses.replace(item, firmness="hard")
    return item


@command("edit", affects_plan=True)
def edit(ctx: Ctx, inp: EditInput) -> ItemResult:
    """Change an item's fields; `from_date` changes a repeating item's series from that date on."""
    item = require_item(ctx, inp.id)
    given = given_fields(inp)
    if inp.from_date is not None:
        if item.series_id is None:
            raise FieldError("from_date", f"T{item.id} doesn't repeat")
        return edit_from(ctx, item, inp.from_date, given)
    values = to_item_values(ctx, given)
    values |= of_yours(values, given)
    changed = edited(ctx, item, values, given)
    if changed.series_id is not None:
        changed.detached = True  # regeneration leaves an edited occurrence alone
    validate(changed)
    if changed.parent_id != item.parent_id:
        check_parent(ctx, item.id, changed.parent_id)
    steps = steps_of(ctx, item) if changed.area_id != item.area_id else []
    moved = work_due_at(ctx, item) if changed.when == "fixed" and changed.start_utc != item.start_utc else []
    update_item(ctx, item, changed)
    for work in moved:  # in this command too: one Undo puts the exam and its prep back where they were
        if (
            work.due_utc
            and item.start_utc
            and (work.due_utc >= item.start_utc or work.due_utc > (changed.start_utc or ""))
        ):
            update_item(ctx, work, dataclasses.replace(work, due_utc=changed.start_utc))
    for step in steps:  # in this command, so one Undo puts them back with it
        if step.area_id in (item.area_id, None):
            update_item(ctx, step, dataclasses.replace(step, area_id=changed.area_id))
    # one time of a repeat goes where its repeat goes ("Only Friday" stays in Friday; 8 Nov it went to Google)
    queue_event_write(ctx, changed, "save", target=calendar_of(ctx, changed.series_id) if changed.series_id else None)
    lengthened = changed.duration_units != item.duration_units  # yours, Friday's, or the new kind's
    if lengthened or "duration_units" in values or changed.parent_id != item.parent_id:  # a length or a project: rest
        for project in {item.parent_id, changed.parent_id, item.id} - {None}:
            keep_rest(ctx, project)  # type: ignore[arg-type]
    if changed.parent_id != item.parent_id:
        reopen_project_of(ctx, item.id or 0)
    if changed.title != item.title:
        from friday.commands.project_options import renamed  # it imports this module, through archive

        renamed(ctx, item.id or 0, changed.title)
        rest_renamed(ctx, item.id or 0, item.title, changed.title)
    stays_as_done(ctx, item, changed, done_by_item(ctx.conn, ctx.user_id)[inp.id])
    return ItemResult(item=item_out(ctx, changed, done_by_item(ctx.conn, ctx.user_id)[inp.id]))


def stays_as_done(ctx: Ctx, before: Item, after: Item, done: Done) -> None:
    """As much done after its length changes as before. Yours counts down from what you typed, so more time typed is
    that much more left; half done of a length of yours is half done of Friday's (24 Dec, change 7: six hours half done,
    given back to Friday, whose guess is two, read as finished)."""
    if done.minutes == 0 or after.amount != "fixed" or not after.duration_units:
        return
    if (before.duration_units, fridays(before)) == (after.duration_units, fridays(after)):
        return
    was, minutes = stand(before, done), done.minutes
    if fridays(after):
        minutes = round(was.share * after.duration_units * UNIT_MIN) if was.share else minutes
    elif fridays(before):
        minutes = was.done
    if minutes != done.minutes:
        write_progress(ctx, before.id or 0, minutes, "slider")


def edited(ctx: Ctx, item: Item, values: dict[str, Any], given: dict[str, Any]) -> Item:
    """An item with what you gave it, and what that changes with it: its kind's settings, its deadline, a length that's
    Friday's to decide, its smallest piece. One time of a repeat and those after it alike (24 Dec, the user's answer:
    "From this one on" gave the later ones the new kind's name and the old one's ways)."""
    base = of_kind(ctx, item, values["preset"], values) if values.get("preset") not in (None, item.preset) else item
    changed = dataclasses.replace(base, **with_its_most(vars(base), values))
    if "preset" in values and changed.when == "fixed" and "event_kind" not in values:
        # an event made a Class or an Exam keeps a class's or an exam's time around it (audit, 8 Nov)
        kind = ctx.settings["presets"].get(changed.preset or "")
        changed = dataclasses.replace(changed, event_kind=(kind.event_kind if kind else None) or "other")
    if "due_utc" in values and values["due_utc"] is None:
        if changed.firmness == "hard" and "firmness" not in values:  # "No due date": no deadline either (audit)
            changed = dataclasses.replace(changed, firmness="none")
    elif "due_utc" in values:
        changed = due_is_a_deadline(changed, values)
    changed = friday_decides(ctx, item, changed, given)
    if "min_chunk_min" not in given and amount_units(changed) != amount_units(base):
        changed.min_chunk_units = fitted_chunk(ctx, base, changed)
    return changed


def work_due_at(ctx: Ctx, event: Item) -> list[Item]:
    """What prepares for an event (an exam's prep, a reading made before a class), open: moved with the event (6 Dec,
    the user: an exam's date couldn't be changed). Prep due at the event moves to its new time; prep due earlier stays,
    unless the event now comes before it, when it's due at the event."""
    from friday.commands.exams import prep_of  # exams imports horizon, which imports this module

    return [w for w in prep_of(ctx, event) if w.status == "todo"]


def steps_of(ctx: Ctx, item: Item) -> list[Item]:
    """What takes a project's or an exam's new tag along with it: its steps, an exam's prep (15 Nov, your choice on a
    client's notes: a project's or exam's tag changed, its steps that had the old tag or none take the new one; one
    tagged otherwise keeps its own). Done ones too, not deleted ones."""
    from friday.commands.exams import prep_of  # exams imports horizon, which imports this module

    kids = [item_from_row(r) for r in rows(
        ctx.conn, "SELECT * FROM items WHERE user_id = ? AND parent_id = ? AND status IN ('todo', 'done') ORDER BY id",
        [ctx.user_id, item.id],
    )]  # fmt: skip
    prep = prep_of(ctx, item) if item.when == "fixed" and is_exam(item) else []
    return [*kids, *(p for p in prep if p.id not in {k.id for k in kids})]


def of_yours(values: dict[str, Any], given: dict[str, Any]) -> dict[str, Any]:
    """Your new length is your estimate now (audit, 8 Nov: an essay cut from 4 h to 1 h still had 8 h planned, the old
    estimate times the cushion)."""
    if "duration_min" not in given or not values.get("duration_units"):
        return {}
    return {"duration_source": "you", "your_estimate_units": values["duration_units"]}


def takes_in(ctx: Ctx, item: Item, from_date: str) -> bool:
    """Whether "from this day on" takes in the time you're looking at, whatever day its repeat had it on: an event by
    the day it's shown on, a to-do while it's open (23 Dec, the audit: Monday's to-do changed on Wednesday, or one time
    moved to another day, was the only one left as it was). Not when you name a day after it."""
    fixed = item.when == "fixed"
    shown = ctx.local(item.start_utc if fixed else item.due_utc) or ""
    return from_date <= max(item.occurrence_date or "", shown[:10], "" if fixed else ctx.today.isoformat())


def edit_from(ctx: Ctx, item: Item, from_date: str, given: dict[str, Any]) -> ItemResult:
    """This occurrence and the later ones changed where they are, and the series' template for those not made yet.
    Each keeps its id and the work recorded on it: remaking them lost both, and failed on the one being edited. New
    times are this one's, and the series' from then on, so each later one moves to them on its own day."""
    assert item.series_id is not None
    refuse_external(ctx, item.series_id)  # a calendar's own repeat changes there (review, 8 Nov)
    values = to_item_values(ctx, given)
    values |= of_yours(values, given)
    times = {k: v for k, v in values.items() if k in TIME_KEYS}
    values = without_times(values)
    if item.when == "fixed" and None in times.values():
        raise FieldError("start" if not times.get("start_utc", "kept") else "end", "say when it starts and ends")
    series = load_series(ctx, item.series_id)
    if times and item.occurrence_date and moves_day(ctx, item, times):
        return ItemResult(
            item=item_out(ctx, move_from(ctx, item, times, values), done_by_item(ctx.conn, ctx.user_id)[item.id or 0])
        )
    its_own = item.id if takes_in(ctx, item, from_date) else 0
    if from_date != item.occurrence_date:
        # the page names the day you see it on, which after a move to another timezone may not be the repeat's own
        from_date = own_day(ctx, series, date.fromisoformat(from_date)).isoformat()
    if times and item.occurrence_date:
        series = retimed(ctx, series, item, times)
        if None in times.values():  # a due taken off: this one ends with its window too, as the later ones do
            times |= {k: timing_on(ctx, series, item.occurrence_date).get(k) for k, v in times.items() if v is None}
    series["template"] = json.dumps(template_edited(ctx, series, item, values | times, given))
    kept = ("template", "dtstart_local", "release_offset_min", "due_offset_min")
    ctx.db.update("series", {"id": item.series_id}, {k: series[k] for k in kept} | {"updated_utc": ctx.now_text})
    so_far = done_by_item(ctx.conn, ctx.user_id)
    for row in rows(
        ctx.conn,
        "SELECT id, occurrence_date FROM items WHERE series_id = ? AND status = 'todo' AND (id = ? OR (detached = 0 "
        "AND occurrence_date >= ?))",
        [item.series_id, its_own, from_date],
    ):
        before = require_item(ctx, row["id"])
        moved = timing_on(ctx, series, row["occurrence_date"]) if row["id"] != item.id else times
        its_times = {k: v for k, v in moved.items() if k in times}
        after = edited(ctx, before, values | its_times, given)
        if after.detached and same_as_made(ctx, series, after):
            after.detached = False  # changed alone first, and now as its repeat makes it: one of its own again (24 Dec)
        validate(after)
        update_item(ctx, before, after)
        stays_as_done(ctx, before, after, so_far[row["id"]])
        # On its calendar too: each time is its own event there (series.materialize_series).
        queue_event_write(ctx, after, "save", target=calendar_of(ctx, item.series_id))
    return ItemResult(item=item_out(ctx, require_item(ctx, item.id), done_by_item(ctx.conn, ctx.user_id)[item.id or 0]))


def template_edited(
    ctx: Ctx, series: dict[str, Any], item: Item, values: dict[str, Any], given: dict[str, Any]
) -> dict[str, Any]:
    """What a repeat's times are made from, once the change made to `item` goes on: changed as one of its times is,
    from what they're made from, not from `item`, which has the change already when it was made there first."""
    was = as_made(series, item)
    now = edited(ctx, was, values, given)
    changes = without_times({k: v for k, v in vars(now).items() if v != getattr(was, k)})
    if not values.get("preset") and "min_chunk_min" not in given:
        changes.pop("min_chunk_units", None)  # each time's smallest piece is cut to its length as it's made
    if "duration_min" in given:
        changes |= {k: getattr(now, k) for k in LENGTHS}  # those made later as these (22 Dec)
    template: dict[str, Any] = json.loads(series["template"])
    return template | changes


def same_as_made(ctx: Ctx, series: dict[str, Any], item: Item) -> bool:
    """Whether a time you changed alone is again as its repeat makes it; Friday's own guess beside a length of yours
    may differ."""
    times = timing_on(ctx, series, item.occurrence_date or "")
    made = decided(ctx, dataclasses.replace(as_made(series, item), **times))
    beside = ("detached", "friday_estimate_units", "estimate_detail")
    return all(v == getattr(made, k) for k, v in vars(item).items() if k not in beside)


def set_status(ctx: Ctx, item_id: int, status: str, completed: str | None = None) -> Item:
    item = require_item(ctx, item_id)
    ctx.db.update("items", {"id": item_id}, {"status": status, "completed_utc": completed, "updated_utc": ctx.now_text})
    return dataclasses.replace(item, status=status, completed_utc=completed)  # type: ignore[arg-type]


def stop_timer_on(ctx: Ctx, item_id: int) -> None:
    """Stop the timer on an item if there is one, its time kept; any other goes on."""
    if ctx.conn.execute("SELECT 1 FROM timer WHERE user_id = ? AND item_id = ?", [ctx.user_id, item_id]).fetchone():
        stop_timer(ctx, item_id=item_id)


def drop_with(ctx: Ctx, item_ids: Iterable[int]) -> None:
    """Drop what goes with something deleted or archived, each as it would go by itself: its timer stopped, and a
    meeting taken off its calendar (24 Dec, the audit: it stayed on Google for good, its guests never told). A meeting
    that's over stays there: it happened, and you deleted what it was part of, not it."""
    for item_id in item_ids:
        stop_timer_on(ctx, item_id)
        dropped = set_status(ctx, item_id, "dropped")
        if (dropped.end_utc or "") > ctx.now_text:
            queue_event_write(ctx, dropped, "delete")


@command("drop", affects_plan=True)
def drop(ctx: Ctx, inp: ItemRef) -> ItemResult:
    """Drop an item and what goes with it (a project's steps, an exam's prep).

    A timer on any of them stops, its time kept, and any other goes on."""
    stop_timer_on(ctx, inp.id)
    prep = exam_prep(ctx, inp.id)
    dropped = set_status(ctx, inp.id, "dropped")
    queue_event_write(ctx, dropped, "delete")
    # In this command, so one Undo brings all of it back: an exam's prep (6 Dec), and the steps under a project, as
    # deleting it on its page does (24 Dec, the audit: deleted from its details, they stayed in the plan, under nothing)
    steps = [r["id"] for r in rows(ctx.conn, DESCENDANTS, [inp.id]) if r["status"] != "dropped"]
    drop_with(ctx, [*steps, *(work.id or 0 for work in prep)])
    if dropped.parent_id is not None:
        keep_rest(ctx, dropped.parent_id)  # a step gone: what's left of the project's length is "More on" it
    from friday.commands.project_options import put_rules_away  # it imports this module, through archive

    put_rules_away(ctx, inp.id)  # a project's own rules go with it, as deleting it on its page does (23 Dec)
    return ItemResult(item=item_out(ctx, dropped))


def exam_prep(ctx: Ctx, item_id: int) -> list[Item]:
    """An exam's open prep, as its popup lists it; none for anything else."""
    from friday.commands.exams import prep_of  # exams imports horizon, which imports this module

    row = one(ctx.conn, "SELECT * FROM items WHERE id = ? AND user_id = ?", [item_id, ctx.user_id])
    item = item_from_row(row) if row else None
    if item is None or item.when != "fixed" or not is_exam(item) or item.status != "todo":
        return []
    return [w for w in prep_of(ctx, item) if w.status == "todo"]


@command("reopen", affects_plan=True)
def reopen(ctx: Ctx, inp: ItemRef) -> ItemResult:
    """Undo a drop or a done."""
    for row in rows(ctx.conn, "SELECT id FROM completions WHERE item_id = ?", [inp.id]):
        ctx.db.delete("completions", {"id": row["id"]})
    done = done_by_item(ctx.conn, ctx.user_id)[inp.id]
    opened = set_status(ctx, inp.id, "todo")
    put_back(ctx, inp.id)  # dropped, and gone from its calendar: back there too
    back_to_its_app(ctx, inp.id, "reopen")
    if (project := project_reopened_by(ctx, inp.id)) is not None:
        reopen(ctx, ItemRef(id=project))  # a step to do again: its project isn't done
    if opened.parent_id is not None:
        keep_rest(ctx, opened.parent_id)  # one dropped takes its time back from the project's "More on" step
    return ItemResult(item=item_out(ctx, opened, done))


def reopen_project_of(ctx: Ctx, step_id: int) -> None:
    """A step to do, new or moved into a finished project: the project isn't done any more (1 Dec, the random worlds:
    a step added after the project's last one was ticked off was planned, yet its project stayed done and left the
    Projects page, so nothing there said what it was waiting for). Reopened in the same command, so one Undo takes
    both back, as reopening a step does."""
    step = one(ctx.conn, "SELECT status FROM items WHERE id = ?", [step_id])
    if step is not None and step["status"] == "todo" and (project := project_reopened_by(ctx, step_id)) is not None:
        reopen(ctx, ItemRef(id=project))


@command("done", affects_plan=True)
def done(ctx: Ctx, inp: DoneInput) -> ItemDone:
    """Complete an item, optionally with the time it really took; with `at`, as of when it was tapped on the phone."""
    return finish(ctx, inp.id, inp.actual_min, done_said(ctx, inp.at))


def finish(ctx: Ctx, item_id: int, actual_min: int | None = None, when: float | None = None) -> ItemDone:
    """An item done `when` it was, as seconds since 1970; None, now. Ticked off while the Mac slept, it was done then
    (23 Dec, the audit: Monday evening's was done on Tuesday morning, late for its due, its timer run all night)."""
    item = require_item(ctx, item_id)
    if item.status == "done":
        raise FieldError("id", "That's done already")
    if item.status == "dropped":  # audit, 8 Nov: a dropped one was marked done, and counted as finished work
        raise FieldError("id", "That one was dropped: open it again first if you did it after all")
    if actual_min is not None and actual_min < 0:  # it taught Friday a negative length (audit, 12 Nov)
        raise FieldError("actual_min", "the time it took can't be less than nothing")
    completed = ctx.now_text if when is None else format_utc(int(when // 60))
    stop_when_done(ctx, item_id, when)
    progress = progress_rows(ctx.conn, ctx.user_id).get(item_id, [])
    planned = (amount_units(item) or 0) * UNIT_MIN
    actual, source = (actual_min, "retro") if actual_min is not None else actual_minutes(progress, planned)
    area = area_names(ctx.conn, ctx.user_id).get(item.area_id) if item.area_id else None
    ctx.db.insert(
        "completions",
        {
            "item_id": item_id,
            "area": area,
            "preset": item.preset,
            "norm_title": identity_text(norm(item.title, ctx.settings["text"].rules(), area)),
            "your_estimate_units": item.your_estimate_units,
            "friday_estimate_units": item.friday_estimate_units,
            "actual_minutes": actual,
            "actual_source": source,
            "completed_utc": completed,
        },
    )
    finished = set_status(ctx, item_id, "done", completed)
    back_to_its_app(ctx, item_id, "done")
    finish_open_steps(ctx, item_id, when)
    over = None
    if (project := last_step_finished(ctx, item_id)) is not None:
        # its last step: the project is done too, undone with it (proposal (h))
        with_it = finish(ctx, project, when=when)
        # a project inside another isn't one under Finished: said once the one at the top is
        over = with_it.finished_project or (with_it.item.title if with_it.item.parent_id is None else None)
    shown = item_out(ctx, finished, done_by_item(ctx.conn, ctx.user_id)[item_id])
    return ItemDone(item=shown, finished_project=over)


def finish_open_steps(ctx: Ctx, item_id: int, when: float | None = None) -> None:
    """A project ticked off finishes the steps under it still to do, and theirs, in this command, so one Undo opens them
    all again (1 Dec, your choice, "Finish its steps too": they stayed open, planned, under a project gone from the
    Projects page). They're done, not timed: no completion is recorded for them, so Friday learns no length from work
    you didn't time; a timer on one stops, its time kept. `when` it was ticked off, as `finish` takes it."""
    for r in rows(ctx.conn, "SELECT id FROM items WHERE user_id = ? AND parent_id = ? AND status = 'todo'",
                  [ctx.user_id, item_id]):  # fmt: skip
        stop_when_done(ctx, r["id"], when)
        set_status(ctx, r["id"], "done", ctx.now_text if when is None else format_utc(int(when // 60)))
        back_to_its_app(ctx, r["id"], "done")
        finish_open_steps(ctx, r["id"], when)


def back_to_its_app(ctx: Ctx, item_id: int, op: str) -> None:
    """Done or opened again here: the same in the to-do app it came from (C96), in this command's transaction."""
    from friday.integrations.sync import queue_write  # the sync runs commands: imported here, not at the top

    queue_write(ctx.conn, item_id, op, ctx.actor, ctx.now_utc, ctx.user_id)


@command("depend", affects_plan=True)
def depend(ctx: Ctx, inp: DependInput) -> Changed:
    """B may start once a fraction of A is done, after a lag."""
    add_dependency(ctx, inp.item_id, inp.depends_on_id, inp.fraction, inp.lag_min)
    return Changed(message=f"T{inp.item_id} waits for T{inp.depends_on_id}")


def add_dependency(ctx: Ctx, item_id: int, depends_on_id: int, fraction: float, lag_min: int) -> None:
    item, other = require_item(ctx, item_id), require_item(ctx, depends_on_id)
    if other.amount == "open" and other.when != "fixed":
        endless = "it's open-ended, so it never finishes"
        raise FieldError("depends_on_id", f"Nothing can wait for “{other.title}”: {endless}")
    if not 0 < fraction <= 1:
        raise FieldError("fraction", "must be above 0 and at most 1")
    edges: dict[int, list[int]] = {}
    for row in rows(ctx.conn, "SELECT item_id, depends_on_id FROM dependencies WHERE user_id = ?", [ctx.user_id]):
        edges.setdefault(row["item_id"], []).append(row["depends_on_id"])
    if item_id == depends_on_id or would_create_cycle(edges, item_id, depends_on_id):
        raise FieldError(
            "depends_on_id",
            (
                f"“{item.title}” can't wait for itself"
                if item.id == other.id
                else f"“{item.title}” can't wait for “{other.title}”: that one already waits for it, a loop"
            ),
        )
    found = one(
        ctx.conn,
        "SELECT id FROM dependencies WHERE user_id = ? AND item_id = ? AND depends_on_id = ?",
        [ctx.user_id, item_id, depends_on_id],
    )
    if found is not None:  # it already waits: the new fraction and lag replace the old
        ctx.db.update("dependencies", {"id": found["id"]}, {"fraction": fraction, "lag_min": lag_min})
        return
    ctx.db.insert(
        "dependencies", {"item_id": item_id, "depends_on_id": depends_on_id, "fraction": fraction, "lag_min": lag_min}
    )


@command("undepend", affects_plan=True)
def undepend(ctx: Ctx, inp: DependInput) -> Changed:
    """Remove a dependency."""
    found = one(
        ctx.conn,
        "SELECT id FROM dependencies WHERE user_id = ? AND item_id = ? AND depends_on_id = ?",
        [ctx.user_id, inp.item_id, inp.depends_on_id],
    )
    if found is None:
        raise FieldError("depends_on_id", f"T{inp.item_id} doesn't wait for T{inp.depends_on_id}")
    ctx.db.delete("dependencies", {"id": found["id"]})
    return Changed(message=f"T{inp.item_id} no longer waits for T{inp.depends_on_id}")


def tag_called(ctx: Ctx, name: str) -> dict[str, Any] | None:
    """The tag of this name whatever its case, one you archived too."""
    found = rows(ctx.conn, "SELECT * FROM areas WHERE user_id = ? ORDER BY id", [ctx.user_id])
    return next((a for a in found if a["name"].lower() == name.strip().lower()), None)


@command("area_add")
def area_add(ctx: Ctx, inp: AreaInput) -> AreaOut:
    """Add an area; one you archived comes back, as it was."""
    if not inp.name.strip():
        raise FieldError("name", "give the tag a name")
    there = tag_called(ctx, inp.name)
    if there is not None and not there["archived"]:
        raise FieldError("name", f"a tag called {inp.name} exists")
    if there is not None:  # 23 Dec, the audit: refused as taken, with nothing in Settings showing it
        color = inp.color or there["color"]
        ctx.db.update("areas", {"id": there["id"]}, {"archived": 0, "color": color})
        return AreaOut(id=there["id"], name=there["name"], color=color, archived=False)
    color = inp.color or paint_for_new(ctx)
    area_id = ctx.db.insert("areas", {"name": inp.name, "color": color})
    return AreaOut(id=area_id, name=inp.name, color=color, archived=False)


def tag_in_waiting(ctx: Ctx, old: str, new: str) -> None:
    waiting = f"SELECT id, input FROM {ASKED} WHERE user_id = ? AND status = 'pending'"
    for s in rows(ctx.conn, waiting, [ctx.user_id]):
        given = json.loads(s["input"] or "{}")
        if given.get("area") and plain_words(str(given["area"])) == plain_words(old):
            write_asked(ctx)(s["id"], {"input": json.dumps(given | {"area": new})})


def follow_rename(ctx: Ctx, old: str, new: str) -> None:
    """What names a tag follows it to its new name. The rules: a buffer by tag and a rule about a tag's work named it by
    its old one, so they stopped reaching anything (audit, 12 Nov); a rule in your words names it in its sentence and
    its kept reading too, by itself or as one of several ("homework or math", 23 Dec). And what's kept under its name:
    the finished work Friday learned its lengths from, the breaks that pause it, and the suggestions waiting under it
    (23 Dec, the audit: a tag planned 1.67 times longer was back to none for a space taken out of its name). All in
    this command, so one Undo puts it all back."""
    for finished in rows(ctx.conn, "SELECT id FROM completions WHERE user_id = ? AND area = ?", [ctx.user_id, old]):
        ctx.db.update("completions", {"id": finished["id"]}, {"area": new})
    named = lambda tags: [new if t == old else t for t in tags]  # noqa: E731
    for v in rows(ctx.conn, "SELECT id, pause FROM vacations WHERE user_id = ? AND pause IS NOT NULL", [ctx.user_id]):
        pause = json.loads(v["pause"])
        if old in pause.get("tags", []):
            ctx.db.update("vacations", {"id": v["id"]}, {"pause": json.dumps(pause | {"tags": named(pause["tags"])})})
    usual = ctx.settings["breaks"].model_dump(mode="json")
    if old in usual["pause"]["tags"]:
        write_setting(ctx, "breaks", usual | {"pause": usual["pause"] | {"tags": named(usual["pause"]["tags"])}})
    tag_in_waiting(ctx, old, new)
    rules, readings = (
        [r.model_dump() for r in ctx.settings["rules"]],
        kv_get(ctx.conn, "rule_readings", {}, ctx.user_id),
    )
    moved = False
    for r in rules:
        by_area = (r.get("params") or {}).get("by_area")
        if isinstance(by_area, dict) and old in by_area:
            r["params"]["by_area"] = {new if k == old else k: v for k, v in by_area.items()}
            moved = True
        scope = renamed_in(r.get("scope"), old, new)
        if scope != r.get("scope"):
            r["scope"], moved = scope, True
            its_name = re.compile(rf"\b{re.escape(old)}(?!\w)", re.IGNORECASE)
            r["reason"] = its_name.sub(lambda _: new, r["reason"]) if r.get("reason") else r.get("reason")
            if reading := (readings or {}).get(r["name"], {}).get("reading"):
                reading["subject"] = its_name.sub(lambda _: new.lower(), str(reading.get("subject") or ""))
    if moved:
        write_setting(ctx, "rules", rules)
        ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "rule_readings"}, {"value": json.dumps(readings or {})})


def renamed_in(scope: dict[str, Any] | None, old: str, new: str) -> dict[str, Any] | None:
    """A rule's scope with a tag's new name, wherever it names the tag."""
    if not scope:
        return scope
    out = dict(scope)
    for key in ("area", "subject"):
        named = out.get(key)
        if named == old:
            out[key] = new
        elif isinstance(named, list) and old in named:
            out[key] = [new if a == old else a for a in named]
    if out.get("any_of"):
        out["any_of"] = [renamed_in(one, old, new) for one in out["any_of"]]
    return out


@command("area_edit", affects_plan=True)
def area_edit(ctx: Ctx, inp: AreaEditInput) -> AreaOut:
    """Rename, recolor or archive an area."""
    found = one(ctx.conn, "SELECT * FROM areas WHERE user_id = ? AND id = ?", [ctx.user_id, inp.id])
    if found is None:
        raise FieldError("id", f"no area {inp.id}")
    if inp.name is not None:  # renamed to one you have was a database error (audit, 12 Nov)
        if not inp.name.strip():
            raise FieldError("name", "give the tag a name")
        there = tag_called(ctx, inp.name)
        if there is not None and there["id"] != inp.id:
            if there["archived"]:
                raise FieldError("name", f"there's an archived tag called {there['name']}: pick another name")
            raise FieldError("name", f"a tag called {inp.name} exists")
    changes = {k: v for k, v in {"name": inp.name, "color": inp.color}.items() if v is not None}
    if inp.archived is not None:
        changes["archived"] = int(inp.archived)
    ctx.db.update("areas", {"id": inp.id}, changes)
    if inp.name is not None and inp.name != found["name"]:
        follow_rename(ctx, found["name"], inp.name)
    after = found | changes
    return AreaOut(id=inp.id, name=after["name"], color=after["color"], archived=bool(after["archived"]))
