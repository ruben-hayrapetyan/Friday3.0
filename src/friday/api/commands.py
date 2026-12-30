"""Input and output of every command and query (DESIGN §9.3). The CLI imports only this package."""

__all__ = ["Empty"]

from datetime import date as calendar_date
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, Field

from friday.api.types import BlockOut, Empty, ItemFields, ItemOut, LateItem, Model


def real_day(text: str | None) -> str | None:
    """A day that exists, "YYYY-MM-DD" (the audit, 8 Nov: 2026-02-30 was a crash inside Friday, not a word)."""
    if text is not None:
        try:
            calendar_date.fromisoformat(text)
        except ValueError as error:
            raise ValueError(f"{text!r} isn't a day: write it as YYYY-MM-DD, a date that exists") from error
    return text


Day = Annotated[str, AfterValidator(real_day)]


class OccurrenceChange(Model):
    """One time of a repeat that isn't like the others (27 Oct: "salsa every Saturday except 11/14, and this Saturday
    it's in Willard Straight Hall"): not that day, or another place, time or title that day."""

    date: Day  # "YYYY-MM-DD": the occurrence that day
    skip: bool = False
    start: str | None = None  # that day's own times, local "YYYY-MM-DDTHH:MM"
    end: str | None = None
    location: str | None = None
    title: str | None = None


class AddInput(ItemFields):
    text: str | None = None  # a quick-add line; fields given alongside it win
    # when you typed it on the phone (local, to the second): "tomorrow" is the day after then, however long the Mac
    # slept (23 Dec, the audit)
    at: str | None = None
    after: list[int] = []
    before: list[int] = []
    every: str | None = None  # repeat shorthand (DESIGN §6.3) or `rrule:…`
    per_window: int | None = None
    calendar: str | None = None  # an event's calendar (its id): "" for only Friday, else "New events go to"
    exceptions: list[OccurrenceChange] = []  # with `every`: the times that differ


class AddOutput(Model):
    item: ItemOut | None = None
    series_id: int | None = None
    # a repeat has no one `item`: its name, and how it goes in words ("Every Mon and Wed"), to say what was added
    # (24 Dec, the audit: "Added  (120)", how many times it had been laid out)
    title: str | None = None
    repeats: str | None = None
    occurrences: int = 0
    warnings: list[str] = []


class EditInput(ItemFields):
    id: int
    from_date: Day | None = None  # for a series occurrence: change the series from this date on


class ItemRef(Model):
    id: int


class ConflictInput(Model):
    """An answer to a disagreement between what Friday learned and a rule (commands/conflicts.py)."""

    key: str
    option: str


class EffectInput(Model):
    """A waiting suggestion of an event, at its own time or at one you've edited it to (local)."""

    id: int
    start: str | None = None
    end: str | None = None


class DoneInput(Model):
    id: int
    actual_min: int | None = Field(None, ge=1)  # what it took (audit, 12 Nov: -30 was kept, and learned from)
    at: str | None = None  # when you tapped Done on the phone (local, to the second): done then (23 Dec, the audit)


class ItemResult(Model):
    item: ItemOut


class ItemDone(ItemResult):
    # the project this was the last step of: finished with it, and under Finished now (23 Dec, the audit: its popup went
    # and the page said only that the step was done)
    finished_project: str | None = None


class DependInput(Model):
    item_id: int
    depends_on_id: int
    fraction: float = 1.0
    lag_min: int = 0


class AreaInput(Model):
    name: str
    color: str | None = None


class AreaEditInput(Model):
    id: int
    name: str | None = None
    color: str | None = None
    archived: bool | None = None


class AreaOut(Model):
    id: int
    name: str
    color: str | None
    archived: bool


class AskLaterInput(Model):
    key: str  # which question ("durations", "meal-length-lunch")
    evidence: str  # what it was based on; it's asked again once that changes


class AsksLaterOut(Model):
    """Questions you said "Not now" to, each with the evidence it was based on (C75)."""

    later: dict[str, str]


class ApartChoice(Model):
    """One answer to what your devices said apart."""

    said: str  # which of them: what `apart_say` takes
    label: str
    text: str | None  # all of it, where the label only says whose it is (your notes)


class ApartQuestion(Model):
    key: str
    evidence: str
    title: str
    why: str  # who said what, and what stands until you say
    choices: list[ApartChoice]  # the one that stands last


class ApartOut(Model):
    """Changed on two of your devices while apart: what the Inbox asks (change 1)."""

    asked: list[ApartQuestion]


class ApartSayInput(Model):
    key: str
    said: str


class TermsOut(Model):
    """Friday's terms as they are now, and whether you have yet to accept them."""

    version: str
    text: str  # markdown
    changes: list[str]  # what changed since the last version, shown to someone who accepted an earlier one
    accepted: str | None  # the version you last accepted; None for never
    needed: bool  # Friday stays locked until you accept these


class TermsAcceptInput(Model):
    version: str  # the version you read: a change while it was open is refused, to be read again


class Changed(Model):
    """A command that changed something without a richer answer."""

    message: str


class ProgressInput(Model):
    id: int
    share: float  # 0 … 1 of the amount


class StartInput(Model):
    id: int
    alongside: bool = False  # keep what's being timed going too: two things at once (2 Nov)
    replaces: int | None = None  # of several being timed, the one it's started instead of: only that one stops (23 Dec)
    # when you tapped Start (the phone's, local, to the second when said): it counts from then, however soon or late it
    # came (a Mac asleep, iCloud slow; 18 Dec, and 24 Dec, the user's answer); else from now
    at: str | None = None


class StuckInput(Model):
    id: int
    note: str = ""  # what's in the way, if you say


class StopInput(Model):
    id: int | None = None  # which of the things being timed; the one started last when not said
    done: bool = False
    # when you stopped, if earlier than now (you forgot the timer): local time; to the second, a phone's tap (18 Dec)
    at: str | None = None


class StartedAtInput(Model):
    id: int | None = None  # which of the things being timed; the one started last when not said
    at: str  # when you really started it: local time, by now and within the last day


