"""Setup's "All of it", for weekday evenings and for weekend days, is all of it: from when the evening starts, or from
getting up, to your bedtime, by your own hours (24 Dec, the user's answer. It kept 10am to 11pm of a weekend day, and an
evening until 11pm, so work came at 8am on a Saturday that was all yours). Whole system, a scratch Friday; Monday 19 Oct
2026, 9am. Up at 7:30am, 9am at weekends; in bed at 11:30pm, 12:30am on Saturdays and Sundays."""

from pathlib import Path
from typing import Any

import pytest

from friday.engine.rules.measures import Reserve
from friday.planner.build import build_problem
from friday.planner.prepare import build_input
from friday.planner.service import replan
from friday.planner.snapshot import take_snapshot
from tests.commands.helpers import App, new_app

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WEEKDAYS, WEEKENDS = set(range(5)), {5, 6}


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def choose(app: App, **change: Any) -> None:
    app.do("setup_save", **(app.do("setup")["answers"] | change))


def saved(app: App, name: str) -> dict[str, Any]:
    settings = take_snapshot(app.conn, app.now_utc).settings
    return next(r for r in settings["rules"] if r.name == name).params


def sentence(app: App, name: str) -> str:
    return next(r["sentence"] for r in app.do("rules") if r["name"] == name)


def kept(app: App, name: str) -> dict[int, list[tuple[int, int]]]:
    """By weekday, the hours of the plan's first such day no work may take, as minutes from its midnight: what the
    engine's rule leaves no room in. Sleep and its morning routine are left out, as the engine leaves them."""
    problem = build_problem(build_input(take_snapshot(app.conn, app.now_utc)))
    grid, out = problem.grid, {}
    for rule in problem.rules:
        if rule.name != name:
            continue
        assert isinstance(rule, Reserve)
        for d in range(grid.n_days):
            weekday = grid.slots[grid.day_slots[d][0]].weekday
            if weekday in out or not rule.on(weekday):
                continue
            free = [s for s in grid.day_slots[d] if not problem.core[s]]
            window = [s for s in free if rule.p.start is None or grid.slots[s].day_minute >= rule.p.start]
            assert sum(int(grid.units[s]) for s in window) <= rule.free_still(d), (weekday, rule.p)
            out[weekday] = [(grid.slots[window[0]].day_minute, grid.slots[window[-1]].day_minute)]
    return out


def test_a_whole_weekend_day_is_kept_from_getting_up_to_bed(app: App) -> None:
    choose(app, weekend_free=13)
    assert set(kept(app, "weekends")) == WEEKENDS


def test_a_whole_evening_is_kept_to_that_nights_bedtime(app: App) -> None:
    """Friday's goes on to 1:30am: longer than Monday's, and each is kept whole and no more."""
    choose(app, evening_free=5, evening_from="19:00", weekend_bedtime="01:30")
    assert set(kept(app, "weekday_evenings")) == WEEKDAYS
    problem = build_problem(build_input(take_snapshot(app.conn, app.now_utc)))
    free = {d: r.p.free for r in problem.rules if r.name == "weekday_evenings" for d in DAYS[:5] if r.on(DAYS.index(d))}
    # 7pm to 11:30pm and the hour past it a deadline may need, in quarter hours; Friday's to 1:30am
    assert free == {"mon": 22, "tue": 22, "wed": 22, "thu": 22, "fri": 30}


def test_it_follows_your_nights_as_they_change(app: App) -> None:
    choose(app, weekend_free=13, evening_free=5)
    before = saved(app, "weekends"), saved(app, "weekday_evenings")
    choose(app, bedtime="01:30", weekend_wake="06:00")
    assert (saved(app, "weekends"), saved(app, "weekday_evenings")) == before  # nothing of it is a time you'd saved
    assert set(kept(app, "weekends")) == WEEKENDS and set(kept(app, "weekday_evenings")) == WEEKDAYS
    app.do("day_override", date="2026-10-24", bedtime="03:00")  # one late Saturday night
    assert set(kept(app, "weekends")) == WEEKENDS


def test_no_work_comes_early_on_a_weekend_thats_all_yours(app: App) -> None:
    """Up at 7am, the plan put work at 8am, before the ten o'clock its rule began at."""
    choose(app, weekend_free=13, weekend_wake="07:00", evening_free=0)
    app.at("2026-10-23T22:00")
    essay = app.do("add", title="Essay", duration_min=150, due="2026-10-26T14:00", firmness="hard")["item"]["id"]
    replan(app.conn, app.now_utc)
    starts = [b["start"] for b in app.do("item", id=essay)["blocks"]]
    assert starts and not [s for s in starts if s[:10] in ("2026-10-24", "2026-10-25")], starts


