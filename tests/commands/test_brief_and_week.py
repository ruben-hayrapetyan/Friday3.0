"""The morning brief, the weekly look back (in Insights since 27 Oct) and a block settled before the Review.
Notifications, which these tests once lived with, were removed on 27 Oct."""

from datetime import date, timedelta
from pathlib import Path

import pytest

from friday.planner.service import replan
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, now="2026-10-19T08:05", horizon_days=3)


def test_a_settled_block_keeps_its_answer_through_the_review(app: App) -> None:
    item = app.do("add", text="essay due tue 17:00 ~1h")["item"]["id"]
    app.do("pin", id=item, start="2026-10-19T09:00", kind="locked")
    replan(app.conn, app.now_utc)
    app.at("2026-10-19T12:00")
    key = f"T{item}@2026-10-19T09:00"
    app.do("settle", block_key=key, status="partial", share=0.5)
    assert app.do("review")["settled"] == {key: 30}
    app.do("review_submit")
    assert app.do("item", id=item)["item"]["done_min"] == 30


def test_the_brief_names_todays_big_rocks(app: App) -> None:
    app.do("add", text="essay due tue 17:00 ~2h")
    app.do("add", text="lecture at mon 14:00 for 1h")
    replan(app.conn, app.now_utc)
    brief = app.do("brief")
    assert [r["title"] for r in brief["rocks"]] == ["essay"] and len(brief["fixed"]) == 1
    assert brief["text"].startswith(brief["summary"]) and "essay" in brief["text"]


def test_the_week_compares_plan_and_record_by_area_and_scores_deadlines(app: App) -> None:
    app.do("area_add", name="CS")
    item = app.do("add", text="PS1 #CS due mon 17:00 ~1h")["item"]["id"]
    app.do("pin", id=item, start="2026-10-19T09:00", kind="locked")
    replan(app.conn, app.now_utc)
    app.at("2026-10-19T11:00").do("log", id=item, start="2026-10-19T09:00", end="2026-10-19T10:30")
    app.do("done", id=item)
    week = app.do("week_review")
    assert (week["start"], week["end"]) == ("2026-10-19", "2026-10-25")
    assert [(a["area"], a["actual_h"]) for a in week["areas"]] == [("CS", 1.5)]
    assert [(d["title"], d["outcome"]) for d in week["deadlines"]] == [("PS1", "on_time")]
    assert week["moves"] == 1


def test_the_weekly_review_lists_finished_carried_and_coming_and_keeps_a_note(app: App) -> None:
    done = app.do("add", text="PS1 due mon 17:00 ~1h")["item"]["id"]
    app.do("add", text="essay due mon 23:00 ~3h")  # planned today, so it carries over
    app.do("add", title="next essay", due="2026-10-27T17:00", duration_min=60)
    replan(app.conn, app.now_utc)
    app.at("2026-10-19T11:00").do("done", id=done)
    app.do("week_note", week="2026-10-19", feel="Busy", notes="Start essays earlier")
    week = app.do("week_review")
    assert [f["title"] for f in week["finished"]] == ["PS1"]
    assert [c["title"] for c in week["carried"]] == ["essay"]
    assert [c["title"] for c in week["coming"]] == ["next essay"]
    assert week["note"] == {"feel": "Busy", "notes": "Start essays earlier"}


def test_where_the_time_went_names_courses_kinds_and_the_biggest_to_dos(app: App) -> None:
    # 31 Oct: with no tags, one "No tag" row held the whole week and said nothing
    chem = app.do("add", text="Chem 2090 Problem Set 9 due wed 17:00 ~2h")["item"]["id"]
    app.do("add", text="Chem Chapter 13 due thu 17:00 ~1h")
    errand = app.do("add", title="Laundry", preset="Errand", duration_min=60)["item"]["id"]
    app.do("pin", id=chem, start="2026-10-19T09:00", kind="locked")
    app.do("pin", id=errand, start="2026-10-19T13:00", kind="locked")
    replan(app.conn, app.now_utc)
    app.at("2026-10-19T11:00").do("log", id=chem, start="2026-10-19T09:00", end="2026-10-19T10:30")
    groups = app.do("week_review")["groups"]
    rows = {g["name"]: g for g in groups}
    assert rows["Chem"]["by"] == "subject" and rows["Chem"]["actual_h"] == 1.5
    assert rows["Chem"]["items"][0]["title"] == "Chem 2090 Problem Set 9"
    assert rows["Errands"]["by"] == "kind" and rows["Errands"]["preset"] == "Errand"
    assert "No area" not in rows and "No tag" not in rows


