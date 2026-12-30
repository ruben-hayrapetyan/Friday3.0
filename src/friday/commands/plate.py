"""The first minute (change 1, drawn 25 Dec): everything on your plate typed in one box, a line each, in place of
Setup's fifteen screens. Each line's reading is shown beside it as you type, with a question where only you can tell;
then the lines and your hours are saved as one change.

People write a line in any order ("Work 9-5 weekdays", "Yoga 7am mon wed"); the quick-add reader (core/quickadd.py)
wants the days before the time, and the time with its am or pm. So a line is put that way, and that reader reads it:
what the box shows is what's added.
"""

import re
from datetime import datetime, timedelta
from typing import NamedTuple

from friday.api.commands import AddInput, Changed, ParseInput, PlateInput, PlateLineInput, SetupInput
from friday.api.views import PlateLineOut
from friday.commands.items import add
from friday.commands.queries import parse_line
from friday.commands.registry import Ctx, command, query
from friday.commands.setup import answers, setup_save
from friday.core.items import FieldError

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
ONE_DAY = r"(?:mon|tues?|wed(?:nes)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:days?)?"
LETTERS = r"(?-i:M?T?W?(?:Th|R)?F?)"  # MWF, TTh, TR: two days or more, in capitals
SEVERAL = rf"{ONE_DAY}(?:(?:\s*(?:,|&|/|and)\s*|\s+){ONE_DAY})*"
WHEN = re.compile(
    rf"\b(?:every\s+|on\s+)?(?:(?P<all>weekdays|every\s*day|daily|weekends)|(?P<letters>(?-i:(?=[MTWRFh]{{2,6}}\b)){LETTERS})"
    rf"|(?P<days>{SEVERAL}))\b",
    re.IGNORECASE,
)
CLOCK = r"(\d{1,2})(?::([0-5]\d))?\s*(am|pm|a|p)?"
RANGE = re.compile(rf"\b(?:from\s+)?{CLOCK}\s*(?:-|–|—|to)\s*{CLOCK}\b", re.IGNORECASE)
AT = re.compile(
    rf"(?:\bat\s+{CLOCK}|\b(\d{{1,2}})(?::([0-5]\d))?\s*(am|pm)|\b(\d{{1,2}}):([0-5]\d)())\b", re.IGNORECASE
)
BARE = re.compile(r"^\s*(\d{1,2})\b(?!\s*(?:h|m|hours?|hrs?|min\w*)\b)", re.IGNORECASE)  # "Dentist Tuesday 2"
COUNTED = re.compile(  # what a number after it counts, so it's no time: "read chapter 7-9"
    r"(?:\b(?:ch(?:apters?|s)?|pages?|pp?|problems?|questions?|ex(?:ercises?)?|sections?|units?)|#)\.?\s*$",
    re.IGNORECASE,
)
DEADLINE = re.compile(r"\b(?:due|by|before)\b", re.IGNORECASE)
COURSEWORK = ("Assignment", "Reading", "Quiz prep", "Exam prep", "Project")
A_CLASS = re.compile(r"\b(?:class|lecture|lab|seminar|recitation|discussion|section|practice)\b", re.IGNORECASE)


class Put(NamedTuple):
    text: str  # the line, as the quick-add reader reads it
    doubt: str | None = None  # what only you can say


def put_plainly(ctx: Ctx, line: str, day: str | None) -> Put:
    """The line with its days first, then its time; asked about when it has a time and nothing says the day."""
    line = " ".join(line.split())
    if DEADLINE.search(line):
        return Put(line)
    on = WHEN.search(line)
    rest = line if on is None else f"{line[: on.start()].rstrip()} {line[on.end() :].lstrip()}"
    time, rest = time_said(ctx, rest, line[on.end() :] if on else "")
    if time is None:
        return Put(line)
    title = tidied(rest)
    if on is None:
        if day is not None:
            return Put(f"{title} {day} {time}")
        if "due_local" in reading(ctx, title):  # a date of its own: "chem midterm Oct 28", today, tomorrow
            return Put(line)
        return Put(title or line, f"Which day is {title or line}?")
    days = days_said(on)
    if len(days) == 7:
        return Put(f"{title} every day {time}")
    every = "every " if len(days) > 1 or on.group("letters") or A_CLASS.search(title) else ""
    return Put(f"{title} {every}{' '.join(days)} {time}")


def time_said(ctx: Ctx, text: str, after_day: str) -> tuple[str | None, str]:
    """The time a line says, written out, and the line without it."""
    span = next((m for m in RANGE.finditer(text) if not COUNTED.search(text[: m.start()]) and hours_fit(m)), None)
    if span is not None:
        start, end = from_to(*span.groups())
        return f"{start}-{end}", text[: span.start()] + text[span.end() :]
    if at := AT.search(text):
        hour, minute, half = next(g for g in (at.groups()[i : i + 3] for i in (0, 3, 6)) if g[0])
        if 1 <= int(hour) <= 12:
            return clock(int(hour), minute, half or usual_half(int(hour))), text[: at.start()] + text[at.end() :]
    if (bare := BARE.match(after_day)) and 1 <= int(bare.group(1)) <= 12:
        name = text.replace(after_day, "", 1) if after_day else text
        kind = reading(ctx, tidied(name)).get("preset") if tidied(name) else None
        if kind not in COURSEWORK:  # "Problem set Tuesday 2" is problem set 2
            hour = int(bare.group(1))
            return clock(hour, None, usual_half(hour)), text.replace(after_day, after_day[bare.end() :], 1)
    return None, text


