"""Work after midnight only when the evening before is full, whatever your bedtime (9 Dec, the user: "did we fix the
issue of scheduling stuff from say 1-5am when it could be scheduled from 9-1am"; their choice "Earlier wins").

Reproduced on a copy of their data: Friday the 18th, bedtime 3am, a CS reading at 1-1:30am with 9:30-10pm free. 1am
was before bedtime, priced by the evening part of the late-night rule, which Friday had learned down to 4% of its
weight: a couple of points, against 600 for switching courses right before the next reading. Now a late night's firm
price, the one past bedtime that no pace or learning lowers, starts at midnight when the bedtime is after midnight but
no later than the day's turn (engine/rules/prices.late_from); a bedtime before midnight, or a night shift's at 8am,
is priced as before. The words say midnight where it applies (core/settings.past_bed_words). Whole system, a scratch
Friday."""

from pathlib import Path

import pytest

from friday.commands.ways import difference
from friday.core.settings import past_bed_words
from friday.engine.rules.prices import late_from
from friday.planner.service import replan
from friday.planner.snapshot import take_snapshot
from friday.planner.store import load_settings
from friday.planner.views import current
from tests.commands.helpers import App, new_app

WEEK = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
NIGHT_OWL = {"bedtime": "03:00", "wake": "10:00", "margin_min": 0}


def friday(tmp_path: Path, night: dict, learned: float = 0.005) -> App:
    """A scratch Friday asleep `night` every night, the late evening's price learned down as the user's was."""
    app = new_app(tmp_path)  # Mon 19 Oct, 9am
    app.do("settings_set", key="sleep", value=dict.fromkeys(WEEK, night))
    rules = app.do("settings")["rules"]
    app.do("settings_set", key="rules",
           value=[r | ({"weight": learned} if r["type"] == "late_night" else {}) for r in rules])  # fmt: skip
    return app


def reading_after_a_locked_one(app: App) -> int:
    """The user's Friday night: a seminar until 9:30pm, a CUAI reading locked 10-11:30pm, and a 30-minute CS reading
    due before morning: it fits 11:30pm-midnight, right after the CUAI reading (a course switch), or after midnight."""
    app.do("add", title="Seminar", start="2026-10-19T10:00", end="2026-10-19T21:30")
    cuai = app.do("add", title="CUAI read papers", duration_min=90, due="2026-10-20T09:00")["item"]["id"]
    app.do("pin", id=cuai, start="2026-10-19T22:00", end="2026-10-19T23:30", kind="locked")
    graphs = app.do("add", title="CS 2110 read graphs", duration_min=30, due="2026-10-20T09:00")["item"]["id"]
    replan(app.conn, app.now_utc)
    return graphs


def blocks(app: App, item: int) -> list[tuple[str, str]]:
    return [(b["start"], b["end"]) for b in app.do("item", id=item)["blocks"]]


def firm_price(app: App, local: str) -> float:
    """The late-night rule's firm part's price an hour, for a chore at `local` (a quarter hour starting then)."""
    from friday.core.time import parse_local, to_utc  # noqa: PLC0415

    state = current(take_snapshot(app.conn, app.now_utc, 1))
    rule = next(r for r in state.problem.rules if r.name == "late_night:past_bed")
    key = next(iter(state.problem.items))
    slot = state.problem.grid.slot_at(to_utc(parse_local(local), "America/New_York"))
    return rule.price(state.problem.items[key], slot)


# glass box


@pytest.mark.parametrize(
    ("bed", "starts"),
    [(23.5, 23.5), (24.0, 24.0), (24.75, 24.0), (27.0, 24.0), (28.0, 24.0), (28.5, 28.5), (32.0, 32.0)],
)
def test_a_late_nights_firm_price_starts_at_midnight_up_to_the_days_turn(bed: float, starts: float) -> None:
    assert late_from(bed, 4.0) == starts  # 11:30pm, midnight, 12:45am, 3am, 4am, 4:30am, a night shift's 8am


def test_the_words_say_midnight_only_where_it_applies(tmp_path: Path) -> None:
    for name in ("owl", "early", "shift"):
        (tmp_path / name).mkdir()
    owl = friday(tmp_path / "owl", NIGHT_OWL, 1.0)
    assert past_bed_words(load_settings(owl.conn)) == "past midnight or your bedtime"
    early = friday(tmp_path / "early", {"bedtime": "23:30", "wake": "07:30", "margin_min": 0}, 1.0)
    assert past_bed_words(load_settings(early.conn)) == "past your bedtime"
    shift = friday(tmp_path / "shift", {"bedtime": "08:00", "wake": "16:00", "margin_min": 0}, 1.0)
    assert past_bed_words(load_settings(shift.conn)) == "past your bedtime"


