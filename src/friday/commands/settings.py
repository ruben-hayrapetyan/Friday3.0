"""Settings and paces (DESIGN §17): settings_set, pace, pace_save, pace_delete, day_override."""

import json
import sqlite3
from collections.abc import Mapping
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any

from friday.api.commands import (
    Changed,
    DayOverrideInput,
    PaceDeleteInput,
    PaceInput,
    PaceOut,
    PaceSaveInput,
    SettingsSetInput,
)
from friday.commands.ai_command import AiCommand
from friday.commands.calendars import reread_calendars
from friday.commands.registry import Ctx, command
from friday.core.calendars import CategorySettings, compiled
from friday.core.dates import day_words, read_date
from friday.core.db import rows
from friday.core.items import FieldError
from friday.core.pace import Dials, PacePeriod, adjust_dials, dials_on, pace_label, period_on, switch_pace, week_differs
from friday.core.settings import VIEW_ONLY, SleepDay, changed_in_part, check_hhmm, to_json, validate_value
from friday.core.time import format_utc, parse_utc, to_local, to_utc
from friday.ingest import local_models
from friday.planner.snapshot import pace_periods
from friday.planner.store import kv_get, kv_set, load_settings, settings_version


def write_setting(ctx: Ctx, key: str, value: Any, reshapes: bool = True) -> Any:
    """Check a setting and save it. One that changes what a good plan is (RESHAPING) has the next replan let go of the
    old plan, unless the change `reshapes` nothing (a rule reworded)."""
    try:
        parsed = validate_value(key, value)
    except ValueError as error:
        raise FieldError("value", str(error)) from error
    # The default pace is a saved one (audit, 12 Nov: one that wasn't was a crash wherever a day's pace is read).
    # friday.toml may set both keys, in either order, so it isn't held to it one key at a time.
    default = parsed.default if key == "pace" else ctx.settings["pace"].default
    if key in ("pace", "paces") and ctx.actor != "config":
        check_default_pace(default, parsed if key == "paces" else ctx.settings["paces"])
    version = settings_version(ctx.conn, ctx.user_id) + 1
    ctx.db.upsert(
        "settings",
        {"user_id": ctx.user_id, "key": key},
        {"value": json.dumps(to_json(key, parsed)), "version": version, "updated_utc": ctx.now_text},
    )
    ctx.settings[key] = parsed
    if key == "time" and parsed.timezone and parsed.timezone != next(reversed(ctx.zones), (0, None))[1]:
        # a move kept with when, so what happened before is read where it happened (core/zones.py, 19 Dec); written
        # as this change's own, so its Undo takes it back too
        ctx.db.insert("zones", {"from_utc": ctx.now_text, "tz": parsed.timezone})
        ctx.memo.pop("zones", None)
    if reshapes and key in RESHAPING:
        loosen_next_replan(ctx, 0.0)
    return parsed


def check_default_pace(default: str, paces: Mapping[str, Dials]) -> None:
    if default not in paces:
        raise FieldError("value", f"the default pace, {default}, isn't one of your saved paces: {', '.join(paces)}")


# Settings a change to alters only what it names: "15 minutes after classes" leaves meetings and exams as they were,
# "easier on Saturdays" the default pace, the AI's daily limit its provider (28 Oct), a day start the timezone (24 Dec).
# As web/src/hooks/useCommand.ts SAVED_IN_PART shows them at once. Any other is the setting whole.
IN_PART = {"event_kinds", "pace", "llm", "time"}


