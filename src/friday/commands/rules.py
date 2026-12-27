"""Rules in your words (v22 Rules, M11): the planner's rules as sentences with a strength and a switch, and new ones
read from what you type by a fixed grammar (`core/rule_text.py`). Every change is a `rules` settings write, so it is
logged and undoable; your sentence and reading are kept in kv `rule_readings` to change the strength later."""

import json
import math
import re
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import asdict, replace
from datetime import date, timedelta
from typing import Any

from friday.api.commands import (
    Changed,
    RuleAddInput,
    RuleEditInput,
    RuleRef,
    RuleSetInput,
    RuleTextInput,
    RuleWinInput,
    SeriesSpacingInput,
)
from friday.api.types import Empty
from friday.api.views import RuleClashOut, RuleConflict, RuleNumber, RuleOut, RuleReadOut, RuleWhyLine, RuleWhyOut
from friday.commands.registry import Ctx, command, query
from friday.commands.settings import write_setting
from friday.core.dates import month_day, parse_duration
from friday.core.db import rows
from friday.core.items import FieldError
from friday.core.quickadd import MEAL
from friday.core.rule_text import (
    DAYS,
    Reading,
    after_what,
    days_spoken,
    hours_kept_out,
    read,
    read_all,
    sentence,
    singular,
    span_said,
    spec,
    with_overrides,
    with_singulars,
    wrong_with,
)
from friday.core.settings import ALL_OF_IT, EXAM_FOCUS_NAME, REFERENCE_RULES, all_of_it, in_quarters, minutes_of
from friday.core.textnorm import identity_text, norm
from friday.core.time import UNIT_MIN, clock_times, parse_utc, planning_date, to_local
from friday.engine.rules import build_rules
from friday.engine.rules.prices import has_words
from friday.planner.contradictions import Conflict, against, contradictions, twins
from friday.planner.even_cut import RULE_TYPE, rule_said
from friday.planner.learning import learnable
from friday.planner.snapshot import take_snapshot
from friday.planner.store import area_names, current_plan, kv_get
from friday.planner.views import Clash
from friday.planner.views import rule_clash as find_clash
from friday.planner.views import rule_clashes as find_clashes_of

DEFAULT_WEIGHT = {r.name: r.weight for r in REFERENCE_RULES}
LEARNED_WEIGHT = 1.0  # a rule a yes to a proposal adds (`learn/proposals.py`) starts at this weight
# "Finish Essay 3 days early", set on the project's page (`project_options`): three times what a rule of this kind
# weighs (17 Nov: at 1, other prices beat it with room to spare)
EARLY_WEIGHT = 3.0
ALWAYS = {"late_work", "late_tasks", "quota"}  # deadlines: they never bend
SAID = {
    "late_work": "Deadlines come first",
    "late_tasks": "Fewer tasks late, and none very late",
    "quota": "Keep pace with long work, week by week",
    "late_night": "Wind down before bed",
    "deep_run": "No more than {threshold} of focused work in a row",
    "daily_load": "At most {threshold} of work a day",
    "even_load": "Spread hard work evenly before it’s due",
    "energy": "Deep work when you’re at your best",
    "soft_late": "Soft deadlines when there’s room",
    "unscheduled": "Get to things with no deadline",
    "chunk_cost": "Fewer, longer sessions",
    "same_course": "Stay on one course for a stretch",
    "buffer": "Breathing room between blocks",
    "target_shortfall": "Reach weekly targets",
    "open_value": "Side projects fill free time",
    "minimize_changes": "Keep the plan steady",
    "finish_early": "Finish work {days} before it’s due",
}
# Built-in rules said by their name, where their type says something else ("spread" is also a rule you write; both
# rules for meals and routines are elastic_shortfall, and both read "Give flexible items their ideal time", 15 Nov).
SAID_BY_NAME = {
    "exam_prep_spread": "Exam prep is spread over the days before the exam, not crammed into one",
    "elastic_shortfall": "Give {what} their ideal length",
    "elastic_minimum": "Never cut {what} below their shortest",
}
# Meals, routines and tasks with a range ("~1–2h") have a shortest and an ideal length: the two rules above say each
# one's (15 Nov, the user: "whenever you're using a variable in parenthesis just say what it's currently set to").
FLEXIBLE = {"elastic_shortfall": "ideal_units", "elastic_minimum": "min_units"}
# Built-in rules that are how the planner works rather than how you like your days: shown folded, below the rest. By
# name: never cutting a meal below its shortest protects you, and is listed with the rules you tune (15 Nov).
BACKGROUND = {"quota", "energy", "soft_late", "unscheduled", "target_shortfall", "elastic_shortfall", "open_value",
              "minimize_changes"}  # fmt: skip
EFFECT = {
    "spacing": "Friday plans each time at least that long after the last one you did",
    "late_cutoff": "Once it's overdue, Friday plans it as soon as it can and never on a later day; when that day "
    "comes and it isn't done, it's left off the plan",
    "time_preference": "Friday avoids those hours",
    "reserve": "Friday keeps that time free",
    "daily_load": "Friday plans less on full days",
    "finish_early": "Friday aims to finish early",
    "spread": "Friday spreads each one over the days before it's due, a share a day",
    "exam_focus": "In those days other courses' work due after the exam waits until it's over, when there's still "
    "time for it before its own due. Its days show on Projects & exams",
    "cluster": "Friday keeps each one's sittings on as few days as it can",
    "after_event": "Friday places it right after",
    "pace": "Every week, Friday plans less on Easy days and more on Push days",
    "skippable": "Friday plans around them as usual, and uses their time only when work would be late otherwise; "
    "the plan says when one gives way",
    "before_event": "Friday ends those days early when you're going (not when it plans work into that event)",
    "travel": "Friday keeps that time free around them, to get there and back, on top of each kind's",
    "fit_gaps": "Friday puts short tasks in the short gaps between events and keeps long free stretches for long work",
    "runs_while_working": "Friday starts a task that runs by itself (laundry) only where the time it runs misses your "
    "events and your sleep, so you're there to see to it",
    "sleep_min": "Friday keeps that much of the night before you wake for sleep, so work past your bedtime doesn't "
    "cut into it",
    "meals_kept": "Work never takes that time: when it would, the work is late instead. When events fill a meal's "
    "usual time, Friday plans it just outside",
    "meal_learned": "From what you track in Insights → Meals, each night Friday plans it or stops, and moves it to "
    "when you eat and how long you take",
    "close_to_due": "Friday plans it in the last free time before it's due (prep: before its exam), each day earlier "
    "costing a little more; a buffer you name is kept clear",
    "ahead": "Friday plans work into that time first and leaves it free only when everything fits without it; each "
    "week the plan says go or skip",
    "late_work": "Already built in and always on: when work would be late, Friday plans past your pace and your "
    "preferences, Easy days too. Your sleep, your daily limit (Settings → Schedule), the meals you never skip and "
    "hours set to Always still hold",
    "even_cut": "When exam prep doesn't all fit before the exams, Friday cuts each exam's prep by the same share",
}
# How firmly a rule holds, after what it does. 24 Dec, the user's answer: "At most 2 h a day" at Always said it "never
# bends", and the plan went past it when work would be late. Only hours ruled out altogether never bend; what the engine
# prices gives way to a deadline at any strength, and a preference to your sleep and full days too.
NEVER_BENDS = ". It never bends."
# One you skip for work frees its night too (planner/solve.py)
NIGHT_KEPT = ". It never bends before an event you go to."
GIVES_WAY = {
    "wellbeing": "still gives way when work would be late.",
    "preferences": "still gives way when work would be late, or a day too full or too late.",
}
BENDS_FOR_LATE = {"night_before", "close", "fit_gaps", "runs_while_working", "sleep_min"}
# Kinds with no strength to pick, and those that hold the same at any
NO_STRENGTH = {"pace", "deadlines", "exam_focus", "optional", "ahead", "around", "meals_kept", "meals_learned"}
SAME_AT_ANY = {
    "late_cutoff": ".",  # what it does says it
    "even_cut": ".",
    "spacing": ". When that would make one late, it's planned closer.",  # planner/spacing.py
}