class SittingInput(Model):
    """A timed sitting as the calendar shows it: the item and its span (local), every timer record in it."""

    id: int
    start: str
    end: str


class SittingEditInput(SittingInput):
    new_start: str  # when you really started and stopped (local)
    new_end: str


class ReportInput(Model):
    """Something the app saw go wrong on your screen."""

    where: str  # the page or the part of it
    message: str
    detail: str | None = None  # a stack trace, or what was on screen


class DiagnoseInput(Model):
    hours: float = Field(3, gt=0, le=24 * 14)


class ProblemsInput(Model):
    days: int = Field(14, gt=0, le=90)


class TimerOut(Model):
    item_id: int | None
    title: str | None = None
    started: str | None
    # the start to the second, in UTC ("2026-10-19T13:08:47Z"): what a phone's clock counts from, the same however long
    # it has run; none on one that isn't running
    began: str | None = None
    minutes: int = 0
    elapsed_s: int = 0  # the running session so far; the bar ticks on from it
    message: str = ""


class LogInput(Model):
    """Past work on an item, or (with `title`) something that happened, recorded as a fixed item."""

    start: str
    end: str
    id: int | None = None
    title: str | None = None


class ReviewEntry(Model):
    block_key: str | None = None  # T42@2026-10-20T14:00, a block of the day
    item_id: int | None = None
    status: Literal["done", "partial", "not_done"] = "done"
    share: float = 1.0  # for partial
    start: str | None = None  # for something added that happened
    end: str | None = None


class ReviewTaskInput(Model):
    date: Day | None = None  # a planning date; today when left out
    item_id: int
    status: Literal["done", "partial", "not_done", "finished"]  # finished: done, and the whole task with it
    minutes: int | None = None  # partial: how much of the planned time you did


class ReviewSubmitInput(Model):
    date: Day | None = None  # a planning date; today when left out
    entries: list[ReviewEntry] = []


class PinInput(Model):
    """The item's pins overlapping the new one, or the block it moves from (`from_start`–`from_end`), are replaced."""

    id: int
    start: str
    end: str | None = None  # default: the item's remaining time, up to its length
    kind: Literal["preferred", "locked"] = "locked"
    from_start: str | None = None
    from_end: str | None = None


class UnpinInput(Model):
    id: int
    pin_id: int | None = None  # one pin; every pin of the item when left out


class ShoveInput(Model):
    """`30m`, `1h`, `12:00-13:30` (today, or `12:00-13:30 wed`), `rest`, `day fri` (or several days)."""

    range: str
    decision: Literal["ask", "shove_anyway", "keep_must_dos", "cancel"] = "ask"


class MustDo(Model):
    item_id: int
    title: str
    extra_late_hours: float
    planned_hours_in_range: float


class ShoveOutput(Model):
    created: list[int] = []  # shove item ids
    must_do: list[MustDo] = []
    message: str = ""
    day: Day | None = None  # the first day cleared (YYYY-MM-DD, a planning day), for the calendar to show it


MealKind = Literal["breakfast", "lunch", "dinner", "snack"]


class FitInput(Model):
    """Do I have time for this? A change Friday tries on a copy of your plan and never keeps."""

    command: Literal["add", "edit", "series_add", "shove", "rule_add", "pin", "day_override"]
    input: dict[str, Any]  # that command's input, as you'd send it
    exact: bool = False  # plan the changed week as a replan would (seconds), not just check the deadlines (instant)


WhatIfCommand = Literal[
    "add", "edit", "series_add", "series_edit", "series_delete", "shove", "rule_add", "pin", "unpin", "day_override",
    "skip", "drop", "repeat", "event_choice", "event_keep",
]  # fmt: skip


class WhatIfChange(Model):
    """A change staged in What if, as the command that would make it. An item another staged change makes is named
    by a placeholder id: -(1000 × that change's place + the item's place + 1)."""

    command: WhatIfCommand
    input: dict[str, Any]


class WhatIfInput(Model):
    """What if: changes tried together on a copy of your plan; nothing is kept until you keep them."""

    changes: list[WhatIfChange]
    start: str  # the range the calendar shows, local
    end: str
    with_hidden: bool = False  # the calendar's events of calendars you hid too, as `plan` gives them


class WhatIfShoveInput(Model):
    """A shove about to be tried in What if: what it would ask, after the changes tried so far."""

    changes: list[WhatIfChange]
    range: str  # as `shove` takes it
    decision: Literal["ask", "keep_must_dos"] = "ask"


class WhatIfShoveOut(Model):
    must_do: list[MustDo] = []  # what it would make late: the question to ask before it's tried
    nothing: str | None = None  # why nothing would be kept free, its must-dos kept


class WhatIfKeepInput(Model):
    changes: list[WhatIfChange]  # kept together: one Undo takes them all back


class BackupInput(Model):
    file: str  # one that `backups` lists, or the file you chose


class Restored(Changed):
    name: str  # what Friday is as of: "last night, 3:30am"
    come_back: str | None  # the backup of how things were, for today


class WhatIfKept(Changed):
    made: list[list[int]]  # the items each change made, in order: what one tried meanwhile names them by


class MealStartInput(Model):
    kind: MealKind | None = None  # by the time when left out: the routine whose window it is, else the hour
    at: str | None = None  # local time; now when left out


class MealEndInput(Model):
    at: str | None = None  # local time; now when left out


class MealLogInput(Model):
    """A meal you didn't tap: when you ate it, after the fact."""

    kind: MealKind
    start: str  # local
    end: str  # local


class MealSkipInput(Model):
    kind: MealKind
    date: Day | None = None  # the planning day; today when left out


class MealEditInput(Model):
    id: int
    start: str | None = None  # local
    end: str | None = None  # local


class MealRef(Model):
    id: int


class MealLengthInput(Model):
    kind: MealKind  # its routine is planned at the length you usually take, from today


