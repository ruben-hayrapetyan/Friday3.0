"""A start and the time before it, on half-hour slots (9 Dec: the user's Friday the 18th, 9-10pm free and a reading at
1am). The travel kept around a meal and the room kept before a chunk are "a start here, and anything in the time
before it", said as start × size + work there, above the size only when both. The size was the quarter hours asked
for; past the plan's first week a slot is a half hour, so the time before held two, and a half hour of work there was
over the limit with nothing starting at all: work was kept out of the half hour before every time a meal could start,
at a skipped meal's price, and a chunk running on into its own next half hour paid for room before itself. Scaled by
the window's own units, it costs only when something starts.

Glass box: the measures' costs on a grid of quarter hours then half hours (zone_problem). Black box: they cost
nothing without a start, and the same as before with one."""

from friday.engine.rules.measures import window_units
from tests.engine.helpers import BOUNDARY as B
from tests.engine.helpers import at, item, plan, zone_problem
from tests.engine.test_rules_prices import cost

BUFFER_15M = [dict(type="buffer", name="buf", weight=3, params=dict(minutes="15m"))]
TRAVEL = [dict(type="travel_kept", name="meal:travel", stage="deadlines", params=dict(price=10000))]


def chores(*units: int) -> list:
    return [item("chore", n + 1, duration_units=u, shape="split", min_chunk_units=1) for n, u in enumerate(units)]


def meal(item_id: int) -> object:
    """Lunch, 30 minutes, 15 minutes' walk before it, any time Tuesday 11:00-14:30 (half-hour slots)."""
    return item("routine", item_id, title="Lunch", min_units=2, ideal_units=2, max_units=2, buffer_before_min=15,
                release_utc=at(1, "11:00"), due_utc=at(1, "14:30"))  # fmt: skip


def slot(p: object, hhmm: str) -> int:
    return p.grid.slot_at(at(1, hhmm))  # type: ignore[attr-defined]


def test_window_units_are_the_slots_own() -> None:
    p = zone_problem(chores(1))
    assert window_units(p.grid, [B - 1]) == 1  # Tuesday 03:45, a quarter hour
    assert window_units(p.grid, [B]) == 2  # Tuesday 04:00, the first half hour
    assert window_units(p.grid, [B, B + 1]) == 4


def test_a_chunk_running_on_into_its_next_half_hour_keeps_no_room_from_itself() -> None:
    p = zone_problem(chores(4), extra=BUFFER_15M)
    assert cost(p, plan(item_1=(B, B + 1)), "buf") == 0  # it was 75: the chunk's own first half hour counted


def test_a_chunk_starting_right_after_other_work_still_pays_for_its_room() -> None:
    p = zone_problem(chores(2, 2), extra=BUFFER_15M)
    assert cost(p, plan(item_1=(B,), item_2=(B + 1,)), "buf") == 2 * 75  # both units before it, as before


def test_work_before_a_time_lunch_could_start_but_doesnt_costs_nothing() -> None:
    p = zone_problem([meal(1), *chores(2)[:0], item("chore", 2, duration_units=2)], extra=TRAVEL)
    # lunch at 13:00; a half hour of work at 11:00-11:30, right before 11:30, where lunch could have started
    assert cost(p, plan(item_1=(slot(p, "13:00"),), item_2=(slot(p, "11:00"),)), "meal:travel") == 0


def test_work_in_the_walk_to_lunch_costs_what_it_did() -> None:
    p = zone_problem([meal(1), item("chore", 2, duration_units=2)], extra=TRAVEL)
    # lunch at 12:00 and work 11:30-12:00, in the walk to it: two quarter hours of it inside
    assert cost(p, plan(item_1=(slot(p, "12:00"),), item_2=(slot(p, "11:30"),)), "meal:travel") > 0


def test_with_quarter_hours_nothing_changes() -> None:
    p = zone_problem(chores(2, 2), extra=BUFFER_15M)
    assert cost(p, plan(item_1=(B - 3,), item_2=(B - 2,)), "buf") == 75  # Monday's quarter hours, one unit before
    assert cost(p, plan(item_1=(B - 4, B - 3)), "buf") == 0
