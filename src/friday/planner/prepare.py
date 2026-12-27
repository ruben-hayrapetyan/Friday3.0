"""Snapshot → BuildInput (DESIGN §15.2): progress per §8, the timer's hold, each day's dials, overrides, pins."""

import dataclasses
from datetime import date, timedelta
from typing import Any

from friday.core import vacations as breaks
from friday.core.items import Item
from friday.core.pace import DayScales, dials_on, scales
from friday.core.settings import minutes_of
from friday.core.time import UNIT_MIN, WEEKDAYS, format_utc, parse_utc, planning_date, planning_day_start_utc, to_local
from friday.planner.build import BuildInput, Dependency, Pin, Spacing, cap_hours_on, night_times
from friday.planner.progress import NOTHING, done_of, fridays, left_of, recorded_minutes, remaining_minutes, slid_since
from friday.planner.snapshot import BlockRow, Snapshot
from friday.planner.spacing import LastDone, brought_closer, let_go_of, over_of, spaced, still_late
from friday.planner.timed import is_sitting, recorded_spans, timed_over, uncovered, with_running


def block_key(item_id: int, start_utc: int) -> str:
    return f"T{item_id}@{format_utc(start_utc)}"


def today(snapshot: Snapshot) -> date:
    """The plan's first day: the planning date of the quarter hour it begins at, the grid's day 0. At 3:50am, with
    days starting at 4am, that is the coming day: read from now, its pace and cap were the day before's, and the cap
    less the work done the day before."""
    time = snapshot.settings["time"]
    return planning_date(-(-snapshot.now_utc // UNIT_MIN) * UNIT_MIN, time.timezone, minutes_of(time.day_start))


def day_of(snapshot: Snapshot, moment: int) -> date:
    time = snapshot.settings["time"]
    return planning_date(moment, time.timezone, minutes_of(time.day_start))


def away_this_morning(snapshot: Snapshot) -> tuple[int, int] | None:
    """While this morning's taps say you were asleep or getting ready (tracked sleep, once you've said you're up):
    from going to bed (else the day's start) until "Ready to work" (else up and your usual routine after it). What a
    plan had there didn't happen: it's neither assumed done nor kept on the day's calendar (21 Nov: up at 12:04, the
    11:45 lunch of a plan made before stayed, and a lunch before you were ready to work showed beside the new one)."""
    sleep = snapshot.sleep
    if sleep is None or sleep.woke_utc is None:
        return None
    time = snapshot.settings["time"]
    if sleep.slept_utc is not None:
        lo = sleep.slept_utc
    else:
        lo = planning_day_start_utc(day_of(snapshot, sleep.woke_utc), time.timezone, minutes_of(time.day_start))
    weekday = WEEKDAYS[to_local(sleep.woke_utc, time.timezone).weekday()]
    hi = sleep.ready_utc if sleep.ready_utc is not None else sleep.woke_utc + (sleep.routine_min.get(weekday) or 0)
    return (lo, hi) if lo < hi else None


def away_tonight(snapshot: Snapshot) -> tuple[int, int] | None:
    """Since tonight's first tap, "Done with work" or else "Going to bed" (tracked sleep): you stopped there, so what a
    plan had after it didn't happen, up to where the new plan begins (14 Dec: a block running at the bed tap was kept
    on the calendar, and counted done, to the next quarter hour)."""
    sleep = snapshot.sleep
    if sleep is None or sleep.done_utc is None:
        return None
    since, upto = sleep.done_utc, -(-snapshot.now_utc // UNIT_MIN) * UNIT_MIN
    return (since, upto) if since < upto else None


def away(snapshot: Snapshot) -> list[tuple[int, int]]:
    """The times you were away, as tracked sleep says: this morning's (`away_this_morning`) and tonight's."""
    return [a for a in (away_this_morning(snapshot), away_tonight(snapshot)) if a is not None]


def awake_parts(start: int, end: int, away: tuple[int, int] | None) -> list[tuple[int, int]]:
    """[start, end) less the time you were away (`away_this_morning`): itself, a piece either side, or nothing."""
    if away is None or end <= away[0] or start >= away[1]:
        return [(start, end)]
    return [(lo, hi) for lo, hi in ((start, away[0]), (away[1], end)) if lo < hi]


def awake_all(start: int, end: int, aways: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """[start, end) less every time you were away (`away`)."""
    parts = [(start, end)]
    for gone in aways:
        parts = [piece for lo, hi in parts for piece in awake_parts(lo, hi, gone)]
    return parts


def assumed_blocks(snapshot: Snapshot) -> list[BlockRow]:
    """Past blocks that count as done until the review says otherwise (§8 rule 1): today's, and an earlier day's
    the plan still holds until that day is reviewed or closed (`close_day` writes them as progress, which settles
    them here). The nightly job runs before the day starts, so it closes a day only the night after next."""
    if snapshot.settings["planner"].assume_unreviewed != "done":
        return []
    upto = -(-snapshot.now_utc // UNIT_MIN) * UNIT_MIN  # where the new plan begins, holding the timed item from there
    sittings = with_running(
        (
            (item_id, parse_utc(r["start_utc"]), parse_utc(r["end_utc"]))
            for item_id, found in snapshot.progress.items()
            for r in found
            if is_sitting(r)
        ),
        (*snapshot.alongside, *([snapshot.timer] if snapshot.timer else [])),
        upto,
    )
    background = by_themselves(snapshot)
    gone = away(snapshot)
    out = []
    for block in snapshot.plan_blocks:
        day = day_of(snapshot, block.start_utc)
        if (
            block.start_utc >= snapshot.now_utc
            or block.tentative
            or day > today(snapshot)
            or day in snapshot.reviewed_dates
            or breaks.on(day, snapshot.vacations) is not None  # a break day's list, not times: never assumed done
        ):
            continue
        # A running block counts up to where the new plan begins, the next quarter hour, so no minutes fall between.
        block = dataclasses.replace(block, end_utc=min(block.end_utc, upto))
        recorded = snapshot.progress.get(block.item_id, ())
        settled = any(r["block_key"] == block_key(block.item_id, block.start_utc) for r in recorded)
        # A sitting of it replaces the block (§8 rule 1); one mostly under other things you timed wasn't done.
        timed = timed_over(block.item_id, block.start_utc, block.end_utc, sittings, background) is not None
        if not settled and not timed and not slid_since(recorded, block.start_utc):
            out.extend(
                dataclasses.replace(block, start_utc=lo, end_utc=hi)
                for lo, hi in awake_all(block.start_utc, block.end_utc, gone)
            )
    return out


def not_recorded(snapshot: Snapshot) -> list[tuple[int, int, bool, bool]]:
    """What counts as done of an item beside its progress rows: its minutes, whether it was today's (an earlier day's
    assumed block counts in all, not toward today's work), and whether it's being timed or only taken as done."""
    this_day = today(snapshot)
    extra = [
        (b.item_id, b.end_utc - b.start_utc, day_of(snapshot, b.start_utc) == this_day, False)
        for b in assumed_blocks(snapshot)
    ]
    for item_id, since in (*snapshot.alongside, *([snapshot.timer] if snapshot.timer else [])):
        # alongside too: its time is being done; what of it is recorded already counts once, as when it stops. One on
        # since the evening before is that day's (24 Dec, the audit: left on overnight, at 8am it had used up the day's
        # limit)
        ran = uncovered(since, snapshot.now_utc, recorded_spans(snapshot.progress.get(item_id, ())))
        extra.append((item_id, sum(hi - lo for lo, hi in ran), day_of(snapshot, since) == this_day, True))
    return extra


def as_it_stands(snapshot: Snapshot) -> Snapshot:
    """The snapshot with each length of Friday's under way as long as it looks now, from the time so far and how much
    is done (`progress.stand`): the plan gives it what its details say is left, and past its guess it's still planned
    (24 Dec, change 7: it left the plan with the work still open). The rest of the planner takes what's done off it."""
    done = {item_id: done_of(found) for item_id, found in snapshot.progress.items()}
    for item_id, minutes, _, timed in not_recorded(snapshot):
        so_far = done.get(item_id, NOTHING)
        done[item_id] = so_far.worked(minutes) if timed else so_far.taken_as_done(minutes)

    def now(item: Item) -> Item:
        so_far = done.get(item.id or 0)
        if so_far is None or so_far.minutes == so_far.timed == 0 or not fridays(item):
            return item
        left = left_of(item, so_far) or 0
        return dataclasses.replace(item, duration_units=left // UNIT_MIN + so_far.minutes // UNIT_MIN)

    return dataclasses.replace(snapshot, items=tuple(now(i) for i in snapshot.items))


def progress_minutes(snapshot: Snapshot) -> tuple[dict[int, int], dict[int, int]]:
    """Minutes done per item, in all and today: recorded rows, assumed blocks and the running timers."""
    total = {item_id: recorded_minutes(list(found)) for item_id, found in snapshot.progress.items()}
    this_day = today(snapshot)
    on_today: dict[int, int] = {}
    for item_id, found in snapshot.progress.items():
        today_rows = [r for r in found if r["start_utc"] and day_of(snapshot, parse_utc(r["start_utc"])) == this_day]
        on_today[item_id] = sum(r["minutes"] for r in today_rows)
    for item_id, minutes, todays, _ in not_recorded(snapshot):
        total[item_id] = total.get(item_id, 0) + minutes
        if todays:
            on_today[item_id] = on_today.get(item_id, 0) + minutes
    for item_id in youre_on(snapshot):
        keep_a_hold(snapshot, item_id, total, on_today)
    return total, on_today


def youre_on(snapshot: Snapshot) -> list[int]:
    """What you're timing yourself, the last started last: all that's timed but what runs by itself, which asks nothing
    more of you once begun (24 Dec, the audit: the laundry's timer, started beside your essay, took its hold, so other
    work was planned over the essay and it left the plan as finished while you were on it)."""
    background = by_themselves(snapshot)
    timed = [*snapshot.alongside, *([snapshot.timer] if snapshot.timer else [])]
    return [item_id for item_id, _ in timed if item_id not in background]


def keep_a_hold(snapshot: Snapshot, item_id: int, total: dict[int, int], on_today: dict[int, int]) -> None:
    """While its timer runs, a hold's worth of an item stays remaining however long it has run (an unreviewed block
    it overlaps counts too): timing past its length extends it in the plan and reflows what came after (scenario
    21), instead of it dropping out as if finished while you're still on it."""
    item = next((i for i in snapshot.items if i.id == item_id), None)
    full = remaining_minutes(item, 0) if item is not None else None
    if full is None:
        return
    over = total.get(item_id, 0) - max(0, full - snapshot.settings["planner"].timer_hold_min)
    if over > 0:
        total[item_id] -= over
        on_today[item_id] = max(0, on_today.get(item_id, 0) - over)


def timer_hold(snapshot: Snapshot) -> tuple[int, int, int] | None:
    """The timed item (the last started of those `youre_on`), held from the plan's first slot for `timer_hold_min` (§8
    rule 2); with no timer, the meal you're eating, its routine held for what's left of its length, so no work is
    planned while you eat."""
    at = snapshot.now_utc + (-snapshot.now_utc) % UNIT_MIN
    if on := youre_on(snapshot):
        return (on[-1], at, at + snapshot.settings["planner"].timer_hold_min)
    meal = next((i for i in snapshot.items if snapshot.eating and i.id == snapshot.eating[0]), None)
    if meal is None or snapshot.eating is None:
        return None
    left = snapshot.eating[1] + (meal.ideal_units or meal.min_units or 1) * UNIT_MIN - at
    return (snapshot.eating[0], at, at + max(UNIT_MIN, left + (-left) % UNIT_MIN))


def away_hold(snapshot: Snapshot) -> tuple[str, int, int] | None:
    """A nap or a snack (`Snapshot.away`), kept clear of work from the plan's first slot until it should end: a quarter
    hour at least while it runs."""
    if snapshot.away is None:
        return None
    title, _, until = snapshot.away
    at = snapshot.now_utc + (-snapshot.now_utc) % UNIT_MIN
    return (title, at, max(at + UNIT_MIN, until + (-until) % UNIT_MIN))


def scales_on(snapshot: Snapshot, day: date) -> DayScales:
    settings = snapshot.settings
    periods, pace = list(snapshot.pace_periods), settings["pace"]
    return scales(dials_on(day, periods, settings["paces"], pace.default, pace.weekly))


def day_scales(snapshot: Snapshot) -> list[DayScales]:
    first, days = today(snapshot), snapshot.settings["time"].allocator_weeks * 7 + 1
    return [scales_on(snapshot, first + timedelta(days=d)) for d in range(days)]


def scales_gone(snapshot: Snapshot) -> list[DayScales]:
    """The paces of the days before today, back to where the earliest open goal's time began: what a week asks for goes
    by all its days (`measures.pace_of`)."""
    first = today(snapshot)
    began = [
        day_of(snapshot, parse_utc(i.release_utc))
        for i in snapshot.items
        if i.amount == "target" and i.status == "todo" and i.release_utc
    ]
    back = (first - min([*began, first])).days
    return [scales_on(snapshot, first - timedelta(days=d)) for d in range(back, 0, -1)]


def worked(snapshot: Snapshot) -> list[tuple[int, int, int]]:
    """What you've worked on and when, as the plan counts it: the times on record, the blocks taken as done, the timers
    running; of what runs by itself, the quarter hour it asked of you."""
    found = [
        (item_id, parse_utc(r["start_utc"]), parse_utc(r["end_utc"]))
        for item_id, records in snapshot.progress.items()
        for r in records
        if r["start_utc"] and r["end_utc"] and r["minutes"] > 0
    ]
    found += [(b.item_id, b.start_utc, b.end_utc) for b in assumed_blocks(snapshot)]
    timed = [*snapshot.alongside, *([snapshot.timer] if snapshot.timer else [])]
    found += [(item_id, since, snapshot.now_utc) for item_id, since in timed]
    background = by_themselves(snapshot)
    return [(i, lo, min(hi, lo + UNIT_MIN) if i in background else hi) for i, lo, hi in found]


def by_themselves(snapshot: Snapshot) -> set[int]:
    """What runs by itself (laundry), those marked done today too."""
    return {i.id for i in (*snapshot.items, *snapshot.finished) if i.background and i.id is not None}


DEBT_NIGHTS = 3


def debt_hours(snapshot: Snapshot) -> dict[date, float]:
    """Sleep debt (DESIGN §12.3): for each night from tonight, the hours of work recorded (or being timed) inside the
    margins after bedtime of the three nights before it. Only work already done counts, so it is known when the plan
    is built; nights more than three ahead owe nothing."""
    settings, time = snapshot.settings, snapshot.settings["time"]
    if settings["sleep"] is None:
        return {}
    first, start = today(snapshot), minutes_of(time.day_start)
    sessions = [
        (parse_utc(r["start_utc"]), parse_utc(r["end_utc"]))
        for found in snapshot.progress.values()
        for r in found
        if r["start_utc"] and r["end_utc"]
    ]
    if snapshot.timer is not None:
        sessions.append((snapshot.timer[1], snapshot.now_utc))
    owed: dict[date, float] = {}
    for back in range(0, DEBT_NIGHTS + 1):  # tonight too: work past bedtime so far makes tomorrow's late hours dearer
        night = first - timedelta(days=back)
        bedtime, wake, margin = night_times(settings, snapshot.day_overrides, night, time.timezone, start)
        hours = sum(max(0, min(end, bedtime + margin) - max(begin, bedtime)) for begin, end in sessions) / 60
        if snapshot.sleep and night in snapshot.sleep.slept_min:  # a tracked night: what it fell short by, if more
            napped = snapshot.sleep.napped_min.get(night + timedelta(days=1), 0)  # less the next day's naps
            hours = max(hours, (wake - bedtime - snapshot.sleep.slept_min[night] - napped) / 60)
        for later in range(1, DEBT_NIGHTS + 1):  # it is owed on each of the three nights after it, from tonight on
            if (owed_on := night + timedelta(days=later)) >= first:
                owed[owed_on] = owed.get(owed_on, 0.0) + hours
    return {day: hours for day, hours in owed.items() if hours > 0}


def break_days(snapshot: Snapshot) -> tuple[date, date]:
    """The planner's own days, today to the allocator's last: what a break reaches into."""
    time = snapshot.settings["time"]
    today = planning_date(snapshot.now_utc, time.timezone, minutes_of(time.day_start))
    return today, today + timedelta(days=time.allocator_weeks * 7 + 1)


def break_caps(snapshot: Snapshot) -> dict[date, dict[str, Any]]:
    """Your day overrides, with each break day's most work (core/vacations.py: none Off, about N things Light)."""
    if not snapshot.vacations:
        return dict(snapshot.day_overrides)
    first, last = break_days(snapshot)

    def usual(day: date) -> float:
        return cap_hours_on(snapshot.settings, snapshot.day_overrides, day)

    return breaks.with_caps(snapshot.day_overrides, snapshot.vacations, usual, first, last)


def break_tags(snapshot: Snapshot) -> dict[tuple[str, ...], list[str]]:
    """Tags a break pauses, and its days: their tasks wait (the `break_days` rule)."""
    return breaks.paused_tags(snapshot.vacations, *break_days(snapshot)) if snapshot.vacations else {}


def running(snapshot: Snapshot, done: dict[int, int]) -> dict[int, tuple[int, int]]:
    """What runs by itself and has begun, not yet marked done: when it began, and how long it runs, in minutes. It's in
    no plan any more, but what waits for it still does until it's over (`build.hold_while_running`)."""
    timed = [*snapshot.alongside, *([snapshot.timer] if snapshot.timer else [])]
    timed += [
        (item_id, parse_utc(r["start_utc"]))
        for item_id, found in snapshot.progress.items()
        for r in found
        if r["start_utc"] and r["minutes"] > 0  # not a block you said you didn't do (24 Dec, the audit)
    ]
    assumed = [(b.item_id, b.start_utc) for b in assumed_blocks(snapshot)]
    out = {}
    for i in snapshot.items:
        if i.id is None or not i.background or not i.duration_units or done.get(i.id, 0) < UNIT_MIN:
            continue  # begun as the plan sees it: a quarter hour of it done, all it asks of you
        # when you really started it, before when a plan had it
        began = [t for of, t in timed if of == i.id] or [t for of, t in assumed if of == i.id]
        if began:
            out[i.id] = (min(began), i.duration_units * UNIT_MIN)
    return out


def off_repeats(snapshot: Snapshot) -> frozenset[int]:
    """Times of repeating tasks that an Off break plans as usual, on its days with no hours for work."""
    if not snapshot.vacations:
        return frozenset()
    time = snapshot.settings["time"]
    start = minutes_of(time.day_start)
    return frozenset(
        i.id
        for i in snapshot.items
        if i.id is not None and breaks.on_an_off_day(i, snapshot.vacations, time.timezone, start)
    )


def build_input(snapshot: Snapshot, end_utc: int | None = None, work_out_spacing: bool = False) -> BuildInput:
    """What the planner plans from. Spaced repeats are kept apart as the current plan kept them (`Snapshot.spacing`):
    a replan works that out afresh (`work_out_spacing`), as does anything when the plan didn't save it."""
    done, on_today = progress_minutes(snapshot)
    pins = [Pin(p.item_id, p.start_utc, p.end_utc, p.kind, p.id, p.want_min) for p in snapshot.pins]  # type: ignore[arg-type]
    current: dict[int, list[tuple[int, int]]] = {}
    for block in snapshot.plan_blocks:
        current.setdefault(block.item_id, []).append((block.start_utc, block.end_utc))
    stability = 1.0 if snapshot.next_stability is None else snapshot.next_stability
    if snapshot.cold_once:
        # A plan made afresh on purpose (another way, its pick, "Which should win?") lets go of where your blocks are:
        # held there (minimize_changes, in wellbeing, above every preference), no reweighing could move them, and every
        # other way came out as your plan or paid for each hour it moved (C89). Pins and what you're timing still hold.
        stability = 0.0
    last = {k: LastDone(*v) for k, v in snapshot.series_last.items()}
    items, waits, originals = spaced(list(snapshot.items), snapshot.series_gaps, last)
    inp = BuildInput(
        items=items,
        now_utc=snapshot.now_utc,
        settings=snapshot.settings,
        dependencies=[*(Dependency(a, b, fraction, lag) for a, b, fraction, lag in snapshot.dependencies), *waits],
        pins=pins,
        areas=snapshot.areas,
        progress_units={k: v // UNIT_MIN for k, v in done.items()},
        progress_today_units={k: v // UNIT_MIN for k, v in on_today.items()},
        carried_units={k: v // UNIT_MIN for k, v in snapshot.carried.items()},
        priorities=snapshot.priorities,
        project_pacing=snapshot.project_pacing,
        project_order=snapshot.project_order,
        any_time=snapshot.any_time,
        step_waits=snapshot.step_waits,
        current=current,
        day_scales=day_scales(snapshot),
        scales_gone=scales_gone(snapshot),
        worked=worked(snapshot),
        minimize_changes_scale=stability,
        hold=timer_hold(snapshot),
        away=away_hold(snapshot),
        day_overrides=break_caps(snapshot),
        paused_tags=break_tags(snapshot),
        off_repeats=off_repeats(snapshot),
        finished=snapshot.finished,
        running=running(snapshot, done),
        last_quotas=snapshot.last_quotas,
        end_utc=end_utc,
        multipliers=snapshot.multipliers,
        debt_hours=debt_hours(snapshot),
        routine_min=snapshot.sleep.routine_min if snapshot.sleep else {},
        woke_utc=snapshot.sleep.woke_utc if snapshot.sleep else None,
        ready_today=bool(snapshot.sleep and snapshot.sleep.ready),
        wind_down_min=snapshot.sleep.wind_down_min if snapshot.sleep else {},
        done_utc=snapshot.sleep.done_utc if snapshot.sleep else None,
        done_night=snapshot.sleep.done_night if snapshot.sleep else None,
        going=snapshot.going,
        skipped=snapshot.skipped,
        hidden=snapshot.hidden,
    )
    if not originals:
        return inp
    others = [d for d in inp.dependencies if d not in waits]
    kept = snapshot.spacing
    if kept is None or work_out_spacing:
        kept = kept_apart(inp, waits, originals, others)
    kept = kept.among(originals)
    items, waits = brought_closer(list(inp.items), waits, originals, kept.closer)
    items, waits = let_go_of(items, waits, originals, kept.let_go)
    return dataclasses.replace(inp, items=items, dependencies=[*others, *waits], spacing=kept)


def kept_apart(
    inp: BuildInput, waits: list[Dependency], originals: dict[int, Item], others: list[Dependency]
) -> Spacing:
    """How far to bring spaced times closer, worked out with quick trial plans. Keeping times apart is a strong
    preference, not a wall (C50): a spaced time that would be late with its wait is brought closer to the one before,
    by as much as it would be late (8 Nov: dropping the wait outright put the next laundry 2.5 days after the last,
    where 6.6 fit)."""
    from friday.planner.service import quick_late  # the planner's own quick check; it builds from this input

    closer: dict[int, int] = {}
    for _ in range(3):  # brought closer by as much as they'd be late, checked again
        _, late = quick_late(inp, with_fallback=False)
        over = over_of(late, originals)
        loose, kept = brought_closer(list(inp.items), waits, originals, over)
        if kept == waits and loose == list(inp.items):
            return Spacing(closer)
        closer = {i: closer.get(i, 0) + over.get(i, 0) for i in closer.keys() | over.keys()}
        waits = kept
        inp = dataclasses.replace(inp, items=loose, dependencies=[*others, *waits])
    # Still late after three rounds: something long covers its due (a trip), so a few hours closer isn't enough.
    # Those times wait for nothing and get their own windows back (8 Nov: laundry went 10 h late past a trip).
    _, late = quick_late(inp, with_fallback=False)
    return Spacing(closer, still_late(late, originals))