class MealPlanInput(Model):
    kind: Literal["breakfast", "lunch", "dinner"]
    plan: bool  # plan it every day at the time and length you have it, or stop planning it


class SleepMarkInput(Model):
    kind: Literal["done", "bed", "up", "ready"]  # done with work, going to bed, up, ready to work
    at: str | None = None  # local time; now when left out
    zone: str | None = None  # `at` is on this zone's clock: a time filled in for a night slept elsewhere


class SleepMarkEditInput(Model):
    id: int
    at: str  # local time


class SleepMarkRef(Model):
    id: int


class NapStartInput(Model):
    at: str | None = None  # local time you lay down; now when left out


class NapEndInput(Model):
    at: str | None = None  # local time you got up; now when left out


class NapLogInput(Model):
    """A nap you didn't tap: when you lay down and when you got up, after the fact."""

    start: str  # local
    end: str  # local


class NapEditInput(Model):
    id: int
    start: str | None = None  # local
    end: str | None = None  # local


class NapRef(Model):
    id: int


class SleepSkipInput(Model):
    date: Day  # the reviewed day
    kind: Literal["done", "bed", "up", "ready"]


class UnshoveInput(Model):
    id: int | None = None  # the most recent shove when left out


class SeriesAddInput(ItemFields):
    every: str
    start_date: Day | None = None  # local date; today when left out
    per_window: int = 1
    release_offset_min: int | None = None
    due_offset_min: int | None = None


class RepeatInput(Model):
    id: int
    every: str  # as `every` in add: "week", "fri", "mon,wed", "other week", "day", "month", "3 days"


class SeriesOut(Model):
    id: int
    rule: str
    description: str
    occurrences: int


class SeriesEditInput(ItemFields):
    id: int
    from_date: Day | None = None
    every: str | None = None
    per_window: int | None = None


class SeriesRef(Model):
    id: int


class SeriesDeleteInput(Model):
    id: int
    # the time clicked: it and every time after it go, the ones before stay (1 Dec); none, the whole repeat
    from_id: int | None = None
    # a calendar's own repeat: deleted on its calendar too, from that time on (6 Dec, the user's choice "Ask each
    # time"); left out, it's only switched off here and stays on the calendar
    from_calendar: bool = False


class SeriesEndInput(Model):
    """When a repeat stops: on a day (`last`, local YYYY-MM-DD, its times that day kept), after so many times
    (`times`, counted from its first), at one of its times (`last_id`: "Make this the last one"), or never (none)."""

    id: int
    last: Day | None = None
    times: int | None = Field(None, ge=1, le=1000)
    last_id: int | None = None


class SeriesSpacingInput(Model):
    id: int
    days: float | None = None  # at least this many days from one time's start to the next's; None for none (C50)


class SettingsSetInput(Model):
    key: str
    value: Any


class TestInviteInput(Model):
    invite: str  # the link (…/join#…), friday://join?invite=…, or the invite alone


class TestUserJoinInput(Model):
    code: str  # as typed: K7QF-29XM, k7qf29xm and "k7qf 29xm" are the same code


class PaceInput(Model):
    name: str | None = None  # a saved pace; dials alone mean custom, starting from the dials in effect
    capacity: float | None = None
    rest: float | None = None
    spread: float | None = None
    growth: float | None = None
    for_days: int | None = None
    until: str | None = None  # a date or weekday
    start: str | None = None  # a date; today when left out (the review's next week starts next week, 23 Nov)


class PaceOut(Model):
    label: str
    dials: dict[str, float]
    start_date: str
    end_date: str | None
    message: str


class PaceSaveInput(Model):
    name: str
    capacity: float | None = None
    rest: float | None = None
    spread: float | None = None
    growth: float | None = None


class PaceDeleteInput(Model):
    name: str


class DayOverrideInput(Model):
    date: Day
    bedtime: str | None = None
    wake: str | None = None
    margin_min: int | None = None
    cap_hours: float | None = Field(None, ge=0, le=24)  # a day's most work, 0 to 24 h (audit: -3 was taken)
    break_extra_min: int | None = Field(None, ge=0, le=1440)  # on a break day: work on top of the break's (30 Nov)


class ReplanOutput(Model):
    plan_id: int | None
    status: str
    message: str


class ResolveInput(Model):
    unlock_pin_ids: list[int]  # let these move: a lock becomes a pin, an event's hold lets work in


class LockKeepInput(Model):
    pin_ids: list[int]  # keep these where they are: not asked again unless they make work an hour later


class LateAcceptInput(Model):
    item_ids: list[int]  # work you accept will be late: not asked again unless it gets an hour later


class UndoInput(Model):
    command_id: int


class RangeInput(Model):
    start: str | None = None  # local; now when left out
    end: str | None = None  # the scheduler horizon's end when left out
    # with the events of calendars you hid (marked `hidden_calendar`), for the plan's Show to switch on; else without
    with_hidden: bool = False


class ItemsInput(Model):
    status: Literal["todo", "done", "dropped", "skipped", "all"] = "todo"
    area: str | None = None
    text: str | None = None


class SetupCalendar(Model):
    name: str
    shown: bool = True  # False: a toggle, kept off your calendar until switched on under Show
    busy: bool = True  # its events block time when Friday plans


class SetupInput(Model):
    """Your answers to the questions Friday asks when it first opens (Setup): each sets the settings and rules it's
    about, all in one change you can undo."""

    # Every answer comes back with the one you changed, so each takes whatever Settings, a rule's pencil or friday.toml
    # may have set, not only what Setup offers (23 Dec, the audit: with a rule set to 10 hours, or Monday off, no answer
    # could be saved).
    wake: str = Field(pattern=r"^\d{2}:\d{2}$")
    bedtime: str = Field(pattern=r"^\d{2}:\d{2}$")
    weekend_wake: str = Field(pattern=r"^\d{2}:\d{2}$")  # Saturday and Sunday mornings
    weekend_bedtime: str = Field(pattern=r"^\d{2}:\d{2}$")  # Friday and Saturday nights
    normal_hours: float = Field(ge=1, le=24)  # a normal day's work: the daily-load rule
    most_hours: float = Field(ge=0, le=24)  # a heavy day's: the daily limit; 0: no work any day
    focus_hours: float = Field(gt=0, le=24)  # the longest stretch of focused work
    evening_free: float = Field(ge=0, le=24)  # hours kept free on weekday evenings; 0: the rule off
    evening_from: str = Field(pattern=r"^\d{2}:\d{2}$")
    weekend_free: float = Field(ge=0, le=24)  # hours kept free each weekend day; 0: the rule off
    finish_early_days: float = Field(ge=0, le=60)  # 0: the rule off; a day and a half, as Rules takes it
    brief: bool
    school: bool = True  # in school (C97): school kinds shown and guessed; off, Tasks and Work tasks instead
    calendars: list[SetupCalendar] = []


