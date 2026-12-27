"""Settings: one validated model per key, defaults, and TOML export and import (DESIGN §17)."""

import copy
import logging
import re
import tomllib
from collections.abc import Mapping
from contextlib import suppress
from functools import cache
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import tomli_w
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)

from friday.core.calendars import (
    NOT_AN_EXAM_FINAL,
    STARTER_CATEGORIES,
    BusySettings,
    CalendarLook,
    CategorySettings,
    check_colors,
)
from friday.core.integrations import DEFAULT_MODELS, INTEGRATION_DEFAULTS, INTEGRATION_TYPES
from friday.core.pace import DEFAULT_PACES, Dials
from friday.core.presets import DEFAULT_PRESETS, Preset
from friday.core.textnorm import TextRules, same_rules
from friday.core.time import WEEKDAYS, Clock, GridSpec

log = logging.getLogger("friday.settings")
HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def minutes_of(hhmm: str) -> int:
    hours, minutes = hhmm.split(":")
    return int(hours) * 60 + int(minutes)


def bedtime_minutes(bedtime: str, wake: str, day_start: int) -> int:
    """A bedtime as minutes from its evening's midnight: past 1440 when it's after midnight, as it is when it comes
    before the day starts (1am) or before you wake (4:30am, waking at noon: that's the next morning, not this one)."""
    bed = minutes_of(bedtime)
    return bed + 1440 if bed < day_start or bed < minutes_of(wake) else bed


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def check_hhmm(value: str) -> str:
    if not HHMM.match(value):
        raise ValueError(f"{value!r} is not a time like 04:00")
    return value


