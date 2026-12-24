"""Price rules, four tests each (DESIGN §12.5): zero when untriggered, an exact hand-computed value,
avoidance when a free alternative exists, and the 15/30-minute zone boundary. Costs are in scaled points,
100 to the point; a slot costs round(weight × price per hour × hours × 100)."""

from datetime import date
from typing import Any

import pytest

from friday.core.pace import Dials, scales
from friday.engine.evaluate import evaluate
from tests.engine.brute import brute_force
from tests.engine.direct_eval import direct_rule_costs
from tests.engine.helpers import BOUNDARY, MON10, at, item, plan, problem, zone_problem

B = BOUNDARY
FAR = at(6, "12:00")  # a due date beyond every test horizon


def cost(p, slots_by_item, rule: str) -> int:  # noqa: ANN001
    ev = evaluate(p, slots_by_item)
    assert ev.rule_totals == direct_rule_costs(p, slots_by_item)
    # late_night's price past bedtime is built beside it in the deadlines stage ("Sleep first", 4 Dec:
    # build.sleep_first): the rule's price is both parts
    return ev.rule_totals[rule] + ev.rule_totals.get(f"{rule}:past_bed", 0)


def assert_avoided(p, rule: str, key: str = "item:1") -> None:  # noqa: ANN001
    """Every optimal plan places all of the item and pays nothing for the rule."""
    result = brute_force(p)
    for best in result.plans:
        assert evaluate(p, best).rule_totals[rule] == 0
        assert sum(int(p.grid.units[s]) for s in best[key]) >= p.items[key].need


# late_work: weight 10, importance × hours late, overflow priced at the horizon end plus 48 h


def test_late_work_is_zero_on_time() -> None:
    p = problem([item("assignment", 1, duration_units=4, due_utc=MON10 + 60, importance=4)], ["late_work"])
    assert cost(p, plan(item_1=(0, 1, 2, 3)), "late_work") == 0


def test_late_work_slot_and_overflow_prices() -> None:
    p = problem([item("assignment", 1, duration_units=4, due_utc=MON10 + 60, importance=4)], ["late_work"])
    assert cost(p, plan(item_1=(1, 2, 3, 4)), "late_work") == 250  # last slot ends 0.25 h late: 4 × 0.25 × 10 × 0.25
    assert cost(p, plan(item_1=()), "late_work") == 4 * 49_000  # per unit: 4 × (1 h + 48 h) × 0.25 × 10
    far = problem([item("assignment", 1, duration_units=4, due_utc=FAR, importance=4)], ["late_work"])
    assert cost(far, plan(item_1=()), "late_work") == 0  # due beyond the horizon: overflow isn't late yet


def test_late_work_is_avoided_when_time_before_the_due_is_free() -> None:
    p = problem([item("assignment", 1, duration_units=2, due_utc=MON10 + 45, min_chunk_units=1)], ["late_work"])
    assert_avoided(p, "late_work")


def test_late_work_across_the_zone_boundary() -> None:
    p = zone_problem([item("assignment", 1, duration_units=2, due_utc=at(1, "04:15"), importance=4)], ["late_work"])
    assert cost(p, plan(item_1=(B,)), "late_work") == 500  # 04:00–04:30 ends 0.25 h late: 4 × 0.25 × 10 × 0.5 h
    assert cost(p, plan(item_1=(B - 2, B - 1)), "late_work") == 0


# late_tasks (personal's): weight 10, a count per hard task late at all (importance × 48) and
# importance × h² / 96 per unit late; unplaced work counts as late.

LATE_TASKS = ["late_tasks"]


def test_late_tasks_is_zero_on_time() -> None:
    p = problem([item("assignment", 1, duration_units=4, due_utc=MON10 + 60, importance=4)], LATE_TASKS)
    assert cost(p, plan(item_1=(0, 1, 2, 3)), "late_tasks") == 0