def test_other_ways_say_it_as_the_why_does() -> None:
    late = "past midnight or your bedtime"
    assert difference({"late_night:past_bed": 400}, {"late_night:past_bed": 0}, ("late_night:past_bed",), late) == (
        "Less work past midnight or your bedtime"
    )
    assert "more work past your bedtime" in difference({}, {"late_night:past_bed": 400}, ("late_night:past_bed",))


# black box: the scratch Friday


def test_the_reading_goes_in_the_free_half_hour_before_midnight_not_after_it(tmp_path: Path) -> None:
    app = friday(tmp_path, NIGHT_OWL)
    graphs = reading_after_a_locked_one(app)
    assert blocks(app, graphs) == [("2026-10-19T23:30", "2026-10-20T00:00")]  # it was 11:45pm-12:15am


def full_evening(app: App) -> int:
    """A seminar until 11:45pm, and a problem set (a hard due) for 9am: it fits only after midnight."""
    app.do("add", title="Seminar", start="2026-10-19T10:00", end="2026-10-19T23:45")
    return app.do("add", title="CS 2110 problem set 4", duration_min=30, due="2026-10-20T09:00",
                  firmness="hard")["item"]["id"]  # fmt: skip


def test_with_the_evening_full_it_still_goes_after_midnight(tmp_path: Path) -> None:
    """Work with a hard due takes the time after midnight before your bedtime when the evening has none (lateness
    comes first). Soft work (a reading) is let go late first, as past bedtime ("Sleep first", 4 Dec)."""
    app = friday(tmp_path, NIGHT_OWL)
    reading = full_evening(app)
    replan(app.conn, app.now_utc)
    [(start, end)] = blocks(app, reading)
    assert start == "2026-10-19T23:45" and "2026-10-20T00:00" < end <= "2026-10-20T03:00"  # into the night, not late


def test_the_firm_price_from_midnight_on_each_of_the_users_nights(tmp_path: Path) -> None:
    """The user's own bedtimes (9 Dec): 1:15, 12:45, 12:45, 2:15, 3, 3:30 and 1:15am."""
    beds = ["01:15", "00:45", "00:45", "02:15", "03:00", "03:30", "01:15"]
    app = new_app(tmp_path)
    nights = {d: {"bedtime": b, "wake": "09:00", "margin_min": 30} for d, b in zip(WEEK, beds, strict=True)}
    app.do("settings_set", key="sleep", value=nights)
    app.do("add", title="chore", duration_min=15, due="2026-10-25T23:00")
    assert past_bed_words(load_settings(app.conn)) == "past midnight or your bedtime"
    for day in range(19, 25):  # Monday to Saturday nights
        assert firm_price(app, f"2026-10-{day}T23:30") == 0  # before midnight: the evening's, as before
        assert firm_price(app, f"2026-10-{day + 1}T00:15") > 0  # after it, firm


def test_a_bedtime_before_midnight_is_priced_as_before(tmp_path: Path) -> None:
    app = friday(tmp_path, {"bedtime": "23:30", "wake": "07:30", "margin_min": 0}, 1.0)
    app.do("add", title="chore", duration_min=15, due="2026-10-21T23:00")
    assert firm_price(app, "2026-10-19T23:15") == 0
    assert firm_price(app, "2026-10-19T23:45") == pytest.approx(20 * 0.5)  # by its end, half an hour past 11:30pm


def test_a_night_shifts_midnight_isnt_late(tmp_path: Path) -> None:
    app = friday(tmp_path, {"bedtime": "08:00", "wake": "16:00", "margin_min": 0}, 1.0)
    app.do("add", title="chore", duration_min=15, due="2026-10-21T23:00")
    assert firm_price(app, "2026-10-20T01:00") == 0


def test_why_says_midnight_for_work_after_it(tmp_path: Path) -> None:
    app = friday(tmp_path, NIGHT_OWL)
    reading = full_evening(app)
    replan(app.conn, app.now_utc)
    [key] = [b["key"] for b in app.do("item", id=reading)["blocks"]]
    said = app.do("why", key=key)["sentence"]
    assert "Working past midnight or your bedtime" in said and "Working past your bedtime" not in said, said
