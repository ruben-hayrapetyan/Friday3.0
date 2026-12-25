"""Work your plans showed late that you finished on time anyway, and what Friday learns from it (2 Nov: "tell me what
friday learns from the fact that it consistently proposes schedules that have things late but i don't do anything
late"). The reading is learn/beat_plan.py's; this gathers what it reads and asks in the Inbox (beside
commands/conflicts.py's questions) before changing anything: later nights. Your margin past bedtime grows on the
evenings you worked into, so Friday plans late work there before showing it late (the margin stays the time it plans
in last). An answer stands until what it's about changes (a longer reach), and after a yes only what you finish from
then on is asked about.

It also asked to plan a kind you finish faster at a share of its length, until 22 Dec: the length you see is the length
that's planned, and what you timed is in Friday's own lengths (commands/estimates.py)."""

import json
from datetime import date, timedelta
from typing import Any

from friday.api.types import Empty
from friday.api.views import BeatFinish, BeatPlanOut
from friday.commands.conflicts import Clash, Option, unanswered
from friday.commands.decisions import spoken
from friday.commands.registry import Ctx, query
from friday.commands.settings import write_setting
from friday.core.db import one, rows
from friday.core.rule_text import days_spoken
from friday.core.time import UNIT_MIN, WEEKDAYS, format_utc, parse_utc, to_local
from friday.learn.beat_plan import Event, Finish, Night, Summary, read, summarize
from friday.planner.build import night_times
from friday.planner.cushion import LEARNED_SOURCES
from friday.planner.planned_late import planned_late
from friday.planner.store import kv_get

WINDOW_DAYS = 56  # finishes this recent are read
SAID_YES = "beat_nights_yes"  # when you last said yes to later nights
LONG_EVENT_MIN = 12 * 60  # a whole-day event isn't time you worked through
SAID = {
    "faster": "in less time than planned",
    "nights": "by working later at night",
    "mornings": "by starting before you're up",
    "events": "by working through events",
    "daytime": "in time planned for other things",
    "untold": "without a record of when",
}


def gathered(ctx: Ctx) -> tuple[list[tuple[Finish, dict[str, Any]]], int]:
    """Recent finishes your plans showed late and finished by their due, each with its row; and how many were
    finished after their due."""
    late = planned_late(ctx.conn, ctx.user_id)
    if not late:
        return [], 0
    found = rows(
        ctx.conn,
        f"SELECT * FROM items WHERE user_id = ? AND status = 'done' AND due_utc IS NOT NULL AND completed_utc >= ? "
        f"AND id IN ({', '.join('?' * len(late))}) ORDER BY completed_utc",
        [ctx.user_id, format_utc(ctx.now_utc - WINDOW_DAYS * 1440), *late],
    )
    on_time = [r for r in found if r["completed_utc"] <= r["due_utc"]]
    return [(finish_of(ctx, r), r | {"late_hours": late[r["id"]]}) for r in on_time], len(found) - len(on_time)


def finish_of(ctx: Ctx, r: dict[str, Any]) -> Finish:
    timed = one(
        ctx.conn,
        f"SELECT actual_minutes FROM completions WHERE user_id = ? AND item_id = ? "
        f"AND actual_source IN ({', '.join('?' * len(LEARNED_SOURCES))}) ORDER BY completed_utc DESC, id DESC LIMIT 1",
        [ctx.user_id, r["id"], *LEARNED_SOURCES],
    )
    worked = rows(
        ctx.conn,
        "SELECT start_utc, end_utc FROM progress WHERE user_id = ? AND item_id = ? AND start_utc IS NOT NULL "
        "AND end_utc IS NOT NULL",
        [ctx.user_id, r["id"]],
    )
    fixed = r["amount"] == "fixed" and r["duration_units"]
    return Finish(
        item_id=r["id"],
        title=r["title"],
        kind=r["preset"],
        planned_min=r["duration_units"] * UNIT_MIN if fixed else None,
        actual_min=timed["actual_minutes"] if timed else None,
        worked=tuple((parse_utc(w["start_utc"]), parse_utc(w["end_utc"])) for w in worked),
    )


def nights_around(ctx: Ctx, finish: Finish) -> list[Night]:
    """The nights your settings kept free around each recorded sitting (bedtime's margin to waking)."""
    if ctx.settings["sleep"] is None or not finish.worked:
        return []
    # each sitting's nights on the clock it was worked by (19 Dec: read in the zone now, after New York -> Los Angeles
    # 12:30am to 3am was 9:30pm to midnight there, before bedtime, and taught nothing)
    days: set[tuple[date, str]] = set()
    for lo, hi in finish.worked:
        zone = ctx.zone_at(lo)
        first, last = to_local(lo, zone).date() - timedelta(days=1), to_local(hi, zone).date()
        days |= {(first + timedelta(days=n), zone) for n in range((last - first).days + 1)}
    overrides = {
        date.fromisoformat(r["date"]): {k: r[k] for k in ("bedtime", "wake", "margin_min")}
        for r in rows(ctx.conn, "SELECT * FROM day_overrides WHERE user_id = ?", [ctx.user_id])
    }
    out = []
    for day, zone in sorted(days):
        bedtime, wake, margin = night_times(ctx.settings, overrides, day, zone, ctx.day_start)
        out.append(Night(WEEKDAYS[day.weekday()], bedtime + margin, wake))
    return out