class TimeSettings(Model):
    timezone: str | None = None  # asked at first run
    day_start: str = "04:00"
    week_start: Weekday = "mon"
    horizon_days: int = Field(14, ge=1, le=28)
    fine_days: int = Field(7, ge=0, le=28)
    fine_slot_min: Literal[15, 30] = 15
    coarse_slot_min: Literal[15, 30, 60] = 30
    allocator_weeks: int = Field(12, ge=1, le=52)
    materialize_days: int = Field(120, ge=1)

    _check_day_start = field_validator("day_start")(check_hhmm)

    @field_validator("timezone")
    @classmethod
    def check_timezone(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                ZoneInfo(value)
            except (ZoneInfoNotFoundError, ValueError) as error:
                raise ValueError(f"unknown timezone {value!r}") from error
        return value

    def grid_spec(self) -> GridSpec:
        if self.timezone is None:
            raise ValueError("timezone: not set yet; run `fridayd init`")
        return GridSpec(
            timezone=self.timezone,
            day_start=minutes_of(self.day_start),
            week_start=WEEKDAYS.index(self.week_start),
            horizon_days=self.horizon_days,
            fine_days=self.fine_days,
            fine_slot_units=self.fine_slot_min // 15,
            coarse_slot_units=self.coarse_slot_min // 15,
        )


class StepBudget(Model):
    max_items: int
    cold: int
    warm: int


DEFAULT_MOVE_WEIGHTS = {
    "shift": 1.0,
    "far_shift": 1.5,
    "swap": 1.0,
    "split": 1.0,
    "merge": 1.0,
    "transfer": 1.0,
    "grow": 1.0,
    "shrink": 0.5,
    "insert": 1.0,
    "drop": 0.3,
    "eject": 0.5,
    "remake": 0.3,
}


class EngineSettings(Model):
    stage_policy: Literal["lexpolish", "weighted", "strict"] = "lexpolish"
    weighted_ratio: float = Field(1000, gt=0)
    stage_weights: tuple[int, int, int] = (1_000_000, 1000, 1)
    seed: int = 0
    chains: int | None = Field(None, ge=1)  # None: engine/sampler.CHAINS, the same on every computer
    # Each search's tries. As many however long the list (change 6, 24 Dec): with the big move, 100,000 do what two
    # million small ones did.
    step_budgets: tuple[StepBudget, ...] = (StepBudget(max_items=1000, cold=100_000, warm=100_000),)
    warm_t0: float = 0.01
    t0: float = 0.1
    t1: float = 0.003
    tabu_after_steps: int = 2_500_000
    repair_steps: int = 50_000
    fallback_threshold: int = 60
    fallback_s: float = 5
    fallback_overload_s: float = 15
    # A warm replan with work late starts from a plan that had the full overload search: 5 s finds what changed as
    # well as 15 did in the stress worlds (1 s didn't), so ticks and commands with work late take ~7 s, not ~20.
    fallback_overload_warm_s: float = 5
    fallback_warm_s: float = 1
    fallback_workers: int = 8
    move_weights: dict[str, float] = Field(default_factory=lambda: dict(DEFAULT_MOVE_WEIGHTS))
    scale: int = 100

    @field_validator("move_weights")
    @classmethod
    def check_moves(cls, value: dict[str, float]) -> dict[str, float]:
        if not set(value) <= set(DEFAULT_MOVE_WEIGHTS) or min(value.values(), default=0) < 0:
            raise ValueError(f"needs a weight ≥ 0 for each of {', '.join(DEFAULT_MOVE_WEIGHTS)}")
        return DEFAULT_MOVE_WEIGHTS | value  # weights saved before a move was added go on standing


class PlannerSettings(Model):
    debounce_s: float = 3
    cancel_after_s: float = 1
    assume_unreviewed: Literal["done", "not_done"] = "done"
    timer_hold_min: int = 30
    # A timer stopped sooner than this records nothing (7 Nov: "can you ignore work sessions less then 5 minutes").
    shortest_sitting_min: int = Field(5, ge=1, le=60)
    lock_conflict_tolerance: float = 1
    tentative_match_min: int = 30
    utilization: float = Field(0.8, gt=0, le=0.95)
    pacing_weight: float = Field(2, ge=0)


class ExecutorSettings(Model):
    swap_run_min: int = 30
    swap_count: int = 3
    soon_hours: float = 24
    notify_minutes: int = 120


class SleepDay(Model):
    bedtime: str  # a time before day_start means after midnight
    wake: str
    margin_min: int = Field(ge=0, le=240)

    _check_times = field_validator("bedtime", "wake")(check_hhmm)


class EventKind(Model):
    before_min: int = Field(0, ge=0)
    after_min: int = Field(0, ge=0)


class RuleSpec(Model):
    type: str
    name: str
    weight: float = Field(1.0, ge=0)
    stage: Literal["deadlines", "wellbeing", "preferences"] | None = None
    scope: dict[str, Any] | None = None
    reason: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = True  # switched off in Rules, kept for when you switch it back


def rule(type: str, name: str, weight: float = 1.0, **params: Any) -> RuleSpec:
    return RuleSpec(type=type, name=name, weight=weight, params=params)


def in_quarters(value: Any) -> int:
    """An amount of time a rule keeps ("10m", "1h"; a bare number is quarter hours), in minutes as the plan goes by it:
    whole quarter hours, up, as the engine reads it (engine/rules.parse_units)."""
    from friday.core.dates import parse_duration  # noqa: PLC0415 (dates reads no settings, but keep this light)

    if isinstance(value, int | float):
        return int(value) * 15
    return -(-(parse_duration(str(value)) or 0) // 15) * 15 if value else 0


# The hours Setup's "All of it" saves in the two rules that keep free time, the most either question offers
# (web/src/dialogs/setupWeek.ts): as many or more are all of it.
ALL_OF_IT = {"weekday_evenings": 5.0, "weekends": 13.0}


def all_of_it(rule: Any) -> bool:
    """Whether a rule keeps the whole of a weekday evening, or of a weekend day, free: to your bedtime, from when the
    evening starts or from getting up, by your own hours (24 Dec, the user's answer: it kept 10am to 11pm, and an
    evening until 11pm). One saved before then says the same, so it's all of it too. Not one whose hours were given
    another way (friday.toml, Settings → Advanced): those are its hours."""
    most = ALL_OF_IT.get(rule.name)
    if most is None or rule.type != "reserve":
        return False
    own = next(r.params for r in REFERENCE_RULES if r.name == rule.name)
    told = ["end"] if rule.name == "weekday_evenings" else ["start", "end"]  # Setup asks when an evening starts
    return in_quarters(rule.params.get("free")) >= most * 60 and all(rule.params.get(k) == own[k] for k in told)


def breathing_room(rules: list[RuleSpec]) -> Any:
    """A to-do's breathing room between blocks in minutes, by its area's name and its kind (the `buffer` rule: its
    own, its area's or its kind's, whichever is most, in whole quarter hours); 0 with the rule off."""
    found = next((r for r in rules if r.type == "buffer" and r.enabled), None)
    params = found.params if found else {}

    def room(area: str | None, preset: str | None) -> int:
        return max(
            in_quarters(params.get("minutes")),
            in_quarters((params.get("by_area") or {}).get(area or "")),
            in_quarters((params.get("by_preset") or {}).get(preset or "")),
        )

    return room


NOT_ROUTINES = {"except_preset": ["Routine"]}
REFERENCE_RULES = (
    rule("late_work", "late_work", 10, overflow_extra_hours=48),
    # personal's: each late task counts, and lateness costs more the later it is.
    rule("late_tasks", "late_tasks", 10, hours=48, square_hours=96),
    rule("quota", "quota", 3),
    # Meals and other routines aren't work: counted as load, any wellbeing cost outweighed a whole meal (M16).
    RuleSpec(
        type="late_night",
        name="late_night",
        scope=NOT_ROUTINES,
        params={"gradient_start": "22:00", "a": 2, "b": 20, "debt_factor": 0.5},
    ),
    # Reading too (light work): a 5-hour reading in one go was as long as any problem set allowed to run (M15).
    RuleSpec(
        type="deep_run", name="deep_run", weight=4, scope={"energy": ["deep", "light"]}, params={"threshold": "3h"}
    ),
    RuleSpec(
        type="reserve",
        name="weekday_evenings",
        weight=2,
        scope=NOT_ROUTINES,
        params={"days_except": ["sat", "sun"], "start": "18:00", "end": "23:00", "free": "2h"},
    ),
    RuleSpec(
        type="reserve",
        name="weekends",
        weight=2,
        scope=NOT_ROUTINES,
        params={"days": ["sat", "sun"], "start": "10:00", "end": "23:00", "free": "4h"},
    ),
    RuleSpec(type="daily_load", name="daily_load", weight=5, scope=NOT_ROUTINES, params={"threshold": "8h"}),
    # A preference, not wellbeing: there, evening out a day by half an hour beat keeping work in one sitting, and a
    # heavy week's 2-hour readings were cut into scraps to hold every day at 3 hours (M15).
    RuleSpec(type="even_load", name="even_load", weight=1, stage="preferences"),
    rule("energy", "energy", 1),
    rule("soft_late", "soft_late", 3),
    rule("unscheduled", "unscheduled", 0.5, base=1),
    rule("chunk_cost", "chunk_cost", 10),
    # Off until you set a buffer (Settings → Schedule, or per tag and kind): 0 minutes makes no measures.
    rule("buffer", "buffer", 3, minutes="0m", by_area={}, by_preset={}),
    # Exam prep a little on each day before the exam rather than all on one (14 Nov: "bring spread back in", said as
    # what it does; tasks aren't marked spread). Where the built-in "spread" rule stood until then (migration 036).
    RuleSpec(type="spread", name="exam_prep_spread", weight=3, scope={"preset": ["Exam prep"]}),
    # One course for a stretch (8 Nov: "math for the entire time not 3 different things"), a count per switch.
    rule("same_course", "same_course", 2),
    rule("target_shortfall", "target_shortfall", curve=[[0.4, 8], [1.0, 3]]),
    rule("elastic_shortfall", "elastic_shortfall", steep=20, gentle=2),
    # A meal below its minimum is a skipped meal: wellbeing, which a preference lost to every evening kept free. Its
    # ideal length stays a preference above, or a 60-minute dinner beat keeping work in one sitting (M16).
    RuleSpec(type="elastic_shortfall", name="elastic_minimum", stage="wellbeing", params={"steep": 20, "gentle": 0}),
    rule("open_value", "open_value", curve=[[0.5, 1], [1.0, 0.5]]),
    # With nothing else to choose between free hours, work landed on its due evening while side projects took the
    # days before; a day's lead costs nothing else. Exam prep belongs in the days just before the exam (M15).
    RuleSpec(
        type="finish_early", name="finish_early", weight=1, scope={"except_preset": ["Exam prep"]}, params={"days": 1}
    ),
    # In the wellbeing stage, not its type's default (preferences): there, any wellbeing gain outweighed keeping the
    # plan, and replans reshuffled hours of work for nothing (PROGRESS decision 120).
    RuleSpec(
        type="minimize_changes",
        name="minimize_changes",
        weight=1,
        stage="wellbeing",
        params={"preferred_multiplier": 10},
    ),
)


class TemplateStep(Model):
    """One child of a project made from a template: its share of the project's hours, in order."""

    title: str
    share: float = Field(gt=0)
    preset: str | None = None


DEFAULT_TEMPLATES = {
    "Essay": (TemplateStep(title="Outline", share=0.15), TemplateStep(title="Draft", share=0.5),
              TemplateStep(title="Revise", share=0.35)),
    "Presentation": (TemplateStep(title="Research", share=0.4), TemplateStep(title="Slides", share=0.4),
                     TemplateStep(title="Rehearse", share=0.2)),
}  # fmt: skip

# Out of school (Setup asks), a project's templates are work's, as its kinds are (17 Nov: "students should not get the
# same options as non-students"); yours once you save or delete one (core.settings DEFAULTS has the student's)
WORK_TEMPLATES = {
    "Report": (TemplateStep(title="Research", share=0.3), TemplateStep(title="Draft", share=0.45),
               TemplateStep(title="Review", share=0.25)),
    "Presentation": (TemplateStep(title="Prepare", share=0.4), TemplateStep(title="Slides", share=0.4),
                     TemplateStep(title="Rehearse", share=0.2)),
    "Event": (TemplateStep(title="Plan", share=0.3), TemplateStep(title="Book", share=0.25),
              TemplateStep(title="Invite", share=0.2), TemplateStep(title="Final checks", share=0.25)),
}  # fmt: skip


class PaceSettings(Model):
    default: str = "Normal"
    weekly: dict[str, str] = {}  # weekday → pace, every week ("go easier on Saturdays"): {"sat": "Easy"}
    switch_stability: float = Field(0.2, ge=0, le=1)


class LearnSettings(Model):
    weights: Literal["off", "suggest", "auto"] = "suggest"
    durations: Literal["off", "suggest", "auto"] = "suggest"  # off: every new length is its kind's usual one (§6.6)
    energy: Literal["off", "suggest", "auto"] = "suggest"  # learned good and bad hours (§21.7)
    drag_weight: float = 3
    prior_sd: float = 1
    theta_min: float = 0.02
    answer_scale: float = 0.05
    state_inference: Literal["off", "on"] = "off"
    state_gate_nats: float = 2
    proposals: Literal["off", "ask"] = "ask"
    proposal_from_week: int = 6
    proposal_every_weeks: int = 2
    proposal_min_gain: float = 0.114
    proposal_min_comparisons: int = 40  # fewer answers give false proposals (M9 measurements, PROGRESS decision 119)
    questions_per_day: int = 3  # one-tap comparisons in the evening review; §21.4 had 2 a week, too few to learn
    questions_per_week: int = 15
    query_stop_disagreement: float = 0.2


class FadingLate(Model):
    """Work that matters less the longer it's overdue (3 Nov: "have the importance of doing a reading on time
    deteriorate as time goes on"; "Half every 3 days", and once faded it stays, planned only in spare time). Its
    importance halves every `half_life_days` it is late, so a reading a week late gives way to work still on time,
    where by default the later work is, the more urgent it gets. Pointless once late (`pointless_late`) wins over it."""

    kinds: tuple[str, ...] = ()
    titles: tuple[str, ...] = ()  # patterns (regular expressions, any case)
    half_life_days: float = Field(3.0, gt=0, le=60)

    def covers(self, preset: str | None, title: str) -> bool:
        if preset in self.kinds:
            return True
        return any(_matches(pattern, title) for pattern in self.titles)

    def factor(self, overdue_min: float) -> float:
        """What's left of its importance after `overdue_min` minutes late: 1 on time, ½ one half-life late."""
        return 0.5 ** (max(0.0, overdue_min) / (self.half_life_days * 1440))


class PointlessLate(Model):
    """Work that's pointless once its deadline has passed: never planned after it (exam prep due before its exam: never
    once the exam starts, planner/prep.py)."""

    kinds: tuple[str, ...] = ("Exam prep",)  # prep for an exam is no use after the exam
    titles: tuple[str, ...] = ()  # patterns (regular expressions, any case), from rules like "no point … after …"

    def covers(self, preset: str | None, title: str) -> bool:
        if preset in self.kinds:
            return True
        return any(_matches(pattern, title) for pattern in self.titles)


def _matches(pattern: str, title: str) -> bool:
    try:
        return re.search(pattern, title, re.IGNORECASE) is not None
    except re.error:
        return False


class ExamFocus(Model):
    """personal's exam focus: in the days before an exam, other courses' work that is due after it
    waits until the exam is over, when a day and half again its length are left before its own due. A rule (14 Nov:
    "this kind of thing should always be a rule and shouldn't be stored in another way"), type `exam_focus`, whose
    params these are; off until you add it in Rules ("focus on exams 3 days before"). `exam_focus_of` reads it."""

    on: bool = False
    days_before: int = Field(3, ge=0, le=14)  # 0: the exam's own day, until it starts (19 Nov)
    words: tuple[str, ...] = ("exam", "prelim", "midterm", "final")

    def finds(self, title: str) -> bool:
        """Whether a title is an exam's: one of the words in it, as a word, or its plural ("finals", as the Exam
        category reads it, 15 Nov), and "final" not a final project or the like (`NOT_AN_EXAM_FINAL`). No words (or
        blank ones) find nothing: an empty pattern matched every event, so every event was an exam (audit, 12 Nov)."""
        said = [w.strip() for w in self.words if w.strip()]
        if not said:
            return False
        each = [re.escape(w) + ("s?" + NOT_AN_EXAM_FINAL if w.lower() in ("final", "finals") else "s?") for w in said]
        return re.search(r"\b(" + "|".join(each) + r")\b", title, re.IGNORECASE) is not None


EXAM_FOCUS_NAME = "you:exam-focus"  # one exam focus rule: a new one takes its place


def exam_focus_of(settings: Mapping[str, Any]) -> ExamFocus:
    """Exam focus as its rule says it: the first switched-on `exam_focus` rule, or off."""
    for rule in settings["rules"]:
        if rule.type == "exam_focus" and rule.enabled:
            days = int(rule.params.get("days_before", 3))
            words = tuple(rule.params.get("words") or ExamFocus().words)
            return ExamFocus(on=True, days_before=min(14, max(0, days)), words=words)
    return ExamFocus()


def exam_focus_days(settings: Mapping[str, Any], exam_id: int | None, title: str) -> int | None:
    """How many days before an exam its course has to itself, or None: the exam's own (its popup, 19 Nov, a user's
    notes: "an argument for each exam focus time to be different - you wouldn't study as much for a quiz compared to a
    prelim"), else the rule's when it's on and the title is an exam's. Someone without exams has neither."""
    each = settings.get("exam_focus_each") or {}
    if exam_id is not None and str(exam_id) in each:
        own = each[str(exam_id)]
        return None if own is None else min(14, max(0, int(own)))  # null: none for this exam; 0: its own day
    focus = exam_focus_of(settings)
    return focus.days_before if focus.on and focus.finds(title) else None


def exam_focus_start(start_utc: int, days: int, settings: Mapping[str, Any]) -> int:
    """When an exam's focus begins: `days` days before it, or with 0 its own day's start (your day starts at 4am,
    say), so "on the day of a prelim, until it" has a morning to work with."""
    if days:
        return start_utc - days * 1440
    from friday.core.time import planning_date, planning_day_start_utc  # noqa: PLC0415 (time reads settings' types)

    tz, day_start = settings["time"].timezone, minutes_of(settings["time"].day_start)
    return planning_day_start_utc(planning_date(start_utc, tz, day_start), tz, day_start)


def exam_focus_rule(days_before: int, words: tuple[str, ...] | None = None) -> RuleSpec:
    """The rule a saved exam focus setting became (friday.toml's [exam_focus], before 14 Nov)."""
    days = min(14, max(0, int(days_before)))
    said = ("Focus on an exam's course on its day, until it starts" if days == 0 else
            f"Focus on an exam's course {'the day' if days == 1 else f'{days} days'} before it")  # fmt: skip
    return RuleSpec(type="exam_focus", name=EXAM_FOCUS_NAME, weight=0, reason=said,
                    params={"days_before": days, "words": list(words or ExamFocus().words)})  # fmt: skip


class PhoneAccess(Model):
    """Friday on your phone over Tailscale (C61): off, Friday answers on this Mac alone; on, also at its Tailscale
    address, to phones you've paired (Settings → Phone)."""

    on: bool = False


class MealTracking(Model):
    """Recording your meals (Sleep & meals): off until you turn it on. When on, the Now bar offers "Eating now" around
    mealtimes and "Done eating" while you eat, and Friday learns when you eat, for how long and what you skip
    (`learn/meals.py`); a meal's real length is offered for its routine, never changed without a yes."""

    on: bool = False
    min_days: int = Field(4, ge=2, le=30)  # days of a meal a weekday group needs before Friday says what's usual


class SleepTracking(Model):
    """Recording your sleep (Settings → Schedule): off until you turn it on. When on, the Now bar has one-tap "I'm up",
    "Ready to work" and "Going to bed", and Friday learns from them (`learn/sleep.py`): your real bedtime and wake time
    (offered, never changed without a yes), your morning routine (kept light) and your sleep debt."""

    on: bool = False
    min_nights: int = Field(4, ge=2, le=30)  # recorded nights a weekday group needs before Friday suggests times
    morning_hours: float = Field(4.0, ge=1, le=8)  # how long after waking "Ready to work" stays on offer


class Sittings(Model):
    """personal's split preference: "I like to do things in one go, but split problem sets first".
    `one_go` makes splitting cost `factor` times more, except for the kinds in `split_first`, which cost half."""

    one_go: bool = False
    split_first: tuple[str, ...] = ()
    factor: float = Field(3.0, ge=1, le=10)


class TextSettings(Model):
    abbreviations: dict[str, str] = Field(
        default_factory=lambda: {
            "ps": "problem set",
            "pset": "problem set",
            "hw": "homework",
            "ch": "chapter",
            "chap": "chapter",
            "lec": "lecture",
            "assn": "assignment",
            "proj": "project",
        }
    )
    numbered_words: tuple[str, ...] = (
        "part", "chapter", "unit", "week", "lecture", "lab", "homework", "set", "exam", "midterm", "quiz",
        "project", "assignment", "module", "section", "volume", "book", "phase", "session", "lesson",
    )  # fmt: skip
    stopwords: tuple[str, ...] = ("a", "an", "the", "of", "for", "on", "to")

    def rules(self) -> TextRules:
        return same_rules(
            TextRules(dict(self.abbreviations), frozenset(self.numbered_words), frozenset(self.stopwords))
        )


class EstimateSettings(Model):
    window_days: int = 365
    area_bonus: float = 0.2
    min_similarity: float = 0.5  # the share of their words two titles have in common to be alike
    k: int = 5
    min_samples: int = 3
    bias_window: int = 20
    bias_min_samples: int = 5
    bias_threshold: float = 1.15
    bias_consistency: float = 0.7
    cushion: bool = True  # plan your estimates at how far over you consistently run
    cushion_cap: float = Field(2.0, ge=1)


class NotifySettings(Model):
    """The morning brief's switch, the address your phone reaches Friday at (for the links in the Friday calendar's
    events), and the one switch notifications have (21 Dec, approved: UI/goals-4-2/notifications.html): the Inbox's
    new things, on all your devices. An event alerts as its own Alert says; a device is quieted in its own settings.
    A setting saved before notifications were removed (27 Oct: its channels, quiet hours, kinds) still reads: what's
    gone is dropped, and its brief switch kept."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    app_url: str | None = None  # e.g. a tailnet https URL
    morning_brief: bool = True  # open the brief with Friday's first look each morning
    inbox: bool = True  # tell you about each new thing in your Inbox, once (Settings → Inbox notifications)

    @model_validator(mode="before")
    @classmethod
    def brief_from_before(cls, value: Any) -> Any:
        if isinstance(value, dict) and "morning_brief" not in value and isinstance(value.get("types"), dict):
            return {**value, "morning_brief": value["types"].get("morning_brief", True)}
        return value


class JobsSettings(Model):
    nightly_replan_at: str = "03:30"
    tick_replan_min: int = 15
    backup_keep: int = 14

    @field_validator("nightly_replan_at")
    @classmethod
    def a_time(cls, value: str) -> str:
        """A clock time, "03:30" or "3:30": the job loop reads it before each pass, and "noon" stopped every job until
        Friday started again (audit, 12 Nov)."""
        if not re.match(r"^([01]?\d|2[0-3]):[0-5]\d$", value):
            raise ValueError(f"{value!r} is not a time like 03:30")
        return value


class ServerSettings(Model):
    port: int = 8765
    data_dir: str = "~/.local/share/friday"
    log_level: Literal["debug", "info", "warning", "error"] = "info"
    allow_plugins: bool = True


class UpdateSettings(Model):
    """When a downloaded update is swapped in: right away, or when you quit Friday."""

    restart: Literal["now", "quit"] = "now"


class Pause(Model):
    """What a break pauses (18 Nov: "every repeating event pauses by default, and a setting configures it"; "say
    somebody has 20 calendars connected"). Only repeating events pause: one-off events stay. `repeating` "all":
    every repeat pauses except those on `calendars`; "only": just the repeats on `calendars`. A repeat named in
    `series_kept` or `series_paused` goes its own way whatever its calendar. Tasks with one of `tags` wait until the
    break is over."""

    repeating: Literal["all", "only"] = "all"
    calendars: list[str] = []
    series_kept: list[int] = []
    series_paused: list[int] = []
    tags: list[str] = []


class BreakSettings(Model):
    """Your defaults for every break (Settings → Breaks); a break can say otherwise for itself."""

    work_min: int = Field(120, ge=15, le=1440)  # Light: about this much work a day (19 Nov: time, not things)
    pause: Pause = Pause()
    plan_meals: bool = False  # 18 Nov: "don't plan meals and sleep as usual during break on default"
    plan_repeating: bool = False  # 21 Nov: "on vacation, errands/other repeated tasks should be turned off by default"
    keep_sleep: bool = False
    # Its meals and sleep counted toward what's usual (Insights, learning): a switch apart from planning them (30 Nov)
    count_meals: bool = False
    count_sleep: bool = False

    @model_validator(mode="before")
    @classmethod
    def things_were_time(cls, data: Any) -> Any:
        """A default saved before 19 Nov as "about N things a day" (a kept Friday Test user) reads as N x 45 min."""
        if isinstance(data, dict) and "per_day" in data:
            things = data["per_day"]
            data = {k: v for k, v in data.items() if k != "per_day"}
            if "work_min" not in data and isinstance(things, int):
                data["work_min"] = things * 45
        return data


class TodoView(Model):
    """How your To-do page lists your work: grouped by kind, by when or by tag; sorted by next up, due date, length or
    title; and whether what's done shows. Kept with your settings, not in one browser, so the iPhone app can list things
    in the same order (11 Dec, the user: "Follow my Mac's choice")."""

    group: Literal["Kind", "When", "Tag"] = "Kind"
    sort: Literal["Next up", "Due date", "Length", "Title"] = "Next up"
    show_done: bool = False


SHORTCUT = re.compile(r"^(ctrl\+)?(alt\+)?(shift\+)?(cmd\+)?[^+\s]+$")  # modifiers in this order, then the key


def shortcut(value: str) -> str:
    if not SHORTCUT.match(value):
        raise ValueError(f"{value!r} isn't a shortcut: modifiers (ctrl, alt, shift, cmd, in that order) and a key")
    return value


def from_any_app(value: str) -> str:
    """One from any app holds ⌃ or ⌘: a key alone, or with only ⌥ or ⇧, types a character in every app (⌥Space is a
    non-breaking space), which it would take."""
    if not any(f"{modifier}+" in shortcut(value) for modifier in ("ctrl", "cmd")):
        raise ValueError(f"{value!r} needs ⌃ or ⌘ to work from any app: without, it types a character in every app")
    return value


class Shortcuts(Model):
    """Friday's keyboard shortcuts, all set in Settings → Shortcuts (21 Dec, approved: UI/shortcuts/index.html; the
    user's recording of 20 Dec: the keys from any app took ⌃Space and ⌃⌥Space from switching input sources). The keys
    from any app, which the Mac app registers unless your Mac or another app uses them (`shortcuts_report`), as
    modifiers and the key's place on the keyboard ("ctrl+alt+cmd+KeyF"); and the in-app keys you changed, by action, as
    the key types it ("q", "cmd+k"); the rest are Friday's (web/src/lib/shortcuts.ts)."""

    anywhere: bool = True  # use the keys from any app
    open: Annotated[str, AfterValidator(from_any_app)] = "ctrl+alt+cmd+KeyF"  # open Friday, or tuck it away
    new_event: Annotated[str, AfterValidator(from_any_app)] = "ctrl+alt+cmd+KeyN"
    ask_claude: Annotated[str, AfterValidator(from_any_app)] = "ctrl+alt+cmd+KeyA"
    keys: dict[str, Annotated[str, AfterValidator(shortcut)]] = {}


class Look(Model):
    """How Friday looks wherever you open it (Settings → Appearance): the theme, the accent's hue, soft or solid
    blocks, the heading face and weight, the hours a day shows, how deadlines show and the to-do rows. Kept with your
    settings, not in one window, so the iPhone app looks the same (17 Dec, the user: "does the app copy over display
    settings from the real friday or not. if not it should"). Each window's chrome, glow and Now bar stay its own."""

    theme: Literal["Dark", "Light", "Match system"] = "Match system"
    accent_hue: int = Field(255, ge=0, le=360)
    blocks: Literal["Soft", "Solid"] = "Soft"
    head_font: Literal["Serif", "Archivo", "Inter"] = "Serif"
    head_weight: Literal["Bold", "Black"] = "Bold"
    hours: Literal["Waking", "All day"] = "Waking"
    deadlines: Literal["Chips", "Lanes"] = "Chips"
    todo_rows: Literal["Compact", "Detailed"] = "Compact"


# How things are shown, or how mail is read: never what's planned, so changing one doesn't replan (23 Dec, the audit:
# Outlook's sign-in switching mail on, or a local model finished downloading, left "Replanning" showing with nothing
# to replan and nobody asked to).
VIEW_ONLY = frozenset({"todo_view", "look", "shortcuts", "gmail", "llm"})

SETTINGS_TYPES: dict[str, Any] = {
    "time": TimeSettings,
    # the clock every time is shown on (Settings → Appearance → Clock): the app, the server's sentences and the command
    # line; a key of its own, so a friday.toml that sets [time] leaves it yours to change in the app
    "clock": Clock,
    "engine": EngineSettings,
    "planner": PlannerSettings,
    "executor": ExecutorSettings,
    "sleep": dict[Weekday, SleepDay] | None,  # set at first run
    "daily_cap": dict[Weekday, float],
    "event_kinds": dict[str, EventKind],
    "presets": dict[str, Preset],
    "kind_order": tuple[str, ...],  # presets, most important first: who gets the time when it can't all fit
    "short_term_first": bool,  # the Short term list's work comes before anything on the Long term list
    "school": bool,  # in school (Setup asks, C97): school kinds and schoolwork shown and guessed; off, never
    "mac_plan": bool,  # the plan as a "Friday" calendar on this Mac, in iCloud, so the iPhone shows it (C113)
    "sleep_tracking": SleepTracking,
    "meal_tracking": MealTracking,
    "phone": PhoneAccess,  # Friday on your phone over Tailscale (C61)
    "rules": tuple[RuleSpec, ...],
    "templates": dict[str, tuple[TemplateStep, ...]],
    "paces": dict[str, Dials],
    "pace": PaceSettings,
    "energy_map": tuple[tuple[float, ...], ...],
    "learn": LearnSettings,
    "text": TextSettings,
    "estimate": EstimateSettings,
    "notify": NotifySettings,
    "jobs": JobsSettings,
    "server": ServerSettings,
    "updates": UpdateSettings,  # Friday's own updater
    "notes": tuple[str, ...],  # what you've told Friday about yourself, read by the AI with everything it reads
    "categories": CategorySettings,  # events colored by their titles, and the filter
    "busy": BusySettings,  # which events count as busy when planning
    "pointless_late": PointlessLate,  # work never planned after its due
    "fading_late": FadingLate,  # work that matters less the longer it's overdue (3 Nov)
    "sittings": Sittings,  # one go, and which kinds to split first
    "calendar_look": CalendarLook,  # each calendar's pigment and toolbar button
    "breaks": BreakSettings,  # your defaults for a break (vacation days)
    "todo_view": TodoView,  # how the To-do page lists your work, followed by the iPhone app
    "look": Look | None,  # how Friday looks, followed by the iPhone app; None until the Mac's window sends its own
    "shortcuts": Shortcuts,  # the keys from any app and the in-app keys you changed (Settings → Shortcuts)
    # an exam's own days of focus before it, by its id: 0 its own day, null none; one not here follows the rule (19 Nov)
    "exam_focus_each": dict[str, int | None],
    **INTEGRATION_TYPES,
}
ADAPTERS = {key: TypeAdapter(kind) for key, kind in SETTINGS_TYPES.items()}
MAX_NOTES, MAX_NOTE_CHARS = 40, 300

DEFAULTS: dict[str, Any] = {
    "time": TimeSettings(),
    "clock": "12h",
    "engine": EngineSettings(),
    "planner": PlannerSettings(),
    "executor": ExecutorSettings(),
    "sleep": None,
    "daily_cap": dict.fromkeys(WEEKDAYS, 10.0),
    "event_kinds": {
        "class": EventKind(before_min=10, after_min=10),
        "meeting": EventKind(before_min=5, after_min=5),
        "exam": EventKind(before_min=15),
        "shove": EventKind(),
        "other": EventKind(),
    },
    "presets": DEFAULT_PRESETS,
    "kind_order": (),
    "short_term_first": False,
    "school": True,  # Friday began as a student's; Setup asks anyone new (C97)
    "mac_plan": False,  # off until you switch it on in its box
    "sleep_tracking": SleepTracking(),
    "meal_tracking": MealTracking(),
    "phone": PhoneAccess(),
    "rules": REFERENCE_RULES,
    "templates": DEFAULT_TEMPLATES,
    "paces": DEFAULT_PACES,
    "pace": PaceSettings(),
    "energy_map": tuple((0.0,) * 48 for _ in WEEKDAYS),
    "learn": LearnSettings(),
    "text": TextSettings(),
    "estimate": EstimateSettings(),
    "notify": NotifySettings(),
    "jobs": JobsSettings(),
    "server": ServerSettings(),
    "updates": UpdateSettings(),
    "notes": (),
    "categories": CategorySettings(categories=STARTER_CATEGORIES),
    "busy": BusySettings(),
    "pointless_late": PointlessLate(),
    "fading_late": FadingLate(),
    "sittings": Sittings(),
    "calendar_look": CalendarLook(),
    "breaks": BreakSettings(),
    "todo_view": TodoView(),
    "look": None,
    "shortcuts": Shortcuts(),
    "exam_focus_each": {},
    **INTEGRATION_DEFAULTS,
}


def validate_value(key: str, value: Any) -> Any:
    """The validated value for one key; raises ValueError naming the key and field."""
    if key not in ADAPTERS:
        raise ValueError(f"{key}: no such settings key")
    try:
        parsed = ADAPTERS[key].validate_python(value)
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(part) for part in (key, *first["loc"]))
        raise ValueError(f"{where}: {first['msg']}") from error
    check_whole_value(key, parsed)
    return parsed


def changed_in_part(key: str, now: Any, given: Any) -> Any:
    """A setting with only what's named changed, as a table of friday.toml and a change by name (settings_set) mean it
    (24 Dec, the second audit: a [time] table with only `day_start` took the timezone away, and with it every plan).
    What isn't named keeps its value, also in a part that has fields of its own (one night, one pace, the breaks'
    pause); a list, and a mapping of your own names inside a part (the week's paces), is given whole. `now` is the
    setting as loaded; the answer is still to be validated."""
    if key == "llm" and isinstance(given, dict) and given.get("provider", now.provider) != now.provider:
        # Another AI brings its own models and address, unless they're named: Claude's don't run on OpenAI, and OpenAI
        # isn't at the last one's address (23 Dec, the audit: it was asked there, with its key).
        kept = {k: v for k, v in fields_of(now).items() if k not in ("model", "small_model", "base_url")}
        return kept | given
    if key == "llm" and isinstance(given, dict) and now.provider == "none" and "provider" not in given:
        # A model of a provider's own, named while none is chosen, chooses it: friday.toml's [llm] with only
        # `model = "claude-…"` meant Claude before there was a None (24 Dec)
        named = next((p for p, own in DEFAULT_MODELS.items() if given.get("model") in own), None)
        return laid_over(now, given) | ({"provider": named} if named else {})
    return laid_over(now, given) if isinstance(now, BaseModel | dict) else given


def laid_over(now: BaseModel | dict[str, Any], given: Any) -> Any:
    if not isinstance(given, dict):
        return given
    fields = fields_of(now) if isinstance(now, BaseModel) else now
    inner = {k: laid_over(fields[k], v) for k, v in given.items() if isinstance(fields.get(k), BaseModel)}
    return {**fields, **given, **inner}


def fields_of(model: BaseModel) -> dict[str, Any]:
    return {name: getattr(model, name) for name, field in type(model).model_fields.items() if not field.exclude}


def known(key: str) -> bool:
    """Whether a stored key is one this version has. One from another version is passed over and stays in the data
    (23 Dec, the audit: back from a test version, Friday stopped while starting, every time, on a setting it didn't
    know)."""
    if key not in ADAPTERS:
        passed_over(key)
    return key in ADAPTERS


def stored_value(key: str, value: Any) -> Any:
    """A stored value, without the fields this version doesn't have (as `known`)."""
    try:
        return validate_value(key, value)
    except ValueError as error:
        found = error.__cause__.errors() if isinstance(error.__cause__, ValidationError) else []
        odd = [e["loc"] for e in found if e["type"] == "extra_forbidden"]
        if not odd:
            raise
        passed_over(f"{key}: {', '.join(str(where[-1]) for where in odd)}")
        return validate_value(key, without(value, odd))


@cache  # the settings are read with every request: said once
def passed_over(what: str) -> None:
    log.warning("a setting of another version is passed over: %s", what)


def without(value: Any, places: list[tuple[int | str, ...]]) -> Any:
    """The value without the fields at these places in it."""
    value = copy.deepcopy(value)
    for *way, last in places:
        inner = value
        with suppress(KeyError, IndexError, TypeError):  # a place named by a type's own label, not the value's
            for step in way:
                inner = inner[step]
            del inner[last]
    return value


def check_whole_value(key: str, value: Any) -> None:
    if key == "sleep" and value is not None and set(value) != set(WEEKDAYS):
        raise ValueError("sleep: needs every weekday")
    if key == "daily_cap" and (set(value) != set(WEEKDAYS) or min(value.values()) < 0):
        raise ValueError("daily_cap: needs hours ≥ 0 for every weekday")
    if key == "energy_map" and (len(value) != 7 or any(len(row) != 48 or min(row) < 0 for row in value)):
        raise ValueError("energy_map: needs 7 rows of 48 half-hour prices ≥ 0")
    if key == "templates" and any(not steps for steps in value.values()):
        raise ValueError("templates: each needs at least one step")
    if key == "notes" and (len(value) > MAX_NOTES or any(len(n) > MAX_NOTE_CHARS or not n.strip() for n in value)):
        raise ValueError(f"notes: at most {MAX_NOTES}, each 1–{MAX_NOTE_CHARS} characters")
    if key == "rules" and len({r.name for r in value}) != len(value):
        raise ValueError("rules: names must be unique")
    if key in ("categories", "calendar_look"):
        check_colors(value)


def to_json(key: str, value: Any) -> Any:
    return ADAPTERS[key].dump_python(value, mode="json")


def export_toml(values: dict[str, Any]) -> str:
    document = {key: drop_none(to_json(key, values[key])) for key in SETTINGS_TYPES if values.get(key) is not None}
    return tomli_w.dumps(document)


def import_toml(text: str) -> dict[str, Any]:
    """Every key from TOML, validated before anything is returned; keys left out keep their defaults."""
    document = tomllib.loads(text)
    focus = document.pop("exam_focus", None)  # a setting until 14 Nov: now the rule it says
    unknown = set(document) - set(SETTINGS_TYPES)
    if unknown:
        raise ValueError(f"{sorted(unknown)[0]}: no such settings key")
    values = DEFAULTS | {key: validate_value(key, value) for key, value in document.items()}
    if focus is not None:
        said = ExamFocus.model_validate(focus)
        kept = tuple(r for r in values["rules"] if r.type != "exam_focus")
        values["rules"] = (*kept, exam_focus_rule(said.days_before, said.words)) if said.on else kept
    return values


def drop_none(value: Any) -> Any:
    # TOML has no null; a missing key reads back as the model's default, which is None for these fields.
    if isinstance(value, dict):
        return {k: drop_none(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [drop_none(v) for v in value]
    return value