@command("settings_set", affects_plan=True)
def settings_set(ctx: Ctx, inp: SettingsSetInput) -> Changed:
    """Change one settings key (validated, versioned, undoable); a key `friday.toml` sets is changed there only."""
    if ctx.actor != "config" and in_the_file(ctx, inp):
        raise FieldError("key", f"{inp.key} is set in friday.toml; change it there")
    all_day = ctx.settings["gcal"].include_all_day
    value = inp.value
    if inp.key in IN_PART:
        value = changed_in_part(inp.key, ctx.settings[inp.key], value)
    had_zone = ctx.settings["time"].timezone is not None
    if inp.key == "time" and had_zone and isinstance(value, dict) and value["timezone"] is None:
        raise FieldError("value", "timezone: Friday can't plan without one; name yours, like America/New_York")
    if inp.key == "llm":
        AiCommand(ctx.conn, ctx.user_id).ask_now(another=True)  # what waits is read with the AI as it is now
        from friday.commands.inbox import forget_refusals  # noqa: PLC0415 (inbox imports items, which imports this)

        forget_refusals(ctx.conn, ctx.user_id)
    if inp.key == "sleep" and isinstance(value, dict) and ctx.settings["sleep"] is not None:
        # "bed by 11 on weeknights": the nights and times named change, the rest stay (27 Oct).
        now = to_json("sleep", ctx.settings["sleep"])
        # a night that isn't its own times is said, not a crash (12 Nov: {"mon": "bad"} was a 500)
        odd = next((day for day, given in value.items() if given is not None and not isinstance(given, dict)), None)
        if odd is not None:
            raise FieldError("value", f'{odd}: give its times, like {{"bedtime": "23:30", "wake": "07:30"}}')
        value = {day: {**now.get(day, {}), **(value.get(day) or {})} for day in now}
    if inp.key == "categories":
        check_patterns(value)
    before = ctx.settings["llm"]  # saving refreshes ctx.settings: the AI as it was, kept first
    from friday.commands.rules import follow_your_day, usual_night  # noqa: PLC0415 (rules saves through this module)

    old_zone, old_day_start = ctx.settings["time"].timezone, ctx.settings["time"].day_start
    old_night = usual_night(ctx.settings)
    write_setting(ctx, inp.key, value)
    ctx.plan_unchanged = inp.key in VIEW_ONLY  # how a list is shown: nothing planned moves
    if inp.key == "time" and old_zone and ctx.settings["time"].timezone not in (None, old_zone):
        from friday.commands.eating import meals_follow_you  # noqa: PLC0415 (eating saves through this module)

        keep_whole_days(ctx, old_zone, ctx.settings["time"].timezone)
        meals_follow_you(ctx, old_zone, ctx.settings["time"].timezone)
    if inp.key == "time":
        from friday.commands.series import follow_day_start_repeats  # noqa: PLC0415 (as rules)

        follow_day_start_repeats(ctx, old_day_start, ctx.settings["time"].day_start)
    if inp.key in ("time", "sleep"):
        follow_your_day(ctx, old_day_start, old_night)
    if inp.key == "llm":
        if ctx.settings["llm"].provider == "none":
            local_models.DOWNLOADS.cancel()  # one still coming would have become your AI when it was done (24 Dec)
        # A local model no longer read with goes, if Friday downloaded it (ingest/local_models.py).
        local_models.forget(ctx.conn, ctx.user_id, before, validate_value("llm", value))
    if inp.key == "gcal" and validate_value("gcal", inp.value).include_all_day != all_day:
        reread_calendars(ctx)  # events seen before would otherwise keep the old reading
    return Changed(message=f"Saved {inp.key}")


def in_the_file(ctx: Ctx, inp: SettingsSetInput) -> bool:
    """Whether friday.toml sets what's being changed. Your timezone alone isn't its [time] table's unless that names
    one: the first setup and your Mac's moves still set it (24 Dec, the second audit). A file read before 24 Dec
    didn't say whether it did: it did if there is one."""
    if inp.key not in kv_get(ctx.conn, "config_keys", [], ctx.user_id):
        return False
    only_the_zone = inp.key == "time" and isinstance(inp.value, dict) and set(inp.value) == {"timezone"}
    there_is_one = ctx.settings["time"].timezone is not None
    return not only_the_zone or kv_get(ctx.conn, "config_zone", there_is_one, ctx.user_id)


def keep_whole_days(ctx: Ctx, old_zone: str, new_zone: str) -> None:
    """A new timezone keeps whole-day events on their dates (C68's open list, 9 Nov: a birthday from midnight to
    midnight in New York was 9pm the evening before to 9pm in Los Angeles). A timed event stays the moment it was."""
    found = rows(
        ctx.conn,
        "SELECT id, start_utc, end_utc FROM items WHERE user_id = ? AND when_kind = 'fixed'"
        " AND start_utc IS NOT NULL AND end_utc IS NOT NULL",
        [ctx.user_id],
    )
    for item in found:
        start, end = to_local(parse_utc(item["start_utc"]), old_zone), to_local(parse_utc(item["end_utc"]), old_zone)
        if end > start and start.time() == end.time() == datetime.min.time():
            ctx.db.update(
                "items",
                {"id": item["id"]},
                {"start_utc": format_utc(to_utc(start, new_zone)), "end_utc": format_utc(to_utc(end, new_zone))},
            )


