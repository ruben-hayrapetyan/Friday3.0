"""Exam prep cut evenly when it doesn't all fit, a rule you add (30 Nov, the user: "if one is late, it doesn't just cut
the prep off of one exam but rather cuts the prep off of all exams evenly (but this is custom so it should be a
rule)"). Black box, through the commands: the rule as you type it, the plan with it and without, what the Rules page
and each prep's details say. Three finals' 60 hours of prep in a week: without it one kept 50 hours and another 10."""

import json
import math
import random
from pathlib import Path

import pytest

from friday.core.rule_text import read, sentence
from friday.planner.service import replan
from friday.planner.snapshot import take_snapshot
from friday.planner.solve import prepared_problem
from friday.planner.store import current_plan
from tests.commands.helpers import App, new_app

RULE = "If exam prep doesn't all fit, cut every exam's prep evenly"
SAID = "If exam prep doesn't all fit, every exam's prep is cut by the same share"
FINALS = (("Math Final", "2026-10-24"), ("Chem Final", "2026-10-25"), ("CS Final", "2026-10-28"))  # CS past the plan


def finals(app: App, hours: tuple[int, ...] = (60, 60, 60)) -> dict[str, int]:
    ids = {}
    for (title, day), length in zip(FINALS, hours, strict=True):
        app.do("add", title=title, preset="Exam", start=f"{day}T09:00", end=f"{day}T11:00")
        made = app.do("add", title=f"Prep: {title}", preset="Exam prep", due=f"{day}T09:00", duration_min=length * 60)
        ids[title] = made["item"]["id"]
    return ids


def planned(app: App, item: int) -> float:
    minutes = 0
    for b in app.do("item", id=item)["blocks"]:
        start, end = (int(b[k][11:13]) * 60 + int(b[k][14:16]) for k in ("start", "end"))
        minutes += (end - start) % 1440
    return minutes / 60


def mine(app: App) -> dict:
    return next(r for r in app.do("rules") if r["name"].startswith("you:"))


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=7)  # Monday 19 October, 09:00


@pytest.mark.parametrize(
    "text",
    [
        RULE,
        "if one exam's prep is late, cut all exams' prep evenly",
        "trim all exams' prep by the same share when there isn't time",
        "don't just cut one exam's prep, cut all exams' prep equally",
        SAID,  # Friday's own words for it, typed back
    ],
)
def test_it_reads_as_the_rule(text: str) -> None:
    reading = read(text)[0]
    assert reading is not None and reading.kind == "even_cut" and sentence(reading) == SAID


@pytest.mark.parametrize(
    "text", ["never cut exam prep evenly", "cut readings evenly", "exam prep as close to the exam"]
)
def test_other_words_dont(text: str) -> None:
    reading = read(text)[0]
    assert reading is None or reading.kind != "even_cut"


def test_without_it_one_exam_loses_most_with_it_every_exam_the_same_share(tmp_path: Path) -> None:
    (tmp_path / "off").mkdir()
    off = new_app(tmp_path / "off", horizon_days=7)
    ids = finals(off)
    replan(off.conn, off.now_utc)
    math_, chem = planned(off, ids["Math Final"]), planned(off, ids["Chem Final"])
    assert abs(math_ - chem) >= 10  # cut unevenly: the bug the rule is for
    (tmp_path / "on").mkdir()
    on = new_app(tmp_path / "on", horizon_days=7)
    ids = finals(on)
    on.do("rule_add", text=RULE)
    replan(on.conn, on.now_utc)
    math_, chem = planned(on, ids["Math Final"]), planned(on, ids["Chem Final"])
    assert abs(math_ - chem) <= 0.5 and 0 < math_ < 60


def test_the_rules_page_and_each_prep_say_what_it_cut(app: App) -> None:
    ids = finals(app)
    app.do("rule_add", text=RULE)
    replan(app.conn, app.now_utc)
    rule = mine(app)
    assert rule["sentence"] == SAID and rule["effect"].startswith("Every exam's prep cut to ") and rule["kept"] == ""
    share = rule["effect"].removeprefix("Every exam's prep cut to ").removesuffix("%")
    for item in ids.values():
        cut = app.do("item", id=item)["cut"]
        assert cut and cut.endswith(f"of 60 h: your rule cuts every exam's prep to {share}%")
    assert planned(app, ids["Math Final"]) == pytest.approx(planned(app, ids["Chem Final"]), abs=0.5)


def test_an_exam_past_the_plan_takes_its_share_of_the_time_before_it(app: App) -> None:
    """CS's final is past the 7-day plan: counting it, Math and Chem leave it room, so each gets less than alone."""
    ids = finals(app)
    app.do("rule_add", text=RULE)
    replan(app.conn, app.now_utc)
    with_cs = planned(app, ids["Math Final"])
    app.do("drop", id=ids["CS Final"])
    replan(app.conn, app.now_utc)
    assert planned(app, ids["Math Final"]) > with_cs


def test_when_it_all_fits_nothing_is_cut(app: App) -> None:
    ids = finals(app, (2, 2, 2))
    app.do("rule_add", text=RULE)
    replan(app.conn, app.now_utc)
    assert mine(app)["effect"] == "All exam prep fits: nothing cut"
    assert app.do("item", id=ids["Math Final"])["cut"] is None and planned(app, ids["Math Final"]) == 2