def readings(ctx: Ctx) -> dict[str, dict[str, Any]]:
    return kv_get(ctx.conn, "rule_readings", {}, ctx.user_id) or {}


def owned_by_file(ctx: Ctx) -> None:
    if "rules" in (kv_get(ctx.conn, "config_keys", [], ctx.user_id) or []):
        raise FieldError("rules", "rules are set in friday.toml; change them there")


def described(ctx: Ctx, text: str, overrides: dict[str, Any]) -> tuple[Reading | None, str]:
    found, strength = read(text) if text.strip() else (None, "Prefer")
    if found is None and overrides.get("kind"):
        found = Reading(overrides["kind"])
    return (with_overrides(found, overrides) if found else None), strength


def usual_night(settings: Mapping[str, Any]) -> tuple[str, str] | None:
    """The bedtime and wake time most of your nights have, or None before you've said any."""
    nights = Counter((d.bedtime, d.wake) for d in (settings["sleep"] or {}).values())
    return nights.most_common(1)[0][0] if nights else None


def made(ctx: Ctx, reading: Reading, strength: str, name: str) -> dict[str, Any]:
    """The planner rule a reading makes: with your tags and kinds, your day's start and your nights."""
    areas, presets = list(area_names(ctx.conn, ctx.user_id).values()), list(ctx.settings["presets"])
    day_start, night = ctx.settings["time"].day_start, usual_night(ctx.settings)
    return spec(reading, strength, name, areas, presets, day_start, night)  # type: ignore[arg-type]


def checked(reading: Reading) -> Reading:
    """The reading, or what it still lacks said (a days rule with no days, a time that is none)."""
    if wrong := wrong_with(reading):
        raise FieldError(*wrong)
    return reading


@query("rule_read")
def rule_read(ctx: Ctx, inp: RuleTextInput) -> RuleReadOut:
    """How a sentence reads as a rule, with any fields you set yourself; nothing is saved."""
    try:
        overrides = json.loads(inp.overrides or "{}")
    except json.JSONDecodeError as error:
        raise FieldError("overrides", "not JSON") from error
    chain, said = read_all(inp.text) if inp.text.strip() and not overrides else ([], "Prefer")
    if len(chain) > 1:  # "no work 7:10–7:20 and 7:30–7:40", "keep evenings and weekends free": the first, the rest
        first, *rest = (read_out(ctx, r, said, inp.editing) for r in chain)
        return first.model_copy(update={"also": rest})
    reading, strength = described(ctx, inp.text, {k: v for k, v in overrides.items() if v is not None or k == "days"})
    if reading is None:
        return RuleReadOut(reading=None, strength=strength, sentence="", effect="Friday can’t read that as a rule yet.")
    return read_out(ctx, reading, strength, inp.editing)


# A weekday's pace, a repeat's spacing and deadlines first aren't rules of their own, so a rule isn't edited into one.
SAID_ELSEWHERE = ("pace", "deadlines", "spacing")
NOT_AN_EDIT = "that's said elsewhere (your week, a repeat, or built in): add it as a new rule"


def holds(ctx: Ctx, reading: Reading) -> dict[str, str]:
    """What each strength does with a rule, to follow its effect: read from the rule it makes, so the words are what the
    plan does. Empty for a kind with no strength to pick."""
    if reading.kind in NO_STRENGTH:
        return {}
    if (same := SAME_AT_ANY.get(reading.kind)) is not None:
        return dict.fromkeys(("Prefer", "Strongly", "Always"), same)
    bends = ", unless work would be late." if reading.kind in BENDS_FOR_LATE else ", unless it has to."
    raw = made(ctx, reading, "Always", "preview")
    [rule] = build_rules([raw])
    if raw["params"].get("price") == "forbid":
        always = NIGHT_KEPT if reading.kind == "night_before" else NEVER_BENDS
    elif raw["params"].get("inside") == "forbid":  # as close to its due as it can be, but for the buffer kept clear
        always = f". The buffer never bends. Always holds it hardest, but the rest {GIVES_WAY[rule.stage]}"
    else:
        always = f". Always holds it hardest, but it {GIVES_WAY[rule.stage]}"
    return {"Prefer": bends, "Strongly": bends, "Always": always}


def read_out(ctx: Ctx, reading: Reading, strength: str, editing: str = "") -> RuleReadOut:
    """What one rule would be and do, and the rules it would contradict."""
    lacks = (wrong_with(reading) or ("", ""))[1]
    # an edit's words that Save would refuse are refused as they're typed (24 Dec, the audit: "It takes its place as a
    # new rule", with Save on, which then said no)
    if not lacks and reading.kind in SAID_ELSEWHERE and editing in readings(ctx):
        lacks = NOT_AN_EDIT
    if lacks:  # shown as it stands, still there to correct
        said = lacks[:1].upper() + lacks[1:]
        return RuleReadOut(reading=reading.to_dict(), strength=strength, sentence="", effect=said)
    new = made(ctx, reading, strength, "preview")
    effect = EFFECT.get(reading.kind if reading.kind in ("ahead", "meals_kept") else new["type"], "")
    if reading.kind == "runs_while_working" and "meals" in (reading.events or ()):  # 23 Nov
        planned = "your events, your meals as they're planned and your sleep"
        effect = effect.replace("your events and your sleep", planned)
    if reading.kind == "meals_learned" and not ctx.settings["meal_tracking"].on:
        effect += ". Meal tracking is off: turn it on in Insights → Meals so Friday has something to learn from"
    if reading.events and reading.kind != "runs_while_working":  # there it says meals, not an event's name
        effect += events_said(events_named(ctx, reading.events))
    if reading.kind == "after":  # 23 Dec, the audit: "right after soccer" matched nothing, and nothing said so
        by_kind = after_what(reading.event or "").get("event_kind")
        effect += events_said(classes_named(ctx) if by_kind else events_named(ctx, (reading.event or "",)))
    if reading.kind == "pace":
        effect += replaced_paces(ctx, dict(reading.paces or ()))
    if reading.kind == "spacing":
        found = repeats_named(ctx, reading.subject)
        effect += f". Sets it on {', '.join(t for _, t in found)}" if found else ". No repeating task has that name yet"
    mine = readings(ctx)
    if new["type"] == "skippable":
        _, moved = taken_from([r.model_dump() for r in ctx.settings["rules"]], new, dict(mine))
        effect += "".join(f". Takes it out of “{m}”" for m in moved)
    said = {r.name: words(r, mine, ctx) for r in ctx.settings["rules"]}
    rules = [r.model_dump() for r in ctx.settings["rules"] if r.name != editing]  # an edit isn't at odds with itself
    conflicts = [conflict_out(c, said) for c in against(new, rules)] if reading.kind not in NOT_COMPARED else []
    old = next((r for r in ctx.settings["rules"] if r.name == editing), None)
    # there's one exam focus: a new one says which it takes the place of (19 Nov: it replaced one unsaid)
    focus = [r for r in ctx.settings["rules"] if reading.kind == "exam_focus" and r.type == "exam_focus"]
    return RuleReadOut(
        reading=reading.to_dict(),
        strength=strength,
        sentence=clock_times(new["reason"]),
        effect=effect,
        holds=holds(ctx, reading),
        conflicts=conflicts,
        have=reading.kind not in SAID_ELSEWHERE and bool(already(ctx, new, editing)),
        starts_over=old is not None and not same_kind(old.model_dump(), mine.get(old.name), new, reading),
        replaces="” and “".join(dict.fromkeys(said[r.name] for r in ([old] if old is not None else []) + focus)),
    )


