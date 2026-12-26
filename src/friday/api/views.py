"""Answers of the queries (DESIGN §9.3): plan, now, status, the calendar and the rest. Inputs are in `commands.py`."""

from typing import Any, Literal

from friday.api.commands import TimerOut
from friday.api.types import BlockOut, ItemOut, LateItem, Model
from friday.core.settings import Look, TodoView, Weekday


class PlanOut(Model):
    plan_id: int | None
    blocks: list[BlockOut]
    fixed: list[ItemOut]
    day_hours: dict[str, float]
    provisional: bool = False
    generation: int = 0  # the changes the blocks have seen: a change whose `generation` is this or less is in them
    sessions: list[BlockOut] = []  # what you timed in the range, when you did it (keys S<id>@<start>)
    paused: list[int] = []  # events a break pauses: drawn paused, their time free


class GuessOut(Model):
    """How long Friday would say a to-do takes now, and where that comes from (estimate/durations.py `Guess`)."""

    minutes: int
    detail: dict[str, Any]


class ItemDetail(Model):
    item: ItemOut
    guess: GuessOut | None = None  # what "Friday decides" (a length of null) would set
    blocks: list[BlockOut]  # a project's: its steps'
    progress: list[dict[str, Any]]
    depends_on: list[dict[str, Any]]
    note: str | None = None  # with no time: why, in the plan's words ("No room before its due", "Waits for …")
    cut: str | None = None  # exam prep your rule cut with every exam's: "Cut to 27 h of 60 h: your rule cuts …"
    # A length of Friday's under way: the minutes left if you said now that so much is done, for each twentieth of it
    # (`progress`), as the bar shows while you move it. None: one of yours, which counts down from what you typed.
    left_if: list[int] | None = None
    # What an event's calendar has of it that another service's can't take along ("Its 3 guests and video call stay
    # behind"), and the calendars it goes to whole (24 Dec: commands/moving.stays_behind)
    stays_behind: str | None = None
    whole_to: list[str] = []


class ParseOutput(Model):
    fields: dict[str, Any]
    spans: list[dict[str, Any]]
    warnings: list[str]
    guess: GuessOut | None = None  # the length it gets when you say none, as adding it decides


class PlateLineOut(Model):
    """How a line of what's on your plate reads (commands/plate.py)."""

    kind: Literal["every", "once", "plan"]  # every week, on a day, or work Friday finds the time for
    title: str
    doubt: str | None = None  # a question only you can answer, before it can be added
    days: list[int] = []  # 0: Monday
    date: str | None = None  # the day, or the first of them
    start: str | None = None
    end: str | None = None
    due: str | None = None
    minutes: int | None = None
    guessed: bool = False  # the length is Friday's guess


class Swap(Model):
    item_id: int
    title: str
    minutes: int
    price: int
    slack_hours: float | None


class Alert(Model):
    item_id: int
    title: str
    kind: str
    latest_start: str


class NowOut(Model):
    current: BlockOut | None
    current_source: str
    timer_minutes: int = 0
    next: BlockOut | None
    swaps: list[Swap]
    alerts: list[Alert]
    fits: list[Swap]
    gap_minutes: int
    free_until: str | None = None  # when the free time ends: `next`'s start, or a hidden calendar's busy time before it
    then_same: bool = False  # timing what's also planned next: `next` is the next other thing


class ReviewOut(Model):
    date: str
    reviewed: bool
    blocks: list[BlockOut]
    sessions: list[dict[str, Any]]
    finished: list[ItemOut]  # remaining reached 0: confirm with `done`
    settled: dict[str, int] = {}  # block key → minutes already answered (by `settle` or an earlier review)
    sleep: list["SleepAsk"] = []  # tracked sleep: the taps that day is missing, to add or skip
    gaps: list["ReviewGap"] = []  # what to answer, by task (`review_task`), then what you said


class ReviewGap(Model):
    """A task's time that day Friday can't account for (27 Oct: Review asks "only the gaps, by task"): blocks that
    ended without a timer running, an answer, or the task checked off. Once answered, what you said."""

    item_id: int
    title: str
    planned_min: int  # the blocks' minutes
    spans: list[list[str]]  # each block's [start, end], local
    blocks: list[str]  # their keys
    due: str | None = None
    last: bool = False  # no time planned for it after these: "Finished it" is the likely answer
    answer: Literal["done", "partial", "not_done"] | None = None  # what you said, once you have
    done_min: int | None = None  # how much of `planned_min` that was
    finished: bool = False  # the task is checked off


class SleepAsk(Model):
    kind: Literal["up", "ready", "done", "bed"]
    date: str  # the day the review is of
    at: str  # a local time to start from: your usual one
    question: str


class PacesOut(Model):
    default: str
    paces: dict[str, dict[str, float]]
    now_label: str
    now_dials: dict[str, float]
    period_end: str | None


class Decision(Model):
    """Something only you can decide, waiting in the Inbox (27 Oct: "decisions but in the inbox with a notification
    symbol"): a lock that makes work late (`resolve`), or work that will be late (the options, or `late_accept`)."""

    key: str  # "lock:-1509", "late", "learned:sleep:mon,tue"
    kind: Literal["lock", "late", "learned", "break", "length"]  # length: how long a to-do is, when it matters
    title: str
    detail: str
    pin_id: int | None = None  # a lock: the pin (an event's hold is the event's id, negative)
    item_id: int | None = None  # a lock: what it holds
    start: str | None = None  # a lock: when, local; a break: its first day
    end: str | None = None  # a break: its last day
    name: str | None = None  # a break: what it would be called
    hours: float = 0  # how much later the work it's about is
    items: list[LateItem] = []  # late work: what will be late
    # length: its answers. learned: what Friday learned against a rule of yours (commands/conflicts.py), its answers,
    # and which side Friday would change: the rule, or what it learned
    options: list["DecisionOption"] = []
    update: Literal["rule", "learned"] | None = None
    # where it comes from, as an email shows what it answers (23 Nov): "Your rule", "What Friday saw"
    evidence: list["EvidenceLine"] = []


class EvidenceLine(Model):
    label: str
    text: str


class DecisionOption(Model):
    id: str
    label: str
    detail: str
    recommended: bool = False


class StatusOut(Model):
    demo: bool = False  # `fridayd demo`: made-up sample data, said on every page
    # this server's process, the Mac app build that started it (none: started by hand) and whether that app is gone,
    # so a Mac app finding a server left over from another build stops it instead of using it (10 Nov)
    server_pid: int = 0
    server_build: str | None = None
    server_orphan: bool = False
    # Friday for Linux (FRIDAY_APP_HOST=linux, H251): Friday's server in the browser, no Mac app around it,
    # so the page offers nothing only the Mac app does (the Mac's calendars, Reminders, Things, the iPhone's plan)
    host: Literal["linux", "page"] | None = None
    devices: bool = False  # whether your other devices can be in step with this one (Settings → Devices)
    removed: str | None = None  # you removed this one on the device called that, and all Friday had here was erased
    # how the desktop's own calendars stand there (Linux/calendars.py): read; "package", the desktop has them and lacks
    # the library Friday reads them with; none; failed, their reader broke; None until it's said, and on a Mac
    desktop_calendars: Literal["reading", "package", "none", "failed"] | None = None
    data_dir: str = ""  # the folder its data is kept in, your home as "~"
    generation: int
    plan_id: int | None
    plan_generation: int | None
    timer: TimerOut | None
    alongside: list[TimerOut] = []  # the other things being timed at once, in the order started
    settings_version: int
    ready: bool  # timezone and sleep are set
    notices: list[str]
    problems: list[str] = []  # the server's banners: a failing worker, plugins that didn't load
    decisions: list[Decision] = []  # waiting in the Inbox, most pressing first
    config_keys: list[str] = []  # settings friday.toml sets: read-only in the app
    suggestions: int = 0  # waiting in the inbox (repeating calendar events wait in Settings → Repeating)
    late: dict[str, float] = {}  # hard work the plan finishes after its due: hours late, by title
    late_items: list[LateItem] = []  # the same, each with its id and due, soonest due first
    # Work with a soft deadline the plan finishes after its due, and work due in the plan's range it doesn't plan at
    # all (27 Oct: readings ran days past their due and nothing said so). Soonest due first.
    slipping: list[LateItem] = []


