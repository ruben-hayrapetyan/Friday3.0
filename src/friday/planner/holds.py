"""An event that holds a task's time (27 Oct: "right now a4 dd is meant to serve as a time storage for doing the a4
design doc"): "A4dd" on your calendar is when you'll write "CS A4 Design Doc". The planner gives the task the event's
time, from its start (or now, once it has begun) for as long as the task has left, as a lock no other work may use;
what's left of the event still keeps other work off. The event itself stays on the calendar as it is, with the task's
block in it. Pure: the snapshot passes what it read (`event_hold` sets the link)."""

from collections.abc import Callable
from dataclasses import replace

from friday.core.items import Item
from friday.core.time import format_utc, parse_utc
from friday.planner.progress import remaining_minutes
from friday.planner.snapshot import PinRow

UNIT = 15  # minutes; the grid's quarter hour
WIDEST = 30  # minutes; the grid's widest slot, past its first days


def held(
    items: tuple[Item, ...],
    pins: tuple[PinRow, ...],
    holds: dict[int, int],
    done: dict[int, int],
    now_utc: int,
    loose: frozenset[int] = frozenset(),
    room: Callable[[Item], int] = lambda task: 0,
) -> tuple[tuple[Item, ...], tuple[PinRow, ...]]:
    """The items and pins as the planner sees them with each held event given to its task. A task held by two events
    takes the earlier first, each for what the ones before left; a task done, or an event over, holds nothing. An event
    in `loose` (you let it move when it made work late, `resolve`) asks for the task there rather than holding it.
    Where one event the task is held in ends less than its breathing room (`room`, minutes) before the next begins, the
    next holds it from once the room is over: two events are two blocks, with time to get from one to the other (4
    Dec, a tester's notes: Mann 370 and then Uris were one block "in Mann 370")."""
    by_id = {i.id: i for i in items}
    changed: dict[int, Item] = {}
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
        # What the task doesn't need stays the event's, without the gap its kind keeps before it (the task is there; the
        # one after it stays, as you're there to its end: 23 Dec, the audit),
        # from where the task's whole slots end: from begin + length exactly, it took back the task's last slot
        rest = begin + length + (-(begin + length) % WIDEST)
        changed[event.id] = (
            replace(event, start_utc=format_utc(rest), buffer_before_min=0)
            if rest < end
            else replace(event, blocks_time=False)
        )
    return tuple(changed.get(i.id or 0, i) for i in items), pins + tuple(extra)
