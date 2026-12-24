"""Work your plans showed late that you finished on time, through the whole command layer (2 Nov: "it consistently
proposes schedules that have things late but i don't do anything late"): real replans save what they show late,
your logged work and `done` are read for how you did it, the Inbox asks, and your answer changes the plan.

Monday 19 Oct 2026, New York; weeknights 11:30pm with an hour of margin (Friday plans nothing from 12:30am), up at
7:30. Each day is busy 9am–11:30pm, so 3 h due at 9am the next morning can't fit in the plan: an hour of margin
is all there is."""

from datetime import timedelta
from pathlib import Path

import pytest

from friday.commands.beat_plan import nights_offer
from friday.core.items import FieldError
from friday.core.time import parse_local, to_utc
from friday.learn.beat_plan import LaterNights, Summary
from friday.planner.planned_late import planned_late
from friday.planner.snapshot import take_snapshot
from friday.planner.store import load_settings
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=3)


def asked(app: App) -> dict[str, dict]:
    return {d["key"]: d for d in app.do("status")["decisions"] if d["kind"] == "learned"}


def answer(app: App, key: str, option: str) -> str:
    return app.do("conflict_resolve", key=key.removeprefix("learned:"), option=option)["message"]


def due_tomorrow(app: App, day: int, preset: str = "Assignment", hours: int = 3) -> int:
    """`hours` of `preset` work due at 9am the morning after 2026-10-`day`, its length yours."""
    return app.do("add", title=f"{preset} {day}", preset=preset, duration_min=hours * 60, firmness="hard",
                  due=f"2026-10-{day + 1:02d}T09:00")["item"]["id"]  # fmt: skip


def shown_late(app: App, day: int, preset: str = "Assignment") -> int:
    """At 9am on 2026-10-`day`, a busy day and work due at 9am the next morning that the plan shows late."""
    app.at(f"2026-10-{day:02d}T09:00")
    app.do("add", title="busy", when="fixed", start=f"2026-10-{day:02d}T09:00", end=f"2026-10-{day:02d}T23:30")
    item = due_tomorrow(app, day, preset)
    app.do("replan")
    assert item in planned_late(app.conn, 1), "the plan should show it late"
    return item


def worked_late(app: App, item: int, day: int, until: str = "03:00") -> None:
    """Worked from 12:30am the night after `day` until `until`, done then: before its 9am due."""
    app.at(f"2026-10-{day + 1:02d}T{until}")
    app.do("log", id=item, start=f"2026-10-{day + 1:02d}T00:30", end=f"2026-10-{day + 1:02d}T{until}")
    app.do("done", id=item)


def three_late_nights(app: App) -> None:
    for day in (19, 20, 21):  # Monday to Wednesday nights
        worked_late(app, shown_late(app, day), day)
    app.at("2026-10-22T09:00")


def worked_until(app: App, until: str, hours: int = 3) -> None:
    """A busy day from now, work due at 9 the next morning that the plan shows late, done at `until` that night."""
    day = parse_local(app.local_now()[:16])
    morning = day + timedelta(days=1)
    app.do("add", title="busy", when="fixed", start=f"{day:%Y-%m-%d}T09:00", end=f"{day:%Y-%m-%d}T23:30")
    item = app.do("add", title=f"Essay {day:%d %b}", preset="Assignment", duration_min=hours * 60, firmness="hard",
                  due=f"{morning:%Y-%m-%d}T09:00")["item"]["id"]  # fmt: skip
    app.do("replan")
    assert item in planned_late(app.conn, 1), "the plan should show it late"
    app.at(f"{morning:%Y-%m-%d}T{until}")
    app.do("log", id=item, start=f"{morning:%Y-%m-%d}T00:30", end=f"{morning:%Y-%m-%d}T{until}")
    app.do("done", id=item)


