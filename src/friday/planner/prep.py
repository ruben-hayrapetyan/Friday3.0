"""Exam prep and the exam it's for. Prep due before its exam stays open, and is planned, until the exam starts (24 Dec,
the user's answer: due the evening before, it was archived that evening, twelve hours before the exam). One reading of
which exam that is, for the plan (build.py, snapshot.due_of), what's archived (commands/pointless.py) and the Projects &
exams page (commands/exams.py)."""

from collections.abc import Collection, Iterable, Mapping

from friday.core import guess
from friday.core.guess import EXAM, course_code
from friday.core.items import Item
from friday.core.time import parse_utc

PREP = {"Exam prep": "exam", "Quiz prep": "quiz"}  # the kinds that prepare for something on a day, and what that is
NEAR_MIN = 3 * 1440  # exam prep due within three days of an exam is for it (planner/build.exam_due reads it so too)


def is_exam(event: Item) -> bool:
    return event.event_kind == "exam" or event.preset == "Exam"


def same_course(event: Item, item: Item) -> bool:
    """Whether prep is for this exam's course: by their numbers when both give one, whatever tag they share, else by a
    shared tag, else as the plan tells courses apart (core/guess.py). 23 Dec, the audit: by the department alone, MATH
    2940's prep was listed under MATH 1920's exam, and dropped with it."""
    numbered = course_code(event.title) is not None and course_code(item.title) is not None
    shared_tag = event.area_id is not None and event.area_id == item.area_id
    return (shared_tag and not numbered) or guess.same_course(event.title, item.title)


def near_its_due(event: Item, item: Item) -> int | None:
    """How far an exam of a prep's course starts from its due, in minutes; None when it isn't the prep's exam."""
    if item.preset != "Exam prep" or not item.due_utc or not event.start_utc:
        return None
    if not (is_exam(event) or EXAM.search(event.title)) or not same_course(event, item):
        return None
    apart = abs(parse_utc(event.start_utc) - parse_utc(item.due_utc))
    return apart if apart <= NEAR_MIN else None


def itself_and_projects(item: Item, items: Mapping[int, Item]) -> set[int]:
    """The item and the projects it's a step of, all the way up."""
    its, at = {item.id or 0}, item
    while at.parent_id is not None and at.parent_id not in its:
        its.add(at.parent_id)
        if (above := items.get(at.parent_id)) is None:
            break
        at = above
    return its


def exams_of(
    item: Item, events: Iterable[Item], waits: Mapping[int, Collection[int]], items: Mapping[int, Item]
) -> list[Item]:
    """The events a prep is for, soonest first: those that wait for it (`waits`: event → what it waits for), or for the
    project it's a step of; with none, the exam of its course nearest its due. None for work that isn't prep."""
    if item.preset not in PREP:
        return []
    its = itself_and_projects(item, items)
    events = [e for e in events if e.start_utc]
    told = [e for e in events if not its.isdisjoint(waits.get(e.id or 0, ()))]
    if told:
        return sorted(told, key=lambda e: e.start_utc or "")
    near = [(apart, e.id or 0, e) for e in events if (apart := near_its_due(e, item)) is not None]
    return [min(near, key=lambda n: n[:2])[2]] if near else []


def open_until(
    item: Item, events: Iterable[Item], waits: Mapping[int, Collection[int]], items: Mapping[int, Item], now_utc: int
) -> int | None:
    """When the exam a prep is for starts, while that's ahead; None once it has started, or with no exam."""
    starts = (parse_utc(e.start_utc or "") for e in exams_of(item, events, waits, items))
    return next((at for at in starts if at > now_utc), None)