def test_late_tasks_counts_a_late_task_once_and_squares_its_hours() -> None:
    p = problem([item("assignment", 1, duration_units=4, due_utc=MON10 + 60, importance=4)], LATE_TASKS)
    # one task late, counted once: 10 × 4 × 48 × 100 = 192000; slot 4 ends 0.25 h late: 10 × 4 × 0.0625 / 96 × 0.25
    # × 100 ≈ 1
    assert cost(p, plan(item_1=(1, 2, 3, 4)), "late_tasks") == 192_001
    # two hours late: 10 × 4 × 2² / 96 × 0.25 × 100 ≈ 42 on top of the count
    late = problem([item("assignment", 1, duration_units=1, due_utc=MON10, importance=4)], LATE_TASKS,
                   slots=12)  # fmt: skip
    assert cost(late, plan(item_1=(7,)), "late_tasks") == 192_000 + 42


def test_late_tasks_prefers_one_task_a_little_later_to_two_tasks_late() -> None:
    a = item("assignment", 1, duration_units=2, due_utc=MON10 + 30, min_chunk_units=1, importance=3)
    b = item("assignment", 2, duration_units=2, due_utc=MON10 + 30, min_chunk_units=1, importance=3)
    p = problem([a, b], LATE_TASKS)
    split = evaluate(p, plan(item_1=(0, 2), item_2=(1, 3))).rule_totals["late_tasks"]  # both a quarter hour late
    one = evaluate(p, plan(item_1=(0, 1), item_2=(2, 3))).rule_totals["late_tasks"]  # only the second is late
    assert one < split


def test_late_tasks_across_the_zone_boundary() -> None:
    p = zone_problem([item("assignment", 1, duration_units=2, due_utc=at(1, "04:15"), importance=4)], LATE_TASKS)
    assert cost(p, plan(item_1=(B,)), "late_tasks") == 192_001  # 04:00–04:30 ends late: the count, and 0.25 h²
    assert cost(p, plan(item_1=(B - 2, B - 1)), "late_tasks") == 0


# soft_late: weight 3, the same formula for soft deadlines


def test_soft_late_is_zero_on_time_and_ignores_hard_items() -> None:
    p = problem([item("reading", 1, duration_units=4, due_utc=MON10 + 60, importance=4),
                 item("assignment", 2, duration_units=4, due_utc=MON10, importance=4)], ["soft_late"])  # fmt: skip
    assert cost(p, plan(item_1=(0, 1, 2, 3), item_2=(4, 5, 6, 7)), "soft_late") == 0


def test_soft_late_exact() -> None:
    p = problem([item("reading", 1, duration_units=4, due_utc=MON10 + 60, importance=4)], ["soft_late"])
    assert cost(p, plan(item_1=(1, 2, 3, 4)), "soft_late") == 75


def test_soft_late_is_avoided() -> None:
    p = problem([item("reading", 1, duration_units=2, due_utc=MON10 + 45, min_chunk_units=1)], ["soft_late"])
    assert_avoided(p, "soft_late")


def test_soft_late_across_the_zone_boundary() -> None:
    p = zone_problem([item("reading", 1, duration_units=2, due_utc=at(1, "04:15"), importance=4)], ["soft_late"])
    assert cost(p, plan(item_1=(B,)), "soft_late") == 150


# unscheduled: weight 0.5, base × importance per overflow hour, for work with no hard due in the horizon and no due
# after it (the allocator's quotas pace that)


def test_unscheduled_is_zero_when_placed_and_skips_hard_work_due_inside() -> None:
    p = problem([item("chore", 1, duration_units=4, importance=2),
                 item("assignment", 2, duration_units=2, due_utc=MON10 + 60)], ["unscheduled"])  # fmt: skip
    assert cost(p, plan(item_1=(0, 1, 2, 3), item_2=()), "unscheduled") == 0


def test_unscheduled_leaves_work_due_after_the_horizon_to_the_allocator() -> None:
    p = problem([item("reading", 1, duration_units=4, due_utc=at(3, "12:00"))], ["unscheduled"])
    assert cost(p, plan(item_1=()), "unscheduled") == 0