NOT_COMPARED = {
    "spacing",
    "late_cutoff",
    "pace",
    "deadlines",
    "exam_focus",
}  # settings, not rules: a pace replaces that day's, and deadlines are built in


def replaced_paces(ctx: Ctx, days: dict[str, str]) -> str:
    """ ". Replaces Push on Saturdays": a weekday's pace is one setting, so a new one takes the old one's place."""
    weekly = ctx.settings["pace"].weekly
    gone = {day: weekly[day] for day, pace in days.items() if weekly.get(day) not in (None, pace)}
    return f". Replaces {paces_said(gone)}" if gone else ""


def paces_said(weekly: Mapping[str, str]) -> str:
    """ "Easy on Wednesdays and Saturdays and Push on Sundays": each pace with its weekdays, in the week's order."""
    by_pace: dict[str, list[str]] = {}
    for day in sorted(weekly, key=DAYS.index):
        by_pace.setdefault(weekly[day], []).append(day)
    return " and ".join(f"{pace} on {days_spoken(tuple(d))}" for pace, d in by_pace.items())


def conflict_out(c: Conflict, said: dict[str, str]) -> RuleConflict:
    return RuleConflict(
        other=c.other, other_sentence=said.get(c.other, c.other), why=c.why, days=list(c.days), overlap=c.overlap
    )


def events_said(found: list[str]) -> str:
    return f". Matches {', '.join(found)}" if found else ". No event has those words in its title yet"


def events_named(ctx: Ctx, words: tuple[str, ...]) -> list[str]:
    """The upcoming events a rule's words find, as the planner matches them: by the words in their titles."""
    rules = ctx.settings["text"].rules()
    wanted = [identity_text(norm(w, rules)) for w in with_singulars(words)]  # "exams" finds "Biology Exam"
    titles = dict.fromkeys(title for title, _ in events_ahead(ctx))
    return [t for t in titles if any(has_words(identity_text(norm(t, rules)), w) for w in wanted)][:6]


def classes_named(ctx: Ctx) -> list[str]:
    """Your classes to come, which "right after class" follows."""
    return list(dict.fromkeys(title for title, kind in events_ahead(ctx) if kind == "class"))[:6]


def events_ahead(ctx: Ctx) -> list[tuple[str, str | None]]:
    """The title and kind of each event to come, by title; not a hidden calendar's (planner/hidden.py)."""
    found = rows(
        ctx.conn,
        "SELECT id, title, event_kind FROM items WHERE user_id = ? AND when_kind = 'fixed' AND status = 'todo' "
        "AND start_utc >= ? ORDER BY title",
        [ctx.user_id, ctx.now_text],
    )
    return [(r["title"], r["event_kind"]) for r in found if not ctx.hidden.calendar(r["id"])]


@command("rule_add", affects_plan=True)
def rule_add(ctx: Ctx, inp: RuleAddInput) -> Changed:
    """Add a rule in your words; Friday plans with it from now. A sentence that says several stretches of the day, or
    keeps two whens free ("keep evenings and weekends free"), adds a rule for each, in one command, so one Undo takes
    them all back; of two rules, the one you don't have, and it says which you do (25 Dec, the user's yes)."""
    chain = chained(inp.text) if not inp.overrides else []
    if len(chain) > 1:
        owned_by_file(ctx)
        each = [(r, already(ctx, made(ctx, checked(r), inp.strength, ""))) for r in chain]
        new, have = [r for r, twin in each if not twin], " and ".join(twin for _, twin in each if twin)
        if not new:
            raise FieldError("text", f"Friday already has these rules: {have}")
        for reading in new:
            add_reading(ctx, reading, inp.text, inp.strength)
        said = "; ".join(made(ctx, r, inp.strength, "")["reason"] for r in new)
        count = f" {len(new)} rules" if len(new) > 1 else ""
        return Changed(message=f"Added{count}: {said}" + (f". You already have {have}" if have else ""))
    return added(ctx, inp.text, inp.strength, inp.overrides)


def chained(text: str) -> list[Reading]:
    """The rules a sentence says when it says more than one (`read_all`); one or none otherwise."""
    return read_all(text)[0] if text.strip() else []


def added(ctx: Ctx, text: str, strength: str, overrides: dict[str, Any] | None = None) -> Changed:
    """A rule in your words added, as the Rules page adds it (also what a learned habit you keep becomes)."""
    owned_by_file(ctx)
    reading, _ = described(ctx, text, overrides or {})
    if reading is None:
        raise FieldError("text", "Friday can’t read that as a rule; try one of the examples")
    return add_reading(ctx, reading, text, strength)


def add_reading(ctx: Ctx, reading: Reading, text: str, strength: str) -> Changed:
    checked(reading)
    if reading.kind == "pace":
        return weekly_pace(ctx, dict(reading.paces or ()), sentence(reading))
    if reading.kind == "deadlines":
        return deadlines_first(ctx)
    if reading.kind == "spacing":
        return spaced_repeats(ctx, reading)
    rules = [r.model_dump() for r in ctx.settings["rules"]]
    if reading.kind == "exam_focus":  # one exam focus: a new one takes the old one's place
        return exam_focus_added(ctx, rules, reading, text)
    name = unique(f"you:{slug(sentence(reading))}", {r["name"] for r in rules})
    new = made(ctx, reading, strength, name)
    not_a_twin(ctx, new)
    mine = readings(ctx)
    rules, moved = taken_from(rules, new, mine) if new["type"] == "skippable" else (rules, [])
    write_setting(ctx, "rules", [*rules, new])
    keep(ctx, {**mine, name: {"reading": reading.to_dict(), "strength": strength, "text": text}})
    return Changed(message=f"Added: {new['reason']}" + "".join(f". Taken out of “{m}”" for m in moved))


def not_a_twin(ctx: Ctx, new: dict[str, Any]) -> None:
    """Refuses a rule you already have (30 Nov: "two of the same rule"), added or made of another by an edit (23 Dec,
    the audit: "No work after 11pm" reworded to 10pm left two of that)."""
    if twin := already(ctx, new):
        raise FieldError("text", f"Friday already has this rule: {twin}")


def already(ctx: Ctx, new: dict[str, Any], editing: str = "") -> str:
    """The rule you have that says the same as a new one, in its words, and that it's off when it is; "" for none."""
    twin = next((r for r in ctx.settings["rules"] if r.name not in (new["name"], editing) and twins(r, new)), None)
    if twin is None:
        return ""
    off = "" if twin.enabled else ", switched off: switch it on in your rules"
    return f"“{words(twin, readings(ctx), ctx)}”{off}"


