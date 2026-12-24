"""Where what Friday learned disagrees with what you said, asked in the Inbox with which side Friday would change
(29 Oct: "make sure that there is guards against any of friday's learned behaviors and the rules contradicting (and
whether the rules need to be updated or the behaviors)").

Four kinds, each a decision with its answers, asked again only when what it's about changes:

- A rule you wrote, or one your answers set, that learning would weigh at under half or over double what you set
  (learn/guard.py holds it within that meanwhile). Friday would keep the rule: you said it; drags are a noisy hint.
- Your sleep times leaving less than your sleep rule's hours asleep once you've wound down. Friday would move your
  bedtime: the times were learned, the rule you wrote.
- "Wind down before bed" starting far from when you wind down: its time came from an older bedtime. Friday would
  move the rule.
- A meal your rule says is never skipped that you skip on most days. Friday would keep the rule (it's what you asked
  for) and lets you turn it off.

And what work your plans showed late but you finished on time says about your time (commands/beat_plan.py): later
nights, kinds planned shorter. There the setting is what Friday would change.

What the planner does on its own needs no question: your morning routine is never planned in, a night counts back
from an early event you go to (planner/build.py), and learning stays within half and double of what you said."""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any, Literal

from friday.api.commands import Changed, ConflictInput
from friday.commands.registry import Ctx, command
from friday.commands.settings import write_setting
from friday.core.dates import day_words
from friday.core.db import one
from friday.core.items import FieldError
from friday.core.rule_text import MEAL_NAMES, days_spoken, meals_in, meals_said
from friday.core.time import WEEKDAYS, clock_time, parse_utc, to_local
from friday.learn import guard
from friday.planner.store import kv_get

ANSWERED = "conflicts_answered"  # kv: decision key → what it was about when answered
WIND_OFF_BY = 45  # minutes "Wind down before bed" may start away from when you wind down
SKIPPED_MOSTLY = 0.5  # a meal skipped this often is one you skip


@dataclass(frozen=True)
class Option:
    id: str
    label: str
    detail: str
    recommended: bool = False


@dataclass(frozen=True)
class Clash:
    key: str
    title: str
    detail: str
    update: Literal["rule", "learned"]  # which side Friday would change
    about: str  # what it's about: asked again when this changes
    options: tuple[Option, ...]
    apply: Callable[[Ctx, str], str] = field(compare=False, repr=False)
    # What it's about, as one thing (23 Nov: breakfast skipped weekdays and breakfast skipped weekends were asked
    # twice): questions with the same subject are asked once, as `whole` says it, with their evidence together.
    subject: str = ""
    whole: str = ""
    evidence: tuple[tuple[str, str], ...] = ()  # (label, text): where it comes from, as an email shows what it answers
    keys: tuple[str, ...] = ()  # the questions it settles, when it's several asked as one


def clashes(ctx: Ctx) -> list[Clash]:
    """Every disagreement between what Friday learned and what you said, not yet answered as it stands."""
    from friday.commands.beat_plan import offers  # noqa: PLC0415 (it builds on this module's Clash)
    from friday.commands.undated import offers as undated  # noqa: PLC0415 (the same)

    found = [*weights(ctx), *sleep_short(ctx), *wind_down(ctx), *meals(ctx), *offers(ctx), *undated(ctx)]
    return one_each(unanswered(ctx, found))


def unanswered(ctx: Ctx, found: list[Clash]) -> list[Clash]:
    """Those you haven't answered as they stand; asked again once what they're about changes."""
    answered = kv_get(ctx.conn, ANSWERED, {}, ctx.user_id) or {}
    return [c for c in found if answered.get(c.key) != c.about]


def one_each(found: list[Clash]) -> list[Clash]:
    """Each subject asked once: questions about the same thing are one, said as the whole thing, with every part's
    evidence (each line once), and answering it answers them all."""
    out: list[Clash] = []
    by: dict[str, int] = {}
    for c in found:
        if not c.subject or c.subject not in by:
            if c.subject:
                by[c.subject] = len(out)
            out.append(c)
            continue
        first = out[by[c.subject]]
        parts = first.keys or (first.key,)
        out[by[c.subject]] = replace(
            first,
            title=first.whole or first.title,
            evidence=tuple(dict.fromkeys([*first.evidence, *c.evidence])),
            keys=(*parts, c.key),
            about="+".join([first.about, c.about]),
            apply=both(first.apply, c.apply),
        )
    return out