def test_the_brief_says_a_pace_set_for_a_while_and_then_that_it_is_over(app: App) -> None:
    app.do("pace", name="Easy", for_days=1)
    replan(app.conn, app.now_utc)
    brief = app.do("brief")
    assert brief["pace"].startswith("Easy pace until") and brief["pace"] in brief["summary"]
    app.at("2026-10-20T08:05")
    assert app.do("brief")["pace"] == "Back to Normal today"


def test_a_week_with_no_plan_yet_planned_nothing(app: App) -> None:
    week = app.do("week_review")
    assert (week["start"], week["areas"], week["groups"]) == ("2026-10-19", [], [])


def test_a_pace_for_today_lasts_until_tomorrow_not_until_today(app: App) -> None:
    """16 Nov (IMG 6716/6717): "Easy today" read "Easy pace until 2026-11-16", the day it was set."""
    app.do("pace", name="Easy", for_days=1)
    assert app.do("brief")["pace"] == "Easy pace until tomorrow"


def test_a_pace_set_for_days_names_the_day_it_gives_way(app: App) -> None:
    app.do("pace", name="Easy", for_days=3)  # Mon, Tue, Wed
    assert app.do("brief")["pace"] == "Easy pace until Thursday"
    app.do("pace", name="Push", for_days=10)  # through Wed 28 Oct
    assert app.do("brief")["pace"] == "Push pace until Thu, Oct 29"


def test_back_on_is_the_day_after_the_last_in_words() -> None:
    from datetime import date

    from friday.commands.reviews import back_on

    today = date(2026, 11, 16)  # a Monday
    assert back_on(today, today) == "tomorrow"
    assert back_on(date(2026, 11, 22), today) == "Mon, Nov 23"  # until Sunday: back next Monday, not "Monday" (today)
    assert back_on(date(2026, 11, 21), today) == "Sunday"
    assert back_on(date(2026, 11, 30), today) == "Tue, Dec 1"