class EffectSpan(Model):
    title: str
    start: str  # local
    end: str


class EffectLate(Model):
    title: str
    hours: float  # how much later accepting would make it
    due: str | None  # local


class EffectOut(Model):
    """What accepting a suggested event would do (commands/effects.py). `event` False: not an event, nothing said."""

    event: bool
    clashes: list[EffectSpan] = []  # events of yours at that time
    takes: list[EffectSpan] = []  # work planned in that time now, which moves
    later: list[EffectLate] = []  # work that would finish later for it


class KindAccuracy(Model):
    kind: str
    n: int
    median: float  # actual time over the estimate: 1.0 is on estimate
    low: float  # the quartiles, for the spread
    high: float


class LengthsJudged(Model):
    """How well Friday's lengths did on your own finished work, each guessed only from what was timed before it."""

    timed: int  # finished and timed, the latest 200 at most
    need: int  # how many it takes to say anything
    judged: int = 0  # of `timed`, those guessed: the first ones are only learned from
    friday_off: float | None = None  # how many times too long or too short it typically was; 1.0 is spot on
    inside: float | None = None  # the share of them that took a time within the range it gave
    typed: int = 0  # of those judged, the ones you typed a length for yourself
    you_off: float | None = None  # and how far off yours typically was; None: too few to say


class InsightsOut(Model):
    weeks: int
    done: int
    timed: int = 0  # of `done`, those with a time you gave (timer, review, log): the only ones `by_kind` compares
    hours: float
    estimate_ratio: float | None
    by_kind: list[KindAccuracy]
    heat: list[list[int]]  # minutes worked by weekday (Monday first) and hour: the columns `heat_hours` says
    heat_hours: list[int] = list(
        range(8, 24)
    )  # each column's hour: 8 to 23, and earlier or past midnight if you work then
    best_hours: str | None  # when you get the most done, in words
    lengths: LengthsJudged | None = None  # None: "Adjust new estimates" is off, so there's no guess from your own work


class StatsOut(Model):
    done_this_week: int
    hours_this_week: float
    late_items: int
    estimate_ratio: float | None


class VacationDay(Model):
    """The break a day is on: its name, Off or Light, and which of its days this is."""

    id: int
    name: str
    mode: Literal["off", "light"]
    day_n: int
    days: int
    work_min: int  # Light: about this much work a day
    keep_sleep: bool = False  # the night is drawn as usual only when the break keeps your sleep schedule
    plan_meals: bool = False  # whether it plans meals: the phone asks at mealtimes only then (24 Dec)
    things: int = 0  # on the day's list
    ticked: int = 0  # ticked off it


class CalendarDay(Model):
    date: str
    cap_hours: float
    pace: str | None  # the pace's name on days that don't use the default
    bedtime: str  # local; sleep's margin runs from here to `core`
    core: str  # the core night, from here to `wake`
    wake: str  # the next morning
    vacation: VacationDay | None = None  # the break it's on


class DueMarker(Model):
    item_id: int
    title: str
    due: str


class CalendarOut(Model):
    now: str  # the server's local time, so the client's clock can follow it
    today: str
    axis_start_min: int  # the earliest wake, minutes after local midnight
    axis_end_min: int  # the latest start of core sleep (bedtime + margin); past 1440 means after midnight
    days: list[CalendarDay]
    dues: list[DueMarker]


class Happening(Model):
    """One thing in `diagnose`'s timeline."""

    at: str
    kind: str  # command, plan, job, report
    summary: str


class Problem(Model):
    """One thing that went wrong, for Settings → Advanced → Diagnose (3 Dec)."""

    at: str  # local
    where: str  # Apple Reminders, Planning, The app, a job
    what: str  # in words
    detail: str = ""  # what a bug report needs: the error and where in Friday it came from


class LogEntry(Model):
    id: int
    at: str
    actor: str
    command: str
    input: dict[str, Any]
    undone_by: int | None


class ProjectOut(Model):
    item: ItemOut
    children: list[ItemOut]  # every descendant; `parent_id` gives the tree
    done_min: int
    remaining_min: int
    planned_finish: str | None  # the last planned work: a block's end, or a date when the allocator plans it
    status: Literal["done", "on_track", "late", "unplanned"]
    step_finish: dict[str, str] = {}  # each open step's planned finish, by id: a date when planned past the plan's days
    any_time: list[int] = []  # its steps that don't wait for the one above (the rest do: the order is the chain)
    # what each step waits for, by id: the steps above it, top first; none: it doesn't wait (core/steps.py, 28 Nov)
    waits: dict[str, list[int]] = {}
    waits_for: dict[str, int] = {}  # a step waiting for one that has no room before its due: that step's id (19 Nov)
    # why a step has no time, as the plan says, by id (23 Nov): "No room before its due", "Waits for …"; none when it
    # has time or the plan says nothing of it
    step_note: dict[str, str] = {}


class ExamPrepOut(Model):
    item: ItemOut
    planned_finish: str | None  # its last planned work, when all it has left is planned


class ExamOut(Model):
    item: ItemOut  # the exam itself, a fixed event
    prep: list[ExamPrepOut]  # what prepares for it, done and to do, soonest due first
    done_min: int
    remaining_min: int
    planned_finish: str | None  # when the last prep is planned to end, once all of it is planned
    status: Literal["no_prep", "ready", "on_track", "late", "unplanned"]
    focus_from: str | None  # when exam focus starts for it (other courses wait): its own days, else the rule's
    focus_days: int | None = None  # its days of focus (0: its own day): its own, else the rule's; None: none (19 Nov)
    focus_own: bool = False  # it has days of its own, not the rule's
    # what your exam focus rule gives it, by its name: what "As your other exams" means for it; None: the rule is off,
    # or isn't for an exam so named (19 Nov, a user's notes: the popup said the rule's 5 days while the exam had none)
    rule_days: int | None = None
    # prep the plan has no room for before it (the learned cushion included): said when the rest finishes in time
    # (19 Nov, a user's notes: "Prep runs past the exam: it's planned to finish 18:30" of an exam at 19:00)
    unfit_min: int = 0
    # its open prep with nothing of it planned, no time and no day: all that "isn't planned yet" counts (8 Dec, a
    # tester's notes: "If this isn't planned, idk what is": it had counted all its prep, most of it planned)
    unplanned_min: int = 0
    # your rule that cuts every exam's prep evenly when not all of it fits (planner/even_cut.py), as this plan cut it:
    # the share, and this exam's open prep before and after (the to-do says the same of each: "Cut to 31 h 45 min of
    # 60 h"); None: nothing of its prep cut
    cut_share: float | None = None
    cut_from_min: int = 0
    cut_to_min: int = 0