class TestLaterNights:
    def test_the_inbox_asks_after_three_late_nights_not_before(self, app: App) -> None:
        for day in (19, 20):
            worked_late(app, shown_late(app, day), day)
        assert "learned:beat:nights" not in asked(app)
        worked_late(app, shown_late(app, 21), 21)
        found = asked(app)["learned:beat:nights"]
        assert found["title"] == "You finish work Friday showed late by working later at night"
        assert (
            "about 2h 30m past where Friday stops planning at night (Mondays, Tuesdays and Wednesdays)"
            in found["detail"]
        )
        assert [(o["id"], o["recommended"]) for o in found["options"]] == [("later", True), ("keep", False)]
        assert found["options"][0]["label"] == "Plan up to 2h 30m later on those nights"

    def test_what_is_offered_is_what_your_nights_would_grow_by(self) -> None:
        """24 Dec, the audit: how far past your nights you worked and how much later Friday would plan are two numbers
        once a night is near its four-hour end."""
        nights = LaterNights({"mon": 240}, extra_min=90, grows_min=30, cases=3)
        asked = nights_offer(Summary([], nights, {}))
        assert asked.options[0].label == "Plan up to 30 min later on those nights"
        assert "working up to about 1h 30m past where Friday stops planning at night (Mondays)" in asked.detail

    def test_late_nights_before_a_move_are_still_late_nights_after_it(self, app: App) -> None:
        """19 Dec, the timezone audit: each sitting and its night were read in Friday's zone now; after New York ->
        Los Angeles, 12:30am to 3am in New York was 9:30pm to midnight there, before bedtime, and taught nothing."""
        three_late_nights(app)
        app.do("settings_set", key="time", value={"timezone": "America/Los_Angeles", "horizon_days": 7})
        found = asked(app)["learned:beat:nights"]
        assert (
            "about 2h 30m past where Friday stops planning at night (Mondays, Tuesdays and Wednesdays)"
            in found["detail"]
        )

    def test_yes_grows_those_evenings_margins_and_late_work_then_fits(self, app: App) -> None:
        three_late_nights(app)
        message = answer(app, "learned:beat:nights", "later")
        assert message == "Later nights on Mondays, Tuesdays and Wednesdays when work would be late"
        sleep = load_settings(app.conn, 1)["sleep"]
        assert [sleep[d].margin_min for d in ("mon", "tue", "wed", "thu", "sun")] == [210, 210, 210, 60, 60]
        assert "learned:beat:nights" not in asked(app)
        app.at("2026-10-26T09:00")  # the next Monday: the same day, the same work
        app.do("add", title="busy", when="fixed", start="2026-10-26T09:00", end="2026-10-26T23:30")
        item = due_tomorrow(app, 26)
        app.do("replan")
        status = app.do("status")
        assert "Assignment 26" not in status["late"] and item not in {i["item_id"] for i in status["late_items"]}
        assert item not in planned_late(app.conn, 1)

    def test_a_yes_isnt_followed_by_the_same_nights_asking_for_later_still(self, app: App) -> None:
        """23 Dec, the audit: seven finishes at uneven times, and right after a yes the Inbox asked for "1h 30m later"
        again, as the longer half of the same ones reached past the new margin. Only new finishes count after a yes."""
        ends = ("02:00", "02:00", "02:00", "03:00", "05:00", "05:00", "05:00")
        for week, until in enumerate(ends):  # Mondays, each a week apart
            app.now_utc = to_utc(parse_local("2026-10-19T09:00") + timedelta(days=7 * week), "America/New_York")
            worked_until(app, until)
        app.now_utc += 6 * 60
        assert "learned:beat:nights" in asked(app)
        answer(app, "learned:beat:nights", "later")
        assert "learned:beat:nights" not in asked(app)
        assert len(app.do("beat_plan")["finishes"]) >= 6  # they're listed all the same
        app.do("undo", command_id=app.results[-3].command_id)
        assert "learned:beat:nights" in asked(app)  # the yes taken back, its question is open again

    def test_new_finishes_past_the_later_nights_are_asked_about(self, app: App) -> None:
        three_late_nights(app)
        answer(app, "learned:beat:nights", "later")  # to 3am on Monday to Wednesday
        for week in (1, 2, 3):
            app.now_utc = to_utc(parse_local("2026-10-19T09:00") + timedelta(days=7 * week), "America/New_York")
            assert "learned:beat:nights" not in asked(app)
            worked_until(app, "04:00", hours=6)
        assert "learned:beat:nights" in asked(app)

    def test_no_keeps_your_nights_and_isnt_asked_again(self, app: App) -> None:
        three_late_nights(app)
        assert answer(app, "learned:beat:nights", "keep") == "Kept your nights"
        assert load_settings(app.conn, 1)["sleep"]["mon"].margin_min == 60
        assert "learned:beat:nights" not in asked(app)

    def test_asked_again_when_you_reach_further(self, app: App) -> None:
        three_late_nights(app)
        answer(app, "learned:beat:nights", "keep")
        for day in (22, 23):  # Thursday and Friday nights, to 4:30am: the median reach grows
            worked_late(app, shown_late(app, day), day, until="04:30")
        worked_late(app, shown_late(app, 26), 26, until="04:30")  # Monday: Sunday night ends at 9am
        assert "learned:beat:nights" in asked(app)

    def test_work_finished_after_its_due_teaches_nothing(self, app: App) -> None:
        for day in (19, 20, 21):
            item = shown_late(app, day)
            app.at(f"2026-10-{day + 1:02d}T10:00")
            app.do("log", id=item, start=f"2026-10-{day + 1:02d}T00:30", end=f"2026-10-{day + 1:02d}T03:00")
            app.do("done", id=item)  # an hour after its due
        assert "learned:beat:nights" not in asked(app)
        out = app.do("beat_plan")
        assert (out["on_time"], out["late"]) == (0, 3)

    def test_an_answer_to_a_settled_question_is_refused(self, app: App) -> None:
        three_late_nights(app)
        answer(app, "learned:beat:nights", "keep")
        with pytest.raises(FieldError):
            answer(app, "learned:beat:nights", "later")