def test_one_alert_is_one_alert(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """23 Dec, the audit: "1 alerts" at the top of the morning."""
    from friday.api.views import Alert
    from friday.commands import reviews

    real = reviews.now
    for n, said in ((0, []), (1, ["1 alert"]), (2, ["2 alerts"])):
        alerts = [Alert(item_id=1, title="essay", kind="start", latest_start="2026-10-19T12:00")] * n
        monkeypatch.setattr(reviews, "now", lambda ctx, inp, a=alerts: real(ctx, inp).model_copy(update={"alerts": a}))
        assert [p for p in app.do("brief")["summary"].split(" · ") if "alert" in p] == said


def test_the_brief_leaves_out_what_you_arent_going_to(app: App) -> None:
    """23 Dec, the audit: an event you said you're not going to, and a class a break pauses, were counted and listed
    under "Fixed today", crossed out on the Plan and with no alert."""
    party = app.do("add", text="office party at mon 17:00 for 1h")["item"]["id"]
    app.do("add", text="lecture at mon 14:00 for 1h")
    replan(app.conn, app.now_utc)
    assert len(app.do("brief")["fixed"]) == 2
    app.do("event_choice", id=party, choice="skip")
    brief = app.do("brief")
    assert [f["title"] for f in brief["fixed"]] == ["lecture"] and "1 fixed" in brief["summary"]


def test_the_brief_opened_later_counts_what_is_left_and_not_what_is_done(app: App) -> None:
    """23 Dec, the audit: opened at 11:30, the brief still listed the essay done at 10 under "What matters today", "not
    today" beside its hour, and counted it: "2 h of work planned"."""
    essay = app.do("add", text="essay due mon 23:00 ~1h")["item"]["id"]
    problems = app.do("add", text="problem set due mon 23:00 ~1h")["item"]["id"]
    app.do("pin", id=essay, start="2026-10-19T09:00", kind="locked")
    app.do("pin", id=problems, start="2026-10-19T10:15", kind="locked")
    replan(app.conn, app.now_utc)
    brief = app.do("brief")
    assert brief["summary"].startswith("2 h of work planned")
    app.at("2026-10-19T10:05").do("done", id=essay)
    for again in (False, True):  # before the next plan, and after it
        if again:
            replan(app.conn, app.now_utc)
        brief = app.do("brief")
        assert [(r["title"], r["planned_min"]) for r in brief["rocks"]] == [("problem set", 60)]
        assert brief["summary"].startswith("1 h of work planned") and "essay" not in brief["text"]


def test_the_brief_says_what_is_left_of_the_days_work(app: App) -> None:
    """What's gone by undone is still today's: listed with its hour, but not counted as ahead."""
    essay = app.do("add", text="essay due mon 23:00 ~1h")["item"]["id"]
    problems = app.do("add", text="problem set due mon 23:00 ~1h")["item"]["id"]
    app.do("pin", id=essay, start="2026-10-19T09:00", kind="locked")
    app.do("pin", id=problems, start="2026-10-19T14:00", kind="locked")
    replan(app.conn, app.now_utc)
    app.at("2026-10-19T11:30")
    brief = app.do("brief")
    assert {r["title"]: r["planned_min"] for r in brief["rocks"]} == {"essay": 60, "problem set": 60}
    assert brief["summary"].startswith("1 h of work left today")
    app.at("2026-10-19T14:30")
    assert app.do("brief")["summary"].startswith("0.5 h of work left today")


def test_a_breaks_brief_leaves_out_the_class_it_pauses(app: App) -> None:
    app.do("add", title="CS 2110", when="fixed", start="2026-10-19T10:00", end="2026-10-19T11:00", every="mon")
    app.do("add", text="dentist at mon 15:00 for 1h")
    app.do("vacation_add", start="2026-10-19", end="2026-10-21", name="Fall break")
    replan(app.conn, app.now_utc)
    today = app.do("plan", start="2026-10-19T04:00", end="2026-10-20T04:00")["fixed"]
    assert {f["title"]: f["left_out"] for f in today} == {"CS 2110": "paused", "dentist": None}
    brief = app.do("brief")
    assert [f["title"] for f in brief["fixed"]] == ["dentist"] and "1 fixed" in brief["summary"]


def test_meals_and_habits_arent_in_the_weeks_lists(app: App) -> None:
    """23 Dec, the audit: "Coming up" was fourteen Lunches and Dinners, all "due", tonight's dinner was carried over
    with Keep or Drop, and a lunch ticked off was a thing you finished, which Trends doesn't count."""
    for title, hour in (("Lunch", 12), ("Dinner", 18)):
        app.do("series_add", title=title, preset="Routine", every="day", duration_min=45,
               release_offset_min=hour * 60, due_offset_min=(hour + 2) * 60)  # fmt: skip
    app.do("series_add", title="Stretch", preset="Habit", every="day", duration_min=15)
    app.do("add", text="essay due mon 23:00 ~3h")
    app.do("add", title="next essay", due="2026-10-27T17:00", duration_min=60)
    replan(app.conn, app.now_utc)
    app.at("2026-10-19T13:00")
    for title in ("Lunch", "Stretch"):
        app.do("done", id=min(r["id"] for r in app.table("items") if r["title"] == title))
    week = app.do("week_review")
    assert week["finished"] == []
    assert [c["title"] for c in week["carried"]] == ["essay"]
    assert [c["title"] for c in week["coming"]] == ["next essay"]
    assert "Meals & routines" in {g["name"] for g in week["groups"]}  # where the time went has them still


def test_an_all_day_event_is_in_the_week_of_its_date(app: App) -> None:
    """23 Dec, the audit: the week ran 4am to 4am, so Monday's all-day event, from midnight, was in the week before."""
    for title, day in (("Fair", 25), ("Conference", 26), ("Trip", 33)):
        start = date(2026, 10, 1) + timedelta(days=day - 1)
        app.do("add", title=title, when="fixed", start=f"{start}T00:00", end=f"{start + timedelta(days=1)}T00:00")
    app.do("add", title="Late show", when="fixed", start="2026-10-26T01:00", end="2026-10-26T03:00")  # Sunday's night
    app.do("add", title="Class", when="fixed", start="2026-10-26T10:00", end="2026-10-26T11:00")
    app.do("add", title="Party", when="fixed", start="2026-11-02T01:00", end="2026-11-02T03:00")  # next Sunday's night
    week = app.do("week_review")
    assert [c["title"] for c in week["coming"]] == ["Conference", "Class", "Party"]
    assert sum(week["fixed_h"].values()) == 24 + 2  # the fair and the late show, this week's
    after = app.do("week_review", date="2026-10-26")
    assert sum(after["fixed_h"].values()) == 24 + 1 + 2


def test_a_weeks_note_is_shown_the_next_week_and_isnt_that_weeks_own(app: App) -> None:
    """23 Dec, the audit: "Notes show up at the top of next week's review", and it was never seen again."""
    assert app.do("week_review")["last_note"] == {}
    app.do("week_note", week="2026-10-19", feel="Fine", notes="Start essays earlier")
    assert app.do("week_review")["last_note"] == {}  # this week's own: in its box
    app.at("2026-10-27T09:00")
    week = app.do("week_review")
    assert week["last_note"] == {"feel": "Fine", "notes": "Start essays earlier"} and week["note"] == {}
    app.at("2026-11-03T09:00")
    assert app.do("week_review")["last_note"] == {}