class ExamFocusFor(Model):
    """What your exam focus rule gives an exam of this name (New exam's "As your other exams")."""

    days: int | None  # None: the rule is off, or isn't for an exam so named


class WeekLoad(Model):
    start: str  # the week's first day
    hours: float  # planned work: the plan's blocks inside the horizon, the allocator's forecast past it
    capacity: float  # hours the allocator may fill
    forecast: bool  # some of the week is past the horizon
    due: list[DueMarker]  # hard deadlines that week


class Rock(Model):
    item_id: int
    title: str
    planned_min: int  # planned today
    due: str | None
    hard: bool
    ticked: bool = False  # on a break day: ticked off the day's list


class BriefOut(Model):
    """The morning brief (DESIGN §20.4), as data and as plain text."""

    rocks: list[Rock]  # today's big things, 3–5; on a break day, the day's list, all of it
    fixed: list[ItemOut]  # today's fixed items: an all-day event on its own dates only
    alerts: list[Alert]
    pace: str | None  # "Easy pace until Fri", "Back to Normal today"; None on an ordinary day and on a break day
    vacation: VacationDay | None = None  # the break today is on: a list, no times and no pace
    sleep: str | None = None  # tracked sleep: a short night, with an Easy day offered beside it
    summary: str
    text: str


class AreaWeek(Model):
    area: str
    planned_h: float  # what each morning's plan held
    actual_h: float  # what was recorded


class TimeItem(Model):
    item_id: int  # the first of them
    title: str
    planned_h: float
    actual_h: float
    count: int = 1  # to-dos with this title, together (the week's dinners)


class TimeGroup(Model):
    """Where the week's time went, one row: a tag, a course read from the titles, or a kind (meals, errands)."""

    name: str
    by: Literal["tag", "subject", "kind", "other"]
    area: str | None = None  # the tag, for its color
    preset: str | None = None  # the kind most of it is, for its color when it has no tag
    planned_h: float
    actual_h: float
    items: list[TimeItem]  # the biggest first


class DeadlineWeek(Model):
    item_id: int
    title: str
    due: str
    outcome: Literal["on_time", "late", "open"]


class WeekItem(Model):
    item_id: int
    title: str
    area: str | None
    when: str  # local time: when it was finished, is due, or happens; a whole-day event's date alone
    note: str = ""


class WeekOut(Model):
    """The week (DESIGN §18.9; in Insights since 27 Oct): planned against actual by area, deadlines and moves."""

    start: str
    end: str  # the last day
    areas: list[AreaWeek]
    groups: list[TimeGroup] = []  # the same time by tag, else course, else kind (31 Oct: "No tag" said nothing)
    fixed_h: dict[str, float]  # fixed time by event kind
    deadlines: list[DeadlineWeek]
    moves: int  # pins, unpins and shoves you made
    learned: list[str] = []  # what Friday learned (M9)
    finished: list[WeekItem] = []  # done this week
    carried: list[WeekItem] = []  # planned this week, still open
    coming: list[WeekItem] = []  # due or fixed in the next seven days
    note: dict[str, str] = {}  # how the week felt and anything to remember (`week_note`)
    last_note: dict[str, str] = {}  # the week before's, shown at the top of this one's (23 Dec)


class Question(Model):
    id: int
    day: str
    a: list[dict[str, Any]]  # that day's blocks in version A: item_id, title, start, end
    b: list[dict[str, Any]]
    fixed: list[dict[str, Any]] = []  # the day's classes and events (title, start, end), the same in both


class WallAsk(Model):
    """A hard rule you worked past: keep it hard, or let it bend?"""

    rule: str  # its name
    sentence: str
    last: str  # when you last began work inside its hours (local), so Not now holds until you do again


class QuestionsOut(Model):
    """What the evening review asks (DESIGN §18.9): at most two comparisons a day, a rule proposal or a wall
    question, and a check-in when state inference is on."""

    comparisons: list[Question]
    proposal: dict[str, str] | None  # {name, sentence}
    wall: WallAsk | None
    checkin: bool


class OrderOut(Model):
    first: str  # the kind you start first (Reading)
    then: str  # over this one, planned then (Assignment)
    chose: int
    of: int


class LearningOut(Model):
    mode: str  # learn.weights
    version: int  # the profile in use; 0 before anything was learned
    multipliers: dict[str, float]
    suggested: dict[str, Any] | None  # {version, changes: [{rule, from, to}], evidence}
    comparisons: int
    drags: int
    answer_noise: float
    state: dict[str, Any] | None  # {on, gain, mood} while state inference is on
    proposals: dict[str, Any]  # pending, accepted, refused
    digest: list[str]
    durations: dict[str, Any] | None = None  # new lengths from what you timed: in use, and from how many
    durations_wanted: bool = True  # the switch as you set it, on until you turn it off (22 Dec)
    # learned hours: in use, observations, the hours where work slips most, declined (you said no: not asked about)
    energy: dict[str, Any] | None = None
    order: OrderOut | None = None  # a kind you keep starting before another that's planned first
    # What each learner has to go on so far, and what it waits for before it can suggest anything: {have, need}.
    # lengths: finished things you timed; order: times you started one kind before another planned first.
    progress: dict[str, dict[str, int]] = {}


class SuggestionOut(Model):
    id: int
    source: str
    origin: str  # what it came from: an email subject, a document's name, an event's summary
    command: str  # add, or edit for a change to something accepted earlier
    input: dict[str, Any]
    quotes: dict[str, str]
    confidence: float
    duplicate_of: int | None
    batch: str | None
    created: str
    repeat: str | None = None  # the repeat in words, when there is one
    source_kind: str = ""  # ics, gcal, gmail or upload
    source_text: str | None = None  # what was read, when it is text (not a PDF or image), for the quotes to sit in
    guess_min: int | None = None  # a task with no length: the one Friday would give it on accept


class ModelCheck(Model):
    model: str
    job: str  # what Friday uses it for
    ok: bool
    said: str  # "Answered", or the error


class AiModelsOut(Model):
    models: list[str]
    error: str | None = None  # why they couldn't be listed (a bad key), in the service's words


class LocalModel(Model):
    name: str
    label: str
    size_gb: float | None  # roughly what it downloads, or takes here
    note: str = ""
    here: bool = False  # on this Mac now
    friday: bool = False  # downloaded by Friday (so removed by Friday when you change models); yours stay


class LocalDownload(Model):
    name: str
    status: Literal["downloading", "done", "failed", "cancelled"]
    completed: int  # bytes
    total: int
    said: str = ""
    error: str | None = None


class LocalModelsOut(Model):
    running: bool  # Ollama answers
    warning: str  # what running a model here means: downloaded here, slow
    catalog: list[LocalModel]  # the open models offered
    others: list[LocalModel]  # the rest Ollama has here
    download: LocalDownload | None
    active: str | None  # the local model Friday reads with, if it reads with one


class RepeatFound(Model):
    batch: str
    title: str
    kind: str  # what Friday read it as
    calendar: str
    pattern: str  # "Every Mon, Wed and Fri, 12:20–13:10"
    count: int  # how many times within the planning horizon
    first: str | None  # the next one's start or due, local; a whole-day event's date alone
    tag: str | None = None  # the course its title names, as a tag to start with ("CS 2110")
    location: str | None = None  # where it is, as the calendar says


