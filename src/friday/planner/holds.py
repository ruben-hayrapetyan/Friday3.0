"""An event that holds a task's time (27 Oct: "right now a4 dd is meant to serve as a time storage for doing the a4
design doc"): "A4dd" on your calendar is when you'll write "CS A4 Design Doc". The planner gives the task the event's
time, from its start (or now, once it has begun) for as long as the task has left, as a lock no other work may use. The
event itself stays as it is, on the calendar and in the plan: its wall is down for that task alone (`build.open_holds`),
so other work keeps off all of it. Pure: the snapshot passes what it read (`event_hold` sets the link)."""

from collections.abc import Callable, Iterable

from friday.core.items import Item
from friday.core.time import parse_utc
from friday.planner.progress import remaining_minutes
from friday.planner.snapshot import PinRow

UNIT = 15  # minutes; the grid's quarter hour


def held(
    items: tuple[Item, ...],
    pins: tuple[PinRow, ...],
    holds: dict[int, int],
    done: dict[int, int],
    now_utc: int,
    loose: frozenset[int] = frozenset(),
    room: Callable[[Item], int] = lambda task: 0,
) -> tuple[PinRow, ...]:
    """The pins as the planner sees them, with each held event's time for its task. A task held by two events
    takes the earlier first, each for what the ones before left; a task done, or an event over, holds nothing. An event
    in `loose` (you let it move when it made work late, `resolve`) asks for the task there rather than holding it.
    Where one event the task is held in ends less than its breathing room (`room`, minutes) before the next begins, the
    next holds it from once the room is over: two events are two blocks, with time to get from one to the other (4
    Dec, a tester's notes: Mann 370 and then Uris were one block "in Mann 370")."""
    by_id = {i.id: i for i in items}
    extra: list[PinRow] = []
    left: dict[int, int] = {}
    ends: dict[int, int] = {}  # where each task's last hold ended
    events = sorted(
        (
            by_id[e]
            for e in holds
            if e in by_id and by_id[e].when == "fixed" and by_id[e].start_utc and by_id[e].end_utc
        ),
        key=lambda e: parse_utc(e.start_utc or ""),
    )
    for event in events:
        assert event.id is not None and event.start_utc is not None and event.end_utc is not None
        task = by_id.get(holds[event.id])
        if task is None or task.id is None or task.when == "fixed" or task.status != "todo" or event.status != "todo":
            continue
        start, end = max(parse_utc(event.start_utc), now_utc - now_utc % UNIT), parse_utc(event.end_utc)
        # What's done counts up to where the plan begins, the next quarter hour, so what's left is held from there (23
        # Dec, the audit: counted from the quarter hour gone, the hold ended before the to-do did).
        begin = max(parse_utc(event.start_utc), -(-now_utc // UNIT) * UNIT)
        if task.id in ends and ends[task.id] <= begin < ends[task.id] + room(task):
            start = begin = ends[task.id] + room(task)
        if task.id not in left:
            left[task.id] = remaining_minutes(task, done.get(task.id, 0)) or 0
        if begin >= end or left[task.id] <= 0:
            continue
        length = min(-(-left[task.id] // UNIT) * UNIT, end - begin)
        left[task.id] -= length
        ends[task.id] = begin + length
        # the whole event, and how much of it the task wants: the planner takes whole grid slots inside it from the
        # first (23 Nov: 9:05 + 45 minutes held no half-hour slot a week out, and the task was planned a week early)
        kind = "preferred" if event.id in loose else "locked"
        extra.append(PinRow(-event.id, task.id, start, end, kind, want_min=length))
    return pins + tuple(extra)


def all_given(items: Iterable[Item], pins: Iterable[PinRow]) -> set[int]:
    """The events with no time left that isn't their task's: skipping or working through one would give nothing more."""
    wanted = {-p.id: p for p in pins if p.want_min}
    return {
        e.id
        for e in items
        if e.id in wanted and e.end_utc and parse_utc(e.end_utc) - wanted[e.id].start_utc - wanted[e.id].want_min < UNIT
    }