def exam_focus_added(ctx: Ctx, rules: list[dict[str, Any]], reading: Reading, text: str) -> Changed:
    new = made(ctx, reading, "Always", EXAM_FOCUS_NAME)
    at = next((n for n, r in enumerate(rules) if r["type"] == "exam_focus"), len(rules))
    mine = {k: v for k, v in readings(ctx).items() if k not in {r["name"] for r in rules if r["type"] == "exam_focus"}}
    kept = [r for r in rules if r["type"] != "exam_focus"]
    was = next((r.get("reason") or "" for r in rules if r["type"] == "exam_focus"), "")
    write_setting(ctx, "rules", kept[:at] + [new] + kept[at:])
    keep(ctx, {**mine, EXAM_FOCUS_NAME: {"reading": reading.to_dict(), "strength": "Always", "text": text}})
    if was and was != sentence(reading):  # say what it took the place of (19 Nov: "Added" while a 5-day rule went)
        return Changed(message=f"Replaced “{was}” with: {sentence(reading)}")
    return Changed(message=f"Added: {sentence(reading)}")


def taken_from(
    rules: list[dict[str, Any]], new: dict[str, Any], mine: dict[str, Any]
) -> tuple[list[dict[str, Any]], list[str]]:
    """One event, one rule: a new optional (or only-when-ahead) rule takes its events out of the other such rules,
    which then say what's left, or go when nothing is (`mine`, the kept readings, is updated to match). Returns the
    rules and what each one that gave something up said before."""
    wanted = {event_key(t) for t in new["params"]["titles"]}
    out, moved = [], []
    for r in rules:
        titles = r["params"].get("titles", []) if r["type"] == "skippable" else []
        left = [t for t in titles if event_key(t) not in wanted]
        if left == titles:
            out.append(r)
            continue
        moved.append(words_of(r, mine))
        if not left:
            mine.pop(r["name"], None)
            continue
        stored = mine.get(r["name"])
        kind = "ahead" if r["params"].get("ahead") else "optional"
        reading = Reading(**{**stored["reading"], "days": None, "paces": None}) if stored else Reading(kind, "events")
        reading = replace(reading, events=tuple(left))
        if stored:
            mine[r["name"]] = {**stored, "reading": reading.to_dict()}
        out.append(r | {"params": r["params"] | {"titles": left}, "reason": sentence(reading)})
    return out, moved


def event_key(title: str) -> str:
    return re.sub(r"^(?:the|my) ", "", " ".join(title.lower().split()))


def words_of(rule: dict[str, Any], mine: dict[str, Any]) -> str:
    return clock_times(rule.get("reason") or mine.get(rule["name"], {}).get("text") or rule["name"])


def deadlines_first(ctx: Ctx) -> Changed:
    """Built in and on unless you switched it off: switched back on, never added twice."""
    rules = [r.model_dump() for r in ctx.settings["rules"]]
    off = [r for r in rules if r["type"] in ("late_work", "late_tasks") and not r["enabled"]]
    if off:
        write_setting(ctx, "rules", [r | {"enabled": True} if r in off else r for r in rules])
        return Changed(message="Deadlines come first is back on: Friday works more when it must, so nothing is late")
    return Changed(message="Already on: Friday works more when it must, so nothing is late")


def repeats_named(ctx: Ctx, words: str) -> list[tuple[int, str]]:
    """Your active repeating tasks whose title has these words in it, one or many, as (id, title): "dish" and "dishes"
    both find "Do the dishes" (23 Dec, the audit: "dishes" was cut to "dishe" and found nothing)."""
    text = ctx.settings["text"].rules()
    wanted = [identity_text(norm(w, text)) for w in with_singulars([words])]

    def named(title: str) -> bool:
        said = identity_text(norm(title, text))
        return any(has_words(t, w) for t in (said, " ".join(map(singular, said.split()))) for w in wanted)

    found = []
    for r in rows(ctx.conn, "SELECT id, template FROM series WHERE user_id = ? AND active = 1", [ctx.user_id]):
        template = json.loads(r["template"])
        title = template.get("title", "")
        if template.get("when_kind", template.get("when")) != "fixed" and named(title):
            found.append((r["id"], title))
    return found


def spaced_repeats(ctx: Ctx, reading: Reading) -> Changed:
    """A rule keeping a repeat's times apart is that repeat's `min_gap_days` (C50), set as its field sets it."""
    found = repeats_named(ctx, reading.subject)
    if not found:
        raise FieldError("text", f"no repeating task is called “{reading.subject}”: make it repeat first")
    from friday.commands.series import series_spacing

    for series_id, _ in found:
        series_spacing(ctx, SeriesSpacingInput(id=series_id, days=reading.amount))
    return Changed(message=f"Added: {sentence(reading)} ({', '.join(t for _, t in found)})")


def weekly_pace(ctx: Ctx, days: dict[str, str], said: str) -> Changed:
    """Those weekdays' pace, every week (`pace.weekly`); Normal clears a day back to the default."""
    pace = ctx.settings["pace"]
    unknown = sorted({p for p in days.values() if p not in ctx.settings["paces"]})
    if unknown:
        raise FieldError("text", f"no pace named {unknown[0]}")
    weekly = {d: p for d, p in {**pace.weekly, **days}.items() if p != pace.default}
    write_setting(ctx, "pace", pace.model_dump() | {"weekly": weekly})
    return Changed(message=f"Every week: {said}")


@command("rule_set", affects_plan=True)
def rule_set(ctx: Ctx, inp: RuleSetInput) -> Changed:
    """Change a rule's strength, or switch it off or on."""
    owned_by_file(ctx)
    rules = [r.model_dump() for r in ctx.settings["rules"]]
    found = next((r for r in rules if r["name"] == inp.name), None)
    if found is None:
        raise FieldError("name", f"no rule named {inp.name}")
    if inp.enabled is not None:
        found["enabled"] = inp.enabled
    if inp.strength is not None:
        restrength(ctx, found, inp.strength)
    write_setting(ctx, "rules", rules)
    return Changed(message="Saved")


@command("rule_edit", affects_plan=True)
def rule_edit(ctx: Ctx, inp: RuleEditInput) -> Changed:
    """Change a rule where it stands (14 Nov: deleting one and adding it again lost its place and its history): your
    words and their reading, or a built-in rule's number, and its strength. Read as the same kind of rule (the same
    sort for the same work), it keeps its name, so how often the plan keeps it and which rules it wins over carry on;
    read as another kind, it takes the old one's place as a new rule. One command, so one Undo puts the old one back."""
    owned_by_file(ctx)
    rules = [r.model_dump() for r in ctx.settings["rules"]]
    at = next((n for n, r in enumerate(rules) if r["name"] == inp.name), None)
    if at is None:
        raise FieldError("name", f"no rule named {inp.name}")
    if inp.name in ALWAYS:
        raise FieldError("name", "deadlines are what Friday plans around, so this rule stays as it is")
    mine = readings(ctx)
    if inp.name not in mine:  # built in, or learned: its number and strength, not its words
        if inp.text is not None and inp.text.strip() and inp.text.strip() != words(ctx.settings["rules"][at], mine):
            raise FieldError("text", "a built-in rule's words stay; its number and strength can change")
        if inp.number is not None:
            renumber(rules[at], inp.number)
        if inp.strength is not None:
            restrength(ctx, rules[at], inp.strength)
        write_setting(ctx, "rules", rules)
        return Changed(message=f"Saved: {words(ctx.settings['rules'][at], mine)}")
    return reworded(ctx, rules, at, inp, mine)


