"""Sleep first (4 Dec, a tester's notes: "Very very very late scheduled tasks", DLI reading at 4-5am with the evening
free; the user: "why is it ever planning stuff at those hours when it can be planning it sooner"; their choice "Sleep
first": work past your bedtime only when it can't fit at normal hours before its due, on Push days too).

Two causes, both fixed: an hour before you wake was priced against the day Friday files it under, so with a bedtime of
4:30am and the day turning at 4am, 4:30-5:30am cost nothing (the new day's free morning) while the evening cost as late;
and "late" began at 10pm whatever your bedtime. Now each hour is priced against the night it falls in, late starts 3
hours before your bedtime and never before 10pm, and the price past bedtime is a rule of its own (build.sleep_first),
in the same stage, where meals are weighed against it, that no pace makes cheaper.

Glass box on the late-night rule's price and sleep_first; black box through the commands and a replan."""

from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from friday.core.time import format_local, parse_utc, to_local, to_utc
from friday.planner.build import build_problem, sleep_first
from friday.planner.prepare import build_input
from friday.planner.service import replan
from friday.planner.snapshot import take_snapshot
from tests.commands.helpers import TZ, App, new_app

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
OWL = {"bedtime": "04:30", "wake": "12:30", "margin_min": 60}  # the tester's kind of night


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)  # Monday 19 Oct 2026, 9am


def nights(app: App, night: dict) -> None:
    app.do("settings_set", key="sleep", value=dict.fromkeys(DAYS, night))


def busy_days(app: App, start: str = "12:30", end: str = "21:30", days: int = 8) -> None:
    """Every day taken from `start` to `end`, as the tester's finals prep took theirs: the evening and the small
    hours are what's left."""
    for k in range(days):
        d = (date(2026, 10, 19) + timedelta(days=k)).isoformat()
        app.do("add", title="busy", when="fixed", start=f"{d}T{start}", end=f"{d}T{end}")


def planned(app: App, prefix: str) -> list[tuple[str, str, str]]:
    """(title, local start, local end) of the to-dos titled `prefix…`, after a replan."""
    replan(app.conn, app.now_utc)
    plan = app.table("plans")[-1]["id"]
    titles = {r["id"]: r["title"] for r in app.table("items")}
    hm = lambda u: format_local(to_local(parse_utc(u), TZ))  # noqa: E731
    return sorted(
        (titles[b["item_id"]], hm(b["start_utc"]), hm(b["end_utc"]))
        for b in app.table("blocks")
        if b["plan_id"] == plan and titles[b["item_id"]].startswith(prefix)
    )


def minutes(t: str) -> int:
    """Minutes since the evening's noon: a night's small hours come after its evening."""
    h, m = int(t[11:13]), int(t[14:16])
    return ((h - 12) % 24) * 60 + m


def readings(app: App, n: int = 3, minutes_each: int = 60, firmness: str | None = None) -> None:
    for k in range(n):
        due = (date(2026, 10, 23) + timedelta(days=k)).isoformat()
        given = {"firmness": firmness} if firmness else {}
        app.do("add", title=f"reading {k}", duration_min=minutes_each, due=f"{due}T23:59", **given)


# --- black box ------------------------------------------------------------------------------------------------------


def test_the_testers_case_nothing_after_bedtime_with_the_evening_free(app: App) -> None:
    nights(app, OWL)
    busy_days(app)
    readings(app)
    blocks = planned(app, "reading")
    assert {b[0] for b in blocks} == {"reading 0", "reading 1", "reading 2"}  # each planned
    # was 4:15-5:30am, after the 4:30 bedtime; now before it, in the evening that was free
    assert all(minutes(end) <= minutes("2026-01-01T04:30") for _, _, end in blocks), blocks


def test_the_evening_comes_before_the_small_hours(app: App) -> None:
    nights(app, OWL)
    busy_days(app)
    readings(app)
    # late starts 3 hours before a 4:30am bedtime: nothing planned from 1:30am while the evening has room
    assert all(minutes(end) <= minutes("2026-01-01T01:30") for _, _, end in planned(app, "reading"))


def test_push_doesnt_buy_hours_past_bedtime(app: App) -> None:
    nights(app, OWL)
    busy_days(app)
    app.do("pace", name="Push", for_days=14)
    readings(app)
    blocks = planned(app, "reading")
    assert len({b[0] for b in blocks}) == 3
    assert all(minutes(end) <= minutes("2026-01-01T04:30") for _, _, end in blocks), blocks