class MailOut(Model):
    id: int
    subject: str
    sender: str
    received: str
    status: Literal["read", "skipped", "failed", "waiting"]
    why: str | None  # why it was skipped or failed
    found: int  # suggestions it made


class GoogleCalendarOut(Model):
    id: str
    name: str
    primary: bool
    on: bool
    kind: str  # a kind's name, or "auto"
    trusted: bool
    last_sync: str | None
    error: str | None
    writable: bool = False  # Google lets you write to it
    editable: bool = False  # changes made in Friday are saved back to it
    account: str | None = None  # the Google account it's read through, or a Mac calendar's account
    also_google: bool = False  # a Mac calendar Friday also reads from Google, under the same name
    color: str | None = None  # the paint nearest its own color (in Google, or on the Mac)


class GoogleAccountOut(Model):
    """A connected Google account and what it lets Friday do."""

    email: str  # "" for the one signed in before Friday kept several, until the next sync finds its address
    gmail: bool  # lets Friday read its mail
    events: bool  # lets Friday save changes to its events
    mail_error: str | None = None  # why its mail couldn't be read last time
    tasks: bool = False  # lets Friday read and tick its Google Tasks (C110)


class GoogleConnectOut(Model):
    """Connecting Google from the app: how the sign-in started there is going, and what Google allows Friday."""

    state: Literal["idle", "waiting", "connected", "failed"]  # idle: none started since the server did, or cancelled
    message: str | None = None  # why it failed, in a sentence
    url: str | None = None  # while waiting: Google's page, to open again
    account: str | None = None  # the sign-in's account: the one asked for (None: any), the one it connected after
    client_file: bool  # the OAuth client JSON Friday signs in with is there
    terminal: bool = False  # `fridayd` is a command on this computer, so `fridayd google-login` can be offered
    calendar: bool  # some Google account is connected
    gmail: bool  # and one lets Friday read its mail
    events: bool  # and one lets Friday save changes to its events
    accounts: list[GoogleAccountOut] = []  # in the order you added them


class UpdateVersionOut(Model):
    """A version of Friday and its notes: a sentence, then New, Changed and Fixed."""

    version: str  # its whole number: the last says whose line it is, .0 everyone's, .1 test users' (16 Dec)
    shown: str = ""  # as people see it: never the last number, a test users' one saying so ("0.9.0 (test)")
    released: str  # 2026-11-07
    summary: str
    new: list[str] = []
    changed: list[str] = []
    fixed: list[str] = []
    test: bool = False  # offered to test users only, not yet to everyone (H224)


class TestUserOut(Model):
    """This Friday as a test user (H224): the code typed in Settings → Updates, and what the site said of it."""

    code: str | None = None  # K7QF-29XM, typed before invites, until it's swapped for this device's key
    name: str | None = None  # the name the hub has for them, once the site knows the code or key
    known: bool | None = None  # the site knows it (True), doesn't (False), or hasn't been asked yet (None)
    device: bool = False  # joined with this device's own key (H233: an invite, or a swapped code); the key stays here


class BackupOut(Model):
    file: str
    name: str  # "last night, 3:30am", "Wed, Dec 23, 3:30am"
    at: str | None  # local; None for a new Friday's, with nothing in it
    before: bool  # made just before you went back to another


class BackupsOut(Model):
    """The backups Friday keeps, newest first, and the one it went back to today, if it did."""

    backups: list[BackupOut]
    restored: str | None = None  # Friday is as it was then: "last night, 3:30am"
    come_back: str | None = None  # the backup of today as it was before


class BackupLook(Model):
    """What going back to a backup would undo."""

    file: str
    name: str
    said: str  # "What you did since then goes: 6 to-dos added, 4 ticked off."
    nothing: bool  # you did nothing since


class UpdateStatusOut(Model):
    """Friday's own updater."""

    checks: bool  # looks for updates: every Mac build but Friday Test (H169)
    have: str | None  # the version running
    have_shown: str | None = None  # as people see it ("0.8.0", "0.9.0 (test)")
    last_checked: str | None = None  # Friday's clock with its zone: 2026-11-19T13:40+09:00
    state: Literal["idle", "checking", "downloading", "ready", "failed"]
    progress: float = 0.0  # while downloading, 0 to 1
    trying: bool = False  # downloaded, and tried on a copy of your data before it's ready (sync/trying.py)
    message: str | None = None  # why it failed, or that it stopped, in a sentence
    held: str | None = None  # a version that's out but not for this computer: "Friday 0.9.5 needs a newer macOS"
    versions: list[UpdateVersionOut] = []  # newer than yours, newest first: each one's notes
    popup: bool = False  # ask about it now: newer, not put off with Later this launch (H124, H145)
    whats_new: list[UpdateVersionOut] = []  # what changed in the version you now have, until you've read it (H118)
    restart: Literal["now", "quit"] = "now"  # when the Mac app swaps a downloaded update in (H146)
    staged: str | None = None  # ready: the new Friday.app, for the Mac app to swap in
    test_user: TestUserOut | None = None  # this Friday is a test user (H224)


class SourceOut(Model):
    id: int
    kind: str
    name: str
    trusted: bool
    enabled: bool
    last_sync: str | None
    last_error: str | None
    service: str | None = None  # the gallery box it was added from (integrations/links.py), if any
    account: str | None = None  # the mailbox it reads, for the box to say its trouble beside it


class SetAsideOut(Model):
    """A suggestion the inbox didn't ask because you have it already (commands/duplicates.py)."""

    id: int
    title: str
    why: str  # "You have CS A4 Design Doc", "Done: …", "Also waiting"
    created: str


class ArchivedOut(Model):
    """Work archived when its due passed, pointless after it, or an exam's prep when the exam began
    (commands/pointless.py): in the Inbox for two weeks."""

    id: int
    title: str
    why: str  # "Its exam is over", "Its exam has started"
    at: str  # when, UTC


class InboxOut(Model):
    suggestions: list[SuggestionOut]
    sources: list[SourceOut]
    llm: dict[str, Any]  # calls and tokens used today against the budget, and whether a key is set
    repeats: int = 0  # repeating calendar events waiting to be imported in Settings → Repeating
    set_aside: list[SetAsideOut] = []  # the last two weeks' duplicates of what you have, newest first
    archived: list[ArchivedOut] = []  # work archived at its due, pointless after it: the last two weeks', newest first


class TokenOut(Model):
    name: str
    scope: str
    created: str
    last_used: str | None


class DocumentOut(Model):
    """A syllabus or handout you uploaded: whether it was read, and what came of it."""

    id: int
    name: str
    kind: str  # pdf, image or text
    received: str  # local
    status: Literal["reading", "read", "failed", "skipped"]
    error: str | None = None  # why it couldn't be read
    found: int = 0  # suggestions it made
    waiting: int = 0  # of those, still in your inbox
    accepted: int = 0
    aside: int = 0  # set aside: you have them already
    elsewhere: int = 0  # set aside: the same thing is waiting in your inbox from somewhere else (a calendar)