def test_with_no_exam_prep_it_covers_nothing(app: App) -> None:
    app.do("add", text="problem set ~2h due thu 23:59")
    app.do("rule_add", text=RULE)
    replan(app.conn, app.now_utc)
    assert mine(app)["effect"] == "Covers nothing in this plan"


def test_switched_off_it_cuts_nothing(app: App) -> None:
    ids = finals(app)
    app.do("rule_add", text=RULE)
    app.do("rule_set", name=mine(app)["name"], enabled=False)
    replan(app.conn, app.now_utc)
    assert mine(app)["effect"] == "Off" and app.do("item", id=ids["Math Final"])["cut"] is None


def test_undo_takes_the_rule_back(app: App) -> None:
    finals(app)
    added = app.full("rule_add", payload={"text": RULE})
    app.do("undo", command_id=added.command_id)
    assert not [r for r in app.do("rules") if r["name"].startswith("you:")]


def test_a_final_days_away_keeps_all_its_prep_though_an_exam_this_morning_cant(tmp_path: Path) -> None:
    """13 Dec, the user: "why its not planning CS Final prep before the CS Final and rather other thigns": a final two
    hours away with 10 hours of prep left cut every exam to its share, a final three days on to a tenth of its own."""
    app = new_app(tmp_path, horizon_days=7)  # Monday 19 October, 09:00
    app.do("add", title="Math Final", preset="Exam", start="2026-10-19T11:00", end="2026-10-19T13:00")
    math_ = app.do("add", title="Prep: Math Final", preset="Exam prep", due="2026-10-19T11:00", duration_min=600)
    app.do("add", title="CS Final", preset="Exam", start="2026-10-22T19:00", end="2026-10-22T21:00")
    cs = app.do("add", title="Prep: CS Final", preset="Exam prep", due="2026-10-22T19:00", duration_min=1200)
    app.do("rule_add", text=RULE)
    replan(app.conn, app.now_utc)
    assert planned(app, cs["item"]["id"]) == 20  # all of it, before Thursday's final
    assert planned(app, math_["item"]["id"]) <= 2  # what two hours hold
    assert app.do("item", id=cs["item"]["id"])["cut"] is None
    said = app.do("item", id=math_["item"]["id"])["cut"]
    assert said and said.endswith("your rule cuts exam prep to what fits before each exam, the same share where exams "
                                  "share their days")  # fmt: skip
    assert mine(app)["effect"].startswith("One exam's prep cut to ") and mine(app)["effect"].endswith(": the rest fits")
    app.at("2026-10-19T11:05")  # the Math final begun: its prep takes nothing, Thursday's keeps all of its
    replan(app.conn, app.now_utc)
    assert planned(app, cs["item"]["id"]) == 20


@pytest.mark.parametrize("seed", range(3))
def test_random_preps_are_cut_to_the_same_share(tmp_path: Path, seed: int) -> None:
    """Random lengths of prep for the three finals: every exam inside the plan gets the same share of its own."""
    rng = random.Random(seed)
    app = new_app(tmp_path, horizon_days=7)
    hours = tuple(rng.choice((30, 45, 60, 80)) for _ in FINALS)
    ids = finals(app, hours)
    app.do("rule_add", text=RULE)
    replan(app.conn, app.now_utc)
    effect = mine(app)["effect"]
    if effect == "All exam prep fits: nothing cut":
        return
    shares = [planned(app, ids[t]) / h for (t, _), h in zip(FINALS[:2], hours[:2], strict=True)]
    assert max(shares) - min(shares) <= 0.02, (seed, hours, shares)


# 24 Dec, the audit: prep that waits for other prep that was cut


@pytest.mark.parametrize("numbered", [True, False], ids=["parts in order", "a wait you set"])
def test_prep_that_waits_for_cut_prep_gets_its_share(app: App, numbered: bool) -> None:
    """The wait asked for the whole of the first one, more than its cut left to plan, so what waited had no time."""
    app.do("rule_add", text=RULE)
    titles = ("CS final prep 1", "CS final prep 2") if numbered else ("Study guide for CS final", "CS practice exam")
    due = "2026-10-21T14:00"
    first, then = (
        app.do("add", title=t, preset="Exam prep", due=due, duration_min=20 * 60)["item"]["id"] for t in titles
    )
    if not numbered:
        app.do("depend", item_id=then, depends_on_id=first)
    app.do("replan")
    report = json.loads(current_plan(app.conn)["report"])
    cut = report["even_cut"]["hours"]
    assert cut[str(first)][1] < 20 and cut[str(then)][1] == cut[str(first)][1]
    for item in (first, then):
        assert planned(app, item) == pytest.approx(cut[str(item)][1], abs=0.5), item
    assert not report["no_room_hours"] and not report["late_hours"]


def test_what_waits_for_half_of_cut_prep_waits_for_half_of_whats_left(app: App) -> None:
    app.do("rule_add", text=RULE)
    due = "2026-10-21T14:00"
    guide = app.do("add", title="Study guide", preset="Exam prep", due=due, duration_min=20 * 60)["item"]["id"]
    exam = app.do("add", title="Practice exam", preset="Exam prep", due=due, duration_min=20 * 60)["item"]["id"]
    app.do("depend", item_id=exam, depends_on_id=guide, fraction=0.5)
    items = prepared_problem(take_snapshot(app.conn, app.now_utc))[1].items
    [wait] = items[f"item:{exam}"].depends_on
    assert wait.total == items[f"item:{guide}"].total_units < 80 and wait.required == math.ceil(wait.total / 2)