class TestFaster:
    def finish_fast(self, app: App, day: int) -> int:
        item = shown_late(app, day, preset="Reading")
        app.at(f"2026-10-{day + 1:02d}T00:30")
        app.do("log", id=item, start=f"2026-10-{day:02d}T23:30", end=f"2026-10-{day + 1:02d}T00:30")
        app.do("done", id=item)  # 1 h of the 3 planned, inside the margin
        return item

    def test_a_kind_finished_in_a_third_of_its_length_is_said_not_asked_about(self, app: App) -> None:
        """Until 22 Dec Friday asked to plan it at half its length, and then said so nowhere on the work."""
        for day in (19, 20, 21):
            self.finish_fast(app, day)
        assert app.do("beat_plan")["counts"] == {"faster": 3}
        assert not [key for key in asked(app) if "speed" in key]

    def test_what_you_give_is_planned_whole_and_what_friday_decides_is_what_you_take(self, app: App) -> None:
        for day in (19, 20, 21):
            self.finish_fast(app, day)
        app.at("2026-10-26T09:00")
        mine = due_tomorrow(app, 26, "Reading", hours=2)
        left = app.do("add", title="Reading 27", preset="Reading")["item"]
        planned = {i.id: i.duration_units for i in take_snapshot(app.conn, app.now_utc).items}
        assert planned[mine] == 8
        assert planned[left["id"]] == left["duration_min"] / 15 == 4  # the hour it took you, not a Reading's usual


class TestTheQuery:
    def test_it_says_what_friday_learned_and_what_it_asks(self, app: App) -> None:
        three_late_nights(app)
        out = app.do("beat_plan")
        assert (out["on_time"], out["late"]) == (3, 0)
        assert out["counts"] == {"nights": 3}
        assert out["said"] == [
            "You finished 3 of the 3 things your plans showed late on time",
            "3 by working later at night",
        ]
        assert out["asking"] == ["You finish work Friday showed late by working later at night"]
        assert all(f["ways"] == ["nights"] and f["late_hours"] > 0 for f in out["finishes"])

    @pytest.mark.parametrize("option", ["keep", "later"])
    def test_an_answered_question_isnt_said_to_be_waiting(self, app: App, option: str) -> None:
        """23 Dec, the audit: Insights kept saying a question was waiting in the Inbox after it was answered, for as
        long as those finishes counted: what's asked is what the Inbox asks."""
        three_late_nights(app)
        answer(app, "learned:beat:nights", option)
        out = app.do("beat_plan")
        assert "learned:beat:nights" not in asked(app) and out["asking"] == []
        assert sum(out["counts"].values()) == 3  # what was learned is still told (as daytime, once the night is later)

    def test_asked_again_it_says_so_again(self, app: App) -> None:
        three_late_nights(app)
        answer(app, "learned:beat:nights", "keep")
        for day in (22, 23):
            worked_late(app, shown_late(app, day), day, until="04:30")
        worked_late(app, shown_late(app, 26), 26, until="04:30")
        assert app.do("beat_plan")["asking"] == [asked(app)["learned:beat:nights"]["title"]]

    def test_a_new_user_has_nothing_to_learn(self, app: App) -> None:
        out = app.do("beat_plan")
        assert (out["on_time"], out["late"], out["finishes"], out["said"], out["asking"]) == (0, 0, [], [], [])

    def test_work_done_on_time_without_a_record_is_untold_and_asks_nothing(self, app: App) -> None:
        for day in (19, 20, 21):
            item = shown_late(app, day)
            app.at(f"2026-10-{day + 1:02d}T08:00").do("done", id=item)
        out = app.do("beat_plan")
        assert out["counts"] == {"untold": 3} and out["asking"] == []
