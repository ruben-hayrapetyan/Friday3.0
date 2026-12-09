"""Work after midnight only when the evening before is full, whatever your bedtime (9 Dec, the user: "did we fix the
issue of scheduling stuff from say 1-5am when it could be scheduled from 9-1am"; their choice "Earlier wins").

Reproduced on a copy of their data: Friday the 18th, bedtime 3am, a CS reading at 1-1:30am with 9:30-10pm free. 1am
was before bedtime, priced by the evening part of the late-night rule, which Friday had learned down to 4%: a couple
of points, against 600 for switching courses right before the next reading. Now the time between midnight and a later
bedtime (one no later than the day's turn: engine/rules/prices.late_from) is a part of its own, built beside the rule
(planner/build.sleep_first): firm (no pace or learning lowers it) and weighed as sleep is (their choice "Strong"), a
quarter hour of it above a switch of course; past bedtime adds its own. Bedtimes before midnight, and a night shift's
at 8am, are priced as before. Why and Other ways say "after midnight". Whole system, a scratch Friday."""

from pathlib import Path

import pytest

from friday.commands.ways import difference
from friday.core.time import parse_local, to_utc
from friday.engine.rules.prices import late_from
from friday.planner.service import replan
from friday.planner.snapshot import take_snapshot
from friday.planner.views import current
from tests.commands.helpers import App, new_app

WEEK = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
NIGHT_OWL = {"bedtime": "03:00", "wake": "10:00", "margin_min": 0}
EARLY = {"bedtime": "23:30", "wake": "07:30", "margin_min": 0}
SHIFT = {"bedtime": "08:00", "wake": "16:00", "margin_min": 0}


def friday(tmp_path: Path, night: dict, learned: float | None = 0.0387) -> App:
    """A scratch Friday asleep `night` every night, with the user's late-night rule (weight 0.4, late from 12:45am)
    and what Friday had learned of it: its evening part at 3.87% (their profile, 9 Dec). None: nothing learned."""
    app = new_app(tmp_path)  # Mon 19 Oct, 9am
    app.do("settings_set", key="sleep", value=dict.fromkeys(WEEK, night))
    rules = app.do("settings")["rules"]
    mine = {"weight": 0.4, "params": {"gradient_start": "00:45", "a": 2, "b": 20, "debt_factor": 0.5}}
    app.do("settings_set", key="rules", value=[r | (mine if r["type"] == "late_night" else {}) for r in rules])
    if learned is not None:
        app.conn.execute(
            "INSERT INTO learned_profile (version, created_utc, theta, answer_noise, state, proposals, "
            "wall_decisions, evidence, status) VALUES (1, '2026-10-01T13:00:00Z', ?, 0.05, NULL, '{}', '{}', 'null', "
            "'active')",
            [f'{{"late_night": {learned}}}'],
        )
    return app


def blocks(app: App, item: int) -> list[tuple[str, str]]:
    return [(b["start"], b["end"]) for b in app.do("item", id=item)["blocks"]]


def price(app: App, part: str, local: str) -> float:
    """A late-night part's price an hour for a quarter hour starting at `local`."""
    if not any(i["title"] == "chore" for i in app.do("items")):
        app.do("add", title="chore", duration_min=15, due="2026-10-31T23:00")
    state = current(take_snapshot(app.conn, app.now_utc, 1))
    rule = next(r for r in state.problem.rules if r.name == f"late_night:{part}")
    chore = next(i for i in state.problem.items.values() if i.title == "chore")
    return rule.price(chore, state.problem.grid.slot_at(to_utc(parse_local(local), "America/New_York")))


def reading_after_a_locked_one(app: App) -> int:
    """The user's Friday night: a seminar until 9:30pm, a CUAI reading locked 10-11:30pm, and a 30-minute CS reading
    due before morning: it fits 11:30pm-midnight, right after the CUAI reading (a course switch), or after midnight."""
    app.do("add", title="Seminar", start="2026-10-19T10:00", end="2026-10-19T21:30")
    cuai = app.do("add", title="CUAI read papers", duration_min=90, due="2026-10-20T09:00")["item"]["id"]
    app.do("pin", id=cuai, start="2026-10-19T22:00", end="2026-10-19T23:30", kind="locked")
    graphs = app.do("add", title="CS 2110 read graphs", duration_min=30, due="2026-10-20T09:00")["item"]["id"]
    replan(app.conn, app.now_utc)
    return graphs


def full_evenings(app: App, nights: int, **work: object) -> int:
    """Seminars until 11:45pm every evening for `nights` nights, and 30 minutes of work due the morning after."""
    for n in range(nights):
        app.do("add", title="Seminar", start=f"2026-10-{19 + n}T10:00", end=f"2026-10-{19 + n}T23:45")
    due = f"2026-10-{19 + nights}T09:00"
    return app.do("add", title="CS 2110 problem set 4", duration_min=30, due=due, **work)["item"]["id"]


# glass box


