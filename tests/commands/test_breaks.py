"""Breaks (vacation days, 18 Nov): a run of days off or light. On a break day repeating events pause (one-off events
stay), meals aren't planned unless you say so, tasks of a paused tag wait, and instead of timed blocks the day has a
list of things to get done to stay on track: about N a day when Light, none when Off (work due inside is done before).
Ticking one on the day's list finishes it, or that day's share of something bigger. Black box through the commands,
then the rules inside. Monday 2026-10-19 9am; the break is Wednesday 21 to Friday 23."""

from pathlib import Path

import pytest

from friday.planner.service import replan
from tests.commands.helpers import App, new_app

WED, THU, FRI = "2026-10-21", "2026-10-22", "2026-10-23"


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path, horizon_days=7)


def add_break(app: App, **more) -> dict:
    return app.do("vacation_add", **({"name": "Fall break", "start": WED, "end": FRI} | more))["vacation"]


def blocks_on(app: App, day: str, item_id: int | None = None) -> list[dict]:
    replan(app.conn, app.now_utc)
    found = app.do("plan", start=f"{day}T04:00", end=f"{day}T23:59")["blocks"]
    return [b for b in found if item_id is None or b["item_id"] == item_id]


def minutes_on(app: App, day: str, item_id: int | None = None) -> int:
    from friday.core.time import parse_local

    return sum(
        int((parse_local(b["end"][:16]) - parse_local(b["start"][:16])).total_seconds() // 60)
        for b in blocks_on(app, day, item_id)
    )


def task(app: App, title: str, minutes: int, due: str, **more) -> int:
    return app.do("add", title=title, duration_min=minutes, due=due, **more)["item"]["id"]


def weekly(app: App, title: str, day: str, every: str) -> None:
    app.do("add", title=title, when="fixed", start=f"{day}T10:00", end=f"{day}T16:00", every=every)


def groceries_daily(app: App) -> None:
    """A repeating errand: 45 minutes a day, between 9am and 8pm."""
    app.do("series_add", title="Groceries", every="day", duration_min=45, release_offset_min=540,
           due_offset_min=1200)  # fmt: skip


def listed_on(app: App, day: str) -> list[str]:
    replan(app.conn, app.now_utc)
    found = app.do("vacation_day", date=day)
    return [t["title"] for t in found.get("tasks", found.get("items", []))]


def event_on(app: App, title: str, day: str) -> int:
    """The time of an event, or of a routine, on that day."""
    return next(i["id"] for i in app.table("items") if i["title"] == title and i["status"] == "todo"
                and (i["occurrence_date"] == day or (i["start_utc"] or "")[:10] == day))  # fmt: skip


class TestAddingOne:
    def test_a_break_is_saved_with_your_defaults(self, app: App) -> None:
        made = add_break(app)
        (listed,) = app.do("vacations")["vacations"]
        assert listed["id"] == made["id"] and listed["name"] == "Fall break"
        assert (listed["start"], listed["end"], listed["mode"], listed["work_min"]) == (WED, FRI, "light", 120)
        assert listed["plan_meals"] is False and listed["keep_sleep"] is False
        assert listed["pause"]["repeating"] == "all"

    def test_a_break_ending_before_it_starts_is_refused(self, app: App) -> None:
        with pytest.raises(Exception, match="ends on or after"):
            app.do("vacation_add", name="Oops", start=FRI, end=WED)

    def test_two_breaks_on_the_same_day_are_refused_by_name(self, app: App) -> None:
        add_break(app)
        with pytest.raises(Exception, match="Fall break"):
            app.do("vacation_add", name="Trip", start=THU, end="2026-10-25")

    def test_a_break_has_a_name_even_when_none_is_given(self, app: App) -> None:
        assert app.do("vacation_add", start=WED, end=FRI)["vacation"]["name"] == "Break"

    def test_editing_changes_what_you_said_and_keeps_the_rest(self, app: App) -> None:
        made = add_break(app)
        app.do("vacation_edit", id=made["id"], mode="off")
        (listed,) = app.do("vacations")["vacations"]
        assert listed["mode"] == "off" and listed["name"] == "Fall break" and listed["end"] == FRI

    def test_deleting_one_and_undoing_brings_it_back(self, app: App) -> None:
        made = add_break(app)
        out = app.full("vacation_delete", payload={"id": made["id"]}, provisional=False)
        assert app.do("vacations")["vacations"] == []
        app.do("undo", command_id=out.command_id)
        assert [v["id"] for v in app.do("vacations")["vacations"]] == [made["id"]]

    def test_the_calendar_says_which_days_are_on_a_break(self, app: App) -> None:
        add_break(app)
        days = {d["date"]: d for d in app.do("calendar", start="2026-10-19", days=7)["days"]}
        assert days["2026-10-20"]["vacation"] is None
        assert days[WED]["vacation"]["name"] == "Fall break" and days[WED]["vacation"]["mode"] == "light"
        assert days[FRI]["vacation"]["day_n"] == 3 and days[FRI]["vacation"]["days"] == 3
        # whether it plans meals, for the phone to ask at mealtimes or not once it's on its own (24 Dec, the audit)
        assert days[WED]["vacation"]["plan_meals"] is False
        app.do("vacation_edit", id=app.do("vacations")["vacations"][0]["id"], plan_meals=True)
        assert app.do("calendar", start=WED, days=1)["days"][0]["vacation"]["plan_meals"] is True


class TestEvents:
    def test_a_repeating_event_pauses_on_break_days_and_frees_its_time(self, app: App) -> None:
        app.do("add", title="Shift", when="fixed", start="2026-10-19T07:00", end="2026-10-19T23:59", every="mon,wed")
        essay = task(app, "essay", 120, "2026-10-21T23:00", release="2026-10-21T04:00")
        add_break(app)
        shift = event_on(app, "Shift", WED)
        plan = app.do("plan", start=f"{WED}T04:00", end=f"{WED}T23:59")
        assert shift in plan["paused"]
        assert next(f for f in plan["fixed"] if f["id"] == shift)["left_out"] == "paused"  # drawn paused
        assert minutes_on(app, WED, essay) == 120  # the day the shift took is free to use

    def test_it_is_not_paused_outside_the_break(self, app: App) -> None:
        weekly(app, "Seminar", "2026-10-19", "mon,wed")
        add_break(app)
        monday = event_on(app, "Seminar", "2026-10-19")
        assert monday not in app.do("plan", start="2026-10-19T04:00", end="2026-10-19T23:59")["paused"]

    def test_a_one_off_event_on_a_break_day_stays(self, app: App) -> None:
        app.do("add", title="Flight", when="fixed", start=f"{THU}T13:00", end=f"{THU}T16:00")
        add_break(app)
        flight = event_on(app, "Flight", THU)
        assert flight not in app.do("plan", start=f"{THU}T04:00", end=f"{THU}T23:59")["paused"]

    def test_the_friday_calendar_picked_pauses_the_repeats_made_here(self, app: App) -> None:
        """23 Dec, the audit: the chooser said "This pauses 1 repeating event", and it stayed on every break day."""
        weekly(app, "Seminar", "2026-10-19", "mon,wed")
        assert {"name": "Friday", "repeats": 1} in app.do("break_choices")["calendars"]
        add_break(app, pause={"repeating": "only", "calendars": ["Friday"]})
        seminar = event_on(app, "Seminar", WED)
        assert seminar in app.do("plan", start=f"{WED}T04:00", end=f"{WED}T23:59")["paused"]

    def test_a_repeat_you_keep_stays_on_the_break(self, app: App) -> None:
        weekly(app, "Choir", "2026-10-19", "mon,wed")
        series = next(i["series_id"] for i in app.table("items") if i["title"] == "Choir")
        add_break(app, pause={"repeating": "all", "series_kept": [series]})
        choir = event_on(app, "Choir", WED)
        assert choir not in app.do("plan", start=f"{WED}T04:00", end=f"{WED}T23:59")["paused"]

    def test_deleting_the_break_brings_the_event_back(self, app: App) -> None:
        weekly(app, "Seminar", "2026-10-19", "mon,wed")
        made = add_break(app)
        app.do("vacation_delete", id=made["id"])
        assert event_on(app, "Seminar", WED) not in app.do("plan", start=f"{WED}T04:00", end=f"{WED}T23:59")["paused"]


class TestWork:
    def test_off_plans_nothing_and_work_due_inside_is_done_before(self, app: App) -> None:
        report = task(app, "report", 180, f"{THU}T17:00")
        add_break(app, mode="off")
        assert all(minutes_on(app, d) == 0 for d in (WED, THU, FRI))
        assert sum(minutes_on(app, d, report) for d in ("2026-10-19", "2026-10-20")) == 180

    def test_light_keeps_a_day_to_about_its_time(self, app: App) -> None:
        for n in range(6):
            task(app, f"reading {n}", 60, f"{FRI}T23:00", release=f"{WED}T04:00")  # more than the days hold
        add_break(app, work_min=90)
        assert 0 < minutes_on(app, WED) <= 90

    # 19 Nov: "the number of time that you spend total working shouldn't depend on the number of events that you
    # choose to do (and the number of time that you should spend working should also be customizeable)"
    @pytest.mark.parametrize(("pieces", "length"), [(8, 30), (2, 150)])
    def test_a_light_days_time_doesnt_depend_on_how_many_things(self, app: App, pieces: int, length: int) -> None:
        for n in range(pieces):
            task(app, f"reading {n}", length, f"{FRI}T23:00", release=f"{WED}T04:00")
        add_break(app, work_min=120)
        for day in (WED, THU):
            assert 90 <= minutes_on(app, day) <= 120, (pieces, day)  # about two hours, many short things or few long

    def test_the_time_a_light_day_holds_is_yours_to_set(self, app: App) -> None:
        for n in range(6):
            task(app, f"reading {n}", 60, f"{FRI}T23:00", release=f"{WED}T04:00")
        app.do("settings_set", key="breaks", value={"work_min": 60})
        add_break(app)
        assert 0 < minutes_on(app, WED) <= 60
        assert app.do("vacations")["vacations"][0]["work_min"] == 60

    def test_the_day_lists_things_by_name_without_times(self, app: App) -> None:
        essay = task(app, "essay", 60, f"{WED}T23:00", release=f"{WED}T04:00")
        add_break(app)
        replan(app.conn, app.now_utc)
        day = app.do("vacation_day", date=WED)
        assert day["vacation"]["name"] == "Fall break"
        (row,) = day["items"]
        assert row["item_id"] == essay and row["title"] == "essay" and row["ticked"] is False
        assert "start" not in row and "end" not in row
        days = {d["date"]: d for d in app.do("calendar", start=WED, days=1)["days"]}
        assert (days[WED]["vacation"]["things"], days[WED]["vacation"]["ticked"]) == (1, 0)

    def test_a_paused_tag_waits_until_after_the_break(self, app: App) -> None:
        app.do("area_add", name="Work")  # a task's tag, as To-do details names it
        work = task(app, "slides", 120, f"{FRI}T23:00", release=f"{WED}T04:00", area="Work")
        reading = task(app, "reading", 120, f"{FRI}T23:00", release=f"{WED}T04:00")
        add_break(app, pause={"repeating": "all", "tags": ["Work"]})
        assert all(minutes_on(app, d, work) == 0 for d in (WED, THU, FRI))  # only break days were open to it
        assert sum(minutes_on(app, d, reading) for d in (WED, THU, FRI)) == 120  # untagged work goes on

    def test_meals_are_not_planned_on_a_break_unless_you_say(self, app: App) -> None:
        app.do("series_add", title="Lunch", preset="Routine", every="day", release_offset_min=450, due_offset_min=630,
               min_min=15, ideal_min=30, max_min=30)  # fmt: skip
        lunch = event_on(app, "Lunch", WED)
        made = add_break(app)
        assert minutes_on(app, WED, lunch) == 0
        app.do("vacation_edit", id=made["id"], plan_meals=True)
        assert minutes_on(app, WED, lunch) > 0

    def test_a_meal_or_repeat_you_locked_on_a_break_stays_and_is_listed(self, app: App) -> None:
        """24 Dec, the simulated crowd: a dinner locked to a break day was planned nowhere, with no word why. What a
        break leaves out is Friday's to plan; a time you locked is yours ("Locked · won't move"), as other work's is."""
        app.do("series_add", title="Lunch", preset="Routine", every="day", release_offset_min=450, due_offset_min=630,
               min_min=15, ideal_min=30, max_min=30)  # fmt: skip
        groceries_daily(app)
        lunch, groceries = event_on(app, "Lunch", WED), event_on(app, "Groceries", THU)
        made = add_break(app, mode="off")
        app.do("pin", id=lunch, start=f"{WED}T12:30", end=f"{WED}T13:00", kind="locked")
        app.do("pin", id=groceries, start=f"{THU}T15:00", end=f"{THU}T15:45", kind="locked")
        for mode in ("off", "light"):
            app.do("vacation_edit", id=made["id"], mode=mode)
            assert [b["start"][11:16] for b in blocks_on(app, WED, lunch)] == ["12:30"], mode
            assert [b["start"][11:16] for b in blocks_on(app, THU, groceries)] == ["15:00"], mode
            assert "Lunch" in listed_on(app, WED) and "Groceries" in listed_on(app, THU), mode
            assert minutes_on(app, THU, event_on(app, "Lunch", THU)) == 0, "only the one you locked"
        app.do("unpin", id=lunch)
        assert minutes_on(app, WED, lunch) == 0 and "Lunch" not in listed_on(app, WED)

    def test_a_lock_already_over_or_a_time_only_asked_for_doesnt_bring_one_back(self, app: App) -> None:
        app.do("series_add", title="Lunch", preset="Routine", every="day", release_offset_min=450, due_offset_min=630,
               min_min=15, ideal_min=30, max_min=30)  # fmt: skip
        lunch = event_on(app, "Lunch", WED)
        add_break(app)
        app.do("pin", id=lunch, start=f"{WED}T12:30", end=f"{WED}T13:00", kind="preferred")
        assert minutes_on(app, WED, lunch) == 0
        app.do("pin", id=lunch, start="2026-10-19T09:15", end="2026-10-19T09:30", kind="locked")
        app.at("2026-10-19T11:00")
        assert minutes_on(app, WED, lunch) == 0

    def test_repeating_tasks_are_not_planned_on_a_break_unless_you_say(self, app: App) -> None:
        """21 Nov, the user: "on vacation, errands/other repeated tasks should be turned off by default". Before, a
        daily errand was late all through an Off break (asked about in the Inbox) and on every Light day's list."""
        groceries_daily(app)
        made = add_break(app, mode="off")
        replan(app.conn, app.now_utc)
        assert not any("Groceries" in name for name in app.do("status")["late"])
        assert app.do("vacations")["vacations"][0]["plan_repeating"] is False
        app.do("vacation_edit", id=made["id"], mode="light")
        assert "Groceries" not in listed_on(app, WED)
        app.do("vacation_edit", id=made["id"], plan_repeating=True)
        assert "Groceries" in listed_on(app, WED)

    def test_your_default_plans_repeating_tasks_on_every_break(self, app: App) -> None:
        groceries_daily(app)
        app.do("settings_set", key="breaks", value={"plan_repeating": True})
        add_break(app)
        assert "Groceries" in listed_on(app, WED)

    def test_a_repeating_tasks_times_outside_the_break_are_planned_as_usual(self, app: App) -> None:
        groceries_daily(app)
        add_break(app)
        assert minutes_on(app, "2026-10-20", event_on(app, "Groceries", "2026-10-20")) == 45  # Tuesday, before it

    def test_a_break_added_mid_day_lists_no_meal_planned_that_morning(self, app: App) -> None:
        """Found in the demo, 18 Nov: a break added at 4pm listed that day's Breakfast and Lunch, kept as blocks begun
        before now from the plan made before the break."""
        app.do("series_add", title="Lunch", preset="Routine", every="day", release_offset_min=450, due_offset_min=630,
               min_min=15, ideal_min=30, max_min=30)  # fmt: skip
        app.at(f"{WED}T08:00")
        replan(app.conn, app.now_utc)  # Wednesday's lunch planned, before any break
        app.at(f"{WED}T16:00")
        add_break(app)
        replan(app.conn, app.now_utc)
        assert [t["title"] for t in app.do("vacation_day", date=WED)["items"]] == []


class TestTicking:
    def test_ticking_a_small_thing_finishes_it_and_unticking_opens_it_again(self, app: App) -> None:
        rent = task(app, "Pay rent", 15, f"{WED}T23:00", release=f"{WED}T04:00")
        add_break(app)
        app.at(f"{WED}T10:00")
        replan(app.conn, app.now_utc)
        app.do("vacation_tick", date=WED, item_id=rent, ticked=True)
        assert next(i for i in app.table("items") if i["id"] == rent)["status"] == "done"
        row = next(r for r in app.do("vacation_day", date=WED)["items"] if r["item_id"] == rent)
        assert row["ticked"] is True
        app.do("vacation_tick", date=WED, item_id=rent, ticked=False)
        assert next(i for i in app.table("items") if i["id"] == rent)["status"] == "todo"

    def test_ticking_a_bigger_thing_counts_the_days_share_and_keeps_it_open(self, app: App) -> None:
        big = task(app, "DLI reading", 360, f"{FRI}T23:00", release=f"{WED}T04:00")  # three break days of it
        add_break(app)
        app.at(f"{WED}T10:00")
        replan(app.conn, app.now_utc)
        share = minutes_on(app, WED, big)
        assert share > 0
        app.do("vacation_tick", date=WED, item_id=big, ticked=True)
        assert next(i for i in app.table("items") if i["id"] == big)["status"] == "todo"
        assert sum(p["minutes"] for p in app.table("progress") if p["item_id"] == big) == share
        replan(app.conn, app.now_utc)
        row = next(r for r in app.do("vacation_day", date=WED)["items"] if r["item_id"] == big)
        assert row["ticked"] is True
        app.do("vacation_tick", date=WED, item_id=big, ticked=False)
        assert not [p for p in app.table("progress") if p["item_id"] == big]

    def test_ticking_a_later_days_part_first_leaves_todays_open(self, app: App) -> None:
        """23 Dec, the audit: tomorrow's part ticked before today's finished the whole essay, and today's two hours
        left the plan: only the days after the ticked one were looked at."""
        big = task(app, "DLI reading", 360, f"{FRI}T23:00", release=f"{WED}T04:00")  # three break days of it
        add_break(app)
        app.at(f"{WED}T08:00")
        today, last = minutes_on(app, WED, big), minutes_on(app, FRI, big)
        assert today > 0 and last > 0
        # 24 Dec, the user's answer: it said "today's part done" of a later day's: the day is named
        said = app.do("vacation_tick", date=FRI, item_id=big, ticked=True)["message"]
        assert said == "DLI reading: Friday's part done"
        assert next(i for i in app.table("items") if i["id"] == big)["status"] == "todo"
        assert sum(p["minutes"] for p in app.table("progress") if p["item_id"] == big) == last
        assert minutes_on(app, WED, big) > 0

    def test_the_last_part_left_finishes_it_whatever_was_planned_before(self, app: App) -> None:
        """Earlier days that are over hold it open no longer: what's left is all on the ticked day."""
        big = task(app, "DLI reading", 60, f"{FRI}T23:00", release=f"{WED}T04:00")
        add_break(app)
        app.at(f"{WED}T08:00")
        minutes_on(app, WED, big)
        app.at(f"{FRI}T12:00")
        assert minutes_on(app, FRI, big) == 60
        app.do("vacation_tick", date=FRI, item_id=big, ticked=True)
        assert next(i for i in app.table("items") if i["id"] == big)["status"] == "done"

    # 24 Dec, the audit: the part ticked while its timer ran was counted in full and the timer went on, so an hour's
    # work and a tick were three; Start, work and tick is how that list is used.

    def big_on_wednesday(self, app: App) -> tuple[int, int]:
        big = task(app, "DLI reading", 360, f"{FRI}T23:00", release=f"{WED}T04:00")
        add_break(app)
        app.at(f"{WED}T10:00")
        return big, minutes_on(app, WED, big)

    def counted(self, app: App, item: int) -> int:
        return sum(p["minutes"] for p in app.table("progress") if p["item_id"] == item)

    def test_ticking_a_part_being_timed_stops_its_timer_and_counts_the_part_once(self, app: App) -> None:
        big, share = self.big_on_wednesday(app)
        app.do("start", id=big)
        said = app.at(f"{WED}T10:40").do("vacation_tick", date=WED, item_id=big, ticked=True)["message"]
        assert said == "DLI reading: today's part done"
        assert app.table("timer") == [] and self.counted(app, big) == share > 40
        (row,) = [t for t in app.do("vacation_day", date=WED)["items"] if t["item_id"] == big]
        assert (row["ticked"], row["timed_min"]) == (True, 40)
        app.do("vacation_tick", date=WED, item_id=big, ticked=False)
        assert self.counted(app, big) == 40  # unticked: what you timed stays

    def test_ticking_another_days_part_leaves_todays_timer_going(self, app: App) -> None:
        big, _ = self.big_on_wednesday(app)
        friday = minutes_on(app, FRI, big)
        app.do("start", id=big)
        app.at(f"{WED}T10:40").do("vacation_tick", date=FRI, item_id=big, ticked=True)
        assert [t["item_id"] for t in app.table("timer")] == [big] and self.counted(app, big) == friday

    def test_hours_logged_that_day_are_part_of_the_part(self, app: App) -> None:
        big, share = self.big_on_wednesday(app)
        app.at(f"{WED}T11:00").do("log", id=big, start=f"{WED}T10:00", end=f"{WED}T10:45")
        app.do("vacation_tick", date=WED, item_id=big, ticked=True)
        assert self.counted(app, big) == share > 45

    def test_the_only_part_the_plan_holds_yet_doesnt_finish_a_longer_task(self, tmp_path: Path) -> None:
        """24 Dec, the audit: "Big essay done" of a six-hour essay with two hours of it planned: the rest was past the
        plan's two weeks, on a long break."""
        app = new_app(tmp_path, now="2026-11-09T09:00", horizon_days=14)
        app.do("vacation_add", name="Trip", start="2026-11-09", end="2026-11-24", mode="light", work_min=120)
        big = task(app, "Big essay", 360, "2026-11-25T17:00")
        days = [f"2026-11-{n:02d}" for n in range(9, 25) if minutes_on(app, f"2026-11-{n:02d}", big)]
        planned = minutes_on(app, days[0], big)
        assert len(days) == 1 and planned < 360, "the plan holds one part of it"
        said = app.do("vacation_tick", date=days[0], item_id=big, ticked=True)["message"]
        assert said.endswith("part done") and ("today" in said) == (days[0] == "2026-11-09")
        assert next(i for i in app.table("items") if i["id"] == big)["status"] == "todo"
        assert self.counted(app, big) == planned

    def test_the_last_part_after_the_others_were_done_finishes_it(self, app: App) -> None:
        big, share = self.big_on_wednesday(app)
        app.do("log", id=big, start=f"{WED}T04:00", end=f"{WED}T08:00")
        rest = 360 - 240
        assert minutes_on(app, WED, big) + minutes_on(app, THU, big) + minutes_on(app, FRI, big) == rest
        for day in (WED, THU, FRI):
            if minutes_on(app, day, big):
                said = app.do("vacation_tick", date=day, item_id=big, ticked=True)["message"]
        assert said == "DLI reading done"

    def test_ticking_a_day_not_on_a_break_is_refused(self, app: App) -> None:
        rent = task(app, "Pay rent", 15, f"{WED}T23:00")
        add_break(app)
        with pytest.raises(Exception, match="isn't on a break"):
            app.do("vacation_tick", date="2026-10-20", item_id=rent, ticked=True)


class TestInside:
    def test_which_repeats_pause_by_calendar(self) -> None:
        from friday.core.vacations import Pause, pauses

        everything = Pause()
        assert pauses(everything, series_id=4, calendar="Work")
        assert not pauses(everything, series_id=None, calendar="Work")  # a one-off stays
        kept = Pause(repeating="all", calendars=["Family"])
        assert pauses(kept, series_id=4, calendar="Work") and not pauses(kept, series_id=4, calendar="Family")
        only = Pause(repeating="only", calendars=["Work"])
        assert pauses(only, series_id=4, calendar="Work") and not pauses(only, series_id=4, calendar="Gym")
        assert not pauses(only, series_id=4, calendar=None)  # made in Friday: not on a calendar named here
        # 23 Dec, the audit: "Friday" picked in the chooser paused nothing, though the page said it did
        friday = Pause(repeating="only", calendars=["Friday"])
        assert pauses(friday, series_id=4, calendar=None) and not pauses(friday, series_id=4, calendar="Work")
        assert not pauses(friday, series_id=None, calendar=None)
        assert pauses(Pause(repeating="only", series_paused=[9]), series_id=9, calendar="Gym")
        assert not pauses(Pause(series_kept=[4]), series_id=4, calendar="Work")

    def test_a_light_day_is_sized_by_its_time(self) -> None:
        from friday.core.vacations import Vacation, day_cap_hours

        light = Vacation(1, "b", WED, FRI, "light", 150)
        assert day_cap_hours(light, usual=8.0) == 2.5
        assert day_cap_hours(light, usual=1.0) == 1.0  # never more than your own cap
        assert day_cap_hours(Vacation(1, "b", WED, FRI, "off", 150), usual=8.0) == 0.0

    def test_a_default_saved_as_things_a_day_reads_as_time(self) -> None:
        """A Friday Test user kept from before 19 Nov saved "about 4 things a day": read as 4 x 45 min."""
        from friday.core.settings import BreakSettings

        assert BreakSettings.model_validate({"per_day": 4}).work_min == 180
        assert BreakSettings().work_min == 120


class TestLearning:
    """Break days teach Friday nothing (18 Nov: "learning and insights should be paused during the break"): they
    don't count toward your averages, or say how long things take."""

    @pytest.fixture
    def october(self, tmp_path: Path) -> App:
        app = new_app(tmp_path, now="2026-10-01T09:00", horizon_days=3)
        app.do("area_add", name="CS")
        return app

    def finish(self, app: App, title: str, minutes: int, day: int) -> int:
        item = app.do("add", text=f"{title} #CS ~1h")["item"]["id"]
        end_min = 10 * 60 + minutes
        start, end = f"2026-10-{day:02d}T10:00", f"2026-10-{day:02d}T{end_min // 60:02d}:{end_min % 60:02d}"
        app.at(end).do("log", id=item, start=start, end=end)
        app.do("done", id=item)
        return item

    def test_lengths_arent_learned_from_a_break(self, october: App) -> None:
        october.do("vacation_add", name="Fall break", start="2026-10-01", end="2026-10-10")
        for n in range(8):
            self.finish(october, f"problem set {n + 1}", 400, n + 1)
        october.at("2026-10-12T09:00")
        assert october.do("learning")["durations"] is None
        assert october.do("add", text="problem set 9 #CS")["item"]["estimate"]["method"] == "usual"

    def test_insights_leave_break_days_out(self, october: App) -> None:
        october.do("vacation_add", name="Fall break", start="2026-10-01", end="2026-10-03")
        self.finish(october, "problem set 1", 400, 2)
        self.finish(october, "problem set 2", 90, 6)
        october.at("2026-10-12T09:00")
        seen = october.do("insights", weeks=4)
        assert seen["done"] == 1 and seen["hours"] == 1.5
        assert sum(map(sum, seen["heat"])) == 90

    def test_a_new_estimate_isnt_drawn_from_a_break(self, october: App) -> None:
        october.do("vacation_add", name="Fall break", start="2026-10-01", end="2026-10-03")
        for n in (1, 2, 3):  # three alike are enough to estimate from, off a break (`similar`, 400 minutes)
            self.finish(october, f"lab report {n}", 400, n)
        october.at("2026-10-12T09:00")
        estimate = october.do("add", text="lab report 4 #CS")["item"]["estimate"]
        assert estimate is None or estimate.get("method") != "similar"


class TestChoices:
    def test_the_chooser_offers_repeats_with_their_calendar_and_every_tag(self, app: App) -> None:
        weekly(app, "Seminar", "2026-10-19", "mon,wed")
        app.do("add", title="Flight", when="fixed", start=f"{THU}T13:00", end=f"{THU}T16:00")
        app.do("area_add", name="Work")
        found = app.do("break_choices")
        assert [s["title"] for s in found["series"]] == ["Seminar"]  # a one-off isn't a repeat
        assert found["series"][0]["calendar"] == "Friday" and found["series"][0]["every"]
        assert {"name": "Friday", "repeats": 1} in found["calendars"]
        assert "Work" in found["tags"]

    def test_a_repeat_that_ended_isnt_offered(self, app: App) -> None:
        """24 Dec, the audit: a class over for weeks was offered, "until Oct 1", and counted in its calendar."""
        weekly(app, "Seminar", "2026-10-05", "mon,wed")
        series = app.table("series")[0]["id"]
        app.do("series_end", id=series, last="2026-10-21")
        assert [s["title"] for s in app.do("break_choices")["series"]] == ["Seminar"]  # its last times are ahead
        app.at("2026-10-22T09:00")
        found = app.do("break_choices")
        assert found["series"] == [] and found["calendars"] == []


class TestSuggested:
    """Breaks are suggested too (18 Nov: "breaks can both be added and suggested"): from an all-day event that says
    you're away, or from weekdays where your repeating events stop. A decision in the Inbox; yours to take or not."""

    def suggested(self, app: App) -> list[dict]:
        return [d for d in app.do("status")["decisions"] if d["kind"] == "break"]

    def test_an_all_day_vacation_event_is_suggested_and_taken(self, app: App) -> None:
        app.do("add", title="Vacation 🌴", when="fixed", start=f"{WED}T00:00", end="2026-10-24T00:00")
        (one,) = self.suggested(app)
        assert (one["start"], one["end"], one["name"]) == (WED, FRI, "Vacation 🌴") and "Vacation" in one["title"]
        app.do("break_suggestion", key=one["key"], take=True)
        (made,) = app.do("vacations")["vacations"]
        assert (made["start"], made["end"], made["name"]) == (WED, FRI, "Vacation 🌴")
        assert self.suggested(app) == []

    def test_one_declined_isnt_asked_again(self, app: App) -> None:
        app.do("add", title="Out of office", when="fixed", start=f"{THU}T00:00", end="2026-10-23T00:00")
        (one,) = self.suggested(app)
        app.do("break_suggestion", key=one["key"], take=False)
        assert self.suggested(app) == [] and app.do("vacations")["vacations"] == []

    @pytest.mark.parametrize("day", ["2026-10-21", "2026-10-22", "2026-10-23", "2026-10-24"])
    def test_one_declined_stays_declined_once_its_days_begin(self, app: App, day: str) -> None:
        """23 Dec, the audit: "Friday won't ask about it again", and it did each day the dates had begun, as the days
        gone by were cut off what it asked about."""
        app.do("add", title="Out of office", when="fixed", start=f"{WED}T00:00", end="2026-10-25T00:00")
        (one,) = self.suggested(app)
        app.do("break_suggestion", key=one["key"], take=False)
        assert self.suggested(app.at(f"{day}T09:00")) == []

    def test_quiet_days_declined_stay_declined_once_they_begin(self, app: App) -> None:
        app.do("add", title="Lecture", when="fixed", start="2026-10-19T10:00", end="2026-10-19T11:00",
               every="rrule:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR",
               exceptions=[{"date": d, "skip": True} for d in ("2026-10-28", "2026-10-29", "2026-10-30")])  # fmt: skip
        (one,) = self.suggested(app)
        app.do("break_suggestion", key=one["key"], take=False)
        assert self.suggested(app.at("2026-10-28T09:00")) == [] == self.suggested(app.at("2026-10-29T09:00"))

    @pytest.mark.parametrize("day", ["10-26", "10-27", "10-28", "10-29", "10-30"])
    def test_nor_on_a_day_between_your_classes(self, app: App, day: str) -> None:
        """24 Dec, the audit: with classes on Monday, Wednesday and Friday, quiet days declined on Sunday were asked
        about again on Tuesday, as "Wednesday to Friday"."""
        app.do("add", title="Lecture", when="fixed", start="2026-10-19T10:00", end="2026-10-19T11:00",
               every="rrule:FREQ=WEEKLY;BYDAY=MO,WE,FR",
               exceptions=[{"date": f"2026-10-{d}", "skip": True} for d in (26, 28, 30)])  # fmt: skip
        (one,) = self.suggested(app)
        assert (one["start"], one["end"]) == ("2026-10-26", "2026-10-30")
        app.do("break_suggestion", key=one["key"], take=False)
        assert self.suggested(app.at(f"2026-{day}T09:00")) == []

    def test_a_trip_that_ends_with_quiet_days_you_declined_is_asked_about(self, app: App) -> None:
        app.do("add", title="Lecture", when="fixed", start="2026-10-19T10:00", end="2026-10-19T11:00",
               every="rrule:FREQ=WEEKLY;BYDAY=MO,WE,FR",
               exceptions=[{"date": f"2026-10-{d}", "skip": True} for d in (26, 28, 30)])  # fmt: skip
        (one,) = self.suggested(app)
        app.do("break_suggestion", key=one["key"], take=False)
        app.do("add", title="Trip", when="fixed", start="2026-10-29T00:00", end="2026-10-31T00:00")
        assert [(d["name"], d["start"]) for d in self.suggested(app)] == [("Trip", "2026-10-29")]

    def test_more_days_than_you_declined_are_asked_about(self, app: App) -> None:
        app.do("add", title="Out of office", when="fixed", start=f"{WED}T00:00", end=f"{FRI}T00:00")
        (one,) = self.suggested(app)
        app.do("break_suggestion", key=one["key"], take=False)
        app.do("add", title="Out of office", when="fixed", start=f"{FRI}T00:00", end="2026-10-28T00:00")
        (longer,) = self.suggested(app)
        assert (longer["start"], longer["end"]) == (WED, "2026-10-27")

    def test_the_days_a_calendar_names_it_on_are_counted_not_the_events(self, app: App) -> None:
        """23 Dec, the audit: Thanksgiving on two calendars said "on 2 days"."""
        for _ in range(2):
            app.do("add", title="Thanksgiving", when="fixed", start="2026-11-26T00:00", end="2026-11-27T00:00")
        (one,) = self.suggested(app)
        assert "Your calendar says “Thanksgiving”. " in one["detail"]
        app.do("add", title="Thanksgiving", when="fixed", start="2026-11-27T00:00", end="2026-11-29T00:00")
        (three,) = self.suggested(app)
        assert "Your calendar says “Thanksgiving” on 3 days. " in three["detail"]

    def test_a_birthday_isnt_a_break(self, app: App) -> None:
        app.do("add", title="Remy's Birthday", when="fixed", start=f"{WED}T00:00", end=f"{THU}T00:00")
        assert self.suggested(app) == []

    # 19 Nov: breaks often come as many all-day events, one a day; "do the more words but be highly general. breaks do
    # not only apply to schoolchildren but also to working adult".

    def test_back_to_back_all_day_days_are_one_break(self, app: App) -> None:
        from datetime import date, timedelta

        for day in ("2026-10-26", "2026-10-27", "2026-10-28", "2026-10-29", "2026-10-30", "2026-11-02"):  # Mon-Fri, Mon
            nxt = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
            app.do("add", title="Spring Break", when="fixed", start=f"{day}T00:00", end=f"{nxt}T00:00")
        (one,) = self.suggested(app)  # the weekend between doesn't split it
        assert (one["start"], one["end"], one["name"]) == ("2026-10-26", "2026-11-02", "Spring Break")

    def test_a_repeating_all_day_event_is_one_break(self, app: App) -> None:
        app.do("add", title="Winter break", when="fixed", start="2026-10-26T00:00", end="2026-10-27T00:00",
               every="rrule:FREQ=DAILY;COUNT=5")  # fmt: skip
        (one,) = self.suggested(app)
        assert (one["start"], one["end"]) == ("2026-10-26", "2026-10-30")

    def test_days_a_week_apart_are_two_breaks(self, app: App) -> None:
        for day, nxt in (("2026-10-26", "2026-10-27"), ("2026-11-04", "2026-11-05")):
            app.do("add", title="Day off", when="fixed", start=f"{day}T00:00", end=f"{nxt}T00:00")
        assert [(d["start"], d["end"]) for d in self.suggested(app)] == [
            ("2026-10-26", "2026-10-26"), ("2026-11-04", "2026-11-04")]  # fmt: skip

    @pytest.mark.parametrize("title", [
        "No classes", "Classes canceled", "School closed", "Reading days", "Thanksgiving", "Fall Break", "Half term",
        "Annual leave", "Parental leave", "Bank holiday", "Public holiday", "Company holiday", "Office closed",
        "Winter shutdown", "Sabbatical", "Personal day", "Floating holiday", "Comp day", "Staycation", "Honeymoon",
        "OOO - Lisbon", "PTO", "Off work", "Long weekend", "Christmas Eve", "New Year's Day", "Furlough",
    ])  # fmt: skip
    def test_many_ways_of_saying_youre_away_for_students_and_workers(self, app: App, title: str) -> None:
        app.do("add", title=title, when="fixed", start=f"{WED}T00:00", end=f"{THU}T00:00")
        assert [d["name"] for d in self.suggested(app)] == [title]

    @pytest.mark.parametrize("title", ["Remy's Birthday", "Team offsite planning", "Payday", "Leaves raked?",
                                       "Breakfast with Sam", "Office hours", "Closing dinner"])  # fmt: skip
    def test_ordinary_all_day_events_arent_breaks(self, app: App, title: str) -> None:
        app.do("add", title=title, when="fixed", start=f"{WED}T00:00", end=f"{THU}T00:00")
        assert self.suggested(app) == []

    def test_weekdays_where_your_repeats_stop_are_suggested(self, app: App) -> None:
        app.do("add", title="Lecture", when="fixed", start="2026-10-19T10:00", end="2026-10-19T11:00",
               every="rrule:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR",
               exceptions=[{"date": d, "skip": True} for d in ("2026-10-28", "2026-10-29", "2026-10-30")])  # fmt: skip
        (one,) = self.suggested(app)
        assert (one["start"], one["end"]) == ("2026-10-28", "2026-10-30")

    def test_a_usual_week_suggests_nothing(self, app: App) -> None:
        app.do("add", title="Lecture", when="fixed", start="2026-10-19T10:00", end="2026-10-19T11:00",
               every="rrule:FREQ=WEEKLY;BYDAY=MO,WE,FR")  # fmt: skip
        assert self.suggested(app) == []

    def test_days_already_on_a_break_arent_suggested(self, app: App) -> None:
        app.do("add", title="Vacation", when="fixed", start=f"{WED}T00:00", end="2026-10-24T00:00")
        add_break(app)
        assert self.suggested(app) == []


class TestEdges:
    def test_moving_a_break_onto_another_is_refused(self, app: App) -> None:
        add_break(app)
        later = app.do("vacation_add", name="Trip", start="2026-10-26", end="2026-10-28")["vacation"]
        with pytest.raises(Exception, match="Fall break"):
            app.do("vacation_edit", id=later["id"], start=THU)

    def test_a_break_can_follow_your_defaults_again(self, app: App) -> None:
        made = add_break(app, work_min=300, plan_meals=True)
        app.do("vacation_edit", id=made["id"], defaults=["work_min", "plan_meals"])
        (v,) = app.do("vacations")["vacations"]
        assert (v["work_min"], v["plan_meals"], v["own"]) == (120, False, [])

    def test_a_blank_name_is_a_break(self, app: App) -> None:
        made = add_break(app)
        app.do("vacation_edit", id=made["id"], name="   ")
        assert app.do("vacations")["vacations"][0]["name"] == "Break"

    def test_a_light_days_time_is_a_quarter_hour_to_a_day(self, app: App) -> None:
        for bad in (10, 1441):
            with pytest.raises(Exception, match="work_min"):
                app.do("vacation_add", start=WED, end=FRI, work_min=bad)

    def test_an_event_after_midnight_belongs_to_the_break_day_before(self, app: App) -> None:
        """The day starts at 4am: a repeat at 1am Saturday is Friday's, the break's last day."""
        app.do("add", title="Late shift", when="fixed", start="2026-10-17T01:00", end="2026-10-17T03:00", every="sat")
        add_break(app)
        shift = next(
            i["id"] for i in app.table("items") if i["title"] == "Late shift" and i["start_utc"] >= "2026-10-24"
        )
        plan = app.do("plan", start=f"{FRI}T04:00", end="2026-10-24T04:00")
        assert shift in plan["paused"]

    def test_a_long_break_plans_and_stops_at_its_end(self, app: App) -> None:
        """A summer-long break: its days reach past the planner's, and work after it is planned as usual."""
        app.do("vacation_add", name="Summer", start=WED, end="2027-01-31", mode="off")
        essay = task(app, "essay", 120, "2027-02-05T17:00")
        assert app.do("calendar", start="2027-01-31", days=2)["days"][1]["vacation"] is None
        replan(app.conn, app.now_utc)
        assert (
            minutes_on(app, WED, essay) == 0 and app.do("vacation_day", date="2026-12-01")["vacation"]["mode"] == "off"
        )

    def test_ticks_on_a_deleted_break_leave_its_day_without_a_list(self, app: App) -> None:
        rent = task(app, "Pay rent", 15, f"{WED}T23:00", release=f"{WED}T04:00")
        made = add_break(app)
        app.at(f"{WED}T10:00")
        replan(app.conn, app.now_utc)
        app.do("vacation_tick", date=WED, item_id=rent, ticked=True)
        app.do("vacation_delete", id=made["id"])
        assert app.do("vacation_day", date=WED) == {"date": WED, "vacation": None, "items": []}
        assert next(i for i in app.table("items") if i["id"] == rent)["status"] == "done"  # what you did stays done

    def test_nothing_is_suggested_before_friday_knows_your_timezone(self, tmp_path: Path) -> None:
        from friday.core.db import connect
        from friday.core.vacations import suggest
        from friday.planner.store import load_settings

        conn = connect(tmp_path / "bare.db")
        assert suggest(conn, 1, load_settings(conn, 1), __import__("datetime").date(2026, 10, 19)) == []


class TestExports:
    def test_the_plan_on_your_phone_has_no_times_on_a_break(self, app: App) -> None:
        """Found in the review, 18 Nov: the "Friday" calendar on the iPhone (and Google's) is the plan's blocks, so a
        break day's list went back onto the phone as times."""
        essay = task(app, "essay", 60, f"{WED}T23:00", release=f"{WED}T04:00")
        reading = task(app, "reading", 60, "2026-10-20T23:00")
        app.do("settings_set", key="mac_plan", value=True)
        add_break(app)
        replan(app.conn, app.now_utc)
        timed = [b for b in app.do("mac_plan")["blocks"] if not b["all_day"]]  # the break's own event aside
        exported = {int(b["key"].split("@")[0].removeprefix("T")) for b in timed}
        assert reading in exported and essay not in exported

    def test_whats_on_now_names_no_planned_time_on_a_break(self, app: App) -> None:
        """Found in the review, 18 Nov: Siri's "what's on now" (and the Now bar) read the plan's blocks, so a break
        day was said in times ("essay until 11"). What you time, and events, still are."""
        essay = task(app, "essay", 120, f"{WED}T23:00", release=f"{WED}T04:00")
        add_break(app)
        app.at(f"{WED}T07:00")
        replan(app.conn, app.now_utc)
        for hour in range(8, 22):
            now = app.at(f"{WED}T{hour:02d}:00").do("now")
            for said in (now["current"], now["next"]):
                assert not said or said["item_id"] != essay or said["start"][:10] != WED, (hour, said)
        app.at(f"{WED}T10:00").do("start", id=essay)
        assert app.do("now")["current"]["item_id"] == essay  # what you time is on

    # 19 Nov, your choice "One event on Friday's calendar": a break is a single all-day event spanning it on Friday's
    # own exported calendar (Google's "Friday", the Mac's), never on yours.

    def test_a_break_is_one_all_day_event_on_the_macs_friday_calendar(self, app: App) -> None:
        app.do("settings_set", key="mac_plan", value=True)
        made = add_break(app)
        replan(app.conn, app.now_utc)
        (one,) = [b for b in app.do("mac_plan")["blocks"] if b["key"].startswith("break:")]
        assert one["key"] == f"break:{made['id']}" and one["title"] == "Fall break" and one["all_day"] is True
        assert (one["start"], one["end"]) == (f"{WED}T00:00:00-04:00", "2026-10-24T00:00:00-04:00")  # through Friday
        assert all(b["all_day"] is False for b in app.do("mac_plan")["blocks"] if b is not one and b != one)

    def test_on_google_the_break_is_one_all_day_event_that_follows_it(self, app: App) -> None:
        from friday.commands.google import publish_plan
        from friday.sim.fakes import FakeGoogle

        app.do("settings_set", key="gcal", value={"publish": True, "publish_debounce_s": 0})
        google = FakeGoogle()
        made = add_break(app)
        replan(app.conn, app.now_utc)
        assert publish_plan(app.conn, app.now_utc, google=google)

        def all_day() -> list[dict]:
            own = next(c for c, name in google.names.items() if name == "Friday")
            return [e for e in google.calendars_by_id[own] if "date" in e["start"]]

        (event,) = all_day()
        assert event["summary"] == "Fall break"
        assert (event["start"], event["end"]) == ({"date": WED}, {"date": "2026-10-24"})  # Google's end: the day after
        app.do("vacation_edit", id=made["id"], end=THU, mode="off")
        replan(app.conn, app.now_utc + 1)
        assert publish_plan(app.conn, app.now_utc + 1, google=google)
        (moved,) = all_day()
        assert moved["end"] == {"date": FRI} and "Off" in moved["description"]
        app.do("vacation_delete", id=made["id"])
        replan(app.conn, app.now_utc + 2)
        assert publish_plan(app.conn, app.now_utc + 2, google=google)
        assert all_day() == []

    def test_a_break_already_under_way_starts_on_the_calendar_today(self, app: App) -> None:
        app.do("settings_set", key="mac_plan", value=True)
        add_break(app, start="2026-10-17", end=WED)  # began Saturday
        replan(app.conn, app.now_utc)
        (one,) = [b for b in app.do("mac_plan")["blocks"] if b["key"].startswith("break:")]
        assert one["start"] == "2026-10-19T00:00:00-04:00"


class TestPassedBlocks:
    """Found in the review, 18 Nov: by default a planned block that passes untimed counts as done (`assume_unreviewed`),
    and the Inbox's review asks about it. A break day's blocks aren't times you were given: a thing on its list is done
    when you tick it or time it, never because a block passed; the review doesn't ask about them."""

    def test_a_break_days_work_isnt_counted_done_because_its_time_passed(self, app: App) -> None:
        essay = task(app, "essay", 120, f"{WED}T23:00", release=f"{WED}T04:00")  # Wednesday's, all of it
        add_break(app)
        app.at(f"{WED}T07:00")
        replan(app.conn, app.now_utc)
        assert minutes_on(app, WED, essay) > 0
        app.at(f"{THU}T21:00")
        replan(app.conn, app.now_utc)
        app.do("close_day", date=WED)
        assert not [p for p in app.table("progress") if p["item_id"] == essay]
        assert app.do("review", date=WED)["blocks"] == []
        assert app.do("item", id=essay)["item"]["remaining_min"] == 120


class TestWithOtherSettings:
    """A break holds whatever else is set (18 Nov: "test on various settings")."""

    def work(self, app: App) -> None:
        for n in range(6):
            task(app, f"reading {n}", 60, f"{FRI}T23:00", release=f"{WED}T04:00")

    @pytest.mark.parametrize("pace", ["Push", "Easy"])
    def test_a_pace_doesnt_stretch_a_light_day(self, app: App, pace: str) -> None:
        self.work(app)
        app.do("pace", name=pace, for_days=14)
        add_break(app, work_min=90)
        for day in (WED, THU, FRI):
            assert minutes_on(app, day) <= 90, (pace, day)

    def test_tracked_meals_and_sleep_dont_bring_meals_back(self, app: App) -> None:
        app.do("settings_set", key="meal_tracking", value={"on": True})
        app.do("settings_set", key="sleep_tracking", value={"on": True})
        app.do("series_add", title="Dinner", preset="Routine", every="day", release_offset_min=13 * 60,
               due_offset_min=16 * 60, min_min=20, ideal_min=40, max_min=60)  # fmt: skip
        dinner = event_on(app, "Dinner", WED)
        self.work(app)
        add_break(app)
        assert minutes_on(app, WED, dinner) == 0
        assert all(t["title"] != "Dinner" for t in app.do("vacation_day", date=WED)["items"])

    def test_a_daily_limit_lower_than_light_wins(self, app: App) -> None:
        self.work(app)
        app.do(
            "settings_set", key="daily_cap", value=dict.fromkeys(("mon", "tue", "wed", "thu", "fri", "sat", "sun"), 1.0)
        )
        add_break(app, work_min=360)
        assert all(minutes_on(app, day) <= 60 for day in (WED, THU, FRI))


def test_a_new_friday_answers_its_status_before_setup(tmp_path: Path) -> None:
    """Found in Friday Test, 18 Nov ("it said that its server isn't running"): before Setup there's no timezone, and the
    suggested breaks asked for today, so `status` answered 422 and the Mac app took the server for down."""
    from friday.commands.registry import run
    from friday.core.db import connect

    conn = connect(tmp_path / "new.db")
    out = run(conn, "status", {}, now_utc=29_870_000, actor="you", provisional=False).result
    assert out["decisions"] == []


class TestDaysThatMakeNoSense:
    """23 Dec, the audit: typing a year into a saved break saved each half of it, so a break could run from the year 2
    to this week and take every day out of the plan."""

    @pytest.mark.parametrize("days", [{"start": "0002-12-31"}, {"end": "2226-10-23"}, {"end": "2028-10-23"}])
    def test_changing_a_break_to_them_is_refused_and_changes_nothing(self, app: App, days: dict[str, str]) -> None:
        made = add_break(app)
        with pytest.raises(Exception, match="a year at most|within five years"):
            app.do("vacation_edit", id=made["id"], **days)
        (kept,) = app.do("vacations")["vacations"]
        assert (kept["start"], kept["end"]) == (WED, FRI)

    @pytest.mark.parametrize(
        ("start", "end"), [("0202-01-01", "0202-01-07"), (WED, "2028-01-01"), ("9999-12-30", "9999-12-31")]
    )
    def test_so_is_adding_one(self, app: App, start: str, end: str) -> None:
        with pytest.raises(Exception, match="a year at most|within five years"):
            app.do("vacation_add", name="Typed", start=start, end=end)
        assert app.do("vacations")["vacations"] == []

    def test_a_long_break_and_one_planned_years_ahead_are_still_yours_to_take(self, app: App) -> None:
        app.do("vacation_add", name="Gap year", start=WED, end="2027-10-20")
        app.do("vacation_add", name="Olympics", start="2028-07-14", end="2028-07-30")
        assert [v["name"] for v in app.do("vacations")["vacations"]] == ["Gap year", "Olympics"]