def reworded(ctx: Ctx, rules: list[dict[str, Any]], at: int, inp: RuleEditInput, mine: dict[str, Any]) -> Changed:
    """A rule of yours with new words, a corrected reading or a new strength, in the same place."""
    old, stored = rules[at], mine[inp.name]
    text = stored["text"] if inp.text is None else inp.text
    if inp.text is None or inp.text == stored["text"]:  # the same words: the reading kept, with what you changed
        reading: Reading | None = with_overrides(stored_reading(stored), inp.overrides)
    else:
        if len(chained(text)) > 1 and not inp.overrides:
            raise FieldError("text", "that says more than one rule: edit it to one, and add the others as new rules")
        reading, _ = described(ctx, text, inp.overrides)
    if reading is None:
        raise FieldError("text", "Friday can’t read that as a rule; say it another way")
    checked(reading)
    if reading.kind in SAID_ELSEWHERE:
        raise FieldError("text", NOT_AN_EDIT)
    strength = inp.strength or stored["strength"]
    same = same_kind(old, stored, made(ctx, reading, strength, old["name"]), reading)
    taken = {r["name"] for r in rules} - {old["name"]}
    name = old["name"] if same else unique(f"you:{slug(sentence(reading))}", taken)
    gone = {old["name"]}
    if reading.kind == "exam_focus":  # one exam focus: this one takes the place of the one you had too
        name = EXAM_FOCUS_NAME
        gone |= {r["name"] for r in rules if r["type"] == "exam_focus"}
    new = made(ctx, reading, strength, name)
    not_a_twin(ctx, new | {"name": old["name"]})
    new["enabled"] = old.get("enabled", True)
    mine = {k: v for k, v in mine.items() if k not in gone}
    at -= sum(1 for r in rules[:at] if r["name"] in gone)
    others = [r for r in rules if r["name"] not in gone]
    others, moved = taken_from(others, new, mine) if new["type"] == "skippable" else (others, [])
    left = others[:at] + [new] + others[at:]
    write_setting(ctx, "rules", left)
    keep(ctx, {**mine, name: {"reading": reading.to_dict(), "strength": strength, "text": text}})
    if not same:  # a new rule: what you said wins over what starts over with it
        wins = kv_get(ctx.conn, "rule_wins", [], ctx.user_id) or []
        kept = [w for w in wins if old["name"] not in (w["winner"], w["loser"])]
        if kept != wins:
            ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "rule_wins"}, {"value": json.dumps(kept)})
        said = f"Replaced with a new rule: {new['reason']}. How often it's kept starts over"
    else:
        said = f"Saved: {new['reason']}"
    return Changed(message=clock_times(said) + "".join(f". Taken out of “{m}”" for m in moved))


def stored_reading(stored: dict[str, Any]) -> Reading:
    raw = stored["reading"]
    fields = {k: v for k, v in raw.items() if k in Reading.__dataclass_fields__}
    lists = {k: tuple(tuple(x) if isinstance(x, list) else x for x in v) for k, v in fields.items()
             if k in ("days", "events", "paces") and v}  # fmt: skip
    return Reading(**(fields | lists | {k: None for k in ("days", "events", "paces") if not fields.get(k)}))


EVENT_KINDS = {"optional", "ahead", "night_before", "around", "meals_kept", "meals_learned"}


def same_kind(old: dict[str, Any], stored: dict[str, Any] | None, new: dict[str, Any], reading: Reading) -> bool:
    """Whether an edit keeps the rule (the same sort of rule for the same work or events: "no work after 10pm" to
    "no work after 11pm on weekdays") or makes another ("gym in the morning"), whose history starts over."""
    before = (stored or {}).get("reading") or {}
    if not before:  # a rule with no words kept: its planner type says what sort it is
        return old["type"] == new["type"]
    if reading.kind != before.get("kind"):  # "keep saturdays free" at Always is another type, but the same rule
        return False
    if reading.kind in EVENT_KINDS:
        return not before.get("events") or bool(set(before["events"]) & set(reading.events or ()))
    return before.get("subject", "work") == reading.subject


# A built-in rule's one number, by its type: which param holds it, how it's said, and the range it can take.
NUMBERS: dict[str, tuple[str, str, str, float, float, float]] = {
    "deep_run": ("threshold", "h", "Hours", 0.5, 12, 0.5),
    "daily_load": ("threshold", "h", "Hours", 1, 16, 0.5),
    "finish_early": ("days", "days", "Days", 1, 14, 1),
    "reserve": ("free", "h", "Hours free", 0.5, 12, 0.5),
    "buffer": ("minutes", "min", "Minutes", 0, 60, 15),  # as the plan goes (24 Dec, the user's answer: it went in 5s)
}


def number_of(rule: Any, mine: dict[str, Any]) -> RuleNumber | None:
    """The number the pencil changes on a built-in or learned rule; None for yours (your words say it) or one
    without."""
    found = NUMBERS.get(rule.type)
    if found is None or rule.name in mine or rule.name in ALWAYS or (rule.reason and rule.reason != rule.name):
        return None
    param, unit, label, low, high, step = found
    raw = rule.params.get(param)
    value = in_quarters(raw) if unit == "min" and raw is not None else number_value(raw, unit)  # what the plan keeps
    if value is None:
        return None

    def with_number(n: float) -> Any:
        return rule.model_copy(update={"params": rule.params | {param: number_param(n, unit)}})

    def said_with(n: float) -> str:
        return words(with_number(n), mine)

    # quarter hours, as breathing room is said; less than all of an evening's or a weekend's for free time
    mark = 0.25 if rule.type == "reserve" else 975.0
    whole = ALL_OF_IT.get(rule.name)
    if whole is not None and not all_of_it(with_number(whole)):
        whole = None
    return RuleNumber(value=value, unit=unit, label=label, low=low, high=max(high, whole or 0), step=step,
                      said=said_with(mark).replace(f"{mark:g}", "{n}"), one=said_with(1.0), whole=whole,
                      whole_said=said_with(whole) if whole is not None else None)  # fmt: skip


def number_value(raw: Any, unit: str) -> float | None:
    if raw is None:
        return None
    if isinstance(raw, int | float):
        return float(raw)
    found = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([hm]?)\s*", str(raw))
    return float(found[1]) if found else None


def number_param(value: float, unit: str) -> Any:
    if unit == "h":
        return f"{value:g}h"
    if unit == "min":
        return f"{int(value)}m"
    return int(value) if value == int(value) else value


def renumber(rule: dict[str, Any], value: float) -> None:
    found = NUMBERS.get(rule["type"])
    if found is None:
        raise FieldError("number", "this rule has no number to change")
    param, unit, _, low, high, _ = found
    high = max(high, ALL_OF_IT.get(rule["name"], 0))
    if not low <= value <= high:
        raise FieldError("number", f"between {low:g} and {high:g} {unit}")
    if unit == "min":  # typed in between: the next quarter hour, which is what the plan would keep
        value = in_quarters(f"{math.ceil(value)}m")
    rule["params"] = rule["params"] | {param: number_param(value, unit)}


def remade(ctx: Ctx, rule: dict[str, Any], strength: str | None = None, **changed: Any) -> bool:
    """A rule of yours made again, where it stands, from the reading Friday kept of your words: at another strength, or
    with a part of the reading changed (`amount`, `events`…), its words then what it says now. False when it has no
    reading: built in, or learned. 23 Dec, the audit: the Inbox's "Lower the rule to 8 h" changed only the rule, so
    the next strength you gave it made it 9 h again, from the reading as it was."""
    mine = readings(ctx)
    stored = mine.get(rule["name"])
    if not stored:
        return False
    reading = replace(stored_reading(stored), **changed)
    strength = strength or stored["strength"]
    rule.update(made(ctx, reading, strength, rule["name"]))
    kept = {"strength": strength} | ({"reading": reading.to_dict(), "text": rule["reason"]} if changed else {})
    keep(ctx, {**mine, rule["name"]: {**stored, **kept}})
    return True