class PlateLineInput(Model):
    """A line of what's on your plate, and the day you answered when it was asked about."""

    text: str
    day: Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"] | None = None


class PlateHours(Model):
    wake: str = Field(pattern=r"^\d{2}:\d{2}$")
    bedtime: str = Field(pattern=r"^\d{2}:\d{2}$")
    most: float = Field(gt=0, le=24)  # the most hours of work in a day


class PlateInput(Model):
    lines: list[PlateLineInput]
    hours: PlateHours | None = None  # the first time: setup's answers, with the rest as Friday guessed them


class ImportPersonalInput(Model):
    todos_path: str | None = None  # Todo List's tasks; ~/Documents/Todo List/todos.json when left out
    categories_path: str | None = None  # Chroma's rules; ~/Library/Application Support/Chroma/categories.json


class ChromaColorsInput(Model):
    colors_path: str | None = None  # Chroma's colors; ~/Library/Application Support/Chroma/colors.json


class OtherWay(Model):
    """Another way to plan the same work."""

    weights: dict[str, float]  # each learnable rule's factor
    seed: int  # the search seed it was made with
    summary: str  # how it differs from your plan, in words
    blocks: list[BlockOut]
    hours: float
    sessions: int
    late: dict[str, float]  # title → hours late
    rule_totals: dict[str, int]
    signature: str = ""  # which blocks it has: two ways with the same one are the same way


class OtherWayInput(Model):
    seed: int  # 1, 2, …: each seed weighs the rules differently


class OneWayOut(Model):
    """One way, asked for one at a time so each shows as it comes; None when it came out as your plan."""

    way: OtherWay | None
    tries: int  # seeds worth trying, from 1, for two ways unlike your plan and each other
    wanted: int  # ways to show


class OtherWaysOut(Model):
    current: dict[str, int]  # your plan's cost by rule
    ways: list[OtherWay]


class OtherWayPickInput(Model):
    weights: dict[str, float]
    seed: int = 0
    rule_totals: dict[str, int]  # the way's, as `other_ways` gave them


class AskClaudeInput(Model):
    text: str
    purpose: Literal["anything", "rule"] = "anything"  # a rule the grammar couldn't read: only rule-shaped answers


class ProposedAction(Model):
    """One change Claude proposes, as the command that makes it; nothing runs until you apply it."""

    sentence: str
    command: str
    input: dict[str, Any]
    error: str | None = None  # the command wouldn't take it as written
    # It only adds, moves, repeats or deletes a calendar event: with claude.events_without_asking on, it applies at
    # once.
    event: bool = False


class AskClaudeOut(Model):
    reply: str  # what Claude says, in a sentence or two
    actions: list[ProposedAction]


class EventGoingInput(Model):
    title: str  # an event you go to: never offered to skip again


class EventCategoryInput(Model):
    id: int  # an event; its category is chosen for every event with its title
    category: str | None = None  # a category's name; "" for none; None to let Friday decide again


class CategoryMergeInput(Model):
    name: str  # the category that goes
    into: str  # the one its events join


class EventCalendarInput(Model):
    """An event to another calendar, as Apple Calendar's Calendar row: `calendar` is its id (as new events name it),
    or "" to keep it only in Friday."""

    id: int
    calendar: str


class EventKeepInput(Model):
    id: int  # one occurrence of an optional event (gym on Thursday)
    going: bool = True  # you're going this time, so work keeps off it; False leaves it to Friday again


class EventChoiceInput(Model):
    id: int  # the event (one time of a repeating one)
    choice: Literal["going", "through", "skip"]  # go; work through it (there, working); skip it (not going)


class EventHoldInput(Model):
    id: int  # the event
    task_id: int | None = None  # the task its time is for; None makes it an event like any other again


class EventsInput(Model):
    text: str = ""
    limit: int = 12


class DateInput(Model):
    date: Day | None = None  # a planning date; today when left out


class ReorderInput(Model):
    parent_id: int
    ids: list[int]  # the steps, first to last


class StepAnyTimeInput(Model):
    id: int  # a project's step
    any_time: bool  # True: it doesn't wait for the step above it; False: it does, as steps do


class GoOnWithoutInput(Model):
    id: int  # work with no room before its due: what waits for it goes on without it


class StepWaitsInput(Model):
    id: int  # a project's step
    after: list[int]  # the steps above it in its project it waits for; none: it doesn't wait


class InsightsInput(Model):
    weeks: int = Field(4, ge=1, le=52)


class PeriodInput(Model):
    """The weeks a meals or sleep card's figures and days come from: Insights' period (2, 4 or 12 weeks; 30 Nov)."""

    weeks: int = Field(2, ge=1, le=52)


class WeekNoteInput(Model):
    week: str  # the week's first day
    feel: str | None = None  # how it felt, one of a few words
    notes: str | None = None  # anything to remember; shown at the top of next week's review


class ParseInput(Model):
    text: str
    # What the add box has beside the line, for the length Friday would give it (`guess`): the kind and tag you picked,
    # over the line's (a tag of "" is No tag, picked); its section's tag, under it; and "Friday decides" picked, over a
    # length in the line.
    preset: str | None = None
    area: str | None = None
    section_area: str | None = None
    friday_decides: bool = False