def test_unscheduled_prices_overflow_only() -> None:
    p = problem([item("chore", 1, duration_units=4, importance=2)], ["unscheduled"])
    assert cost(p, plan(item_1=()), "unscheduled") == 4 * 25  # 0.5 × 2 pt/h × 0.25 h per unit


def test_unscheduled_is_avoided_by_placing_the_work() -> None:
    assert_avoided(problem([item("chore", 1, duration_units=2)], ["unscheduled"]), "unscheduled")


def test_unscheduled_across_the_zone_boundary() -> None:
    p = zone_problem([item("chore", 1, duration_units=3, shape="split", min_chunk_units=1, importance=2)],
                     ["unscheduled"])  # fmt: skip
    assert cost(p, plan(item_1=(B, B + 1)), "unscheduled") == 0  # two 30-minute slots hold all 3 units
    assert cost(p, plan(item_1=(B,)), "unscheduled") == 25  # one unit left over


# late_night: a × (min(τ, bed) − 22) + b × debt × (τ − bed), weight × the rest dial


def test_late_night_is_zero_in_the_day() -> None:
    p = problem([item("chore", 1, duration_units=1)], ["late_night"])
    assert cost(p, plan(item_1=(0,)), "late_night") == 0


def test_late_night_gradient_and_margin() -> None:
    p = problem([item("chore", 1, duration_units=1)], ["late_night"], now=at(0, "22:15"))
    assert cost(p, plan(item_1=(0,)), "late_night") == 25  # ends 22:30: 2 × 0.5 = 1 pt/h
    assert cost(p, plan(item_1=(6,)), "late_night") == 325  # ends 24:00: 2 × 1.5 + 20 × 0.5 = 13 pt/h


def test_late_night_sleep_debt_and_the_rest_dial() -> None:
    chore = [item("chore", 1, duration_units=1)]
    base = problem(chore, ["late_night"], now=at(0, "23:45"), slots=1)
    assert cost(base, plan(item_1=(0,)), "late_night") == round((2 * 1.5 + 20 * 0.5) * 25)
    rested = problem(chore, ["late_night"], now=at(0, "23:45"), slots=1, scales=[scales(Dials(rest=2.0))],
                     debt_hours={date(2026, 10, 19): 2.0})  # fmt: skip
    # the evening part × rest 2; past bedtime isn't weighed by the pace (Sleep first, 4 Dec), its sleep debt still is:
    # debt multiplier 1 + 0.5 × rest 2 × 2 h = 3: (2 × 2 × 1.5 + 20 × 3 × 0.5) × 0.25 × 100
    assert cost(rested, plan(item_1=(0,)), "late_night") == 900


def test_late_night_prices_the_first_hour_after_waking_gently() -> None:
    p = problem([item("chore", 1, duration_units=1)], ["late_night"], slots=None, days=2)
    wake = p.nights[date(2026, 10, 19)].wake_utc  # Tuesday morning
    assert cost(p, plan(item_1=(p.grid.slot_at(wake),)), "late_night") == 50  # 2 pt/h for 15 minutes
    assert cost(p, plan(item_1=(p.grid.slot_at(wake + 45),)), "late_night") == 50
    assert cost(p, plan(item_1=(p.grid.slot_at(wake + 60),)), "late_night") == 0


def test_late_night_is_avoided_before_the_gradient() -> None:
    p = problem([item("chore", 1, duration_units=2, shape="split", min_chunk_units=1)], ["late_night", "unscheduled"],
                now=at(0, "21:00"))  # fmt: skip
    assert_avoided(p, "late_night")


def test_late_night_across_the_zone_boundary() -> None:
    p = zone_problem([item("chore", 1, duration_units=3, shape="split", min_chunk_units=1)], ["late_night"])
    evening = p.grid.slot_at(at(1, "22:00"))
    assert p.grid.units[evening] == 2
    # a 02:00 bedtime: late from 23:00, three hours before it (4 Dec: late is late for you, never before 22:00). Mon
    # 23:45 ends at 24:00: 2 × 1 = 2 pt/h × 0.25 h; Tue 22:00–22:30 isn't late yet
    assert cost(p, plan(item_1=(3, evening)), "late_night") == 50
    assert cost(p, plan(item_1=(3,)), "late_night") == 50