def check_patterns(value: Any) -> None:
    """A category or a filter whose pattern can't be read is refused, by name (23 Dec, the audit: the page judged them
    by its own browser's reading). Only as it's saved: one kept from before finds nothing (core/calendars.py)."""
    try:
        said: CategorySettings = validate_value("categories", value)
    except ValueError as error:
        raise FieldError("value", str(error)) from error
    patterns = [(c.name, c.pattern) for c in said.categories]
    patterns += [("the filter", said.filter.pattern)] if said.filter else []
    for name, pattern in patterns:
        if compiled(pattern) is None:
            raise FieldError("value", f"categories: the pattern of {name} can't be read")


# Keys that change what a good plan is: the next replan follows them instead of holding the old plan.
RESHAPING = {"rules", "sleep", "daily_cap", "energy_map", "kind_order", "event_kinds"}


def loosen_next_replan(ctx: Ctx, stability: float) -> None:
    """How much the next replan holds today's plan (`minimize_changes`' scale); it applies once."""
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "next_stability"}, {"value": json.dumps(stability)})


def plan_wanted(conn: sqlite3.Connection, user_id: int) -> tuple[dict[str, Any], list[Any], Any]:
    """What you've set that loosens the next replan when you change it: rules and hours, projects' paces, your pace."""
    marks = ", ".join("?" * len(RESHAPING))
    found = rows(conn, f"SELECT key, value FROM settings WHERE user_id = ? AND key IN ({marks}) ORDER BY key",
                 [user_id, *sorted(RESHAPING)])  # fmt: skip
    kept = {r["key"]: json.loads(r["value"]) for r in found}
    if "rules" in kept:  # but not what one is called (project_options.renamed)
        kept["rules"] = [{k: v for k, v in r.items() if k != "reason"} for r in kept["rules"]]
    projects = kv_get(conn, "project_options", {}, user_id) or {}
    return kept, sorted((k, v.get("pacing")) for k, v in projects.items()), pace_periods(conn, user_id)


def loosened_too(conn: sqlite3.Connection, before: Any, user_id: int) -> None:
    """You changed one of those on another device: the next replan follows it here as it would have there (25 Dec, a
    phone put away before it had planned; the laptop's plan held every block where it was)."""
    (*were, pace), (*are, now) = before, plan_wanted(conn, user_id)
    if were != are:
        kv_set(conn, "next_stability", 0.0, user_id)
    elif pace != now:
        kv_set(conn, "next_stability", load_settings(conn, user_id)["pace"].switch_stability, user_id)


def dials_now(ctx: Ctx, periods: list[PacePeriod]) -> Dials:
    pace = ctx.settings["pace"]
    return dials_on(ctx.today, periods, ctx.settings["paces"], pace.default, pace.weekly)


def end_date(ctx: Ctx, inp: PaceInput, start: date | None = None) -> date | None:
    if inp.for_days is not None:
        if inp.for_days < 1:
            raise FieldError("for_days", "must be at least 1")
        return (start or ctx.today) + timedelta(days=inp.for_days - 1)
    if inp.until is not None:
        found = read_date(inp.until.lower().split(), 0, ctx.today)
        if found is None:
            raise FieldError("until", f"{inp.until!r} isn't a date")
        if found[0] < ctx.today:  # a pace starts today (audit, 12 Nov: a day gone by was a database error)
            raise FieldError("until", f"{day_words(found[0])} is before today")
        return found[0]
    return None


def given_dials(inp: PaceInput | PaceSaveInput) -> dict[str, float | None]:
    return {"capacity": inp.capacity, "rest": inp.rest, "spread": inp.spread, "growth": inp.growth}


