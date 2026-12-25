"""Price and forbid rules (DESIGN §12.2): a cost per hour of an item in a slot, or a ban."""

import math
import re
from datetime import date, timedelta
from typing import Any, Literal

import numpy as np

from friday.core.textnorm import identity_text, norm
from friday.core.time import MINUTES_PER_DAY, UNIT_MIN, local_midnight, planning_date, to_local
from friday.engine.pwl import Hinge, Measure
from friday.engine.rules import (
    FORBID,
    Clock,
    EventScope,
    Rule,
    in_hour_window,
    matching_weekdays,
    rule_type,
)


def lateness_price(rule: Rule, item: Any, s: int, extra_hours: float) -> float:
    grid = rule.problem.grid
    if item.due_utc is None:
        return 0.0
    if s == grid.S:
        due = item.own_due if item.own_due is not None else item.due_utc
        extra = extra_hours if due <= grid.horizon_end else 0.0  # due after it: unplaced isn't late yet
        return item.importance * item.late_share * (hours_late(item, grid.horizon_end) + extra)
    return item.importance * item.late_share * hours_late(item, int(grid.end[s]))


WANTED = 0.1  # what an hour past the lock that wants work sooner costs, of an hour past its own due


def hours_late(item: Any, t: int) -> float:
    """How late work ending at minute `t` is, in hours. Wanted by a lock before its own due (`EngineItem.own_due`), an
    hour in between counts a tenth: it's done by the lock when there's room, and no other work is made late for it when
    there isn't."""
    own = item.own_due if item.own_due is not None else item.due_utc  # with no due of its own, the lock is its only one
    t -= item.late_past
    return max(0, t - own) / 60 + WANTED * max(0, min(t, own) - item.due_utc) / 60


@rule_type("late_work")
class LateWork(Rule):
    default_stage = "deadlines"
    applies_to = {"fixed"}

    class Params(Rule.Params):
        overflow_extra_hours: float = 48

    def applies_also(self, item):
        return item.firmness == "hard"

    def price(self, item, s):
        return lateness_price(self, item, s, self.p.overflow_extra_hours)


@rule_type("late_tasks")
class LateTasks(Rule):
    """personal's lateness (its decisions 38–39), on top of late_work: a fixed cost for each hard task
    that is late at all, since people count late tasks and late_work alone prefers many tasks a little late to one;
    and a price that grows with the square of the hours late, so one task very late costs more than several a little.
    `hours`: what a late task costs, in hours late of one unit of its work; `square_hours`: h² / square_hours per unit
    (0 switches it off). Work left unplaced counts as late, so leaving it off the plan never dodges the count. Work
    late whatever the plan counts a tenth or less beside work that needn't be (engine/late_anyway.py)."""

    default_stage = "deadlines"
    applies_to = {"fixed"}

    class Params(Rule.Params):
        hours: float = 48
        square_hours: float = 96

    def applies_also(self, item):
        return item.firmness == "hard" and item.own_due is not None

    def price(self, item, s):
        if not self.p.square_hours or item.own_due is None:
            return 0.0
        grid = self.problem.grid
        if s == grid.S and item.own_due > grid.horizon_end:
            return 0.0  # due after the horizon: unplaced isn't late yet
        end = grid.horizon_end + 48 * 60 if s == grid.S else int(grid.end[s])  # unplaced: the horizon and two days
        hours = max(0.0, (end - item.late_past - item.own_due) / 60)
        return item.importance * item.late_share * hours * hours / self.p.square_hours

    def measures(self, ctx):
        grid = ctx.grid
        for item in self.scoped_items():
            if item.own_due > grid.horizon_end:
                continue
            late = [(item.key, s) for s in item.allowed if int(grid.end[s]) > item.own_due]
            counts = item.importance * item.late_share * self.p.hours
            expr = ctx.any_of(f"lt:{self.name}:{item.key}", late)
            if not expr.is_const():
                yield Measure(f"{item.key}", expr, "count", (Hinge("above", 0, counts),))
            yield Measure(f"{item.key}:over", ctx.over(item.key), "units", (Hinge("above", 0, 4 * counts),))


