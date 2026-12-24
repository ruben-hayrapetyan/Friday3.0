"""Response types shared by commands, the server and the CLI. Times are local `YYYY-MM-DDTHH:MM`; lengths minutes."""

from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ItemFields(Model):
    """Item fields as the API speaks them. Every field is optional so `edit` can send only what changes."""

    title: str | None = None
    notes: str | None = None
    preset: str | None = None
    area: str | None = None
    tags: list[str] | None = None
    parent_id: int | None = None
    when: Literal["fixed", "window", "anytime"] | None = None
    start: str | None = None
    end: str | None = None
    release: str | None = None
    due: str | None = None
    amount: Literal["fixed", "elastic", "target", "open"] | None = None
    duration_min: int | None = None  # null: Friday decides, from what you timed (DESIGN §6.6)
    min_min: int | None = None
    ideal_min: int | None = None
    max_min: int | None = None
    target_min: int | None = None
    cap_min: int | None = None
    daily_ceiling_min: int | None = None
    shape: Literal["one_sitting", "split"] | None = None
    min_chunk_min: int | None = None
    max_chunk_min: int | None = None
    chunk_cost: float | None = None
    firmness: Literal["hard", "soft", "none"] | None = None
    importance: int | None = None
    neglect_carry: float | None = None
    energy: Literal["deep", "light", "physical", "social"] | None = None
    location: str | None = None
    # an event's alert, minutes before it starts; null, none (21 Dec); below 0, after a whole day's midnight (-540: 9am)
    alert_min: int | None = Field(None, gt=-24 * 60)
    color: str | None = None
    certainty: Literal["planned", "tentative"] | None = None
    event_kind: str | None = None
    blocks_time: bool | None = None
    free: bool | None = None
    long_term: bool | None = None
    expires: bool | None = None
    background: bool | None = None  # runs by itself once started: only its first quarter hour needs you
    buffer_before_min: int | None = None
    buffer_after_min: int | None = None


class ItemOut(Model):
    id: int
    title: str
    of: str | None = None  # the project it's a step of, or the exam it's prep for (commands/owners.py)
    preset: str | None
    area: str | None
    tags: list[str]
    parent_id: int | None
    when: str
    start: str | None
    end: str | None
    release: str | None
    due: str | None
    amount: str
    # How long it takes in all. A length of Friday's under way moves with the time so far and how much is done of it
    # (planner/progress.py `stand`), so it's always `done_min` and what's left; one you typed stays as you typed it.
    duration_min: int | None
    firmness: str
    importance: int
    energy: str | None
    shape: str
    color: str | None = None
    notes: str = ""
    long_term: bool = False
    background: bool = False  # runs by itself once started: other work is planned on top of it
    expires: bool | None = None  # your own say on pointless-if-late; None follows the kinds in settings
    pointless_late: bool = False  # what's in effect: never planned after its due (exam prep: its exam, if later)
    fading_late: bool = False  # matters less the longer it's overdue (settings `fading_late`)
    cushion: float = 1.0  # how far over you consistently run on work like this; the plan reserves that much more
    calendar: str | None = None  # the calendar an event came from
    calendar_color: str | None = None  # its pigment, set in Settings → Calendars
    saves_to_calendar: bool = False  # changes made here are saved back to its calendar
    calendar_repeat: bool = False  # one of a calendar's own repeats: Delete asks whether it goes there too
    category: str | None = None  # its category (commands/categories.py)
    category_color: str | None = None
    category_by: str | None = None  # who said: "you", "always" (your words), "similar" (its clues), "claude"
    category_like: str | None = None  # the event it's like, when its clues decided
    category_hint: str | None = None  # the clues' unsure guess, offered on the card and not painted
    chroma_color: str | None = None  # the pigment Chroma showed it in, before your own or its category's
    blocks_time: bool | None = None  # an event: whether work keeps off its time (an all-day one's doesn't, as a rule)
    left_out: str | None = None  # why it doesn't count as busy: calendar, reminder, free, filtered, skipped or through
    filtered: bool = False  # the categories' filter hides it (office hours), when you hide what it hides
    # On a calendar you hid (planner/hidden.py): its name. Shown in the plan only while you switch it on under Show;
    # left out of every other answer.
    hidden_calendar: str | None = None
    # An optional event (gym, climbing club) the plan gives to work, with the work that takes it: you're skipping it,
    # and the calendar says so rather than draw the work over it (plan query). `going`: you said you'd go this time.
    gives_way_to: str | None = None
    optional: bool = False
    going: bool = False
    holds: dict[str, Any] | None = None  # an event whose time is for a task: {id, title} (`event_hold`)
    certainty: str
    event_kind: str | None = None
    status: str
    series_id: int | None
    # The day its repeat has it on, whatever day you moved it to: "from this one on" starts there (24 Dec)
    occurrence_date: str | None = None
    done_min: int  # recorded progress
    remaining_min: int | None  # None for open items
    share: float | None = None  # how much of it is done, 0 to 1, as you said and moved on by what you did since
    timed_min: int = 0  # of `done_min`, what was really timed or logged
    length_range: list[int] | None = None  # a length of Friday's: two times in three it takes between these minutes
    # While a length of Friday's is being timed: what will be left after each further quarter hour of this sitting
    # (minutes, the first as it began). Past the guess it's never nothing, so don't count `remaining_min` down.
    left_after: list[float] | None = None
    estimate: dict[str, Any] | None = None
    guess_min: int | None = None  # Friday's own guess at its length, beside yours when you gave one
    length_by: Literal["you", "friday"] | None = None  # whose length; edit it with null: Friday decides
    buffer_before_min: int | None = None  # an event's gap, or a task's time to get there
    buffer_after_min: int | None = None  # and to get back
    location: str | None = None  # where an event is: its calendar's, or what you typed
    alert_min: int | None = None  # an event's alert: minutes before it starts; none, no alert (21 Dec)
    waiting_on: list[int] = []  # unfinished items this one depends on (filled by the `items` query)