# time_preference: a price, or FORBID, on matching weekdays and hours


EXTRA_REST = [
    dict(type="time_preference", name="rest", weight=2, params=dict(days=["mon"], price=4)),
    dict(type="time_preference", name="nope", params=dict(start="10:00", end="10:30", price="forbid")),
]


def test_time_preference_is_zero_on_other_days() -> None:
    p = problem([item("chore", 1, duration_units=4)], extra=[dict(type="time_preference", name="tue",
                                                                  params=dict(days=["tue"], price=4))])  # fmt: skip
    assert cost(p, plan(item_1=(0, 1, 2, 3)), "tue") == 0


def test_time_preference_price_and_forbid() -> None:
    p = problem([item("chore", 1, duration_units=4)], extra=EXTRA_REST)
    assert 0 not in p.items["item:1"].allowed_set and 1 not in p.items["item:1"].allowed_set
    assert cost(p, plan(item_1=(2, 3)), "rest") == 400  # 2 × 4 pt/h × 0.25 h per slot


def test_time_preference_is_avoided() -> None:
    rule = dict(type="time_preference", name="morning", params=dict(start="10:00", end="10:30", price=4))
    p = problem([item("chore", 1, duration_units=2, shape="split", min_chunk_units=1)], ["unscheduled"], [rule])
    assert_avoided(p, "morning")


def test_time_preference_across_the_zone_boundary() -> None:
    rule = dict(type="time_preference", name="early", params=dict(start="04:00", end="05:00", price=1))
    p = zone_problem([item("chore", 1, duration_units=3, shape="split", min_chunk_units=1)], extra=[rule])
    assert cost(p, plan(item_1=(B - 1, B)), "early") == 50  # 03:45 is outside; 04:00–04:30 is 1 pt/h × 0.5 h


# energy: energy_map[weekday][half hour] for deep work


def test_energy_is_zero_in_good_hours_and_for_light_work() -> None:
    p = problem([item("assignment", 1, duration_units=2, due_utc=FAR), item("reading", 2, duration_units=2)],
                ["energy"], now=at(0, "08:00"))  # fmt: skip
    assert cost(p, plan(item_1=(), item_2=(0, 1)), "energy") == 0
    assert cost(problem([item("assignment", 1, duration_units=2, due_utc=FAR)], ["energy"]), plan(item_1=(0, 1)),
                "energy") == 0  # fmt: skip


def test_energy_uses_the_weekday_hour_map() -> None:
    p = problem([item("assignment", 1, duration_units=2, due_utc=FAR)], ["energy"], now=at(0, "08:00"))
    assert cost(p, plan(item_1=(0, 1)), "energy") == 50  # 08:xx costs 1 pt/h


def test_energy_is_avoided_in_free_hours() -> None:
    p = problem([item("assignment", 1, duration_units=2, min_chunk_units=1)], ["energy", "unscheduled"],
                now=at(0, "09:30"))  # fmt: skip
    assert_avoided(p, "energy")


def test_energy_across_the_zone_boundary() -> None:
    p = zone_problem([item("assignment", 1, duration_units=2, due_utc=FAR)], ["energy"])
    assert cost(p, plan(item_1=(B,)), "energy") == 150  # 04:xx costs 3 pt/h × 0.5 h


# finish_early: min(L, days into the lead zone before the due)


FINISH = [dict(type="finish_early", name="fe", params=dict(days=2))]


def test_finish_early_is_zero_before_the_lead_zone() -> None:
    p = problem([item("reading", 1, duration_units=4, due_utc=FAR)], extra=FINISH)
    assert cost(p, plan(item_1=(0, 1, 2, 3)), "fe") == 0