class MacWriteOut(Model):
    """A change to one of the Mac's events, for the Mac app to make through EventKit: its times (timed with an offset,
    or whole days with the end the day after the last) and, if you renamed or moved it here, its title and place; a
    delete, of that time or (`delete_from`) of it and every later time of its repeat; or a new event, made on that
    calendar (`create`)."""

    id: int
    op: Literal["save", "delete", "delete_from", "create", "repeat", "end_repeat", "move"]
    calendar: str  # EventKit's calendarIdentifier
    to: str | None = None  # a move: the calendar it goes to (another of the Mac's)
    moving: bool = False  # a delete that is a move off the Mac: its description is sent back with the answer (24 Dec)
    event: str = ""  # the occurrence's id, as the Mac app sent it ("<identifier>@<occurrence start, Unix seconds>")
    title: str | None = None  # only when you renamed it in Friday (always for a new one): else the calendar's stays
    start: str | None = None
    end: str | None = None
    all_day: bool = False
    location: str | None = None  # only when you changed it in Friday ("" clears it); a new one's, if it has one
    notes: str | None = None  # a new event's notes
    rule: str | None = None  # a repeat's RRULE ("FREQ=WEEKLY;BYDAY=FR"; an UNTIL in the Mac's own time); end_repeat:
    # only the end, "UNTIL=YYYYMMDD" (that day's times kept) or "" (never)
    alerts: list[int] | None = None  # its alarms, minutes before it starts, when you changed its alert here ([]: none;
    # always for a new one); else the calendar's stay (21 Dec)


class RuleReadOut(Model):
    reading: dict[str, Any] | None  # what the grammar read, with your overrides; None when it can't
    strength: str
    sentence: str
    effect: str
    # How firmly it holds at each strength, to follow `effect` as it stands (". It never bends."); empty for a kind with
    # no strength to pick
    holds: dict[str, str] = {}
    conflicts: list["RuleConflict"] = []  # the switched-on rules it would contradict or overlap
    also: list["RuleReadOut"] = []  # the sentence's other rules, when it says more than one (`read_all`)
    have: bool = False  # whether one of your rules says the same already: with others beside it, only they are added
    # Editing a rule: whether this reads as another kind of rule than the one it replaces, so it would be a new rule
    # whose kept history starts over, and that rule's sentence.
    starts_over: bool = False
    replaces: str = ""


class RuleConflict(Model):
    """Two rules at odds, found from the rules themselves (`planner/contradictions.py`)."""

    other: str  # the other rule's name
    other_sentence: str
    why: str  # "together they leave no time for deep work on Saturdays"
    days: list[str] = []  # the weekdays it bites on; empty for all of them
    overlap: bool = False  # the same kind of rule for the same work, not a contradiction: the stricter counts


class RuleOut(Model):
    name: str
    type: str
    sentence: str
    source: Literal["you", "learned", "default"]
    strength: str  # Prefer, Strongly or Always
    enabled: bool
    kept: str  # how often the current plan keeps it
    effect: str
    editable: bool  # strength can change (deadline rules always hold)
    background: bool = False  # the planner's own workings, folded away below the rules people tune
    wins_over: list[str] = []  # rules you said this one beats when they clash ("Which should win?")
    gives_way_to: list[str] = []  # rules you said beat this one
    contradicts: list[RuleConflict] = []  # switched-on rules this one can't be kept together with
    violated: list[str] = []  # the days (ISO dates) this plan doesn't keep it, as "Violated on Tue, Thu" says them
    words: str | None = None  # what you typed, for a rule of yours: the pencil opens it in the rule box
    reading: dict[str, Any] | None = None  # Friday's reading of your words, with your corrections
    number: "RuleNumber | None" = None  # a built-in rule's number the pencil changes


class RuleNumber(Model):
    """A built-in rule's one number (hours of focused work in a row, days early): what it is, and its sentence with
    another in its place, `{n}` where the number goes (`one` for 1), so a change shows before the server answers."""

    value: float
    unit: str  # "h", "days" or "min"
    label: str
    low: float
    high: float
    step: float
    said: str
    one: str
    whole: float | None = None  # this many or more is all of it (Setup's "All of it"), said as `whole_said`
    whole_said: str | None = None


class SetupOut(Model):
    """Setup's questions, answered with what Friday does now; `done` once you've been through them."""

    done: bool
    toured: bool = False  # the tour was offered (once, when setup first finished; never again on its own)
    answers: dict[str, Any]  # SetupInput's fields, from the settings in effect
    events: dict[str, int] = {}  # each calendar's events in the next two weeks


class RuleClashOut(Model):
    """What a rule is up against, when the plan bends it: the rule that gives way when it's kept, on which days."""

    rule: str
    other: str | None  # None: it bends for deadlines, or nothing else would give
    days: list[str] = []  # ISO dates
    sentence: str = ""
    other_sentence: str = ""
    # "Mon: it clashes with “Fewer, longer sessions”: finishing Lab 9 2 days sooner splits it into 3 sittings instead
    # of 1. Which should win?", the question only when it's asked (`ask`)
    said: str = ""
    because: str = ""  # "Finishing Lab 9 2 days sooner splits it into 3 sittings instead of 1", from the two plans
    when: str = ""  # "Mon and Tue", the days of `days`
    ask: bool = False  # your answer decides it: the Inbox asks which should win (planner/views.py ASK_SHARE)


class RuleWhyLine(Model):
    days: list[str]  # ISO dates
    said: str  # "Tue and Thu: CS essay (due Wed) needed those hours"
    items: list[int] = []  # the work that took the time, most of it first


class RuleWhyOut(Model):
    """Why this plan violates a rule, from the plan itself: the work placed where the rule is broken, day by day, and
    what it's due by (14 Nov: the answer said plainly and concretely)."""

    rule: str
    sentence: str
    lines: list[RuleWhyLine] = []


class PairCode(Model):
    """What a phone scans to pair: the address with its one-time code after the #, as a QR code (SVG)."""

    url: str
    svg: str
    minutes: int


class PairedPhone(Model):
    id: str
    name: str
    paired: str
    last_used: str | None


class IPhoneLink(Model):
    """The Mac app's link to the iPhone app through iCloud, as it last said (C145; Settings → Phone)."""

    state: Literal["linked", "unlinked", "failed", "stopped"]  # stopped: not heard from in three minutes
    said: str | None  # why not linked, or why a round didn't go through, in the Mac app's words
    at: str  # when the Mac app last said, local
    synced: str | None  # when a round last went through, local; None before the first


class IPhoneApp(Model):
    """Friday for iPhone's App Store page, and a QR code an iPhone's camera opens it from (SVG)."""

    url: str
    svg: str


class PhoneStatus(Model):
    on: bool
    address: str | None  # this Mac's Tailscale address, when Tailscale is up
    name: str | None  # and its name there
    phones: list[PairedPhone]
    iphone: IPhoneLink | None = None  # the iPhone app's link, once the Mac app has said how it's going
    iphone_app: IPhoneApp | None = None  # where to get the iPhone app, while offered here (until a phone links)


class EventModeOut(Model):
    """Whether work may take an event's time, as its editor shows it."""

    mode: Literal["kept", "optional", "ahead"]
    rule: str | None  # the rule that says it, in words, when one names this event
    covered_by: list[str]  # broader rules that reach it by a word of its title ("gym is optional")