@pytest.mark.parametrize(
    ("bed", "starts"),
    [(23.5, 23.5), (24.0, 24.0), (24.75, 24.0), (27.0, 24.0), (28.0, 24.0), (28.5, 28.5), (32.0, 32.0)],
)
def test_after_midnight_starts_at_midnight_for_a_bedtime_up_to_the_days_turn(bed: float, starts: float) -> None:
    assert late_from(bed, 4.0) == starts  # 11:30pm, midnight, 12:45am, 3am, 4am, 4:30am, a night shift's 8am


def test_after_midnight_is_firm_and_flat_and_past_bedtime_adds_its_own(tmp_path: Path) -> None:
    app = friday(tmp_path, NIGHT_OWL)
    assert price(app, "after_midnight", "2026-10-19T23:30") == 0
    assert price(app, "after_midnight", "2026-10-20T00:00") == price(app, "after_midnight", "2026-10-20T02:45") == 200
    assert price(app, "past_bed", "2026-10-20T01:00") == 0
    # past bedtime never costs less than before it (9 Dec, the suite: priced only past bedtime, a quarter hour after
    # Riley's bedtime cost less than one before it, and a problem set went there, asleep)
    assert price(app, "after_midnight", "2026-10-20T03:00") == 200
    assert price(app, "past_bed", "2026-10-20T03:00") == pytest.approx(20 * 0.25)


def test_each_of_the_users_nights_has_it_from_midnight(tmp_path: Path) -> None:
    """The user's own bedtimes (9 Dec): 1:15, 12:45, 12:45, 2:15, 3, 3:30 and 1:15am."""
    beds = ["01:15", "00:45", "00:45", "02:15", "03:00", "03:30", "01:15"]
    app = new_app(tmp_path)
    nights = {d: {"bedtime": b, "wake": "09:00", "margin_min": 30} for d, b in zip(WEEK, beds, strict=True)}
    app.do("settings_set", key="sleep", value=nights)
    for day in range(19, 25):  # Monday to Saturday nights
        assert price(app, "after_midnight", f"2026-10-{day}T23:30") == 0
        assert price(app, "after_midnight", f"2026-10-{day + 1}T00:15") == 200


def test_a_bedtime_before_midnight_has_none_and_past_bedtime_is_priced_as_before(tmp_path: Path) -> None:
    app = friday(tmp_path, EARLY, None)
    assert price(app, "after_midnight", "2026-10-20T00:30") == 0
    assert price(app, "past_bed", "2026-10-19T23:45") == pytest.approx(20 * 0.5)  # by its end, half an hour past


def test_a_night_shifts_midnight_isnt_late(tmp_path: Path) -> None:
    app = friday(tmp_path, SHIFT, None)
    assert price(app, "after_midnight", "2026-10-20T01:00") == 0


def test_other_ways_name_it() -> None:
    rules = ("late_night:after_midnight", "late_night:past_bed")
    assert difference({"late_night:after_midnight": 400}, {}, rules) == "Less work after midnight"
    assert (
        difference({}, {"late_night:past_bed": 400}, rules) == "Arranged differently; but more work past your bedtime"
    )


# black box: the scratch Friday


def test_the_reading_goes_in_the_free_half_hour_before_midnight_not_after_it(tmp_path: Path) -> None:
    app = friday(tmp_path, NIGHT_OWL)
    graphs = reading_after_a_locked_one(app)
    assert blocks(app, graphs) == [("2026-10-19T23:30", "2026-10-20T00:00")]  # it was 11:45pm-12:15am


def test_with_the_evening_full_hard_work_goes_into_the_night_before_bedtime(tmp_path: Path) -> None:
    app = friday(tmp_path, NIGHT_OWL)
    work = full_evenings(app, 1, firmness="hard")
    replan(app.conn, app.now_utc)
    [(start, end)] = blocks(app, work)
    assert start == "2026-10-19T23:45" and "2026-10-20T00:00" < end <= "2026-10-20T03:00"


def test_soft_work_with_no_room_but_after_midnight_is_left_unplanned_not_put_there(tmp_path: Path) -> None:
    """The drawback the user chose with "Strong" (9 Dec): weighed as sleep, after midnight goes before soft work's
    lateness, as past bedtime does ("Sleep first"); the work shows as not planned rather than at 12:15am."""
    app = friday(tmp_path, NIGHT_OWL)
    reading = full_evenings(app, 3, firmness="soft")
    replan(app.conn, app.now_utc)
    assert not [(a, b) for a, b in blocks(app, reading) if "T00:" <= a[10:] < "T04:"]


def test_why_names_it(tmp_path: Path) -> None:
    app = friday(tmp_path, NIGHT_OWL)
    work = full_evenings(app, 1, firmness="hard")
    replan(app.conn, app.now_utc)
    [key] = [b["key"] for b in app.do("item", id=work)["blocks"]]
    said = app.do("why", key=key)["sentence"]
    assert "Working after midnight" in said and "past your bedtime" not in said, said