class BlockRef(Model):
    key: str  # T42@2026-10-20T14:00


class WhyOut(Model):
    key: str
    sentence: str
    costs: dict[str, int]
    total: int


class WhyNotInput(Model):
    key: str
    start: str | None = None


class WhyNotOut(Model):
    key: str
    to_start: str | None
    to_end: str | None = None  # where the moved block would end: what's left of one under way is shorter
    wall: str | None
    difference: dict[str, int]
    total: int
    note: str | None = None  # instead of an answer: the block is under way with nothing left to move, or being timed


class PreviewWeightsInput(Model):
    weights: dict[str, float] = {}
    off: list[str] = []
    rules: list[dict[str, Any]] | None = None  # a whole rules list to try in place of yours (changed params too)


class RuleTotalsInput(Model):
    day: Day | None = None


class TriageStep(Model):
    command: str
    input: dict[str, Any]


class TriageOption(Model):
    action: str
    steps: list[TriageStep]  # applying the option runs these commands in order
    late_hours_saved: float
    side_effects: list[str] = []
    skip_title: str | None = None  # an event offered to skip; `event_going` stops offering it


class TriageEvent(Model):
    """An event before the late work's due you could work through ("Pick an event to work through…", 30 Nov)."""

    id: int
    title: str
    start: str  # local
    end: str


class TriageOut(Model):
    late: dict[str, float]  # item title → late hours now
    options: list[TriageOption]
    late_ids: list[int] = []  # the late work, for "Leave it late" (late_accept)
    late_items: list[LateItem] = []  # the same work, each with its id and due, as status has it
    no_less_late: bool = False  # proven that no plan is less late (engine/least.py); False when it can't be told
    # Work the plan plans after its due or has no room for without calling it late (soft dues, and work steps wait
    # behind): the Plan page and the Inbox send you here about it too, so it's named here, never "Everything fits".
    slipping: list[LateItem] = []
    events: list[TriageEvent] = []  # events before its due that keep work off, soonest first


class LightenInput(Model):
    """Days that hold more than your usual: a week from its first day, or one day."""

    start: Day
    days: int = Field(7, ge=1, le=7)  # 7, a week; 1, a day


class LightenOption(Model):
    action: str
    steps: list[TriageStep]  # applying the option runs these commands in order
    hours_moved: float  # the hours it takes out of those days
    side_effects: list[str] = []


class LightenOut(Model):
    options: list[LightenOption]


class LogListInput(Model):
    limit: int = 20
    item_id: int | None = None  # only commands naming this item


class FitsInput(Model):
    minutes: int | None = None  # the gap; until the next block when left out
    start: str | None = None  # where the gap begins, a local time; now when left out


class CalendarInput(Model):
    start: str | None = None  # a local date; today when left out
    days: int = Field(7, ge=1, le=42)  # six weeks: the month view


class LoadInput(Model):
    weeks: int = Field(12, ge=1, le=52)


class TemplateApplyInput(Model):
    """A project from a template: a parent item with one child per step, each after the one before."""

    template: str
    title: str
    hours: float = Field(gt=0)  # the whole project; steps get their share
    due: str | None = None
    release: str | None = None
    area: str | None = None


class TemplateSaveInput(Model):
    name: str
    project_id: int  # its children, in order, become the steps


class SettleInput(Model):
    """A past block settled before the review: done, partly or not done."""

    block_key: str
    status: Literal["done", "partial", "not_done"] = "done"
    share: float = 1.0
    until: str | None = None  # local: the block as the calendar showed it, pieces joined, to here


class CompareAnswerInput(Model):
    id: int  # the comparison
    answer: Literal["a", "b", "skip"]


class ProposalAnswerInput(Model):
    """Yes or no to a proposed rule (`kind` "rule") or to a wall question (`kind` "wall": yes keeps it hard)."""

    kind: Literal["rule", "wall"]
    name: str  # the template (`fri_sat:late:any`) or the rule
    yes: bool


class CheckinInput(Model):
    state: Literal["tired", "normal", "motivated"]


class VersionInput(Model):
    version: int


class ResetInput(Model):
    module: Literal["weights", "state", "proposals", "durations", "energy", "all"] = "all"


class LearnOrderInput(Model):
    first: str
    then: str
    use: bool  # plan `first` ahead of `then` from now (kind_order), or don't offer it again


class LearnModuleInput(Model):
    module: Literal["durations", "energy"]
    use: bool


class SourceInput(Model):
    """A calendar feed (`ics`, with `url`). Feeds can also be listed in `friday.toml`."""

    kind: Literal["ics"] = "ics"
    name: str
    url: str
    trusted: bool = False
    service: str | None = None  # the service it's from, as the gallery's box for it adds it (integrations/links.py)


class SourceEditInput(Model):
    id: int
    name: str | None = None
    url: str | None = None
    trusted: bool | None = None
    enabled: bool | None = None


class SourceRemoveInput(Model):
    id: int
    forget: bool = False  # also delete what it brought in (its raw inputs, and the suggestions you haven't accepted)


class DocumentInput(Model):
    """A document to read for tasks: a syllabus, a handout, a screenshot. Text, or base64 for a PDF or image."""

    name: str
    media_type: str = "text/plain"  # text/plain, text/html (read as its text), application/pdf, image/png, image/jpeg
    content: str


class GoogleClientInput(Model):
    """The OAuth client JSON downloaded from Google Cloud (a Desktop app's), as text."""

    content: str


class GoogleConnectInput(Model):
    """Which account to sign in: none to add one (Google's page asks which), or one already connected to sign it in
    again (to allow Gmail, or when its sign-in expired); `tasks` asks for Google Tasks too (C110)."""

    account: str | None = None
    tasks: bool = False


class GoogleTasksInput(Model):
    account: str  # a Google account that allowed Tasks


class GoogleAccountInput(Model):
    account: str  # a connected account's address


class SuggestionInput(Model):
    id: int
    edits: dict[str, Any] = {}  # fields to change before accepting