@command("pace", affects_plan=True)
def pace(ctx: Ctx, inp: PaceInput) -> PaceOut:
    """Switch to a saved pace, or set dials directly, from today for a while or until changed (§17.6)."""
    periods = list(pace_periods(ctx.conn, ctx.user_id))
    paces = ctx.settings["paces"]
    if inp.name is not None:
        name = next((p for p in paces if p.lower() == inp.name.lower()), None)
        if name is None:
            raise FieldError("name", f"no pace called {inp.name}; saved: {', '.join(paces)}")
        base = paces[name]
    else:
        base = dials_now(ctx, periods)
    try:
        dials = adjust_dials(base, **given_dials(inp))
    except ValueError as error:
        raise FieldError("dials", str(error)) from error
    label = pace_label(dials, paces)
    start = start_date(ctx, inp)
    until = end_date(ctx, inp, start)
    default, weekly = ctx.settings["pace"].default, ctx.settings["pace"].weekly
    # the weekly review sends your usual pace for next week as it is: your week's own paces are part of that
    own_week = weekly if inp.start is None else {}
    after = switch_pace(periods, start, dials, None if label == "Custom" else label, until, default, own_week)
    write_periods(ctx, after)
    loosen_next_replan(ctx, ctx.settings["pace"].switch_stability)
    following = period_on(until + timedelta(days=1), after) if until else None  # one you chose before, for later days
    then = following and (following.pace_name or "Custom")
    return PaceOut(
        label=label,
        dials=dials.model_dump(),
        start_date=start.isoformat(),
        end_date=until.isoformat() if until else None,
        message=pace_message(label, until, default, None if start == ctx.today else start, then)
        if label != default or inp.start is not None or then
        else default_message(label, ctx.today, until, default, weekly),
    )


def default_message(label: str, today: date, until: date | None, default: str, weekly: Mapping[str, str]) -> str:
    """Your usual pace picked, with what your week's own paces do: they give way on dates you named, and hold else."""
    from friday.commands.rules import paces_said  # noqa: PLC0415 (rules saves through this module)

    if week_differs(today, until, weekly, default):
        span = "today only" if until == today else f"today through {day_words(until or today)}"
        return f"{label} pace, {span}. Then your week's own paces again."
    own = {d: p for d, p in weekly.items() if p != default}
    if until is None and own:
        return f"{label} pace from today. Your week's own paces still hold: {paces_said(own)}."
    return pace_message(label, until, default)


def start_date(ctx: Ctx, inp: PaceInput) -> date:
    """When the pace starts: today, or the day given (the weekly review's next week starts next week, 23 Nov: it set
    next week's pace from today, so the rest of the week being reviewed ran at it)."""
    if inp.start is None:
        return ctx.today
    try:
        start = date.fromisoformat(inp.start[:10])
    except ValueError as error:
        raise FieldError("start", f"{inp.start!r} isn't a date") from error
    if start < ctx.today:
        raise FieldError("start", f"{day_words(start)} is before today")
    return start


def pace_message(
    label: str, until: date | None, default: str, start: date | None = None, then: str | None = None
) -> str:
    """`then`: the pace of the days right after, when you've chosen one for them."""
    when = f"from {day_words(start)}" if start else "from today"
    if label == default and not then:
        return f"{label} pace {when}."
    if until is None:
        return f"{label} pace {when} until you change it."
    first = day_words(start) if start else "today"
    return f"{label} pace, {first} through {day_words(until)}. Then {then or f'back to {default}'}."


def write_periods(ctx: Ctx, after: list[PacePeriod]) -> None:
    """Make the stored periods equal `after`: matching rows keep their id (with a new end date if it moved),
    rows with no match are deleted, and the periods left over are inserted."""
    left = list(after)
    for row in rows(ctx.conn, "SELECT * FROM pace_periods WHERE user_id = ?", [ctx.user_id]):
        match = next((p for p in left if same_period(p, row)), None)
        if match is None:
            ctx.db.delete("pace_periods", {"id": row["id"]})
            continue
        left.remove(match)
        ending = match.end_date.isoformat() if match.end_date else None
        ctx.db.update("pace_periods", {"id": row["id"]}, {"end_date": ending})
    for period in left:
        ctx.db.insert(
            "pace_periods",
            {
                "pace_name": period.pace_name,
                "dials": period.dials.model_dump_json(),
                "start_date": period.start_date.isoformat(),
                "end_date": period.end_date.isoformat() if period.end_date else None,
                "created_utc": ctx.now_text,
            },
        )


def same_period(period: PacePeriod, row: dict[str, Any]) -> bool:
    return (
        period.start_date.isoformat() == row["start_date"]
        and period.pace_name == row["pace_name"]
        and period.dials == Dials.model_validate(json.loads(row["dials"]))
    )