def restrength(ctx: Ctx, rule: dict[str, Any], strength: str) -> None:
    if remade(ctx, rule, strength):
        return
    if rule["name"] in ALWAYS or strength == "Always":
        raise FieldError("strength", "this rule's strength can be Prefer or Strongly")
    base = base_weight(rule["name"])
    rule["weight"] = (rule["weight"] if base is None else base) * (3 if strength == "Strongly" else 1)


def base_weight(name: str) -> float | None:
    """A rule's weight at Prefer: a default's, or a learned rule's (12 Nov: each Strongly on a learned rule tripled
    it again, and Prefer never brought it back), or that of a project's own (24 Dec, the audit: the same of it), None
    for one Friday doesn't know the start of."""
    if name in DEFAULT_WEIGHT:
        return DEFAULT_WEIGHT[name]
    if name.startswith("you:project:"):
        return EARLY_WEIGHT
    return LEARNED_WEIGHT if name.startswith("learned:") else None


@command("rule_remove", affects_plan=True)
def rule_remove(ctx: Ctx, inp: RuleRef) -> Changed:
    """Delete a rule (a default one comes back only by adding it again in Settings → Advanced)."""
    owned_by_file(ctx)
    if inp.name in ALWAYS:
        raise FieldError("name", "deadlines are what Friday plans around, so this rule stays")
    rules = [r.model_dump() for r in ctx.settings["rules"] if r.name != inp.name]
    if len(rules) == len(ctx.settings["rules"]):
        raise FieldError("name", f"no rule named {inp.name}")
    write_setting(ctx, "rules", rules)
    # Your answers about it go with it (15 Nov: a client's Rules page said "Wins over 'spread'" for a rule long gone).
    wins = kv_get(ctx.conn, "rule_wins", [], ctx.user_id)
    kept = [w for w in wins if inp.name not in (w["winner"], w["loser"])]
    if len(kept) != len(wins):
        ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "rule_wins"}, {"value": json.dumps(kept)})
    return Changed(message="Deleted")


def rule_sentences(ctx: Ctx) -> dict[str, str]:
    """Each rule's sentence, as the Rules page says it ("Wind down before bed"), by its name."""
    mine = readings(ctx)
    return {r.name: words(r, mine, ctx) for r in ctx.settings["rules"]}


@query("rules")
def rules(ctx: Ctx, inp: Empty) -> list[RuleOut]:
    """Every rule in your words: where it came from, its strength, whether it's on and how often the plan keeps it."""
    mine = readings(ctx)
    report = current_report(ctx)
    by_day = report.get("rule_totals_by_day", {})
    said = rule_sentences(ctx)
    # Only answers about two rules you still have (15 Nov: "Wins over 'spread'" outlived the rule it named).
    wins = [w for w in kv_get(ctx.conn, "rule_wins", [], ctx.user_id) if w["winner"] in said and w["loser"] in said]
    against_each = contradictions([r.model_dump() for r in ctx.settings["rules"]], wins)
    days = sorted(d for d in by_day if d != "other")  # "other" is what no one day carries, not a day
    out = []
    for r in ctx.settings["rules"]:
        source = "you" if r.name.startswith("you:") else "default" if r.name in DEFAULT_WEIGHT else "learned"
        bent = [d for d in days if by_day[d].get(r.name, 0) > 0] if r.enabled else []
        empty = r.enabled and r.name in report.get("covers_nothing", [])  # none of its work is in this plan
        elsewhere = r.enabled and by_day.get("other", {}).get(r.name, 0) > 0
        counted = r.enabled and not empty and r.type != RULE_TYPE  # the even cut isn't kept by day
        kept = kept_said(len(days), bent, elsewhere) if counted else ""
        out.append(
            RuleOut(
                name=r.name,
                type=r.type,
                sentence=said[r.name],
                source=source,
                strength=strength_of(r, mine),
                enabled=r.enabled,
                kept=kept,
                effect=rule_said(report.get("even_cut"))  # a step before planning: what it cut, not a price kept
                if r.type == RULE_TYPE and r.enabled and report
                else effect_said(r.enabled, bool(report), empty, bent, elsewhere, lambda: ctx.today),
                violated=bent,
                editable=r.name not in ALWAYS,
                background=source == "default" and (r.name in BACKGROUND or unset_buffer(r)),
                wins_over=[w["loser"] for w in wins if w["winner"] == r.name],
                gives_way_to=[w["winner"] for w in wins if w["loser"] == r.name],
                contradicts=[conflict_out(c, said) for c in against_each.get(r.name, [])],
                words=mine[r.name].get("text") or said[r.name] if r.name in mine else None,
                reading=mine[r.name]["reading"] if r.name in mine else None,
                number=number_of(r, mine),
            )
        )
    return out


@query("rule_clash")
def rule_clash(ctx: Ctx, inp: RuleRef) -> RuleClashOut:
    """What a rule the plan bends is up against: plans once more with it weighed far more (a few seconds)."""
    rule = next((r for r in ctx.settings["rules"] if r.name == inp.name), None)
    if rule is None:
        raise FieldError("name", f"no rule named {inp.name}")
    mine = readings(ctx)
    said = {r.name: words(r, mine, ctx) for r in ctx.settings["rules"]}
    if inp.name not in learnable(ctx.settings):
        return RuleClashOut(rule=inp.name, other=None, sentence=said[inp.name])
    found = find_clash(take_snapshot(ctx.conn, ctx.now_utc, ctx.user_id), inp.name)
    if found is None:
        return RuleClashOut(rule=inp.name, other=None, sentence=said[inp.name])
    return clash_out(ctx, inp.name, found, said)


def clash_out(ctx: Ctx, name: str, found: Clash, said: dict[str, str]) -> RuleClashOut:
    """A clash in words, with its because (15 Nov: the user, "if clashes are problematic, ask in inbox about them,
    else, add the because"): "Which should win?" only for one your answer decides."""
    other = said.get(found.other, found.other)
    when = days_and(found.days, ctx.today)
    because = found.because[:1].lower() + found.because[1:]
    question = " Which should win?" if found.ask else ""
    return RuleClashOut(
        rule=name,
        other=found.other,
        days=found.days,
        sentence=said[name],
        other_sentence=other,
        said=f"{f'{when}: it' if when else 'It'} clashes with “{other}”: {because}.{question}",
        because=found.because,
        when=when,
        ask=found.ask,
    )


MOST_CLASHES = 6  # rules a night looks into, the most often violated first: each is a plan made afresh


def find_clashes(conn: Any, now_utc: int, user_id: int = 1) -> int:
    """What each rule your plan violates is up against, kept for the Inbox (`rule_clashes`): the server's job runs
    this once a night, as each takes a plan made afresh (seconds to half a minute). Returns how many it found."""
    snapshot = take_snapshot(conn, now_utc, user_id)
    saved = current_plan(conn, user_id)
    by_day = json.loads(saved["report"]).get("rule_totals_by_day", {}) if saved else {}
    on = {r.name for r in snapshot.settings["rules"] if r.enabled}
    days = {
        n: sum(1 for d, t in by_day.items() if d != "other" and t.get(n, 0) > 0) for n in learnable(snapshot.settings)
    }
    names = sorted((n for n in days if days[n] and n in on), key=lambda n: -days[n])[:MOST_CLASHES]
    found = {n: asdict(c) for n, c in find_clashes_of(snapshot, names).items() if c is not None}
    conn.execute(
        "INSERT INTO kv (user_id, key, value) VALUES (?, 'rule_clashes', ?) "
        "ON CONFLICT (user_id, key) DO UPDATE SET value = excluded.value",
        [user_id, json.dumps(found)],
    )
    return len(found)