def test_a_deadline_still_takes_what_it_needs(app: App) -> None:
    choose(app, weekend_free=13)
    app.at("2026-10-24T09:00")
    essay = app.do("add", title="Essay", duration_min=120, due="2026-10-25T17:00", firmness="hard")["item"]["id"]
    replan(app.conn, app.now_utc)
    blocks = app.do("item", id=essay)["blocks"]
    assert blocks and all(b["end"] <= "2026-10-25T17:00" for b in blocks)


def test_less_than_all_of_it_is_kept_in_the_rules_own_hours(app: App) -> None:
    choose(app, weekend_free=12, evening_free=4)
    problem = build_problem(build_input(take_snapshot(app.conn, app.now_utc)))
    found = {r.name: (r.p.start, r.p.end, r.p.free) for r in problem.rules if isinstance(r, Reserve)}
    assert found == {"weekday_evenings": (18 * 60, 23 * 60, 16), "weekends": (10 * 60, 23 * 60, 48)}
    assert sentence(app, "weekends") == "Keep 12 h free weekends (10am–11pm)"


def test_its_rule_says_so_in_your_words(app: App) -> None:
    choose(app, weekend_free=13, evening_free=5, evening_from="19:00")
    assert sentence(app, "weekends") == "Keep weekends free, from getting up to bedtime"
    assert sentence(app, "weekday_evenings") == "Keep weekday evenings free, from 7pm to bedtime"
    answers = app.do("setup")["answers"]
    assert (answers["weekend_free"], answers["evening_free"], answers["evening_from"]) == (13, 5, "19:00")


def test_someone_who_chose_it_before_has_all_of_it_now(app: App) -> None:
    """Their rule was saved as 13 hours of 10am to 11pm: it's read as what they chose, and nothing is rewritten."""
    old = {"days": ["sat", "sun"], "start": "10:00", "end": "23:00", "free": "13h"}
    rules = [r.model_dump() for r in take_snapshot(app.conn, app.now_utc).settings["rules"]]
    next(r for r in rules if r["name"] == "weekends")["params"] = old
    app.do("settings_set", key="rules", value=rules)
    assert set(kept(app, "weekends")) == WEEKENDS
    assert sentence(app, "weekends") == "Keep weekends free, from getting up to bedtime"
    assert saved(app, "weekends") == old


def test_hours_you_gave_the_rule_yourself_stay(app: App) -> None:
    """In friday.toml or Settings → Advanced: until 5pm is until 5pm, however many hours of it."""
    rules = [r.model_dump() for r in take_snapshot(app.conn, app.now_utc).settings["rules"]]
    next(r for r in rules if r["name"] == "weekends")["params"] |= {"start": "08:00", "end": "17:00", "free": "13h"}
    app.do("settings_set", key="rules", value=rules)
    problem = build_problem(build_input(take_snapshot(app.conn, app.now_utc)))
    [rule] = [r for r in problem.rules if r.name == "weekends"]
    assert (rule.p.start, rule.p.end, rule.p.free) == (8 * 60, 17 * 60, 52)
    assert sentence(app, "weekends") == "Keep 13 h free weekends (8am–5pm)"


def test_the_pencil_can_make_it_all_of_it_and_less_again(app: App) -> None:
    def number(name: str) -> dict[str, Any]:
        return next(r["number"] for r in app.do("rules") if r["name"] == name)

    assert (number("weekends")["whole"], number("weekday_evenings")["whole"]) == (13, 5)
    assert number("weekends")["whole_said"] == "Keep weekends free, from getting up to bedtime"
    assert number("weekends")["said"] == "Keep {n} h free weekends (10am–11pm)"
    assert number("deep_run")["whole"] is None
    app.do("rule_edit", name="weekends", number=13)
    assert number("weekends")["value"] == 13 and set(kept(app, "weekends")) == WEEKENDS
    assert number("weekends")["said"] == "Keep {n} h free weekends (10am–11pm)"  # a smaller number's words
    app.do("rule_edit", name="weekends", number=6)
    assert sentence(app, "weekends") == "Keep 6 h free weekends (10am–11pm)"


@pytest.mark.parametrize("pace", ["Push", "Easy"])
def test_a_pace_keeps_its_share_of_the_whole_day(app: App, pace: str) -> None:
    """A pace that rests less keeps less of a weekend, of the whole of it: half of 16 hours, not of 13."""
    choose(app, weekend_free=13)
    rest = app.do("settings")["paces"][pace]["rest"]
    app.do("settings_set", key="pace", value={"default": pace})
    problem = build_problem(build_input(take_snapshot(app.conn, app.now_utc)))
    grid = problem.grid
    d = next(d for d in range(grid.n_days) if grid.slots[grid.day_slots[d][0]].weekday == 5)
    rule = next(r for r in problem.rules if r.name == "weekends" and r.on(5))
    whole = sum(int(grid.units[s]) for s in grid.day_slots[d] if not problem.core[s])
    assert rule.free_still(d) == pytest.approx(whole * rest, abs=4)