def both(a: Callable[[Ctx, str], str], b: Callable[[Ctx, str], str]) -> Callable[[Ctx, str], str]:
    def apply(ctx: Ctx, option: str) -> str:
        said = a(ctx, option)
        b(ctx, option)
        return said

    return apply


@command("conflict_resolve", affects_plan=True)
def conflict_resolve(ctx: Ctx, inp: ConflictInput) -> Changed:
    """Answer a question of Friday's in the Inbox (what it learned against a rule, how long a to-do is): the change the
    answer names, and it isn't asked again until what it's about changes."""
    from friday.commands.decisions import report_of  # noqa: PLC0415 (decisions asks these)
    from friday.commands.length_question import length_question  # noqa: PLC0415 (it builds on this module's Clash)

    asked = [*length_question(ctx, report_of(ctx)), *clashes(ctx)]
    found = next((c for c in asked if c.key == inp.key), None)
    if found is None:
        raise FieldError("key", "that's settled already")
    if inp.option not in {o.id for o in found.options}:
        raise FieldError("option", f"no answer {inp.option!r} to that")
    message = found.apply(ctx, inp.option)
    answered = kv_get(ctx.conn, ANSWERED, {}, ctx.user_id) or {}
    abouts = found.about.split("+") if found.keys else [found.about]
    put(ctx, ANSWERED, answered | dict(zip(found.keys or (found.key,), abouts, strict=True)))
    return Changed(message=message)


# Learned weights against what you said.


def weights(ctx: Ctx) -> list[Clash]:
    row = one(
        ctx.conn,
        "SELECT theta FROM learned_profile WHERE user_id = ? AND status = 'active' ORDER BY version DESC LIMIT 1",
        [ctx.user_id],
    )
    if row is None or not row["theta"]:
        return []
    held, freed = (
        kv_get(ctx.conn, guard.HELD, [], ctx.user_id) or [],
        kv_get(ctx.conn, guard.FREED, [], ctx.user_id) or [],
    )
    from friday.commands.rules import readings, strength_of, words  # noqa: PLC0415 (rules imports the planner)

    mine = readings(ctx)
    out = []
    for rule, theta in guard.outside(json.loads(row["theta"]), ctx.settings["rules"], held, freed):
        said = words(rule, mine)
        less = theta < guard.BAND[0]
        yours = str(rule.name).startswith("you:")
        how = f"{fraction(theta)} what {'you set' if yours else 'your answers set'}"
        options = [
            Option("keep", "Keep it as written", "Friday plans with it as you set it, and stops learning it.", True),
            Option(
                "free", "Weigh it as Friday learned", f"It counts {'less' if less else 'more'}, as your moves suggest."
            ),
        ]
        if yours and less and strength_of(rule, mine) == "Strongly":
            options.append(Option("prefer", "Make it a preference", "From Strongly to Prefer: it gives way sooner."))
        out.append(
            Clash(
                key=f"weight:{rule.name}",
                title=f"Your moves go {'against' if less else 'far beyond'} “{said}”",
                detail=f"From how you've moved things, Friday learned to weigh it at {how}. "
                f"Until you decide, it counts at {'half' if less else 'double'}.",
                update="learned",
                about=f"{rule.name}:{'low' if less else 'high'}",
                options=tuple(options),
                apply=lambda ctx_, option, name=rule.name: answer_weight(ctx_, name, option),
            )
        )
    return out


def answer_weight(ctx: Ctx, name: str, option: str) -> str:
    if option == "keep":
        put(ctx, guard.HELD, sorted({*(kv_get(ctx.conn, guard.HELD, [], ctx.user_id) or []), name}))
        return "Kept as written"
    if option == "free":
        put(ctx, guard.FREED, sorted({*(kv_get(ctx.conn, guard.FREED, [], ctx.user_id) or []), name}))
        return "Weighed as Friday learned"
    from friday.commands.rules import restrength  # noqa: PLC0415

    rules = [r.model_dump() for r in ctx.settings["rules"]]
    restrength(ctx, next(r for r in rules if r["name"] == name), "Prefer")
    write_setting(ctx, "rules", rules)
    return "Made a preference"


def fraction(theta: float) -> str:
    """0.033 → "about a thirtieth of"; 0.4 → "about half"; 3.2 → "about 3.2 times"."""
    if theta >= 1:
        return f"about {theta:.1f} times"
    n = round(1 / theta)
    return "about half" if n <= 2 else "about a third of" if n == 3 else f"about 1/{n} of"


# Your sleep times against your sleep rule.