def events_around(ctx: Ctx, finish: Finish) -> list[Event]:
    """Events counted as busy that overlap any recorded sitting."""
    if not finish.worked:
        return []
    lo, hi = min(w[0] for w in finish.worked), max(w[1] for w in finish.worked)
    found = rows(
        ctx.conn,
        "SELECT id, title, start_utc, end_utc FROM items WHERE user_id = ? AND when_kind = 'fixed' AND blocks_time = 1 "
        "AND status IN ('todo', 'done') AND id != ? AND start_utc < ? AND end_utc > ?",
        [ctx.user_id, finish.item_id, format_utc(hi), format_utc(lo)],
    )
    # a hidden calendar's events aren't named, nor worked through (planner/hidden.py)
    spans = [(r["title"], parse_utc(r["start_utc"]), parse_utc(r["end_utc"])) for r in found
             if not ctx.hidden.calendar(r["id"])]  # fmt: skip
    return [Event(t, s, e) for t, s, e in spans if e - s < LONG_EVENT_MIN]


def summary(ctx: Ctx) -> tuple[Summary, list[dict[str, Any]], int]:
    found, finished_late = gathered(ctx)
    hows = [read(f, nights_around(ctx, f), events_around(ctx, f)) for f, _ in found]
    sleep = ctx.settings["sleep"] or {}
    margins = {d: s.margin_min for d, s in sleep.items()}
    # 23 Dec, the audit: read against the later nights, half the same finishes still reached past them, so a yes was
    # followed at once by "Plan up to 1h 30m later", with nothing new done
    yes = kv_get(ctx.conn, SAID_YES, "", ctx.user_id)
    unanswered = [h for h, (_, r) in zip(hows, found, strict=True) if r["completed_utc"] > yes]
    return summarize(hows, margins, unanswered), [r for _, r in found], finished_late


@query("beat_plan")
def beat_plan(ctx: Ctx, inp: Empty) -> BeatPlanOut:
    """Work your plans showed late that you finished on time: how, and what Friday would change."""
    found, found_rows, finished_late = summary(ctx)
    finishes = [
        BeatFinish(
            item_id=h.finish.item_id,
            title=h.finish.title,
            due=ctx.local(r["due_utc"]) or "",
            finished=ctx.local(r["completed_utc"]) or "",
            late_hours=r["late_hours"],
            ways=list(h.ways),
            speed=round(h.speed, 2) if h.speed is not None else None,
            events=list(h.events),
        )
        for h, r in zip(found.hows, found_rows, strict=True)
    ]
    return BeatPlanOut(
        on_time=len(finishes),
        late=finished_late,
        finishes=finishes,
        counts=dict(found.counts),
        said=said(found, finished_late),
        asking=[c.title for c in unanswered(ctx, offers_from(ctx, found))],  # what the Inbox asks (23 Dec, the audit)
    )


def said(found: Summary, finished_late: int) -> list[str]:
    """What Friday learned, in words."""
    n = len(found.hows)
    if not n:
        return []
    shown = n + finished_late
    out = [f"You finished {n} of the {shown} things your plans showed late on time"]
    for way, count in sorted(found.counts.items(), key=lambda kv: -kv[1]):
        out.append(f"{count} {SAID[way]}")
    return out


def offers(ctx: Ctx) -> list[Clash]:
    """The Inbox's question from what you finished on time: later nights."""
    found, _, _ = summary(ctx)
    return offers_from(ctx, found)


def offers_from(ctx: Ctx, found: Summary) -> list[Clash]:
    return [nights_offer(found)] if found.nights is not None else []


def nights_offer(found: Summary) -> Clash:
    nights = found.nights
    assert nights is not None
    evenings = tuple(nights.margins)
    extra = spoken(nights.extra_min / 60)
    return Clash(
        key="beat:nights",
        title="You finish work Friday showed late by working later at night",
        detail=f"{nights.cases} things your plans showed late you finished on time, working up to about {extra} past "
        f"where Friday stops planning at night ({days_spoken(evenings)}). Friday can plan into that time before "
        "showing work late; it stays the time it plans in last.",
        update="rule",
        about=json.dumps(dict(nights.margins), sort_keys=True),
        options=(
            # what saying yes adds, which nights near their four hours have less left of (24 Dec, the audit: with three
            # and a half already, "up to 1h 30m later" added 30 minutes)
            Option(
                "later",
                f"Plan up to {spoken(nights.grows_min / 60)} later on those nights",
                "Only when work would be late otherwise.",
                True,
            ),  # fmt: skip
            Option("keep", "Keep my nights as they are", "Friday keeps showing that work late."),
        ),
        apply=lambda ctx_, option, margins=dict(nights.margins): answer_nights(ctx_, option, margins),
    )


def answer_nights(ctx: Ctx, option: str, margins: dict[str, int]) -> str:
    if option == "keep":
        return "Kept your nights"
    sleep = {d: s.model_dump() for d, s in ctx.settings["sleep"].items()}
    for day, margin in margins.items():
        sleep[day]["margin_min"] = margin
    write_setting(ctx, "sleep", sleep)
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": SAID_YES}, {"value": json.dumps(ctx.now_text)})
    return f"Later nights on {days_spoken(tuple(margins))} when work would be late"