@rule_type("soft_late")
class SoftLate(Rule):
    applies_to = {"fixed"}

    class Params(Rule.Params):
        overflow_extra_hours: float = 48

    def applies_also(self, item):
        return item.firmness == "soft"

    def price(self, item, s):
        return lateness_price(self, item, s, self.p.overflow_extra_hours)


@rule_type("late_night")
class LateNight(Rule):
    """Work late in the evening and past your bedtime costs, more the later it is; the first hour after waking and the
    wind-down before bed cost too. Late starts at 10pm, or three hours before your bedtime if that's later. Each
    hour is priced against the night it falls in: one before you wake is the night
    before's, whatever day Friday files it under (4 Dec, a tester's notes: with a bedtime of 4:30am and the day turning
    at 4am, 4:30-5:30am was priced as the new day's free morning, and readings went there with the evening free).

    `part` splits it in three: "evening" (the price up to bedtime, the morning and the wind-down) stays yours in the
    wellbeing stage, weighed by the day's pace and what Friday learns of you; "past_bed" (work after bedtime) is built
    beside it, in the same stage, and no pace or learning makes it cheaper (the user's choice "Sleep first": work past
    your bedtime only when it can't fit at normal hours before its due); "after_midnight" (work after midnight before a
    later bedtime, when that bedtime is no later than the day's turn: `late_from`, and on past it) is built beside them
    too, firm and in the same stage as past bedtime, weighed as your sleep is (9 Dec, the user's choices "Earlier wins"
    and "Strong": with a 3am bedtime, 1am cost a couple of points, learned down to 4%, and a reading went there from a
    free 9:30pm rather than switch courses). "all" is the three, as one rule."""

    default_stage = "wellbeing"

    class Params(Rule.Params):
        gradient_start: Clock = 22 * 60  # late from here, or `before_bed_h` before your bedtime if that's later
        before_bed_h: float = 3.0
        a: float = 2
        b: float = 20
        debt_factor: float = 0.5
        # The first hour after waking costs what 23:00 does: free time isn't a reason to start homework at 07:00.
        morning: float = 2
        morning_min: int = 60
        evening: float = 2  # an hour in your learned wind-down before bed (tracked sleep), as the morning's
        part: Literal["all", "evening", "past_bed", "after_midnight"] = "all"
        # An hour after midnight on a night whose bedtime is after midnight (and no later than the day's turn), firm:
        # a quarter hour of it costs more than a switch of course (9 Dec, "Earlier wins"); past bedtime adds `b`
        after_midnight: float = 200
        night_before: bool = True  # an hour before you wake is the night before's (off: the research's pricing)
        midnight: bool = True  # a late night's after-midnight price (late_from; off: the research's pricing)

    def prepare(self, problem):
        super().prepare(problem)
        tz = problem.grid.spec.timezone
        # Local clock hours since the planning date's midnight, so a DST night is priced by the clock.
        self.slot_end_hours = [
            (to_local(slot.end_utc, tz) - local_midnight(slot.date)).total_seconds() / 3600
            for slot in problem.grid.slots
        ]
        self.bed_hours = {
            day: (to_local(night.bedtime_utc, tz) - local_midnight(day)).total_seconds() / 3600
            for day, night in problem.nights.items()
        }
        self.wake_on = {day + timedelta(days=1): night.wake_utc for day, night in problem.nights.items()}
        # Tracked sleep's learned routine (0 once you're ready to work) in place of the hour after waking.
        self.routine_on = {day + timedelta(days=1): night.routine_min for day, night in problem.nights.items()}

    def day_mult(self, day):
        # past bedtime is sleep, and after midnight late whatever the bedtime: a pace trades neither ("Sleep first",
        # "Earlier wins"); the evening is the pace's to weigh
        return 1.0 if self.p.part in ("past_bed", "after_midnight") else self.problem.scales[day].late_night_weight

    def price(self, item, s):
        grid = self.problem.grid
        if s == grid.S:
            return 0.0
        slot = grid.slots[s]
        tau = self.slot_end_hours[s]
        wake = self.wake_on.get(slot.date)
        night_of = slot.date
        if (
            self.p.night_before
            and wake is not None
            and slot.start_utc < wake
            and (slot.date - timedelta(days=1)) in self.problem.nights
        ):
            # before you wake: the night before's hour, counted from that night's own midnight
            night_of, tau = slot.date - timedelta(days=1), tau + 24
        bed = self.bed_hours[night_of]
        firm = late_from(bed, self.problem.grid.spec.day_start / 60) if self.p.midnight else bed
        debt = self.problem.nights[night_of].debt_hours
        multiplier = 1 + self.p.debt_factor * self.problem.scales[slot.day].debt_factor * debt
        past_bed = self.p.b * multiplier * max(0.0, tau - bed)
        if self.p.part == "past_bed":
            return past_bed
        # after midnight on a late night, all of it: past bedtime adds its own on top, so it never costs less
        after_midnight = self.p.after_midnight if firm < bed and tau > firm else 0.0
        if self.p.part == "after_midnight":
            return after_midnight
        # late is late for you: 10pm for a bedtime of 1am or earlier, 1:30am for one of 4:30am (4 Dec, a tester's
        # notes: their evening from 10pm cost as late, and the hour after their bedtime, filed under the next day,
        # didn't)
        gradient = max(self.p.gradient_start / 60, bed - self.p.before_bed_h)
        routine = self.routine_on.get(slot.date)
        morning = self.p.morning_min if routine is None else routine
        waking = self.p.morning if wake is not None and wake <= slot.start_utc < wake + morning else 0.0
        night = self.problem.nights[slot.date]  # after "Done with work" nothing is planned: the night's wall (core)
        wind = night.wind_down_min
        winding = self.p.evening if wind and slot.end_utc > night.bedtime_utc - wind else 0.0
        evening = self.p.a * max(0.0, min(tau, firm) - gradient) + waking + winding
        return evening if self.p.part == "evening" else evening + after_midnight + past_bed