class SeriesRow(Model):
    id: int
    title: str
    area: str | None
    fixed: bool  # a class or commitment at a set time, rather than flexible work
    pattern: str  # the repeat in words
    next: str | None  # the next open occurrence's start or due, local; a whole-day event's date alone
    source: str  # "you", or the feed or calendar it came from
    active: bool
    external: bool = False  # it repeats in a calendar, which makes its times: changed there, not here
    min_gap_days: float | None = None  # its times kept at least this many days apart (C50)
    next_id: int | None = None  # the next open time, which Settings → Repeating opens in its editor (8 Nov)
    rule: str = ""  # how it repeats (an RRULE), for the editor's Repeats
    ends: str | None = None  # the day of its last time, local YYYY-MM-DD; None if it never ends
    left: int | None = None  # with an end: its times still to come, today's included


class DuplicateGroup(Model):
    key: str  # the words the copies share
    keep: int  # the copy Friday would keep: the most done, else one from a calendar it still reads, else the first
    items: list[ItemOut]


class DuplicatesOut(Model):
    groups: list[DuplicateGroup]
    sources: dict[int, str]  # where each copy came from: a calendar, mail, or you


class ToReviewOut(Model):
    items: list[ItemOut]
    sources: dict[int, str]
    started: bool  # a review is under way (Review again was pressed and not everything is checked yet)


class SleepNightOut(Model):
    date: str  # the evening's day
    bed: str | None = None  # local times
    up: str | None = None  # the next morning
    ready: str | None = None
    ready_timed: bool = False  # ready is the first timer you started, not a tap
    bed_id: int | None = None
    up_id: int | None = None
    ready_id: int | None = None
    slept_min: int | None = None
    planned_min: int  # the sleep your bedtime and wake time give that night
    planned_bed: str | None = None  # local: the bedtime and wake time set for that night
    planned_up: str | None = None
    routine_min: int | None = None
    done: str | None = None  # done with work, that evening
    done_timed: bool = False  # done is the last timer you stopped before bed, not a tap
    done_id: int | None = None
    left_out: bool = False  # on a break that doesn't count its sleep: shown, out of what's usual (30 Nov)
    zone: str | None = None  # slept in a zone other than Friday's now: its times and plan are its clock (19 Dec)
    wind_down_min: int | None = None  # done with work to bed


class NapOut(Model):
    id: int
    date: str  # the planning day
    start: str  # local
    end: str | None = None  # local; None while you nap
    minutes: int | None = None
    zone: str | None = None  # taken in a zone other than Friday's now: its times are that zone's clock (19 Dec)


class SleepChangeOut(Model):
    days: list[str]
    field: Literal["bedtime", "wake"]
    now: str  # HH:MM
    learned: str


class FitLate(Model):
    item_id: int
    title: str
    before_h: float  # hours it finishes after its due now (0: on time)
    after_h: float  # with the change
    short_h: float | None = None  # quick: hours of its work that would no longer fit before its due


class FitTime(Model):
    start: str  # local
    end: str


class WhatIfChangeOut(Model):
    said: str  # the change in words: "Add Dinner with Sam, Fri 7pm"
    error: str | None = None  # refused, and why (the others still apply)
    late: list[str] = []  # the quick check, on top of the changes before it: what it leaves short ("Essay 2 h")
    created: list[int] = []  # items it makes, as the trial calendar shows them
    changed: list[int] = []  # items it moves, skips or drops
    # of an event it adds that repeats: its first time and its rule, as `add` takes them (24 Dec, the audit: the page
    # knew neither of one tried in words, and a change to it in the drawer made it a single event)
    start: str | None = None
    end: str | None = None
    every: str | None = None


class WhatIfDay(Model):
    date: str
    before: str | None = None  # local HH:MM: when the day's work ends now
    after: str | None = None  # with the changes


class FitOut(Model):
    """Do I have time for this?: whether everything still fits with the change, in a sentence and in parts."""

    verdict: Literal["fits", "tight", "late"]
    said: str
    exact: bool
    later: list[FitLate] = []  # work that would end later past its due than it does now
    spare_h: float | None = None  # a new task's free hours before it must start, with everything due before it
    later_nights: bool = False  # exact: it fits, by working later at night than the plan does now
    moved: int = 0  # exact: blocks of your plan that would move
    instead: list[FitTime] = []  # an event that makes work late: nearby times that don't
    seconds: float = 0.0


class MealOut(Model):
    id: int
    kind: str
    date: str
    start: str | None = None  # local
    end: str | None = None  # local; None while eating
    minutes: int | None = None
    skipped: bool = False
    item_id: int | None = None  # the routine it ticked off (that day's Lunch): the calendar draws the meal in its place
    nth: int = 1  # its place among that day's meals of its kind: 2 is a second dinner (5 Nov)
    zone: str | None = None  # eaten in a zone other than Friday's now: its times are that zone's clock (19 Dec)


class MealDayOut(Model):
    date: str
    meals: list[MealOut] = []


class MealLearnedOut(Model):
    """What a meal usually is, on weekdays or at weekends, once there are enough days of it."""

    kind: str
    group: Literal["weekdays", "weekends"]
    days: int  # days recorded (eaten or skipped)
    usual_start: str | None = None  # "12:45": the median, to the quarter hour
    usual_min: int | None = None  # how long, the median
    start_spread_min: int | None = None  # how much the start moves (the middle half of days)
    skip_share: float | None = None  # of the days recorded, skipped


class MealChangeOut(Model):
    kind: str
    planned_min: int  # the routine's length now
    usual_min: int  # what you take
    new_min: int  # what it would be planned at: what you take, up to the quarter hour
    # "weekdays" or "weekends": which of the meal's two routines it's about; None for its only one
    days: str | None = None


class MealTimeOut(Model):
    """A meal routine planned well off when you eat it: its window moved to sit around your usual time."""

    kind: str
    usual_start: str  # HH:MM
    start: str  # the window planned now, HH:MM
    end: str
    new_start: str  # the window offered
    new_end: str
    days: str | None = None  # which of the meal's two routines, as MealChangeOut has it


class MealPlanOut(Model):
    """A meal you have most days with none planned (plan: true), or one planned that you mostly skip (false)."""

    kind: str
    plan: bool
    usual_start: str | None = None  # HH:MM: when you usually have it
    usual_min: int | None = None
    days: str | None = None  # the days you skip it on, when its other routine stays; None for all of it


class MealsOut(Model):
    on: bool
    eating: MealOut | None = None  # the meal you're eating now
    next: str | None = None  # the meal the Now bar offers now, when you aren't eating
    again: str | None = None  # the meal you last had today, offered again when you aren't eating ("Another dinner")
    days: list[MealDayOut] = []  # the period's days, newest first
    learned: list[MealLearnedOut] = []  # what's usual in those days (the card's figures)
    known: list[MealLearnedOut] = []  # what Friday learned from the last eight weeks: what it plans by
    known_days: int = 0  # the days of one meal counted in those weeks, of the meal with most: `min_days` to be learned
    weeks: int = 2  # the period
    changes: list[MealChangeOut] = []  # routine lengths 10 minutes or more off what you take
    min_days: int = 4
    times: list[MealTimeOut] = []  # routines whose window is well off when you eat
    plans: list[MealPlanOut] = []  # meals to start or stop planning
    decided: list[str] = []  # meals a rule leaves to Friday: what's learned of them it applies itself, each night
    # today's routine for each meal, by its item id: started, it's that meal eaten (progress.py meal_of); the phone
    # shows it so at once (18 Dec)
    routines: dict[str, int] = {}


class WhatIfReadyOut(Model):
    """What if's plan without your changes, made ready as What if opens: whether one had to be planned."""

    planned: bool