class BlockOut(Model):
    key: str  # T42@2026-10-20T14:00
    item_id: int
    title: str
    area: str | None = None
    preset: str | None = None  # its kind: work with no tag wears its kind's paint
    estimated: bool = False  # the item's length is Friday's estimate, drawn with a `~`
    start: str
    end: str
    pinned: Literal["preferred", "locked"] | None = None
    tentative: bool = False
    fixed: bool = False  # a class or event at a set time, not planned work
    cost: dict[str, int] = {}
    # A past block, what became of it: done (finished, marked done, or counted done while unmarked blocks count),
    # timed (a timer sitting covers it: the sitting shows instead), missed (not done: Friday plans it again), gone
    # (the item was deleted or skipped). None for what's still ahead.
    state: Literal["done", "timed", "missed", "gone"] | None = None
    background: bool = False  # it runs by itself: its first quarter hour needs you, other work goes on top of the rest


class LateChange(Model):
    """Hard work a plan finishes after its due; two can share a name, so each is told apart by its item (23 Dec)."""

    item_id: int
    title: str  # with whose it is: "Prep: Bio project"
    hours: float
    before: float | None = None  # in a full preview, how late it was without the change (0: on time)


class ChangeOut(Model):
    added: list[BlockOut] = []
    moved: list[dict[str, Any]] = []
    removed: list[BlockOut] = []
    inputs: list[dict[str, Any]] = []
    rule_totals_before: dict[str, int] = {}
    rule_totals_after: dict[str, int] = {}
    notices: list[str] = []
    late_hours: dict[str, float] = {}  # hard work finishing after its due, by title
    # a full preview: the same without the change, so what it makes later shows apart from what was late already
    late_hours_before: dict[str, float] | None = None
    late: list[LateChange] = []  # the same, item by item


class CommandResult(Model):
    command_id: int | None  # None for queries and previews
    result: Any
    provisional: list[BlockOut] | None = None  # the executor's quick placement, drawn as ghosts
    changes: ChangeOut | None = None  # preview "full": what a warm solve would change
    preview: bool = False
    repeated: bool = False  # an idempotency key matched an earlier run
    # The plan generation this change made: the plan view has seen it once its `generation` is this or later.
    generation: int | None = None
    # What the quick placement needs, when it's made after the answer (server/placer.py): the generation, the items
    # changed, and the span a dragged block left, by item.
    _placing: tuple[int, set[int], dict[int, list[tuple[int, int]]]] | None = PrivateAttr(default=None)


class Empty(Model):
    pass


@dataclass(frozen=True)
class Verb:
    """One registry entry as the CLI sees it (the list is generated into `api/verbs.py`)."""

    method: str
    path: str
    input: type[BaseModel]
    mutates: bool
    affects_plan: bool
    summary: str


class WaitingStep(Model):
    id: int
    title: str
    # why it waits (planner/build.Dependency.why): "step", "yours", "part", "spacing", or "short_term" (your Short term
    # before long term holding long-term work back: not a step of it, 4 Dec)
    why: str = "step"


class LateItem(Model):
    item_id: int
    title: str
    due: str | None  # local
    hours: float  # how late the plan finishes it (0 when it isn't planned)
    planned: bool = True  # False: no time for it in the plan at all
    waiting: list[WaitingStep] = []  # steps of its project that wait for it, unplanned while it has no room (19 Nov)
    waits_for: str | None = None  # the work with no room it waits for, by name, when that's why it's late (1 Dec)