@query("rule_clashes")
def rule_clashes(ctx: Ctx, inp: Empty) -> list[RuleClashOut]:
    """The clashes your answer decides, for the Inbox: found overnight (`find_clashes`), while the rule is still
    violated, both rules are still yours and on, and you haven't said which wins."""
    mine = readings(ctx)
    said = {r.name: words(r, mine, ctx) for r in ctx.settings["rules"]}
    on = {r.name for r in ctx.settings["rules"] if r.enabled} & set(learnable(ctx.settings))
    answered = [{w["winner"], w["loser"]} for w in kv_get(ctx.conn, "rule_wins", [], ctx.user_id)]
    by_day = current_report(ctx).get("rule_totals_by_day", {})
    out = []
    for name, kept in (kv_get(ctx.conn, "rule_clashes", {}, ctx.user_id) or {}).items():
        found = Clash(**kept)
        violated = any(t.get(name, 0) > 0 for d, t in by_day.items() if d != "other")
        if found.ask and violated and {name, found.other} <= on and {name, found.other} not in answered:
            out.append(clash_out(ctx, name, found, said))
    return out


@query("rule_why")
def rule_why(ctx: Ctx, inp: RuleRef) -> RuleWhyOut:
    """Why this plan violates a rule: on each day, the work there and its due.

    Read from the plan, with no planning, so at once: on each day it's broken, the work the plan put where it breaks
    it, and what that work is due by. Days with the same work say it once."""
    rule = next((r for r in ctx.settings["rules"] if r.name == inp.name), None)
    if rule is None:
        raise FieldError("name", f"no rule named {inp.name}")
    sentence_of = words(rule, readings(ctx), ctx)
    saved = current_plan(ctx.conn, ctx.user_id)
    if saved is None:
        return RuleWhyOut(rule=inp.name, sentence=sentence_of)
    by_day = json.loads(saved["report"]).get("rule_totals_by_day", {})
    bent = sorted(d for d, totals in by_day.items() if d != "other" and totals.get(inp.name, 0) > 0)
    work = work_by_day(ctx, saved["id"], inp.name)
    grouped: dict[tuple[int, ...], list[str]] = {}
    for day in bent:
        grouped.setdefault(tuple(i for i, _ in work.get(day, [])), []).append(day)
    titles = {i: said for found in work.values() for i, said in found}
    lines = []
    for items, on in grouped.items():
        if items:
            what = listed([titles[i] for i in items], 3)
            said = f"{days_and(on, ctx.today)}: {what} needed those hours"
        else:
            said = f"{days_and(on, ctx.today)}: the day's work as a whole needed the time"
        lines.append(RuleWhyLine(days=on, said=clock_times(said), items=list(items)))
    return RuleWhyOut(rule=inp.name, sentence=sentence_of, lines=lines)


def work_by_day(ctx: Ctx, plan_id: int, name: str) -> dict[str, list[tuple[int, str]]]:
    """Each day's work in the plan that costs this rule something, the costliest first: (item id, "CS essay (due
    Wed)")."""
    tz, day_start = ctx.tz, minutes_of(ctx.settings["time"].day_start)
    cost: dict[str, dict[int, int]] = {}
    said: dict[int, str] = {}
    found = rows(
        ctx.conn,
        "SELECT b.item_id, b.start_utc, b.cost, i.title, i.due_utc FROM blocks b JOIN items i ON i.id = b.item_id "
        "WHERE b.plan_id = ?",
        [plan_id],
    )
    for block in found:
        paid = json.loads(block["cost"]).get(name, 0)
        if paid <= 0:
            continue
        day = planning_date(parse_utc(block["start_utc"]), tz, day_start).isoformat()
        cost.setdefault(day, {})
        cost[day][block["item_id"]] = cost[day].get(block["item_id"], 0) + paid
        late = bool(block["due_utc"]) and parse_utc(block["start_utc"]) >= parse_utc(block["due_utc"])
        said[block["item_id"]] = f"{block['title']} ({due_said(ctx, block['due_utc'], late)})"
    return {d: [(i, said[i]) for i, _ in sorted(c.items(), key=lambda kv: -kv[1])] for d, c in cost.items()}


def due_said(ctx: Ctx, due_utc: str | None, late: bool = False) -> str:
    """ "due Wed" this week, "due Nov 24" further off, "late: due Mon" when it's planned after it, "no due date"."""
    if not due_utc:
        return "no due date"
    due = to_local(parse_utc(due_utc), ctx.tz)
    when = f"{due:%a}" if abs((due.date() - ctx.today).days) < 7 else month_day(due)
    return f"late: due {when}" if late else f"due {when}"


def listed(things: list[str], most: int) -> str:
    shown = things[:most] + ([f"{len(things) - most} more"] if len(things) > most else [])
    return shown[0] if len(shown) == 1 else ", ".join(shown[:-1]) + " and " + shown[-1]


def day_names(isos: list[str], today: date) -> list[str]:
    """ "Tue", or "Tue 24" when the days run past a week, so two Tuesdays aren't one."""
    days = [date.fromisoformat(d) for d in isos]
    long = bool(days) and (max(days) - min(today, *days)) >= timedelta(days=7)
    return [f"{d:%a} {d.day}" if long else f"{d:%a}" for d in days]


def days_and(isos: list[str], today: date) -> str:
    return listed(day_names(isos, today), 4) if isos else ""


def kept_said(days: int, bent: list[str], elsewhere: bool) -> str:
    """On how many of the plan's days a rule was kept (30 Nov, a tester: "if a rule is violated in this plan, how is it
    kept on 13/13 days? what does kept 13/13 even mean?"): none counted when it was violated, but on no one day."""
    if not days or (elsewhere and not bent):
        return ""
    return f"kept on all {days} days" if not bent else f"kept on {days - len(bent)} of {days} days"


def effect_said(
    enabled: bool, planned: bool, empty: bool, bent: list[str], elsewhere: bool, today: Callable[[], date]
) -> str:
    """What a rule did in this plan: Off only when you switched it off (30 Nov: a plan where no rule cost anything
    said every rule was Off), nothing before there's a plan, and "Covers nothing" for a rule none of this plan's work
    is in. Today only when there's a plan: before Friday knows your time zone there's no today."""
    if not enabled:
        return "Off"
    if not planned:
        return ""
    return "Covers nothing in this plan" if empty else violated_said(bent, elsewhere, today())


def violated_said(bent: list[str], elsewhere: bool, today: date) -> str:
    """ "Violated on Tue, Thu" (14 Nov: the user's word, not "bent" or "gives way"), or kept throughout."""
    if bent:
        names = day_names(bent, today)
        return "Violated on " + (
            ", ".join(names) if len(names) <= 4 else f"{', '.join(names[:4])} and {len(names) - 4} more"
        )
    return "Violated in this plan" if elsewhere else "Kept throughout this plan"