def test_work_that_would_be_late_still_goes_past_bedtime(app: App) -> None:
    """Lateness comes first: a firm due with no other room is worked past bedtime, not missed."""
    nights(app, OWL)
    # Monday's evening and small hours are all that's left before the due: 9:30pm to Tuesday 6:30am
    app.do("add", title="busy", when="fixed", start="2026-10-19T09:00", end="2026-10-19T21:30")
    app.do("add", title="report", duration_min=8 * 60, due="2026-10-20T06:30", firmness="hard")
    blocks = planned(app, "report")
    total = sum((datetime.fromisoformat(e) - datetime.fromisoformat(s)).seconds // 60 for _, s, e in blocks)
    assert total == 8 * 60
    assert max(e for _, _, e in blocks) > "2026-10-20T04:30"  # past bedtime, as it must be


def test_a_usual_bedtime_plans_as_before(app: App) -> None:
    """Bedtimes up to 1am keep late at 10pm: with the day free, nothing in the evening at all."""
    readings(app, n=2)
    assert all(s[11:] >= "08:00" and e[11:] <= "22:00" for _, s, e in planned(app, "reading"))


def test_why_says_its_past_your_bedtime(app: App) -> None:
    nights(app, OWL)
    app.do("add", title="busy", when="fixed", start="2026-10-19T09:00", end="2026-10-19T21:30")
    app.do("add", title="report", duration_min=8 * 60, due="2026-10-20T06:30", firmness="hard")
    blocks = planned(app, "report")
    last = max(blocks, key=lambda b: b[2])
    key = next(
        f"T{b['item_id']}@{format_local(to_local(parse_utc(b['start_utc']), TZ))}"
        for b in app.table("blocks")
        if b["plan_id"] == app.table("plans")[-1]["id"]
        and format_local(to_local(parse_utc(b["start_utc"]), TZ)) == last[1]
    )
    assert "Working past your bedtime" in app.do("why", key=key)["sentence"]


# --- glass box ------------------------------------------------------------------------------------------------------


def late_night_rules(app: App) -> dict[str, object]:
    app.do("add", title="essay", duration_min=60, due="2026-10-25T23:59")  # something to price
    problem = build_problem(build_input(take_snapshot(app.conn, app.now_utc)))
    return problem, {r.name: r for r in problem.rules if r.type == "late_night"}


def slot_at(problem, local: str) -> int:  # noqa: ANN001
    when = to_utc(datetime.fromisoformat(local), TZ)
    return next(s for s, slot in enumerate(problem.grid.slots) if slot.start_utc == when)


def test_the_rule_is_built_in_three_parts(app: App) -> None:
    _, rules = late_night_rules(app)
    assert set(rules) == {"late_night", "late_night:past_bed", "late_night:after_midnight"}
    # after midnight on a late night, weighed as sleep is: "Earlier wins" and "Strong", 9 Dec
    assert (rules["late_night:after_midnight"].p.part, rules["late_night:after_midnight"].stage) == (
        "after_midnight",
        "wellbeing",
    )
    assert (rules["late_night"].p.part, rules["late_night"].stage) == ("evening", "wellbeing")
    # past bedtime in the same stage, where keeping meals is weighed against it (in the deadlines stage it outweighed
    # them: Priya's packed fortnight skipped 13 meals)
    assert (rules["late_night:past_bed"].p.part, rules["late_night:past_bed"].stage) == ("past_bed", "wellbeing")


def test_an_hour_before_you_wake_is_the_night_befores(app: App) -> None:
    nights(app, OWL)
    problem, rules = late_night_rules(app)
    past, evening = rules["late_night:past_bed"], rules["late_night"]
    item = next(iter(problem.items.values()))
    tue_4_45am = slot_at(problem, "2026-10-20T04:45")  # filed under Tuesday (the day turns at 4am), Monday's night
    assert past.price(item, tue_4_45am) > 0  # was 0: Tuesday's free morning
    assert past.price(item, slot_at(problem, "2026-10-20T04:00")) == 0  # before bedtime
    assert evening.price(item, slot_at(problem, "2026-10-20T04:00")) > 0  # but late: 2.5 hours after 1:30am
    assert evening.price(item, slot_at(problem, "2026-10-19T23:00")) == 0  # an owl's 11pm isn't late
    assert past.price(item, slot_at(problem, "2026-10-20T13:00")) == 0  # awake again


def test_late_starts_at_10pm_for_a_usual_bedtime(app: App) -> None:
    problem, rules = late_night_rules(app)  # the helper's weeknights: 11:30pm to 7:30am
    item = next(iter(problem.items.values()))
    evening = rules["late_night"]
    assert evening.price(item, slot_at(problem, "2026-10-19T21:30")) == 0
    assert evening.price(item, slot_at(problem, "2026-10-19T22:30")) > 0


def test_past_bedtime_isnt_weighed_by_the_pace(app: App) -> None:
    nights(app, OWL)
    app.do("pace", name="Push", for_days=14)
    problem, rules = late_night_rules(app)
    day = problem.grid.slots[slot_at(problem, "2026-10-20T05:00")].day
    assert rules["late_night:past_bed"].day_mult(day) == 1.0
    assert rules["late_night"].day_mult(day) == 0.5  # Push's rest, as before


def test_sleep_first_splits_only_a_whole_late_night_rule() -> None:
    whole = {"type": "late_night", "name": "late_night", "weight": 2.0, "params": {"b": 20}}
    out = sleep_first([whole, {"type": "buffer", "name": "buffer"}])
    assert [r["name"] for r in out] == ["late_night", "late_night:past_bed", "late_night:after_midnight", "buffer"]
    assert out[0]["params"] == {"b": 20, "part": "evening"} and out[0]["weight"] == 2.0
    assert out[1]["params"]["part"] == "past_bed" and out[1]["weight"] == 2.0 and "stage" not in out[1]
    staged = {**whole, "stage": "preferences"}
    assert {r.get("stage") for r in sleep_first([staged])} == {"preferences"}  # every part where you put the rule
    off = {**whole, "weight": 0}
    assert sleep_first([off]) == [off]  # at no weight, as it is