class RepeatBatch(Model):
    batch: str  # a repeating calendar event waiting to come in: "repeat:<its id>"


class BatchInput(Model):
    batch: str
    edits: dict[str, Any] = {}  # applied to every suggestion in it: a repeating event's kind or tag, say


class BatchOut(Changed):
    """A batch accepted: which of it couldn't be, still in your Inbox (`message` says why)."""

    waiting: list[int] = []


class AskInput(Model):
    text: str


class GmailAppInput(Model):
    """A Gmail address and its app password (16 letters, spaces allowed), kept in secrets.toml, never sent back;
    an empty password forgets the address."""

    address: str = Field(max_length=320)
    password: str = Field("", max_length=100)


class AiKeyInput(Model):
    """An AI service's key, kept in secrets.toml (never in settings, never sent back); "" forgets it."""

    provider: Literal["claude", "openai", "gemini", "grok", "muse", "compatible"]
    key: str = Field(max_length=500)


class AiModelsInput(Model):
    """Whose models to list: a provider (and the address you gave, for another service), chosen or not yet."""

    provider: Literal["claude", "openai", "gemini", "grok", "muse", "compatible", "local"]
    base_url: str | None = None


class LocalModelInput(Model):
    """An open model for Ollama to run on this Mac, by its name ("llama3.2:3b", "nate/instinct")."""

    name: str = Field(min_length=1, max_length=120)


class TokenInput(Model):
    name: str = Field(min_length=1, max_length=40)
    scope: Literal["read", "read-write"] = "read"


class TokenRef(Model):
    name: str


class TokenMade(Model):
    name: str
    scope: str
    token: str  # shown this once


class RuleTextInput(Model):
    text: str = ""
    overrides: str = "{}"  # JSON: Reading fields you set yourself (a query string can't carry a mapping)
    editing: str = ""  # the rule this reading would replace, when you're editing one (it isn't compared with itself)


class PhoneSetInput(Model):
    on: bool


class PhoneRef(Model):
    id: str


class EventModeInput(Model):
    title: str


class EventOptionalInput(Model):
    """Whether work may take an event's time (its editor's "Can work take its time?")."""

    title: str
    mode: Literal["kept", "optional", "ahead"]


class RuleAddInput(Model):
    text: str = ""
    overrides: dict[str, Any] = {}  # Reading fields you set yourself: subject, rel, at, until, days, amount, event
    strength: Literal["Prefer", "Strongly", "Always"] = "Prefer"


class RuleSetInput(Model):
    name: str
    strength: Literal["Prefer", "Strongly", "Always"] | None = None
    enabled: bool | None = None


class RuleRef(Model):
    name: str


class RuleEditInput(Model):
    """A rule changed where it stands: your words and Friday's reading of them (with your corrections), or a built-in
    rule's number; and its strength."""

    name: str
    text: str | None = None  # new words, for a rule of yours; None keeps them
    overrides: dict[str, Any] = {}  # Reading fields you set yourself, as rule_add takes them
    strength: Literal["Prefer", "Strongly", "Always"] | None = None
    number: float | None = None  # a built-in rule's number: its hours, days or minutes


class MailLogInput(Model):
    limit: int = Field(60, ge=1, le=500)


class RepeatPick(Model):
    batch: str  # "repeat:<event id>", as calendar_repeats lists it
    area: str | None = None  # the tag its occurrences get, "" for none; not given, the one Friday reads from its title
    kind: str | None = None  # instead of the kind Friday read


class RepeatsImportInput(Model):
    repeats: list[RepeatPick] = Field(min_length=1)


class CalendarSetInput(Model):
    id: str  # the Google calendar's id, or the Mac's with `mac`
    mac: bool = False  # one of the Mac's calendars, which the Mac app feeds in
    on: bool | None = None
    kind: str | None = None  # a kind's name, or "auto" to decide per event
    trusted: bool | None = None  # its events skip the inbox
    editable: bool | None = None  # changes made in Friday are saved back to it


class RuleWinInput(Model):
    """Your answer to "Which should win?": `winner` beats `loser` whenever they clash."""

    winner: str
    loser: str


class MacCalendar(Model):
    """One of the Mac's calendars, as EventKit lists it."""

    id: str  # EventKit's calendarIdentifier
    name: str
    account: str = ""  # the account it belongs to: iCloud, an email address, On My Mac
    type: Literal["local", "caldav", "exchange", "subscription", "birthday", "other"] = "other"
    color: str | None = None  # "#rrggbb"
    writable: bool = False
    unread: bool = False  # listed but not read this time (Linux/calendars.py): what Friday has of it stays


class MacEvent(Model):
    """One occurrence of an event on the Mac: timed with an offset ("2026-10-23T09:00:00-04:00"), or whole days with
    the end the day after the last ("2026-10-23" to "2026-10-24"), as Google gives them."""

    id: str  # unique per occurrence
    calendar: str  # its calendar's id
    title: str = ""
    start: str
    end: str
    all_day: bool = False
    series: str | None = None  # the repeating event it is an occurrence of
    rule: str | None = None  # its repeat, as an RRULE ("FREQ=YEARLY"): Calendar's own, as Google gives its with them
    series_start: str | None = None  # the repeat's first time, as start is written: where its rule counts from
    zone: str | None = None  # whose clock the repeat keeps ("Asia/Tokyo"); none: the time wherever you are
    free: bool = False  # shown as free (availability)
    declined: bool = False  # you declined the invitation
    guests: int = Field(0, ge=0)  # people invited, without you or a room (24 Dec); what it has stays in its account
    call: bool = False  # its link is a video call's
    location: str = ""  # where it is, as Calendar has it
    # its first alarm, minutes before it starts; none: no alarm (21 Dec); a whole day's may be after its midnight
    # (-540: 9am on the day)
    alert_min: int | None = Field(None, gt=-24 * 60)


class MacWriteStartInput(Model):
    """A change to one of the Mac's events (`mac_writes`) the Mac app is about to make."""

    id: int