def late_from(bed: float, day_start: float) -> float:
    """Where a night's late hours stop being the evening's, in hours from its midnight: its bedtime, or midnight when
    the bedtime is after midnight but no later than the day's turn (4am). A later bedtime is a day of another shape (a
    night shift, asleep 8am to 4pm), whose midnight isn't late; it keeps its own."""
    return 24.0 if 24.0 < bed <= 24.0 + day_start else bed


@rule_type("time_preference")
class TimePreference(Rule):
    class Params(Rule.Params):
        days: Any = None
        days_except: Any = None
        start: Clock | None = None
        end: Clock | None = None
        price: float | Literal["forbid"] = 1.0
        other_days: bool = False  # all of the days not named too: work kept to one afternoon isn't for another day

    def prepare(self, problem):
        super().prepare(problem)
        self.weekdays = matching_weekdays(self.p.days, self.p.days_except)

    def matches(self, s: int) -> bool:
        slot = self.problem.grid.slots[s]
        if slot.weekday not in self.weekdays:
            return self.p.other_days
        return in_hour_window(slot.local_minute, self.p.start, self.p.end)

    def price(self, item, s):
        if s == self.problem.grid.S or self.p.price == FORBID:
            return 0.0
        return float(self.p.price) if self.matches(s) else 0.0

    def forbids(self, item, s):
        return self.p.price == FORBID and self.matches(s)

    def day_price(self, day):
        whole = self.p.start is None and self.p.end is None
        if not (whole if day.weekday() in self.weekdays else self.p.other_days):
            return 0.0
        return math.inf if self.p.price == FORBID else float(self.p.price)