@command("pace_save", affects_plan=True)
def pace_save(ctx: Ctx, inp: PaceSaveInput) -> Changed:
    """Create or change a saved pace; dials left out keep the pace's values, or the dials in effect now."""
    paces = dict(ctx.settings["paces"])
    name = next((p for p in paces if p.lower() == inp.name.lower()), inp.name)
    periods = list(pace_periods(ctx.conn, ctx.user_id))
    was = paces.get(name)
    base = was or dials_now(ctx, periods)
    try:
        paces[name] = adjust_dials(base, **given_dials(inp))
    except ValueError as error:
        raise FieldError("dials", str(error)) from error
    write_setting(ctx, "paces", {k: v.model_dump() for k, v in paces.items()})
    d = paces[name]
    after = [p for period in periods for p in at_new_dials(period, name, was, d, ctx.today)]
    if after != periods:
        write_periods(ctx, after)
        loosen_next_replan(ctx, ctx.settings["pace"].switch_stability)  # as switching to it does
    return Changed(
        message=f"Saved pace {name}: capacity {d.capacity:g} · rest {d.rest:g} · spread {d.spread:g} · "
        f"growth {d.growth:g}"
    )


def at_new_dials(period: PacePeriod, name: str, was: Dials | None, now: Dials, today: date) -> list[PacePeriod]:
    """A period at a saved pace whose dials changed, at the new ones from today on (24 Dec, the audit: a period keeps
    dials of its own, so changing the pace you were on changed nothing, and called it Custom). Days gone stay as they
    were, and so does a period at dials you set by hand."""
    over = period.end_date is not None and period.end_date < today
    if period.pace_name != name or period.dials != was or over or was == now:
        return [period]
    gone = [replace(period, end_date=today - timedelta(days=1))] if period.start_date < today else []
    return [*gone, replace(period, dials=now, start_date=max(period.start_date, today))]


@command("pace_delete", affects_plan=True)  # days that used it go back to the default
def pace_delete(ctx: Ctx, inp: PaceDeleteInput) -> Changed:
    """Delete a saved pace (not the default, nor the one in use)."""
    paces = dict(ctx.settings["paces"])
    name = next((p for p in paces if p.lower() == inp.name.lower()), None)
    if name is None:
        raise FieldError("name", f"no pace called {inp.name}")
    if name == ctx.settings["pace"].default:
        raise FieldError("name", f"{name} is the default pace")
    periods = list(pace_periods(ctx.conn, ctx.user_id))
    if pace_label(dials_now(ctx, periods), paces) == name:
        raise FieldError("name", f"{name} is in use now")
    weekly = ctx.settings["pace"].weekly
    if name in weekly.values():  # its days go back to the default (audit, 8 Nov: they still said it under Your week)
        kept = {day: pace for day, pace in weekly.items() if pace != name}
        write_setting(ctx, "pace", ctx.settings["pace"].model_dump() | {"weekly": kept})
    del paces[name]
    write_setting(ctx, "paces", {k: v.model_dump() for k, v in paces.items()})
    return Changed(message=f"Deleted pace {name}")


@command("day_override", affects_plan=True)
def day_override(ctx: Ctx, inp: DayOverrideInput) -> Changed:
    """One date's bedtime, wake, sleep margin or daily cap, over the weekday settings; what you leave out stays."""
    try:
        day = date.fromisoformat(inp.date)
    except ValueError as error:
        raise FieldError("date", str(error)) from error
    for name in ("bedtime", "wake"):  # a bad time is said on its own field, not the date's (12 Nov)
        if getattr(inp, name) is not None:
            try:
                check_hhmm(getattr(inp, name))
            except ValueError as error:
                raise FieldError(name, str(error)) from error
    if inp.margin_min is not None:
        SleepDay(bedtime="23:00", wake="07:00", margin_min=inp.margin_min)
    # Only the fields given (null clears one): Thursday's cap stays when its sleep margin is set later.
    fields = ("bedtime", "wake", "margin_min", "cap_hours", "break_extra_min")
    values = {name: getattr(inp, name) for name in fields if name in inp.model_fields_set}
    if values:
        ctx.db.upsert("day_overrides", {"user_id": ctx.user_id, "date": day.isoformat()}, values)
    return Changed(message=f"Set {day_words(day)}")