class MacWrittenInput(Model):
    """What the Mac app made of a change to one of the Mac's events (`mac_writes`)."""

    id: int  # the change's id
    ok: bool
    error: str | None = None  # why not, when it couldn't
    gone: bool = False  # the event wasn't on its calendar any more
    later: bool = False  # not made, for now: its calendar can't be reached (Friday for Linux); asked for again
    notes: str | None = None  # its description there, when it was deleted to be made elsewhere (`moving`)
    event: MacEvent | None = None  # the event as it is after the change (its id moves with a one-off event's start)


class MacSyncInput(Model):
    """What the Mac app sees on the Mac's calendars, between `since` and `until` (times with an offset)."""

    calendars: list[MacCalendar]
    events: list[MacEvent]
    since: str
    until: str


class KindAddInput(Model):
    name: str
    like: str  # the kind it starts as a copy of


class KindRemoveInput(Model):
    name: str
    move_to: str  # where its items, series and settings go


class MergeGroup(Model):
    keep: int  # the copy that stays, with the others' time logged moved onto it
    drop: list[int]


class MergeInput(Model):
    groups: list[MergeGroup]


class ItemIds(Model):
    ids: list[int]


class ReviewedInput(Model):
    ids: list[int]
    keep: bool = True  # False takes them off your list (your calendar keeps its event)


# Integrations (C96: Todoist and the others; commands/integrations.py)
Arrival = Literal["inbox_first", "straight", "inbox"]


class ConnectInput(Model):
    kind: str
    token: str
    fields: dict[str, str] = {}  # what else the service needs, by name (Jira: your site and email)


class ArrivalInput(Model):
    id: int
    arrival: Arrival


class DisconnectInput(Model):
    id: int
    keep: bool  # what it brought in stays in Friday, or is dropped from it (nothing changes in the service)


class MacPlanBlock(Model):
    key: str  # the block's own key: the same block keeps its event
    title: str
    start: str  # RFC 3339, UTC; a break's: its first day's midnight, in your zone
    end: str
    tentative: bool
    all_day: bool = False  # a break, one all-day event over its days (19 Nov)


class MacPlanOut(Model):
    """The plan for the Mac app's "Friday" calendar (C113): whether it's wanted, which plan, and its blocks."""

    wanted: bool
    name: str = "Friday"
    plan: int | None = None
    blocks: list[MacPlanBlock] = []
    problem: str | None = None  # why the calendar isn't there, as the Mac app last said (23 Dec); none: nothing wrong


class MacPlanReport(Model):
    """From Friday's Mac app: why it can't keep the "Friday" calendar (macOS said no, no account takes one), in words;
    none once it can."""

    problem: str | None = Field(None, max_length=300)


class SignInInput(Model):
    kind: str
    origin: str  # the page's own address (http://127.0.0.1:<port>), where the service sends your browser back
    fields: dict[str, str] = {}


class SignInOut(Model):
    url: str  # the service's sign-in page


class TokenPageInput(Model):
    kind: str


class TokenPageOut(Model):
    url: str | None  # the service's page that gives you a token for Friday; None: not ready in this copy of Friday
    ready: bool = True  # this copy of Friday can connect it (Friday's app is registered there)


class ListsInput(Model):
    id: int  # the integration


class TodoListOut(Model):
    """One of a service's to-do lists (Notion's databases), as its box shows it."""

    id: str
    name: str
    on: bool  # read now
    team: bool  # a team's (a person column): only what's assigned to you is read
    made: int  # open to-dos it brought into Friday


class ListSetInput(Model):
    id: int  # the integration
    list: str
    on: bool
    keep: bool = True  # switched off: what it brought in stays in Friday (no longer kept in step), or is dropped


class Connected(Model):
    id: int
    kind: str
    name: str
    arrival: Arrival
    two_way: bool
    last_sync: str | None
    last_error: str | None
    made: int  # open to-dos it brought in
    waiting: int = 0  # its to-dos waiting in your Inbox to be accepted
    lists: bool = False  # it has lists to choose from (Notion's databases): integration_lists
    off_removes: bool = False  # a list switched off takes its to-dos out of Friday at once, without asking
    reading: bool = False  # connected, its first read not done yet (and nothing wrong): the box shows a spinner
    signs_in: bool = False  # connected by signing in on the service's page (integration_sign_in), not a token
    needs_sign_in: bool = False  # its token is gone (a disconnect undone, 24 Nov): sign in again to read it


class ConnectOutput(Model):
    message: str
    source: Connected


class MailAppInput(Model):
    """A mailbox read by app password (C99): iCloud Mail, Yahoo, Fastmail, or another IMAP server (`host`)."""

    provider: Literal["icloud", "yahoo", "fastmail", "other"]
    address: str
    password: str  # never logged; kept only in secrets.toml
    host: str | None = None  # Other mail's IMAP server


class MailAppForgetInput(Model):
    address: str


class MailAppAccount(Model):
    provider: str
    name: str  # "iCloud Mail"
    address: str
    last_sync: str | None = None  # when Friday last read it, or tried to; local
    last_error: str | None = None  # why it couldn't, in words


# Apple Reminders, through the Mac app (C100; integrations/reminders.py)
class MacReminder(Model):
    id: str  # EventKit's calendarItemIdentifier
    title: str
    notes: str = ""
    # "2026-11-20" (a whole day), "2026-11-20T17:00:00-05:00", or "2026-11-20T17:00": 5pm wherever you are
    due: str | None = None
    list: str = ""
    list_id: str = ""  # its list's EventKit calendarIdentifier (none from Things, or a Mac app before 13 Nov)
    url: str | None = None
    completed: bool = False
    when: str | None = None  # Things: the day you meant to do it ("When"), beside its deadline (`due`)


class MacList(Model):
    """One of your lists in Reminders: EventKit's calendarIdentifier, which stays when the list is renamed."""

    id: str
    title: str


MacKind = Literal["reminders", "things"]