def nights_learned(ctx: Ctx) -> tuple[dict[str, int], dict[str, int]]:
    """Learned wind-down (by evening) and routine (by morning), in minutes; empty without sleep tracking."""
    if not ctx.settings["sleep_tracking"].on or ctx.settings["sleep"] is None:
        return {}, {}
    from friday.commands.sleeping import LEARN_DAYS, recorded  # noqa: PLC0415
    from friday.learn.sleep import learn  # noqa: PLC0415

    learned = learn(recorded(ctx, LEARN_DAYS).values(), ctx.settings["sleep_tracking"].min_nights)
    return dict(learned.wind_down_min), dict(learned.routine_min)


def minutes(hhmm: str) -> int:
    return int(hhmm[:2]) * 60 + int(hhmm[3:5])


def clock(m: int) -> str:
    m %= 24 * 60
    return f"{m // 60:02d}:{m % 60:02d}"


def short_nights(sleep: dict[str, Any], rules: list[Any], wind: dict[str, int]) -> dict[tuple, list[str]]:
    """The evenings whose bedtime and the next morning's wake leave less than a sleep rule's hours asleep after
    winding down, grouped by (bedtime, wake, wind-down, hours, rule): what `sleep` would do against `rules`. `sleep`
    maps each weekday to its bedtime and wake ("HH:MM"), as settings or as a suggestion has them."""
    wants = [r for r in rules if r.type == "sleep_min" and r.enabled]
    groups: dict[tuple, list[str]] = {}
    for i, day in enumerate(WEEKDAYS):
        nights = [r for r in wants if not r.params.get("days") or day in r.params["days"]]
        if not nights:
            continue
        rule = max(nights, key=lambda r: float(r.params.get("hours", 7.0)))
        hours = float(rule.params.get("hours", 7.0))
        bed, wake = time_of(sleep[day], "bedtime"), time_of(sleep[WEEKDAYS[(i + 1) % 7]], "wake")
        down = wind.get(day, 0)
        if (minutes(wake) - minutes(bed)) % (24 * 60) - down < hours * 60:
            groups.setdefault((bed, wake, down, hours, rule.name), []).append(day)
    return groups


def time_of(night: Any, field_: str) -> str:
    return str(night[field_] if isinstance(night, dict) else getattr(night, field_))