class WhatIfOut(Model):
    """What if: the calendar with the staged changes, and what they cost together, against the plan without them."""

    plan: PlanOut
    changes: list[WhatIfChangeOut]
    verdict: Literal["fits", "tight", "late"]
    said: str
    later: list[FitLate] = []  # work with a hard due ahead that would end later past it
    sooner: list[FitLate] = []  # work that would be less late
    slipped: list[str] = []  # soft dues ahead the plan would now finish after (how far past one means little)
    later_days: list[WhatIfDay] = []  # days the work ends later
    notices: list[str] = []  # what the plan says with them that it doesn't now (an optional event given up)
    moved: int = 0  # your blocks that move
    seconds: float = 0.0


class SleepOut(Model):
    on: bool
    next: Literal["up", "ready", "done", "bed"] | None = None  # the tap the Now bar offers now
    up: str | None = None  # this morning's, local
    ready: str | None = None
    nights: list[SleepNightOut] = []  # the period's nights, newest first
    average_slept_min: int | None = None  # over the period's nights that count (30 Nov: it was the last seven)
    weeks: int = 2  # the period
    usual_night_min: int | None = None  # your usual night as your sleep setting has it; a night an hour under is short
    routine_min: dict[str, int] = {}  # learned, by the weekday of the morning
    wind_down_min: dict[str, int] = {}  # learned, done with work to bed, by the weekday of the evening
    done: str | None = None  # tonight's done with work, local
    changes: list[SleepChangeOut] = []  # learned times half an hour or more off the ones set
    suggested: dict[str, Any] | None = None  # the whole sleep setting with them, for `settings_set`
    against: list[str] = []  # how the suggested times would break your sleep rule, said before you take them
    recorded_nights: int = 0
    min_nights: int = 4
    napping: NapOut | None = None  # the nap you're taking now
    naps: list[NapOut] = []  # the last two weeks, newest first
    usual_nap_min: int | None = None  # how long you usually nap, once Friday has three naps to go on


class BeatFinish(Model):
    """Work a plan showed late that you finished on time, and how (learn/beat_plan.py)."""

    item_id: int
    title: str
    due: str
    finished: str
    late_hours: float  # the most a plan showed it late
    ways: list[str]  # faster, nights, mornings, events, daytime, untold
    speed: float | None = None  # what you took ÷ what was planned
    events: list[str] = []  # events you worked through


class BeatPlanOut(Model):
    """Work your plans showed late that you finished on time anyway (2 Nov), what Friday learned from it, and the
    questions it asks in the Inbox."""

    on_time: int
    late: int  # shown late and finished after the due
    finishes: list[BeatFinish]
    counts: dict[str, int]  # way → finishes that used it
    said: list[str]
    asking: list[str]  # the Inbox questions open now


class OngoingWeek(Model):
    start: str  # local, the week's first moment
    end: str
    target_min: int  # its hours a week, with what carried in
    carried_min: int
    done_min: int
    planned_min: int  # still planned from now, this week only
    item_id: int  # the week's own item, to start or time


class OngoingOut(Model):
    """An ongoing project: hours a week with no deadline, its week now and the weeks before."""

    id: int  # the repeat's id
    title: str
    area: str | None
    active: bool  # false while paused
    hours_per_week: float
    carry: float  # 0, 0.5 or 1: how much of a short week comes into the next
    week: OngoingWeek | None  # this week, while it isn't paused
    past: list[OngoingWeek]  # up to six weeks before, oldest first
    touched: list[str]  # the local dates with work on it, the last eight weeks
    rhythm_days: int | None  # days a week to touch it; None, whenever it fits
    priority: int  # 1 lowest to 5 highest
    aim_min: int  # this week's hours a week as your pace and its priority make them
    paused_until: str | None  # a local date it's paused until
    as_before: bool = False  # a weekly goal made outside the shelf: it plans as it always has until a setting changes


class FinishedProject(Model):
    """An archived project: what it took against what its steps were planned to take."""

    id: int
    title: str
    area: str | None
    finished: str | None  # local, when it was archived
    steps: int
    estimate_min: int
    actual_min: int


class ProjectOptionsOut(Model):
    id: int  # the project's item id
    pacing: str | None  # front, linear or back; None: its kind's
    early_days: float  # aims to finish this many days early (a rule of yours); 0: no such rule


class VacationThing(Model):
    """One thing on a break day's list: a task by name, no times (18 Nov: "make it about tasks")."""

    item_id: int
    title: str
    area: str | None  # its tag, as To-do details names it
    preset: str | None  # its kind
    ticked: bool  # ticked off this day's list
    done: bool  # the task is finished
    timed_min: int  # what you timed of it that day


class VacationDayOut(Model):
    date: str
    vacation: VacationDay | None
    items: list[VacationThing]


class CalendarChoice(Model):
    name: str
    repeats: int  # its repeating events


class SeriesChoice(Model):
    id: int
    title: str
    calendar: str  # its calendar's name, or "Friday" for one made here
    every: str  # when it repeats, in words


class BreakChoicesOut(Model):
    """What a break can pause, for its chooser: every calendar, tag and repeating event."""

    calendars: list[CalendarChoice]
    tags: list[str]
    series: list[SeriesChoice]


class TipOut(Model):
    """A pro tip to show now (#23), or none: a feature you may be missing, and the page it's on."""

    id: str | None = None
    text: str | None = None
    page: str | None = None


class EventAlert(Model):
    """An event kept only in Friday, alerting as its Alert says (21 Dec): one on a calendar alerts from that
    calendar's own app."""

    id: int  # the item's
    title: str
    start: str  # local
    at: str  # when it alerts, with its offset ("2026-10-19T14:50:00-04:00")
    all_day: bool = False
    location: str | None = None


class InboxWaiting(Model):
    """One thing waiting in the Inbox, for the devices to tell of once."""

    key: str  # "decision:late", "suggestion:12": what a device keeps as told
    title: str


class NotificationsOut(Model):
    """What the Mac and each iPhone tell you (21 Dec, approved: UI/goals-4-2/notifications.html): Friday's own events
    at their alerts, nearest first, for two weeks; and what's waiting in the Inbox, said even with its switch off, so
    a device keeps it as seen and tells only what's new once it's on."""

    inbox: bool  # Settings → Inbox notifications
    clock: str = "12h"  # your Clock setting, for the times the banners say
    events: list[EventAlert] = []
    waiting: list[InboxWaiting] = []