def test_finish_early_exact() -> None:
    p = problem([item("reading", 1, duration_units=4, due_utc=MON10 + 2880)], extra=FINISH)
    assert cost(p, plan(item_1=(0, 1, 2, 3)), "fe") == sum(round(m / 1440 * 25) for m in (15, 30, 45, 60))
    assert cost(p, plan(item_1=()), "fe") == 4 * round(120 / 1440 * 25)  # overflow, priced at the horizon end


def test_finish_early_is_avoided_by_working_early() -> None:
    p = problem([item("reading", 1, duration_units=2, due_utc=MON10 + 2880 + 60, min_chunk_units=1)],
                ["unscheduled"], FINISH)  # fmt: skip
    assert_avoided(p, "fe")


def test_finish_early_across_the_zone_boundary() -> None:
    p = zone_problem([item("reading", 1, duration_units=2, due_utc=at(3, "04:30"))], extra=FINISH)
    assert cost(p, plan(item_1=(B,)), "fe") == 0  # ends exactly where the lead zone starts
    assert cost(p, plan(item_1=(B + 1,)), "fe") == round(30 / 1440 * 50)


# room_to_run_over: work Friday isn't sure of, before a hard due (24 Dec, change 7: "Room before a deadline")


ROOM = [dict(type="room_to_run_over", name="room", weight=2)]


def unsure(spare_min: int = 60, **more: Any) -> Any:  # noqa: ANN401
    """An hour's assignment due four hours on, its range an hour more."""
    given = dict(duration_units=4, due_utc=MON10 + 240, duration_source="estimate", friday_estimate_units=4,
                 estimate_detail={"range": [30, 60 + spare_min]}, min_chunk_units=1)  # fmt: skip
    return item("assignment", 1, **(given | more))


def test_room_is_free_where_a_slow_one_still_ends_on_time() -> None:
    p = problem([unsure()], extra=ROOM, slots=16)
    assert cost(p, plan(item_1=(8, 9, 10, 11)), "room") == 0  # an hour is left before 2pm


def test_room_exact() -> None:
    p = problem([unsure()], extra=ROOM, slots=16)
    assert cost(p, plan(item_1=(12, 13, 14, 15)), "room") == sum(
        round(200 * short / 4 * 0.25) for short in (1, 2, 3, 4)
    )
    assert cost(p, plan(item_1=()), "room") == 0  # not planned at all is lateness's to price


def test_room_is_made_by_working_early() -> None:
    p = problem([unsure()], ["late_work"], ROOM, slots=16)
    assert_avoided(p, "room")


def test_room_across_the_zone_boundary() -> None:
    p = zone_problem([unsure(due_utc=at(1, "05:30"))], extra=ROOM)
    assert cost(p, plan(item_1=(B - 2, B - 1, B)), "room") == 0  # ends 4:30: an hour left
    assert cost(p, plan(item_1=(B + 1, B + 2)), "room") == round(200 * 2 / 4 * 0.5) + round(200 * 0.5)


def test_time_an_event_or_a_locked_one_takes_is_no_room() -> None:
    p = problem([unsure(), lecture(MON10 + 180, MON10 + 240)], extra=ROOM, slots=16)
    assert cost(p, plan(item_1=(8, 9, 10, 11)), "room") > 0 and cost(p, plan(item_1=(4, 5, 6, 7)), "room") == 0


@pytest.mark.parametrize(
    "sure",
    [
        dict(firmness="soft"),
        dict(duration_source="you"),  # you said how long
        dict(estimate_detail={"method": "usual", "like": 0}),  # decided before it said a range
        dict(estimate_detail=None),
        dict(duration_units=8),  # changed since
        dict(due_utc=at(6, "12:00")),  # days past what's planned
    ],
)
def test_no_room_is_asked_for_what_is_sure_or_can_wait(sure: dict[str, Any]) -> None:
    p = problem([unsure(**sure)], extra=ROOM, slots=16)
    last = range(16 - p.items["item:1"].need, 16)
    assert cost(p, plan(item_1=tuple(last)), "room") == 0


def test_the_more_is_done_the_less_room() -> None:
    p = problem([unsure(120)], extra=ROOM, slots=16, progress_units={1: 2})
    assert (p.items["item:1"].need, p.items["item:1"].spare) == (2, 4)  # half done: half the doubt is left