class TakenKey(Model):
    key: str  # the keys it tried, as Settings keeps them ("ctrl+Space")
    why: str


class ShortcutsReport(Model):
    """The keys from any app the Mac app couldn't take, by action ("ask_claude"): which keys, and why in its words
    (your Mac uses them, and for what; or another app does). None: all taken."""

    taken: dict[Literal["open", "new_event", "ask_claude"], TakenKey] = {}


class PhoneLinkReport(Model):
    """How the link to your iPhone is going, from Friday's Mac app (C145): `linked` (a round went through iCloud),
    `unlinked` (it can't link, `said` says why) or `failed` (a round didn't go through, `said` says why)."""

    state: Literal["linked", "unlinked", "failed"]
    said: str | None = Field(None, max_length=300)


class RemindersSyncInput(Model):
    """Your open to-dos in an app on this Mac (Apple Reminders, Things), from Friday's Mac app; or `denied` when macOS
    didn't let it read them, `missing` when the app isn't on this Mac, `failed` when it didn't answer."""

    kind: MacKind = "reminders"
    reminders: list[MacReminder] = []
    lists: list[MacList | str] = []  # Reminders' lists with their ids; Things' (and an older Mac app's) by title
    denied: bool = False
    missing: bool = False
    failed: bool = False


class MacAppInput(Model):
    kind: MacKind = "reminders"


class ReminderJob(Model):
    id: int
    external_id: str
    op: Literal["done", "reopen"]


class ReminderWritesOut(Model):
    wanted: bool  # Reminders is connected: the Mac app reads them (asking macOS first) and sends these
    unread: bool = False  # connected, and Friday has no reading of them (connected again): the Mac app sends them all
    jobs: list[ReminderJob] = []
    # what kept the Mac app from reading it, as its box says it now; the Mac app says it again when it isn't this
    problem: Literal["denied", "missing", "failed"] | None = None


class ReminderWrittenInput(Model):
    id: int
    ok: bool
    error: str | None = None


class OngoingAddInput(Model):
    title: str = Field(min_length=1)
    hours_per_week: float = Field(gt=0, le=60)
    area: str | None = None
    carry: float = Field(0.5, ge=0, le=1)  # how much of a short week comes into the next: none, half, all


class OngoingSetInput(Model):
    id: int  # the repeat's id
    title: str | None = None
    area: str | None = None  # its tag, made when new; "" for none
    hours_per_week: float | None = Field(None, gt=0, le=60)
    carry: float | None = Field(None, ge=0, le=1)
    rhythm_days: int | None = Field(None, ge=0, le=7)  # days a week to touch it; 0, whenever it fits
    priority: int | None = Field(None, ge=1, le=5)  # 1 lowest to 5 highest; 3 is the pace as it is
    paused_until: str | None = None  # a date to pause it until; "resume" until you resume it; "" resumes now


class ProjectRef(Model):
    id: int  # the project's item id


class ProjectSetInput(Model):
    id: int  # the project's item id
    pacing: Literal["front", "linear", "back", "kind"] | None = None  # "kind": as its kind is paced
    early_days: float | None = Field(None, ge=0, le=30)  # aim to finish this many days before its due; 0 for none


class PauseIn(Model):
    """What a break pauses (core/settings.py `Pause`)."""

    repeating: Literal["all", "only"] = "all"
    calendars: list[str] = []
    series_kept: list[int] = []
    series_paused: list[int] = []
    tags: list[str] = []


class VacationAddInput(Model):
    """A break: its days, Off or Light, and anything it sets for itself (else your defaults, Settings → Breaks)."""

    name: str | None = Field(None, max_length=80)
    start: calendar_date
    end: calendar_date
    mode: Literal["off", "light"] = "light"
    work_min: int | None = Field(None, ge=15, le=1440)  # Light: about this much work a day
    pause: PauseIn | None = None
    plan_meals: bool | None = None
    plan_repeating: bool | None = None
    keep_sleep: bool | None = None
    count_meals: bool | None = None  # its meals count toward what's usual (30 Nov)
    count_sleep: bool | None = None


class VacationEditInput(Model):
    """What changes; `defaults` names what goes back to following your defaults (work_min, pause, plan_meals,
    plan_repeating, keep_sleep)."""

    id: int
    name: str | None = Field(None, max_length=80)
    start: calendar_date | None = None
    end: calendar_date | None = None
    mode: Literal["off", "light"] | None = None
    work_min: int | None = Field(None, ge=15, le=1440)
    pause: PauseIn | None = None
    plan_meals: bool | None = None
    plan_repeating: bool | None = None
    keep_sleep: bool | None = None
    count_meals: bool | None = None
    count_sleep: bool | None = None
    defaults: list[
        Literal["work_min", "pause", "plan_meals", "plan_repeating", "keep_sleep", "count_meals", "count_sleep"]
    ] = []


class VacationOut(Model):
    id: int
    name: str
    start: str
    end: str
    days: int
    mode: Literal["off", "light"]
    work_min: int  # Light: about this much work a day
    pause: PauseIn
    plan_meals: bool
    plan_repeating: bool  # repeating tasks (errands, chores) on its days
    keep_sleep: bool
    count_meals: bool = False  # its meals count toward what's usual (30 Nov)
    count_sleep: bool = False
    own: list[str]  # what this break set itself; the rest follows your defaults


class VacationResult(Model):
    vacation: VacationOut
    message: str


class VacationsOut(Model):
    vacations: list[VacationOut]


class VacationTickInput(Model):
    date: calendar_date
    item_id: int
    ticked: bool = True


class BreakSuggestionInput(Model):
    """A suggested break (an Inbox decision, `break:<first>:<last>`): taken, it's added; not, it isn't asked again."""

    key: str
    take: bool = True


class VacationDayInput(Model):
    date: calendar_date


class ExamFocusForInput(Model):
    """An exam's name, to say what your exam focus rule gives an exam so named (query exam_focus_for)."""

    title: str


class TipInput(Model):
    id: str
    closed: bool = False  # closed with ×: that tip doesn't come back