@rule_type("break_days")
class BreakDays(Rule):
    """A break pauses tasks of these tags (core/vacations.py): none of their work on its days. Made by the planner
    from your breaks, never written by you."""

    class Params(Rule.Params):
        dates: list[str] = []

    def prepare(self, problem):
        super().prepare(problem)
        self.days = {date.fromisoformat(d) for d in self.p.dates}

    def forbids(self, item, s):
        return s < self.problem.grid.S and self.problem.grid.slots[s].date in self.days

    def day_price(self, day):
        return math.inf if day in self.days else 0.0


def titled(problem: Any, titles: list[str]) -> Any:
    """The events whose title has one of these in it ("gym" finds "Gym" and "Gym with Sam"), as `scope` reads titles."""
    wanted = [identity_text(norm(t, problem.text)) for t in titles if t.strip()]
    return [f for f in problem.fixed if f.kind != "shove" and any(has_words(f.norm_title, w) for w in wanted)]


def has_words(title: str, words: str) -> bool:
    """Whether a title has these words in it, as words: "gym" is in "Gym with Sam", "pe" isn't in "Open"."""
    return bool(words) and re.search(rf"(?<!\w){re.escape(words)}(?!\w)", title) is not None


@rule_type("skippable")
class Skippable(Rule):
    """`Gym and climbing club are optional`: their time isn't walled off (build leaves it free), but work there costs
    in the wellbeing stage, so Friday plans around them as around any event and uses their time only when work would
    otherwise be late; the plan then says which one gives way. `Climbing club only if I'm ahead` is the other way
    round (`ahead`, priced in the preferences stage): work takes that time before a late night or a broken rule, so
    it stays free only in weeks the work fits without it, and the plan says go."""

    default_stage = "wellbeing"

    class Params(Rule.Params):
        titles: list[str] = []
        price: float = 4.0
        ahead: bool = False  # you go only when you're ahead: said in the plan as "go" when its time is left free
        # Starts (UTC minutes) of its events the plan already gives to work (planner/solve.py): skipped either way, so
        # the rest of their time costs nothing more. Priced by the quarter hour, a plan took a corner of the gym and
        # left the rest, and the calendar drew work over an event you'd be skipping anyway (27 Oct).
        given: list[int] = []
        # Starts of its events kept from work for this plan: the plan took only a corner of each, and skipping a whole
        # gym for a quarter hour of work isn't worth it when the work fits without it (planner/solve.py).
        kept: list[int] = []

    def prepare(self, problem):
        super().prepare(problem)
        given, kept = set(self.p.given), set(self.p.kept)
        events = titled(problem, self.p.titles)
        self.covered = problem.slots_covered(
            (f.blocked_lo, f.blocked_hi) for f in events if f.start_utc not in given and f.start_utc not in kept
        )
        self.walled = problem.slots_covered((f.blocked_lo, f.blocked_hi) for f in events if f.start_utc in kept)

    def price(self, item, s):
        return float(self.p.price) if s < self.problem.grid.S and self.covered[s] else 0.0

    def forbids(self, item, s):
        return s < self.problem.grid.S and bool(self.walled[s])


