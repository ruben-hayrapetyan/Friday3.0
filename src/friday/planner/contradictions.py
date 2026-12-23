"""Rules that contradict each other, read from the rules themselves rather than from a plan (the Rules page): two
rules about the same work whose hours together leave it no time ("Deep work in the morning" and "No work before
noon"), every day or on some days ("Reading 9–11am on Saturdays" and "Keep Saturday mornings free"). Alongside, the
rules that overlap: one kind of rule twice for the same work, with different amounts ("At most 8 h a day" and "At most
6 h a day", where the stricter is the one that counts) or the same hours twice. `rule_clash` finds what a rule is up
against in this week's plan; this needs no plan, so it can warn before a rule is added.

Hours are compared as the planner reads them (`time_preference` and a `reserve` kept wholly free): each weekday's
quarter hours a rule keeps its work out of. A day one rule rules out on its own ("No work on Sundays") isn't a
contradiction with the other rules about that day; only what the two do together counts."""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from friday.core.rule_text import DAYS, days_spoken, hours_in, singular
from friday.core.time import MINUTES_PER_DAY, UNIT_MIN
from friday.engine.rules import as_list, in_hour_window, matching_weekdays, parse_clock, parse_units

QUARTER = 15
FULL = (1 << (MINUTES_PER_DAY // QUARTER)) - 1  # every quarter hour of a day
EXCLUDING = {"except_preset"}  # a scope that only leaves kinds out is still about work in general
AMOUNTS = {"daily_load": "threshold", "finish_early": "days", "sleep_min": "hours"}


@dataclass(frozen=True)
class Conflict:
    other: str  # the other rule's name
    why: str  # in plain words, to follow "Contradicts “…”:" or "Overlaps “…”:"
    days: tuple[str, ...] = ()  # the weekdays it bites on; () for all of them
    overlap: bool = False  # the same kind of rule for the same work: not a contradiction, the stricter counts


def contradictions(rules: list[dict[str, Any]], wins: list[dict[str, str]]) -> dict[str, list[Conflict]]:
    """Each switched-on rule's contradictions with the others, by rule name; a pair you said which wins is settled."""
    settled = {frozenset((w["winner"], w["loser"])) for w in wins}
    on = [r for r in rules if r.get("enabled", True)]
    out: dict[str, list[Conflict]] = {}
    for i, a in enumerate(on):
        for b in on[i + 1 :]:
            if frozenset((a["name"], b["name"])) in settled:
                continue
            found = conflict(a, b)
            if found and not found.overlap:
                out.setdefault(a["name"], []).append(found)
                out.setdefault(b["name"], []).append(Conflict(a["name"], found.why, found.days))
    return out


def against(new: dict[str, Any], rules: list[dict[str, Any]]) -> list[Conflict]:
    """What a rule about to be added contradicts or overlaps among the switched-on rules."""
    return [c for r in rules if r.get("enabled", True) and (c := conflict(new, r))]


def conflict(a: dict[str, Any], b: dict[str, Any]) -> Conflict | None:
    """How b stands against a: its contradiction, its overlap, or None. The Conflict names b."""
    meal = meals_clash(a, b)
    if meal is not None or kept_meals(a) is not None or learned_meals(a) is not None:
        return meal  # a rule about meals is compared by its meals, not its hours (23 Nov)
    subject = shared(a.get("scope"), b.get("scope"))
    if subject is None:
        return None
    same_scope = same_work(a.get("scope"), b.get("scope"))
    if same_scope and a["type"] == b["type"] and a["type"] in AMOUNTS:
        return amounts(a, b, subject)
    ma, mb = hours(a), hours(b)
    if ma is None or mb is None:
        return None
    if same_scope and ma == mb:
        return Conflict(b["name"], f"the same hours for {subject}", overlap=True)
    days = no_time(ma, mb)
    if days is None:
        return None
    if days == DAYS:  # work kept to one day has no other: that day is what the two are at odds on
        days = kept_to(a) or kept_to(b) or DAYS
    on = "" if days == DAYS else f" on {days_spoken(days)}"
    return Conflict(b["name"], f"together they leave no time for {subject}{on}", days if days != DAYS else ())


MEALS = ("breakfast", "lunch", "dinner")


def kept_meals(rule: dict[str, Any]) -> set[str] | None:
    """The meals a rule says are never skipped for work (an elastic_shortfall over meal routines), or None."""
    pattern = " ".join((rule.get("scope") or {}).get("title_regex") or [])
    if rule.get("type") != "elastic_shortfall" or not pattern:
        return None
    found = {m for m in MEALS if m in pattern}
    return found or None


def learned_meals(rule: dict[str, Any]) -> set[str] | None:
    """The meals a rule lets Friday decide from your habits, or None."""
    if rule.get("type") != "meal_learned":
        return None
    return set((rule.get("params") or {}).get("meals") or MEALS)


def meals_clash(a: dict[str, Any], b: dict[str, Any]) -> Conflict | None:
    """Rules about the same meals (23 Nov: "Meals are never skipped for work" was added over "Let Friday decide
    breakfast from your habits" and "Lunch and dinner are never skipped", and nothing said so): kept against learned
    is a contradiction, kept against kept an overlap."""
    ka, kb, la, lb = kept_meals(a), kept_meals(b), learned_meals(a), learned_meals(b)
    if ka and kb and ka & kb:
        return Conflict(b["name"], f"both keep {said(ka & kb)}", overlap=True)
    both = (ka & lb if ka and lb else set()) | (la & kb if la and kb else set())
    if both:
        return Conflict(b["name"], f"one keeps {said(both)} whatever your habits, the other lets your habits decide")
    return None


def said(meals: set[str]) -> str:
    names = [m for m in MEALS if m in meals]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def amounts(a: dict[str, Any], b: dict[str, Any], subject: str) -> Conflict | None:
    key = AMOUNTS[a["type"]]
    x, y = a["params"].get(key), b["params"].get(key)
    if x is None or y is None:
        return None
    if a["type"] == "daily_load":
        lo, hi = sorted((parse_units(x), parse_units(y)))
        if lo == hi:
            return Conflict(b["name"], f"the same daily limit for {subject}", overlap=True)
        said = f"{short(lo)} and {short(hi)}"
        return Conflict(b["name"], f"both limit {subject} a day ({said}); the lower one is what counts", overlap=True)
    if a["type"] == "sleep_min":
        lo, hi = sorted((float(x), float(y)))
        if lo == hi:
            return Conflict(b["name"], "the same night's sleep", overlap=True)
        return Conflict(b["name"], f"both keep sleep ({lo:g} and {hi:g} h a night); the longer one is what counts",
                        overlap=True)  # fmt: skip
    lo, hi = sorted((float(x), float(y)))
    if lo == hi:
        return Conflict(b["name"], f"the same head start for {subject}", overlap=True)
    # not "0 and 2 days" for 12 hours (audit, 8 Nov), nor "1 days" (23 Dec, the audit)
    each = [(hours_in(d), "hour") if d < 1 else (d, "day") for d in (lo, hi)]
    said = f"{lo:g} and {hi:g} days" if lo >= 1 else " and ".join(f"{n:g} {u}{'s' * (n != 1)}" for n, u in each)
    why = f"both say how early to finish {subject} ({said} before it’s due); the earlier one is what counts"
    return Conflict(b["name"], why, overlap=True)


def short(units: int) -> str:
    return f"{units * UNIT_MIN / 60:g} h"


def no_time(a: list[int], b: list[int]) -> tuple[str, ...] | None:
    """The weekdays two rules together leave no time on (neither alone does), or every day when together they leave
    none all week; None when there's time left."""
    both = [x | y for x, y in zip(a, b, strict=True)]
    if all(d == FULL for d in both) and not all(d == FULL for d in a) and not all(d == FULL for d in b):
        return DAYS
    days = tuple(DAYS[w] for w in range(7) if both[w] == FULL and a[w] != FULL and b[w] != FULL)
    return days or None


def kept_to(rule: dict[str, Any]) -> tuple[str, ...]:
    """The days a rule keeps its work to ("reading 9–11am on Saturdays"), or () for one that says nothing of others."""
    p = rule.get("params") or {}
    return tuple(d for d in DAYS if d in (p.get("days") or ())) if p.get("other_days") else ()


def hours(rule: dict[str, Any]) -> list[int] | None:
    """Each weekday's quarter hours (Monday first) the rule keeps its work out of; None for a rule not about hours."""
    p = rule.get("params") or {}
    if rule["type"] == "reserve":
        if not wholly_free(p):
            return None
    elif rule["type"] != "time_preference":
        return None
    weekdays = matching_weekdays(p.get("days"), p.get("days_except"))
    start = parse_clock(p["start"]) if p.get("start") is not None else None
    end = parse_clock(p["end"]) if p.get("end") is not None else None
    day = sum(1 << q for q in range(MINUTES_PER_DAY // QUARTER) if in_hour_window(q * QUARTER, start, end))
    other = FULL if p.get("other_days") else 0  # kept to these days: the others are out whole
    return [day if w in weekdays else other for w in range(7)]


def wholly_free(p: dict[str, Any]) -> bool:
    """A reserve that keeps all of its window free (`keep saturday mornings free`), not some of it (`lighter`)."""
    start, end = p.get("start"), p.get("end")
    window = (parse_clock(end) - parse_clock(start)) % MINUTES_PER_DAY if start is not None and end is not None else 0
    return parse_units(p.get("free", "8h")) * UNIT_MIN >= (window or MINUTES_PER_DAY)


def general(scope: dict[str, Any] | None) -> bool:
    return not scope or set(scope) <= EXCLUDING


def shared(a: dict[str, Any] | None, b: dict[str, Any] | None) -> str | None:
    """The work two rules are both about, in words; None when they're about different work."""
    if general(a) and general(b):
        return "work"
    if general(a) or general(b):
        wide, narrow = (a, b) if general(a) else (b, a)
        left_out = as_list((wide or {}).get("except_preset")) or []
        named = (narrow or {}).get("any_of") or [narrow or {}]
        if all(any(p in left_out for p in as_list(one.get("preset")) or []) for one in named):
            return None
        return words(narrow or {})
    return words(a or {}) if same_work(a, b) else None


def same_work(a: dict[str, Any] | None, b: dict[str, Any] | None) -> bool:
    if general(a) and general(b):
        return True
    return not general(a) and not general(b) and normal(a or {}) == normal(b or {})


def normal(scope: dict[str, Any]) -> dict[str, list[str]]:
    """A scope whatever order or case its names are in, and whichever of two was said first."""
    out = {k: sorted(str(v).lower() for v in as_list(scope[k]) or []) for k in scope if k not in {*EXCLUDING, "any_of"}}
    if scope.get("any_of"):
        out["any_of"] = sorted(json.dumps(normal(one), sort_keys=True) for one in scope["any_of"])
    return out


def words(scope: dict[str, Any]) -> str:
    """deep work; reading; gym; assignment or math."""
    if scope.get("any_of"):
        return " or ".join(words(one) for one in scope["any_of"])
    if as_list(scope.get("energy")) == ["deep"]:
        return "deep work"
    for key in ("title", "subject", "area", "preset", "tags", "energy"):
        found = as_list(scope.get(key))
        if found:
            forms = [str(v).lower() for v in found]
            also = {singular(w) for w in forms if singular(w) != w}  # kept beside its plural only to be found by it
            return " or ".join(w for w in forms if w not in also)
    return "that work"


def twins(a: Any, b: Any) -> bool:
    """Two rules that say the same thing: the same kind, for the same work, with the same settings, whatever their
    names or strengths (30 Nov, a tester: the built-in exam prep spread and "Spread exam prep over several days" were
    said to clash: "why were there two of the same rule"). One value and a list of it are the same."""

    def named(scope: Mapping[str, Any]) -> str:
        said = {k: sorted(v) if isinstance(v, list | tuple) else [v] for k, v in scope.items() if k != "any_of"}
        either = {"any_of": sorted(named(one) for one in scope["any_of"])} if scope.get("any_of") else {}
        return json.dumps(said | either, sort_keys=True)

    def plain(rule: Any) -> tuple:
        r = rule if isinstance(rule, Mapping) else rule.model_dump()
        return (
            r["type"],
            r.get("stage"),
            named(r.get("scope") or {}),
            json.dumps(r.get("params") or {}, sort_keys=True),
        )

    return plain(a) == plain(b)