def hours_fit(m: re.Match[str]) -> bool:
    return 1 <= int(m.group(1)) <= 12 and 1 <= int(m.group(4)) <= 12


def from_to(h1: str, m1: str | None, half1: str | None, h2: str, m2: str | None, half2: str | None) -> tuple[str, str]:
    """Both ends with their am or pm. One not said: the other's when that runs forward; else a day's usual hours, so 9-5
    and 7-3 begin in the morning, 1-4 and 7-9 are after noon."""
    a, b = int(h1) % 12 * 60 + int(m1 or 0), int(h2) % 12 * 60 + int(m2 or 0)
    first, last = (h[0].lower() + "m" if h else None for h in (half1, half2))
    if first is None:
        first = last if last and a < b else ("am" if last == "pm" else "pm") if last else "am" if b <= a else None
        first = first or usual_half(int(h1))
    if last is None:
        last = first if a < b else {"am": "pm", "pm": "am"}[first]
    return clock(int(h1), m1, first), clock(int(h2), m2, last)


def usual_half(hour: int) -> str:
    """Of an hour with no am or pm: from 8 to 11 it's the morning's."""
    return "am" if 8 <= hour < 12 else "pm"


def clock(hour: int, minute: str | None, half: str) -> str:
    return f"{hour}{f':{minute}' if minute else ''}{half[0].lower()}m"


def days_said(on: re.Match[str]) -> list[str]:
    if group := on.group("all"):
        group = group.lower()
        return list(DAYS[:5] if group == "weekdays" else DAYS[5:] if group == "weekends" else DAYS)
    if letters := on.group("letters"):
        spelled = {"M": "mon", "T": "tue", "W": "wed", "Th": "thu", "R": "thu", "F": "fri"}
        return [spelled[found] for found in re.findall(r"Th|[MTWRF]", letters)]
    named = {found[:3].lower() for found in re.findall(ONE_DAY, on.group("days"), re.IGNORECASE)}
    return [d for d in DAYS if d in named]


def tidied(title: str) -> str:
    return re.sub(r"(?:\s|,)+(?:every|on|at|from)?\s*$", "", " ".join(title.split()), flags=re.IGNORECASE).strip(" ,")


def reading(ctx: Ctx, text: str) -> dict:
    return parse_line(ctx, ParseInput(text=text)).fields


@query("plate_line")
def plate_line(ctx: Ctx, inp: PlateLineInput) -> PlateLineOut:
    """How one line of what's on your plate reads: every week, on a day or work to plan, or the question it needs."""
    put = put_plainly(ctx, inp.text, inp.day)
    if put.doubt:
        return PlateLineOut(kind="once", title=put.text, doubt=put.doubt)
    read = parse_line(ctx, ParseInput(text=put.text))
    fields = read.fields
    title = str(fields.get("title") or put.text)
    if start := fields.get("start_local"):
        rule = re.search(r"BYDAY=([A-Z,]+)", fields.get("rrule") or "")
        weekly = [("MO", "TU", "WE", "TH", "FR", "SA", "SU").index(d) for d in rule.group(1).split(",")] if rule else []
        if "FREQ=DAILY" in (fields.get("rrule") or ""):
            weekly = list(range(7))
        begins = datetime.fromisoformat(start)
        ends = datetime.fromisoformat(fields["end_local"]) if fields.get("end_local") else begins + timedelta(hours=1)
        return PlateLineOut(
            kind="every" if fields.get("rrule") else "once", title=title, days=weekly or [begins.weekday()],
            date=begins.date().isoformat(), start=f"{begins:%H:%M}", end=f"{ends:%H:%M}",
        )  # fmt: skip
    yours = fields.get("duration_units")
    return PlateLineOut(
        kind="plan", title=title, due=fields.get("due_local"), guessed=yours is None,
        minutes=yours * 15 if yours is not None else read.guess.minutes if read.guess else None,
    )  # fmt: skip


@command("plate_save", affects_plan=True)
def plate_save(ctx: Ctx, inp: PlateInput) -> Changed:
    """Every line added; the first time, with when you're up, when you're in bed and the most you'll work in a day."""
    lines = [(line, put_plainly(ctx, line.text, line.day)) for line in inp.lines if line.text.strip()]
    for _, put in lines:
        if put.doubt:
            raise FieldError("lines", put.doubt)
    if yours := inp.hours:
        now = answers(ctx, {})
        nights = {
            "wake": yours.wake,
            "weekend_wake": yours.wake,
            "bedtime": yours.bedtime,
            "weekend_bedtime": yours.bedtime,
        }
        work = {"most_hours": yours.most, "normal_hours": min(now["normal_hours"], yours.most)}
        setup_save(ctx, SetupInput(**now | nights | work))
    added = [add(ctx, AddInput(text=put.text)) for _, put in lines]
    one = (added[0].title or added[0].item and added[0].item.title) if len(added) == 1 else None
    return Changed(message=f"Added {one or f'{len(added)} things'}")