@rule_type("before_event")
class BeforeEvent(Rule):
    """`No work after 10pm the night before climbing club`: on each planning day before one of its events, work from
    `after` until the day ends costs (or, Always, is ruled out). The event's planning day is the one it starts in, so a
    6am club on Wednesday makes Tuesday night early. Only when you're going: not before an occurrence you said you
    aren't going to (it no longer holds its time, and isn't one you marked optional), nor on `skip_days`, the event
    days whose time the plan gives to work (planner/solve.py lifts those nights and plans once more)."""

    class Params(Rule.Params):
        titles: list[str] = []
        after: Clock = 22 * 60
        price: float | Literal["forbid"] = 2.0
        skip_days: list[str] = []  # ISO dates of events not gone to: their nights are free

    def prepare(self, problem):
        super().prepare(problem)
        spec = problem.grid.spec
        # An optional event you haven't chosen that starts while you'd be asleep isn't one you go to: it didn't wake
        # you (planner/build.py early_event), so its night before isn't kept for it either (14 Nov).
        going = [
            f
            for f in titled(problem, self.p.titles)
            if f.blocks_time or (f.skippable and not problem.asleep_at(f.start_utc))
        ]
        days = {planning_date(f.start_utc, spec.timezone, spec.day_start) for f in going}
        days -= {date.fromisoformat(d) for d in self.p.skip_days}
        self.nights = {d - timedelta(days=1) for d in days}
        # Past midnight ("no work after 1am the night before") is still that planning day's night: 1am is 25:00.
        self.after = self.p.after + (1440 if self.p.after < spec.day_start else 0)

    def matches(self, s: int) -> bool:
        slot = self.problem.grid.slots[s]
        return slot.date in self.nights and slot.day_minute + slot.units * UNIT_MIN > self.after

    def price(self, item, s):
        if s == self.problem.grid.S or self.p.price == FORBID:
            return 0.0
        return float(self.p.price) if self.matches(s) else 0.0

    def forbids(self, item, s):
        return self.p.price == FORBID and self.matches(s)