class PhoneSnapshot(Model):
    """What Friday on your iPhone shows (C94, C143–C145, 9 Dec): the Mac's own answers, put together, so the phone says
    what the Mac's pages say, in their words and numbers. The Mac app's link sends it to the phone through your iCloud
    when it changes; the phone shows it, offline too, until the next."""

    version: int  # this shape's: a phone that reads an older one asks to be updated rather than misread it
    made: str  # local: when the Mac made it
    made_utc: str  # and in UTC ("2026-11-01T06:05Z"): which of two is newer when the clocks turn back (23 Dec)
    taps: bool = True  # Add and Done take when they were tapped, and a change its zone (23 Dec): sent only when so
    alerts: bool = True  # this Mac keeps events' alerts (21 Dec): the phone shows an event's Alert row only then
    pages: bool = True  # this Mac answers the pages behind the phone's eye (26 Dec): it lists them only then
    notifications: NotificationsOut | None = None  # what the phone tells you, as the Mac does (21 Dec)
    # the changes its plan has seen (PlanOut's): the phone keeps showing its own change on the plan until this reaches
    # its answer's, so a moved block doesn't jump back while the Mac plans again (12 Dec)
    generation: int
    # the plan a quick placement made while Friday plans again: it says the newest generation but isn't the plan yet,
    # so the phone keeps showing its own change on it until a plan that isn't (13 Dec: a lock showed, then vanished)
    provisional: bool = False
    plan_id: int | None
    timezone: str
    day_start: str  # when your day turns ("04:00"): a block before it belongs to the day before
    clock: Literal["12h", "24h"]
    today: str  # your planning day
    now: NowOut  # the Dock: what's on now and next
    plan: PlanOut  # the Plan page, from today's start for a week
    todos: list[ItemOut]  # To-do's list: everything open
    decisions: list[Decision]  # the Inbox's questions, most pressing first
    badge: int  # their count: the Dock's badge on the Mac, the app's badge on the phone
    suggestions: int  # the Inbox's suggestions waiting
    timer: TimerOut | None  # what you're timing, from when
    # What the calendar draws (the Plan page's Show): your calendars, each with its paint and whether you hid it on the
    # Mac (its events come in the plan marked `hidden_calendar`, off until switched on); Friday's past plan; and what
    # the categories' filter hides, by its label (its events come marked `filtered`). The phone keeps its own switches.
    calendars: list["PhoneCalendar"] = []
    show_past_plan: bool = True
    filter: str | None = None
    # What else the Mac's pages draw (11 Dec, the user, on the phone: two timers, "it doesn't show that i have been
    # timing some stuff", "it doesn't show that ive eaten breakfast", the colors): the timers alongside, today's meals
    # (in place of the routines they ticked off; your timed sittings are the plan's `sessions`), and each tag's and
    # kind's paint, decided as the Mac's pages decide it (core/paints.py).
    alongside: list[TimerOut] = []
    meals: "MealsOut | None" = None
    paints: "PhonePaints | None" = None
    # To-do as the Mac lists it: your To-do page's grouping and sort (settings `todo_view`), each to-do's next planned
    # start past the week too (the To-do page's horizon, a project's from its steps'), what you finished today, and the
    # plan's late and slipping work (the Due view says which Friday has late).
    todo_view: TodoView | None = None
    # How the Mac looks (settings `look`: theme, accent, blocks, heading face, hours, deadlines, to-do rows; none until
    # its window sends its own) and the week's first day (17 Dec, the user: the phone should copy the display settings)
    look: Look | None = None
    week_start: Weekday = "mon"
    next: dict[str, str] = {}  # item id → its next block's start, local
    done_today: list[ItemOut] = []
    late: list[LateItem] = []
    # An event's Calendar row (11 Dec): the calendars it can be on, and where a new one goes ("" only Friday)
    calendar_targets: list["CalendarTarget"] = []
    new_events_to: str | None = None
    # Past the week (11 Dec: "events far into the future don't show up"): Friday's plan to the end of its own weeks,
    # and past them, your calendars a year ahead as they are
    later: "PlanOut | None" = None
    # Before today (17 Dec, the owner: the phone's week strip goes back "4 weeks"): the Plan page's answer for the days
    # from `past_from` to today's start: the events, Friday's past plan, what you timed
    past: "PlanOut | None" = None
    past_from: str | None = None
    # each day's sleep (bedtime, core, wake) and break from past_from to the end of the plan's weeks, and the deadlines
    # a year ahead, as the calendar query says them (17 Dec: the Mac's breaks, deadlines and sleep bands on the phone)
    days: list[CalendarDay] = []
    dues: list[DueMarker] = []
    # each break day's list among those days, as the Mac's break day lists it (17 Dec, the user: "Show + tick off")
    break_days: list[VacationDayOut] = []
    # each rule's sentence by its name, as the Rules page says it: Try elsewhere's costs, rule by rule (17 Dec)
    rules: dict[str, str] = {}
    ahead: list["AheadEvent"] = []
    sleep: "PhoneSleep | None" = None  # the Meals & sleep tab's (11 Dec): only when you track sleep
    repeats: list["RepeatOut"] = []  # your calendars' repeats past `ahead`, drawn there (11 Dec: "do the proper fix")


class PhoneSleep(Model):
    """Your sleep, as the phone's Meals & sleep tab shows it: the tap to offer now (the Now bar's), this morning's and
    tonight's marks, the last week's nights, the nap you're taking."""

    on: bool
    next: Literal["up", "ready", "done", "bed"] | None = None
    up: str | None = None
    ready: str | None = None
    done: str | None = None
    nights: list[SleepNightOut] = []
    napping: NapOut | None = None
    usual_nap_min: int | None = None


class RepeatRule(Model):
    """A repeat's parts the phone draws (core/repeats.for_phone): how often, every how many, which days and months,
    its last time, the day its weeks start."""

    freq: Literal["DAILY", "WEEKLY", "MONTHLY", "YEARLY"]
    interval: int = 1
    by_day: list[str] = []
    by_month_day: list[int] = []
    by_month: list[int] = []
    until: str | None = None
    wkst: str = "MO"


class RepeatOut(Model):
    """A repeat of a calendar Friday reads, past what's read time by time (commands/ahead.py): drawn on the phone
    from `after` (iPhone/Sources/Repeats.swift), as an event of its calendar's, not Friday's yet."""

    title: str
    start: str  # its first time, local
    minutes: int
    all_day: bool = False
    location: str | None = None
    gone: list[str] = []  # times taken out of it
    after: str
    rule: RepeatRule
    calendar: str
    calendar_color: str | None = None
    category: str | None = None
    category_color: str | None = None
    filtered: bool = False
    hidden_calendar: str | None = None
    left_out: str | None = None


class AheadEvent(Model):
    """An event on a calendar Friday reads, past Friday's own weeks: shown as it is, not Friday's yet
    (commands/ahead.py). In the phone's event's shape, `ahead` marking it."""

    id: int
    title: str
    start: str
    end: str
    location: str | None = None
    calendar: str
    calendar_color: str | None = None
    category: str | None = None
    category_color: str | None = None
    filtered: bool = False
    hidden_calendar: str | None = None
    left_out: str | None = None
    ahead: bool = True


class CalendarTarget(Model):
    """A calendar an event can be on, as the Mac's event editor lists them (commands/moving.py)."""

    id: str
    name: str
    via: Literal["google", "mac"]
    account: str | None = None
    color: str | None = None
    device: str | None = None  # another device of yours it's saved through, by its name; None: this one


class CalendarElsewhere(Model):
    """A calendar another device of yours reads into your plan (planner/elsewhere.py)."""

    id: str
    name: str
    color: str | None
    account: str | None
    device: str  # its name


class PhonePaint(Model):
    name: str  # the tag's or kind's
    paint: str | int  # a pigment's id, a hue (an older tag's), or "n", the neutral gray


class PhonePaints(Model):
    """Each tag's and kind's paint. Lists, not maps by name: the phone reads keys as snake_case to camelCase, which
    would change a name like "lab_notes"."""

    tags: list[PhonePaint] = []
    kinds: list[PhonePaint] = []


class PhoneCalendar(Model):
    name: str
    color: str | None = None  # its pigment, set in Settings → Calendars
    hidden: bool = False  # hidden on the Mac: its events are off until you switch them on