def sleep_short(ctx: Ctx) -> list[Clash]:
    sleep = ctx.settings["sleep"]
    if sleep is None:
        return []
    wind, _ = nights_learned(ctx)
    groups = short_nights(sleep, ctx.settings["rules"], wind)
    out = []
    for (bed, wake, down, hours, name), days in groups.items():
        bedtime = clock(minutes(wake) - round(hours * 60) - down)
        asleep = (minutes(wake) - minutes(bed)) % (24 * 60) - down
        lower = max(4.0, asleep // 15 * 15 / 60)
        said = f"{hours:g} h"
        out.append(
            Clash(
                key=f"sleep:{','.join(days)}",
                title=f"Your sleep times leave {asleep // 60} h {asleep % 60:02d} m asleep; your rule asks for {said}",
                detail=f"{days_spoken(tuple(days))}: bed at {clock_time(bed)}, up at {clock_time(wake)}"
                + (f", about {down} min winding down first" if down else "")
                + ". The times are what Friday learned; the rule is what you wrote.",
                update="learned",
                about=f"{bed}-{wake}-{down}-{hours}",
                options=(
                    Option(
                        "bedtime",
                        f"Go to bed at {clock_time(bedtime)}",
                        f"Your {said} asleep, after winding down.",
                        True,
                    ),
                    Option("rule", f"Lower the rule to {lower:g} h", "Keep these times; plan with less sleep."),
                ),
                apply=lambda ctx_, option, days=days, bedtime=bedtime, name=name, lower=lower: answer_sleep(
                    ctx_, option, days, bedtime, name, lower
                ),
            )
        )
    return out


def answer_sleep(ctx: Ctx, option: str, days: list[str], bedtime: str, name: str, lower: float) -> str:
    if option == "bedtime":
        sleep = {d: s.model_dump() for d, s in ctx.settings["sleep"].items()}
        for day in days:
            sleep[day]["bedtime"] = bedtime
        write_setting(ctx, "sleep", sleep)
        return f"Bed at {clock_time(bedtime)} on {days_spoken(tuple(days))}"
    rules = [r.model_dump() for r in ctx.settings["rules"]]
    rule = next(r for r in rules if r["name"] == name)
    from friday.commands.rules import remade  # noqa: PLC0415

    if not remade(ctx, rule, amount=lower):  # built in: its hours and its words
        rule["params"] = {**rule["params"], "hours": lower}
        rule["reason"] = f"At least {lower:g} h of sleep a night"
    write_setting(ctx, "rules", rules)
    return str(rule["reason"])  # with the nights it's for, as the Rules page says it


# "Wind down before bed" against when you wind down.


def wind_down(ctx: Ctx) -> list[Clash]:
    rule = next((r for r in ctx.settings["rules"] if r.type == "late_night" and r.enabled), None)
    sleep = ctx.settings["sleep"]
    if rule is None or sleep is None:
        return []
    wind, _ = nights_learned(ctx)
    school = ("sun", "mon", "tue", "wed", "thu")
    beds = [sleep[d].bedtime for d in school]
    bed = max(set(beds), key=beds.count)  # most school nights'
    down = next((wind[d] for d in school if sleep[d].bedtime == bed and d in wind), None)
    if down is None:
        return []
    start = str(rule.params.get("gradient_start") or "22:00")
    since_noon = lambda hhmm: (minutes(hhmm) - 12 * 60) % (24 * 60)  # noqa: E731 (11:30pm and 12:30am are an hour apart)
    expected = clock(minutes(bed) - down)
    if abs(since_noon(start) - since_noon(expected)) < WIND_OFF_BY:
        return []
    return [
        Clash(
            key="wind_down",
            title=f"“Wind down before bed” starts at {clock_time(start)}, "
            f"but you wind down from about {clock_time(expected)}",
            detail=f"Your bedtime is {clock_time(bed)} and you wind down for about {down} min, as Friday learned. "
            "The rule's time came from an earlier bedtime.",
            update="rule",
            about=f"{start}-{expected}",
            options=(
                Option("rule", f"Start winding down at {clock_time(expected)}", "Late work costs from then on.", True),
                Option("keep", f"Keep {clock_time(start)}", f"Late work costs from {clock_time(start)}, as now."),
            ),
            apply=lambda ctx_, option, expected=expected: answer_wind(ctx_, option, expected),
        )
    ]


def answer_wind(ctx: Ctx, option: str, expected: str) -> str:
    if option == "keep":
        return "Kept as it is"
    rules = [r.model_dump() for r in ctx.settings["rules"]]
    rule = next(r for r in rules if r["type"] == "late_night")
    rule["params"] = {**rule["params"], "gradient_start": expected}
    write_setting(ctx, "rules", rules)
    return f"Winding down from {clock_time(expected)}"


# Meals your rule keeps that you skip.


def meals(ctx: Ctx) -> list[Clash]:
    if not ctx.settings["meal_tracking"].on:
        return []
    kept = [
        r
        for r in ctx.settings["rules"]
        if r.type == "elastic_shortfall"
        and r.enabled
        and str(r.name).startswith("you:")
        and (r.scope or {}).get("title_regex")
    ]
    if not kept:
        return []
    from friday.commands.eating import learned  # noqa: PLC0415

    out = []
    found = learned(ctx)
    skipped = [m for m in found if m.skip_share is not None and m.skip_share >= SKIPPED_MOSTLY]
    for meal in skipped:
        rule = next((r for r in kept if any(re.search(p, meal.kind) for p in r.scope["title_regex"])), None)
        if rule is None:
            continue
        groups = [m.group for m in skipped if m.kind == meal.kind]
        out.append(
            Clash(
                key=f"meal:{meal.kind}:{meal.group}",
                title=f"You skip {meal.kind} on most {meal.group}, but your rule says it's never skipped",
                detail="The rule keeps planning it; turning it off lets work take its time.",
                subject=f"meal:{meal.kind}:{rule.name}",
                whole=f"You skip {meal.kind} on most days, but your rule says it's never skipped",
                evidence=(("Your rule", rule_said(ctx, rule)), ("What Friday saw", skips_said(ctx, meal.kind, groups))),
                update="learned",
                about=f"{meal.kind}:{meal.group}",
                options=meal_answers(meal.kind, rule),
                apply=lambda ctx_, option, name=rule.name, kind=meal.kind: answer_meal(ctx_, option, name, kind),
            )
        )
    return out


def rule_said(ctx: Ctx, rule: Any) -> str:
    """A rule in its own words, and when you added it, from what Friday did when you did (the command log)."""
    words = f"“{rule.reason}”" if rule.reason else "A rule of yours"
    # and the words you typed, when Friday read them as something else (23 Nov: "Things that can happen during other
    # events can't happen during meals" was saved as "Meals are never skipped for work", and asked about as such)
    typed = ((kv_get(ctx.conn, "rule_readings", {}, ctx.user_id) or {}).get(rule.name) or {}).get("text") or ""
    if typed.strip() and typed.strip().rstrip(".").lower() != str(rule.reason or "").strip().rstrip(".").lower():
        words += f", from your words “{typed.strip()}”"
    added = one(
        ctx.conn,
        "SELECT at_utc, actor FROM command_log WHERE user_id = ? AND command = 'rule_add' AND undone_by IS NULL "
        "AND json_extract(result, '$.message') = ? ORDER BY id DESC LIMIT 1",
        [ctx.user_id, f"Added: {rule.reason}"],
    )
    if added is None:
        return words
    by = "you" if added["actor"] in ("you", "cli") else "Claude" if added["actor"].startswith("agent:") else "Friday"
    return f"{words}, which {by} added on {day_words(to_local(parse_utc(added['at_utc']), ctx.tz))}"


def skips_said(ctx: Ctx, kind: str, groups: list[str]) -> str:
    """How often a meal was skipped, in the groups of days it's mostly skipped on, and over which days."""
    from friday.commands.eating import LEARN_DAYS, recorded  # noqa: PLC0415
    from friday.learn.meals import group_of  # noqa: PLC0415

    days: dict[str, dict[Any, bool]] = {g: {} for g in groups}
    for m in recorded(ctx, LEARN_DAYS):
        g = group_of(m.date)
        if m.kind == kind and g in days:
            days[g][m.date] = days[g].get(m.date, True) and m.skipped  # a meal eaten counts over a skip
    named = {"weekdays": "weekdays", "weekends": "weekend days"}
    parts = [f"{sum(d.values())} of {len(d)} {named[g]}" for g, d in days.items() if d]
    seen = sorted(day for d in days.values() for day in d)
    if not seen:
        return f"{kind.capitalize()} mostly skipped"
    return f"{kind.capitalize()} skipped on {' and '.join(parts)}, {day_words(seen[0])} to {day_words(seen[-1])}"


def kept_meals(rule: Any) -> tuple[str, ...]:
    """The meals a rule keeps, as its words name them ("Meals" is all three)."""
    return meals_in(str(rule.reason or "").lower()) or MEAL_NAMES


def without(rule: Any, kind: str) -> tuple[tuple[str, ...], str]:
    """What a rule keeps once a meal leaves it, and its words then."""
    left = tuple(m for m in kept_meals(rule) if m != kind)
    return left, f"{meals_said(left)} {'is' if len(left) == 1 else 'are'} never skipped for work" if left else ""


def meal_answers(kind: str, rule: Any) -> tuple[Option, ...]:
    """Keep the meal planned; leave just this meal out when the rule keeps others (23 Nov, your answer: "Offer both":
    turning the rule off stopped keeping lunch and dinner too, which you never skip); or the whole rule off, said."""
    left, words = without(rule, kind)
    keep = Option("keep", f"Keep planning {kind}", "The rule stands; Friday keeps its time.", True)
    if not left:
        return keep, Option("off", "Turn the rule off", "Work may take meal times when it needs them.")
    others = " and ".join([", ".join(left[:-1]), left[-1]] if len(left) > 1 else left)
    return (
        keep,
        Option("leave", f"Leave {kind} out of the rule", f"The rule becomes “{words}”."),
        Option("off", "Turn the whole rule off", f"Work may take any meal's time when it needs it, {others} too."),
    )


ALIASES = {"lunch": ("lunch", "brunch"), "dinner": ("dinner", "supper"), "breakfast": ("breakfast",)}


def answer_meal(ctx: Ctx, option: str, name: str, kind: str = "") -> str:
    if option == "keep":
        return "Kept the rule"
    rules = [r.model_dump() for r in ctx.settings["rules"]]
    found = next(r for r in rules if r["name"] == name)
    spec = next(r for r in ctx.settings["rules"] if r.name == name)
    left, words = without(spec, kind)
    if option == "leave" and left:
        from friday.commands.rules import remade  # noqa: PLC0415

        if not remade(ctx, found, events=left):
            names = [w for m in left for w in ALIASES[m]]
            found["scope"] = {**(found.get("scope") or {}), "title_regex": [rf"(?i)\b({'|'.join(names)})s?\b"]}
            found["reason"] = words
        write_setting(ctx, "rules", rules)
        return f"Left {kind} out: {words}"
    found["enabled"] = False
    write_setting(ctx, "rules", rules)
    return "Turned the rule off"


def put(ctx: Ctx, key: str, value: Any) -> None:
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": key}, {"value": json.dumps(value)})