@rule_type("energy")
class Energy(Rule):
    default_scope = {"energy": "deep"}

    def price(self, item, s):
        grid = self.problem.grid
        if s == grid.S:
            return 0.0
        slot = grid.slots[s]
        return float(self.problem.energy_map[slot.weekday][slot.local_minute // 30])


@rule_type("finish_early")
class FinishEarly(Rule):
    applies_to = {"fixed"}

    class Params(Rule.Params):
        days: float = 2.0

    def applies_also(self, item):
        return item.due_utc is not None

    def price(self, item, s):
        grid = self.problem.grid
        end = grid.horizon_end if s == grid.S else int(grid.end[s])
        lead = self.p.days
        return min(lead, max(0.0, (end - (item.due_utc - lead * MINUTES_PER_DAY)) / MINUTES_PER_DAY))


def aim_of(rules: list[Rule], item: Any) -> int:
    """When work aims to be done: its due, less the most days a Finish early rule that reaches it says."""
    days = max((r.p.days for r in rules if r.type == "finish_early" and r.problem is not None and r.applies(item)),
               default=0.0)  # fmt: skip
    return item.due_utc - math.ceil(days * MINUTES_PER_DAY)


@rule_type("room_to_run_over")
class RoomToRunOver(Rule):
    """The less sure Friday is of a length, the earlier the work is planned to be done, so a slow one is still on time
    (24 Dec, change 7: the user's choice "plan it early enough for a slow one"). Its most likely length is what's
    planned; the rest of its range (`EngineItem.spare`) should still fit between its end and its hard due, in time it
    could be worked: awake, no event, nothing locked there. Work that leaves less costs, up to the whole price with no
    room at all. A preference, as finishing early is: it shapes a plan where there's room, and nothing is made late or
    put past your bedtime for it."""

    applies_to = {"fixed"}

    def applies_also(self, item):
        return item.spare > 0 and item.firmness == "hard" and item.due_utc is not None

    def prepare(self, problem):
        super().prepare(problem)
        self.asleep = problem.slots_covered((n.bedtime_utc, n.core[1]) for n in problem.nights.values())
        self.room: dict[str, list[int]] = {}  # by item: the units it could still be worked after each slot

    def room_after(self, item) -> list[int]:
        if item.key not in self.room:
            grid, owner = self.problem.grid, self.problem.lock_owner
            left, out = 0, [0] * grid.S
            for s in reversed(range(grid.S)):
                out[s] = left
                mine = owner.get(s, item.key) == item.key and not self.problem.taken(item, s)
                if mine and not self.asleep[s] and int(grid.end[s]) <= item.due_utc:
                    left += int(grid.units[s])
            self.room[item.key] = out
        return self.room[item.key]

    def price(self, item, s):
        grid = self.problem.grid
        if s == grid.S or item.due_utc > grid.horizon_end:  # not planned at all is lateness's; a later due has room
            return 0.0
        return max(0, item.spare - self.room_after(item)[s]) / item.spare


@rule_type("close_to_due")
class CloseToDue(Rule):
    """`Exam prep as close to the exam as possible`: an hour of it costs `per_day` for each day it ends before its due
    (prep's due is its exam), up to `cap_days`, so it lands in the last free time before. `buffer_min` (`finished a
    day before`) moves that aim earlier and keeps the stretch after it clear: an hour there costs `inside`, more than a
    week early does, or (Always) none goes there."""

    applies_to = {"fixed", "elastic", "target"}

    class Params(Rule.Params):
        buffer_min: int = 0
        per_day: float = 1.0
        cap_days: float = 7.0
        inside: float | Literal["forbid"] = 10.0

    def applies_also(self, item):
        return item.due_utc is not None

    def inside(self, item, s: int) -> bool:
        return int(self.problem.grid.end[s]) > item.due_utc - self.p.buffer_min

    def price(self, item, s):
        grid = self.problem.grid
        if s == grid.S or item.due_utc is None:
            return 0.0
        if self.inside(item, s):
            return 0.0 if self.p.inside == FORBID else float(self.p.inside) * (self.p.buffer_min > 0)
        early = (item.due_utc - self.p.buffer_min - int(grid.end[s])) / MINUTES_PER_DAY
        return self.p.per_day * min(self.p.cap_days, early)

    def forbids(self, item, s):
        return self.p.inside == FORBID and self.p.buffer_min > 0 and item.due_utc is not None and self.inside(item, s)


@rule_type("fit_gaps")
class FitGaps(Rule):
    """`Short tasks in short gaps, long ones in long stretches`: an hour of a task costs `price` times how far its
    sitting (all of it, or its longest piece when it's split) is from the free stretch the slot is in, between events
    and the night: |gap − sitting| ÷ the longer of the two. A half-hour task in the 45 minutes between classes is
    almost free, and in a four-hour afternoon costs nearly the whole price; a three-hour essay the other way round."""

    applies_to = {"fixed"}

    class Params(Rule.Params):
        price: float = 2.0

    def prepare(self, problem):
        super().prepare(problem)
        grid, free = problem.grid, ~(problem.blocked | problem.core)
        self.gap = np.zeros(grid.S, dtype=np.int64)  # minutes of the free stretch each slot is in (0: not free)
        s = 0
        while s < grid.S:
            if not free[s]:
                s += 1
                continue
            run = [s]
            while (
                run[-1] + 1 < grid.S
                and free[run[-1] + 1]
                and grid.end[run[-1]] == grid.start[run[-1] + 1]
                and grid.slots[run[-1] + 1].day == grid.slots[s].day
            ):
                run.append(run[-1] + 1)
            self.gap[run] = sum(int(grid.units[r]) for r in run) * UNIT_MIN
            s = run[-1] + 1

    def sitting(self, item) -> int:
        need = item.need or 1
        return min(need, item.max_chunk or need) * UNIT_MIN

    def price(self, item, s):
        if s == self.problem.grid.S or not self.gap[s]:
            return 0.0
        gap, sitting = int(self.gap[s]), self.sitting(item)
        return self.p.price * abs(gap - sitting) / max(gap, sitting)


@rule_type("runs_while_working")
class RunsWhileWorking(Rule):
    """`Things that run by themselves only while I'm working, not during events`: a task that runs by itself (laundry,
    a long simulation) is started only where the time it then runs misses your events and, with `sleep`, the night,
    so you're there to tend it and move it on (27 Oct). `price` an hour of its running in them instead, or `forbid`."""

    applies_to = {"fixed"}

    class Params(Rule.Params):
        price: float | Literal["forbid"] = FORBID
        sleep: bool = True
        meals: bool = False  # off your meals too, as the plan puts them (23 Nov)
        meal_slots: list[int] = []  # the slots the plan put meals in, kept clear on planning again (planner/solve.py)

    def applies_also(self, item):
        return item.runs_units > 0

    def prepare(self, problem):
        super().prepare(problem)
        grid = problem.grid
        away = problem.events[: grid.S] | (problem.core[: grid.S] if self.p.sleep else False)
        if self.p.meals and self.p.meal_slots:
            away = away.copy()
            away[[s for s in self.p.meal_slots if s < grid.S]] = True
        # Units away (at an event, asleep) before each slot, so any stretch's are a subtraction.
        self.away_before = np.concatenate([[0], np.cumsum(np.where(away, grid.units[: grid.S], 0))])

    def away_units(self, item, s) -> int:
        """Units of its running, started at s, that fall in an event or the night."""
        grid = self.problem.grid
        lo = int(grid.end[s])
        hi = lo + item.runs_units * UNIT_MIN
        first = int(np.searchsorted(grid.end[: grid.S], lo, side="right"))
        last = int(np.searchsorted(grid.start[: grid.S], hi, side="left"))
        return int(self.away_before[last] - self.away_before[first]) if last > first else 0

    def price(self, item, s):
        if s == self.problem.grid.S or self.p.price == FORBID:
            return 0.0
        return float(self.p.price) * self.away_units(item, s) * UNIT_MIN / 60

    def forbids(self, item, s):
        return self.p.price == FORBID and s < self.problem.grid.S and self.away_units(item, s) > 0


@rule_type("sleep_min")
class SleepMin(Rule):
    """`At least 7 hours of sleep a night` (27 Oct: "I thought that there was some sleep penalty"): the `hours` before
    each morning's wake are kept for sleep, and before them the evening's wind-down learned from tracked sleep (29 Oct:
    "don't count wind down inside [the] hours, it should be from sleep to wakeup"), so work that ends there still
    leaves the whole `hours` asleep. Your bedtime and wake stay as set; what this guards is how far past bedtime a
    deadline may push (the night's margin, which `late_night` only prices) and a bedtime set later than that before
    waking. Work there costs `price` an hour of the sleep it takes, on top of `late_night`'s, or with `forbid` never
    goes there, so work is late before your night is short. `days`: the nights it holds on, by the evening's weekday.

    The sleep a night loses runs from when you'd be asleep to the end of its last work there, empty time between
    included (14 Nov: "there is a large chunk of time that doesn't make any sense why there is that kind of a gap
    between events"): you don't sleep the hour and a half between a block ending at midnight and one at 1:45am. Priced
    by the quarter hour of work, the rest of a broken night was free, so a half hour at 1:45am cost what it would at
    midnight, right after the work before it. Each kept quarter hour costs when any work comes at or after it that
    night; an event's own time there isn't work's to pay for."""

    default_stage = "wellbeing"

    class Params(Rule.Params):
        hours: float = 7.0
        days: Any = None
        price: float | Literal["forbid"] = 40.0

    def prepare(self, problem):
        super().prepare(problem)
        grid = problem.grid
        nights = matching_weekdays(self.p.days, None)
        span = round(self.p.hours * 60)
        kept = np.zeros(grid.S, dtype=bool)
        self.nights_kept: list[list[int]] = []  # each night's kept slots, in order
        for day, night in sorted(problem.nights.items()):
            if day.weekday() in nights:
                asleep_by = night.wake_utc - span - (night.wind_down_min or 0)
                tonight = (grid.start[: grid.S] < night.wake_utc) & (grid.end[: grid.S] > asleep_by)
                kept |= tonight
                self.nights_kept.append([int(s) for s in np.flatnonzero(tonight)])
        self.kept = kept

    def forbids(self, item, s):
        return self.p.price == FORBID and s < self.problem.grid.S and bool(self.kept[s])

    def measures(self, ctx):
        if self.p.price == FORBID:
            return
        problem = self.problem
        scoped = self.scoped_items()
        for slots in self.nights_kept:
            # Who may work in each kept slot: the pairs of every quarter hour at or after a slot are its group's.
            later: list[tuple[str, int]] = []
            for s in reversed(slots):
                later = [(i.key, s) for i in scoped if s in i.allowed_set] + later
                if problem.blocked[s] or problem.core[s]:
                    continue  # an event's time (its gaps too) isn't lost to work; the core is never worked in
                awake = ctx.any_of(f"{self.name}:awake@{s}", later)
                if not awake.is_const():
                    units = int(problem.grid.units[s])
                    yield Measure(f"awake@{s}", awake * units, "units", (Hinge("above", 0, float(self.p.price)),))


@rule_type("meal_window")
class MealWindow(Rule):
    """A meal outside its own window (the planner lets it reach out only on a day events leave no room in it): each
    hour of it there costs `price`, more the further out, so it goes as near its window as it can (dinner at 5pm
    before a 6pm Zoom, not at 3)."""

    default_stage = "wellbeing"
    applies_to = {"elastic", "fixed"}

    class Params(Rule.Params):
        price: float = 2000.0

    def applies_also(self, item):
        return item.meal_window is not None

    def price(self, item, s):
        grid = self.problem.grid
        if s == grid.S or item.meal_window is None:
            return 0.0
        lo, hi = item.meal_window
        away = max(0, lo - int(grid.start[s]), int(grid.end[s]) - hi)
        return self.p.price * (1 + away / 60) if away else 0.0


@rule_type("unscheduled")
class Unscheduled(Rule):
    applies_to = {"fixed"}

    class Params(Rule.Params):
        base: float = 1.0

    def applies_also(self, item):
        # Work due after the horizon is paced by the allocator's quotas; pulling all of it in now would front-load it.
        if item.due_utc is None:
            return True
        due_inside = item.due_utc <= self.problem.grid.horizon_end
        return due_inside and item.firmness != "hard"

    def price(self, item, s):
        return self.p.base * item.importance if s == self.problem.grid.S else 0.0


@rule_type("after_event")
class AfterEvent(Rule):
    class Params(Rule.Params):
        events: Any = None
        measure_from: Literal["last", "any"] = "last"
        slope: float = 1.0
        cap: float = 4.0
        on_days_without: Literal["ignore", "cap"] = "ignore"

    def prepare(self, problem):
        super().prepare(problem)
        scope = EventScope(**self.p.events) if isinstance(self.p.events, dict) else self.p.events
        spec = problem.grid.spec
        self.ends: dict[Any, list[int]] = {}
        for event in problem.fixed:
            if event.skipped:
                continue  # you're not there (24 Dec, the audit: gym "right after class" waited for one you're skipping)
            if scope is None or scope.matches(event, problem):
                day = planning_date(event.start_utc, spec.timezone, spec.day_start)
                self.ends.setdefault(day, []).append(event.blocked_hi)
        for ends in self.ends.values():
            ends.sort()

    def price(self, item, s):
        grid = self.problem.grid
        if s == grid.S:
            return 0.0
        slot = grid.slots[s]
        ends = self.ends.get(slot.date)
        if not ends:
            return self.p.cap if self.p.on_days_without == "cap" else 0.0
        if self.p.measure_from == "last":
            reference = ends[-1]
        else:
            earlier = [e for e in ends if e <= slot.start_utc]
            if not earlier:
                return self.p.cap
            reference = earlier[-1]
        if slot.start_utc < reference:
            return self.p.cap
        return min(self.p.cap, self.p.slope * (slot.start_utc - reference) / 60)