@command("rule_win", affects_plan=True)
def rule_win(ctx: Ctx, inp: RuleWinInput) -> Changed:
    """Which of two clashing rules wins from now on; a new answer for the same two replaces the old one."""
    names = set(learnable(ctx.settings))
    for field, name in (("winner", inp.winner), ("loser", inp.loser)):
        if name not in names:
            raise FieldError(
                field,
                f"{name} isn't a rule that can give way"
                if any(r.name == name for r in ctx.settings["rules"])
                else f"no rule named {name}",
            )
    if inp.winner == inp.loser:
        raise FieldError("loser", "a rule can't win over itself")
    pair = {inp.winner, inp.loser}
    kept = [w for w in kv_get(ctx.conn, "rule_wins", [], ctx.user_id) if {w["winner"], w["loser"]} != pair]
    kept.append({"winner": inp.winner, "loser": inp.loser})
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "rule_wins"}, {"value": json.dumps(kept)})
    mine = readings(ctx)
    said = {r.name: words(r, mine, ctx) for r in ctx.settings["rules"]}
    return Changed(message=f"“{said[inp.winner]}” wins over “{said[inp.loser]}”")


def unset_buffer(rule: Any) -> bool:
    """Breathing room of 0 minutes everywhere does nothing until you set some (Settings → Schedule)."""
    p = rule.params
    return (
        rule.type == "buffer"
        and p.get("minutes") in (None, "0m", 0)
        and not p.get("by_area")
        and not p.get("by_preset")
    )


def words(rule: Any, mine: dict[str, Any], ctx: Ctx | None = None) -> str:
    """A rule in words; with `ctx`, the meals' and routines' rules name their lengths as they are now."""
    return clock_times(written(rule, mine, ctx))  # rules saved before the 12-hour clock read the same as new ones


def written(rule: Any, mine: dict[str, Any], ctx: Ctx | None = None) -> str:
    if rule.name in mine or (rule.reason and rule.reason != rule.name):
        return rule.reason or rule.name
    said = SAID_BY_NAME.get(rule.name) or SAID.get(rule.type) or rule.name.replace("_", " ").capitalize()
    if rule.name in FLEXIBLE:
        return flexible_said(said, flexible_lengths(ctx, FLEXIBLE[rule.name]) if ctx else None)
    params = {k: hours(v) for k, v in rule.params.items()}
    if rule.type == "finish_early":  # "a day", "2 days"
        days = rule.params.get("days", 1)
        params["days"] = "a day" if days == 1 else f"{days:g} days"
    if all_of_it(rule):
        since = f"from {rule.params['start']}" if rule.name == "weekday_evenings" else "from getting up"
        return f"Keep {rule.name.replace('_', ' ')} free, {since} to bedtime"
    if rule.type == "reserve":
        span = f"{rule.params.get('start')}–{rule.params.get('end')}"
        return f"Keep {params.get('free', '')} free {rule.name.replace('_', ' ')} ({span})"
    if rule.type == "buffer" and (kept := in_quarters(rule.params.get("minutes"))):
        given = rule.params["minutes"]
        between = isinstance(given, str) and parse_duration(given) != kept  # saved when Rules went in fives, or by hand
        return f"{said}: {kept}m" + (f" (you set {given}; the plan goes by quarter hours)" if between else "")
    try:
        return said.format(**params)
    except KeyError:
        return said


def flexible_lengths(ctx: Ctx, field: str) -> tuple[list[tuple[str, int]], list[tuple[str, int]]]:
    """Each meal or routine and each task with a range still to do, with that length now (its next one's, for one that
    repeats): (title, minutes); meals first, by the time of day they start, then other routines, then tasks by due."""
    found = rows(
        ctx.conn,
        f"SELECT title, preset, series_id, {field} AS units, release_utc, due_utc FROM items WHERE user_id = ? "
        "AND status = 'todo' AND amount = 'elastic' AND min_units IS NOT NULL AND ideal_units IS NOT NULL "
        "AND (due_utc IS NULL OR due_utc >= ?) ORDER BY coalesce(release_utc, due_utc), id",
        [ctx.user_id, ctx.now_text],
    )
    routines: dict[str, tuple[tuple[int, int], str, int]] = {}
    tasks: dict[str, tuple[str, int]] = {}
    for row in found:
        key = row["title"].strip().lower()
        if row["series_id"] is not None or row["preset"] == "Routine":
            at = to_local(parse_utc(row["release_utc"]), ctx.tz) if row["release_utc"] else None
            when = (0 if MEAL.search(row["title"]) else 1, at.hour * 60 + at.minute if at else 24 * 60)
            routines.setdefault(key, (when, row["title"], row["units"]))
        else:
            tasks.setdefault(key, (row["title"], row["units"]))
    ordered = sorted(routines.values(), key=lambda r: r[0])
    return [(t, u * UNIT_MIN) for _, t, u in ordered], [(t, u * UNIT_MIN) for t, u in tasks.values()]


def flexible_said(said: str, lengths: tuple[list[tuple[str, int]], list[tuple[str, int]]] | None) -> str:
    """ "Give meals and routines their ideal length: Lunch 45 min and Dinner 1 h"; tasks with a range ("~1–2h") come
    after them, and the head names them too. More than three: "… and 2 more"."""
    routines, tasks = lengths or ([], [])
    what = "meals, routines and tasks with a range" if tasks else "meals and routines"
    head = said.format(what=what)
    each = [f"{title} {span_said(minutes)}" for title, minutes in routines + tasks]
    return f"{head}: {listed(each, 3)}" if each else head


def hours(value: Any) -> Any:
    return value.replace("h", " h") if isinstance(value, str) and re.fullmatch(r"\d+(\.\d+)?h", value) else value


def strength_of(rule: Any, mine: dict[str, Any]) -> str:
    if rule.name in mine:
        return mine[rule.name]["strength"]
    if rule.name in ALWAYS or rule.params.get("price") == "forbid" or rule.type == "exam_focus":
        return "Always"  # exam focus holds work back outright: it doesn't bend
    base = base_weight(rule.name)
    return "Strongly" if base is not None and rule.weight >= 3 * base > 0 else "Prefer"


def current_report(ctx: Ctx) -> dict[str, Any]:
    saved = current_plan(ctx.conn, ctx.user_id)
    return json.loads(saved["report"]) if saved else {}


def keep(ctx: Ctx, value: dict[str, Any]) -> None:
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "rule_readings"}, {"value": json.dumps(value)})


def follow_your_day(ctx: Ctx, day_start: str, night: tuple[str, str] | None) -> None:
    """A new day start, or new nights, move the rules whose hours ran to the old ones (audit, 12 Nov: they kept 4am
    whatever your day start): your "before" and "after" rules, read from your words. Hours you set yourself in another
    way stay, and so do rules friday.toml sets."""
    now = (ctx.settings["time"].day_start, usual_night(ctx.settings))
    if now == (day_start, night) or "rules" in (kv_get(ctx.conn, "config_keys", [], ctx.user_id) or []):
        return
    mine, moved = readings(ctx), False
    rules = [r.model_dump() for r in ctx.settings["rules"]]
    for rule in rules:
        reading = stored_reading(mine[rule["name"]]) if rule["name"] in mine else None
        if reading is None or reading.kind != "window" or rule["type"] != "time_preference":
            continue
        hours_now, kept = hours_kept_out(reading, *now), (rule["params"].get("start"), rule["params"].get("end"))
        # a rule made before 23 Dec knew no nights
        if kept != hours_now and kept in (hours_kept_out(reading, day_start, n) for n in (night, None)):
            rule["params"] |= {"start": hours_now[0], "end": hours_now[1]}
            moved = True
    if moved:
        write_setting(ctx, "rules", rules)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]


def unique(name: str, taken: set[str]) -> str:
    n, out = 2, name
    while out in taken:
        out, n = f"{name}-{n}", n + 1
    return out