# after_event: pulls items to start right after matching fixed items


AFTER = [dict(type="after_event", name="ae", params=dict(events=dict(event_kind="class"), slope=2, cap=3))]


def lecture(start: int, end: int):  # noqa: ANN201
    return item("class", 9, start_utc=start, end_utc=end, event_kind="class", buffer_after_min=0, buffer_before_min=0)


def test_after_event_is_zero_on_days_without_a_match() -> None:
    p = problem([item("habit", 2, duration_units=1)], extra=AFTER)
    assert cost(p, plan(item_2=(3,)), "ae") == 0


def test_after_event_distance_and_cap() -> None:
    p = problem([lecture(MON10 - 120, MON10 + 30), item("habit", 2, duration_units=1)], extra=AFTER,
                now=MON10 - 60, slots=12)  # fmt: skip
    g = p.grid
    assert cost(p, plan(item_2=(g.slot_at(MON10 + 30),)), "ae") == 0  # starts as the class ends
    assert cost(p, plan(item_2=(g.slot_at(MON10 + 60),)), "ae") == 25  # 30 min later: 2 × 0.5 pt/h
    assert cost(p, plan(item_2=(g.slot_at(MON10 + 105),)), "ae") == round(2.5 * 25)  # 75 min: 2.5 pt/h, under the cap


@pytest.mark.parametrize(
    ("said", "event", "counts"),
    [
        ("gym", "Gym with Sam", True),
        ("gym", "Gym", True),
        ("gym", "Gymnastics", False),
        (["my labs", "my lab"], "My Lab: Chem", True),
    ],
)
def test_after_event_finds_the_event_by_the_words_you_named(said: object, event: str, counts: bool) -> None:
    """23 Dec, the audit: "reading right after gym" counted only an event titled exactly "Gym": on the day of "Gym with
    Sam" the rule was "added" and did nothing. The other rules that name an event find its words in the title."""
    after = [dict(type="after_event", name="ae", params=dict(events=dict(title=said), slope=2, cap=3))]
    gym = item(
        "class", 9, title=event, start_utc=MON10 - 60, end_utc=MON10 + 30, buffer_after_min=0, buffer_before_min=0
    )
    p = problem([gym, item("habit", 2, duration_units=1)], extra=after)
    assert (cost(p, plan(item_2=(4,)), "ae") > 0) is counts


def test_after_event_is_avoided_by_starting_right_after() -> None:
    p = problem([lecture(MON10 - 60, MON10 + 30), item("habit", 2, duration_units=1)], ["unscheduled"], AFTER)
    assert_avoided(p, "ae", "item:2")


def test_after_event_across_the_zone_boundary() -> None:
    p = zone_problem([lecture(at(1, "04:00"), at(1, "04:30")), item("habit", 2, duration_units=2)], extra=AFTER)
    assert cost(p, plan(item_2=(B + 2,)), "ae") == 50  # 05:00 is 30 min after: 1 pt/h × 0.5 h


@pytest.mark.parametrize("skipped", [True, False])
def test_after_event_passes_over_one_youre_skipping(skipped: bool) -> None:
    """24 Dec, the audit: "gym right after class" waited for the 3pm class you said you're skipping. One you work
    through, or whose time holds a to-do, blocks no time either, and is still one you're at."""
    second = item("class", 8, start_utc=MON10 + 60, end_utc=MON10 + 90, event_kind="class", buffer_after_min=0,
                  buffer_before_min=0, blocks_time=False)  # fmt: skip
    p = problem([lecture(MON10 - 60, MON10 + 15), second, item("habit", 2, duration_units=1)], extra=AFTER, slots=12,
                skipped=frozenset({8}) if skipped else frozenset())  # fmt: skip
    after_first, after_second = plan(item_2=(1,)), plan(item_2=(6,))
    assert cost(p, after_first if skipped else after_second, "ae") == 0
    assert cost(p, after_second if skipped else after_first, "ae") > 0
