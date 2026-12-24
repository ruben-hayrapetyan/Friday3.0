"""Terminal output for answers a short scenario rarely gives (cli/render.py): a free gap and what fits it, a block
that can't move, moved and removed blocks, a repeated command, a server not set up, and an answer with no renderer
of its own."""

import json
from datetime import datetime

import pytest

from friday.cli import render


def test_a_free_gap_says_how_long_what_fits_and_what_must_start_soon() -> None:
    answer = {
        "current": None,
        "gap_minutes": 45,
        "next": None,
        "swaps": [],
        "alerts": [{"latest_start": "2026-10-19T15:30", "title": "essay", "kind": "deadline"}],
        "fits": [{"title": "reading", "minutes": 30}, {"title": "email", "minutes": 15}],
    }
    assert render.now(answer) == [
        "Now  free  45 min",
        "! Start by Mon 3:30pm:  essay (deadline)",
        "Fits this gap:  reading (30 min) · email (15 min)",
    ]
    nothing = {"current": None, "gap_minutes": 0, "next": None, "swaps": [], "alerts": [], "fits": []}
    assert render.now(nothing) == ["Nothing planned."]


def test_work_that_doesnt_fit_before_its_due_isnt_told_to_start_by_a_time_gone_by() -> None:
    # 23 Dec, the audit: "Start by 1:59pm" was said of work that can't be finished in time whenever you start.
    alert = {"latest_start": "2026-10-19T13:59", "title": "essay", "kind": "triage"}
    answer = {"current": None, "gap_minutes": 0, "next": None, "swaps": [], "alerts": [alert], "fits": []}
    assert render.now(answer) == ["Nothing planned.", "! Doesn't fit before its due:  essay"]


def test_a_repeat_added_is_said_by_its_name_and_how_it_goes() -> None:
    # 24 Dec, the audit: "Repeats as S7: 120 occurrences so far", how many times it had been laid out ahead.
    answer = {"item": None, "series_id": 7, "title": "Lab report", "repeats": "Every Fri", "occurrences": 120}
    assert render.added(answer | {"warnings": ["No room this week"]}) == [
        "Added S7  Lab report   Every Fri",
        "! No room this week",
    ]


def test_a_block_that_cant_move_says_why() -> None:
    answer = {"key": "T4@2026-10-20T14:00", "to_start": "2026-10-21T09:00", "wall": "it's locked there"}
    assert render.why_not(answer) == ["Can't move T4@Tue14:00 to Wed, Oct 21, 9am: it's locked there"]


def test_moved_and_removed_blocks_and_the_plans_notices() -> None:
    answer = {
        "added": [],
        "moved": [{"title": "essay", "before": [["2026-10-19T09:00", "2026-10-19T11:00"]],
                   "after": [["2026-10-20T14:00", "2026-10-20T16:00"]]}],
        "removed": [{"title": "laundry", "start": "2026-10-19T20:00", "end": "2026-10-19T21:00"}],
        "inputs": [{"command_id": 9, "actor": "you", "command": "pin"}, {"kind": "clock"}],
        "notices": ["Rule mine is off"],
    }  # fmt: skip
    assert render.changes(answer) == [
        "Moved    essay  Mon 9am-11am -> Tue 2pm-4pm",
        "Removed  laundry  Mon 8pm-9pm",
        "  because C9 you pin",
        "! Rule mine is off",
    ]
    assert render.changes({"added": [], "moved": [], "removed": [], "inputs": [], "notices": []}) == ["No changes."]


def test_a_repeated_command_and_a_preview_say_so() -> None:
    repeated = {"command_id": 7, "result": {"message": "Saved"}, "repeated": True}
    assert render.command_lines("settings_set", repeated) == [
        "Saved   (C7, undo: friday undo C7)",
        "(already done earlier with this idempotency key)",
    ]
    preview = {"command_id": None, "preview": True, "result": {"message": "Would save"}}
    assert render.command_lines("settings_set", preview) == ["Preview; nothing changed.", "Would save"]


def test_a_server_not_set_up_and_its_problems_are_warnings() -> None:
    answer = {"plan_id": None, "plan_generation": None, "generation": 1, "timer": None, "ready": False,
              "problems": ["Google isn't connected"], "notices": ["Rule mine is off"]}  # fmt: skip
    assert render.status(answer) == [
        "No plan yet",
        "! Not set up yet: run `fridayd init`",
        "! Google isn't connected",
        "! Rule mine is off",
    ]


def test_an_answer_without_a_renderer_prints_its_message_or_its_json() -> None:
    assert render.fallback({}) == ["Done"]
    assert render.fallback({"message": "Saved", "id": 3}) == ["Saved"]
    assert render.fallback({"id": 3}) == ["{", '  "id": 3', "}"]
    assert render.fallback([1]) == ["[", "  1", "]"]


def test_pinned_and_tentative_blocks_are_marked_and_finished_looking_work_asked_about() -> None:
    assert render.block_title({"title": "essay", "pinned": "locked", "tentative": True}) == "essay  [locked, tentative]"
    item = {
        "id": 3,
        "title": "essay",
        "area": "CS",
        "when": "window",
        "remaining_min": 0,
        "status": "todo",
        "due": None,
    }
    assert render.item_row(item) == ["T3", "essay · CS", "0 min", "", "finished?"]


def test_a_paces_period_end_and_a_load_week_that_is_planned() -> None:
    answer = {"default": "Normal", "now_label": "Push", "period_end": "2026-10-23",
              "paces": {"Normal": {"capacity": 1}, "Push": {"capacity": 1.2, "rest": 0.5}}}  # fmt: skip
    assert render.paces(answer)[-1] == "Now: Push through 2026-10-23"
    week = {"start": "2026-10-19", "hours": 12.5, "capacity": 40, "forecast": False, "due": [{"title": "essay"}]}
    assert render.load([week]) == ["2026-10-19  12.5 / 40 h  planned  essay"]


def test_on_the_24_hour_clock_times_have_their_leading_zero_and_midnight_is_00_00() -> None:
    render.use_clock(lambda: "24h")
    assert render.span("2026-10-19T09:05", "2026-10-19T14:30") == "Mon 09:05-14:30"
    assert render.when("2026-10-20T00:00") == "Tue, Oct 20, 00:00"
    assert render.span("2026-10-19T23:00", "2026-10-20T01:00") == "Mon 23:00-Tue 01:00"


def test_on_the_12_hour_clock_a_span_across_midnight_names_both_days() -> None:
    assert render.span("2026-10-19T23:00", "2026-10-20T01:00") == "Mon 11pm-Tue 1am"
    assert render.when("2026-10-20T00:00") == "Tue, Oct 20, 12am"
    assert render.when(None) == ""


def test_the_clock_is_asked_once_and_only_when_a_time_is_printed() -> None:
    asked: list[str] = []

    def ask() -> render.Clock:
        asked.append("settings")
        return "24h"

    render.use_clock(ask)
    assert render.fallback({"message": "Saved"}) == ["Saved"] and asked == []  # no time printed, nothing asked
    assert render.clock("2026-10-19T09:00", "2026-10-19T10:00") == "09:00-10:00"
    assert render.clock("2026-10-19T13:00", "2026-10-19T14:00") == "13:00-14:00"
    assert asked == ["settings"]


def test_times_down_a_column_are_padded_so_the_titles_line_up() -> None:
    blocks = [
        {"start": "2026-10-19T09:00", "end": "2026-10-19T10:00", "title": "reading", "key": "T1@2026-10-19T09:00"},
        {"start": "2026-10-19T12:30", "end": "2026-10-19T13:45", "title": "essay", "key": "T2@2026-10-19T12:30"},
    ]
    plan = {"plan_id": 3, "provisional": False, "day_hours": {"2026-10-19": 2.5}, "blocks": blocks, "fixed": []}
    assert render.plan(plan) == [
        "Plan P3",
        "Mon, Oct 19   2.5 h",
        "  9am-10am        reading   T1@Mon09:00",
        "  12:30pm-1:45pm  essay   T2@Mon12:30",
    ]


# 23 Dec, the audit: what the command line said wasn't what Friday has


def test_words_between_colons_stay_as_you_typed_them(capsys: pytest.CaptureFixture[str]) -> None:
    """ ":key:" was printed as an emoji, in --json too, so a script read a title you never wrote."""
    title = "Return the :key: to :star: Sam"
    render.show("items", [{"title": title}], as_json=True)
    assert json.loads(capsys.readouterr().out) == [{"title": title}]
    render.show("fits", [{"item_id": 3, "title": title, "minutes": 30}], as_json=False)
    render.error(f"nothing called {title}")
    said = capsys.readouterr()
    assert title in said.out and title in said.err


def event(start: str, end: str) -> dict[str, object]:
    return {"id": 2, "when": "fixed", "start": start, "end": end, "title": "Dentist", "status": "todo", "area": None,
            "of": None, "remaining_min": None}  # fmt: skip


def test_an_event_past_the_coming_week_is_said_with_its_date() -> None:
    """March 9 was "Tue 3pm-4pm", as this coming Tuesday is, so a date Friday read wrong couldn't be noticed."""
    said = lambda *times: render.item_row(event(*times))[2]  # noqa: E731
    assert said("2027-03-09T15:00", "2027-03-09T16:00") == "Tue, Mar 9, 3pm-4pm"
    assert said("2026-10-19T15:00", "2026-10-19T16:00") == "Mon 3pm-4pm"  # today
    assert said("2026-10-25T15:00", "2026-10-25T16:00") == "Sun 3pm-4pm"
    assert said("2026-10-26T15:00", "2026-10-26T16:00") == "Mon, Oct 26, 3pm-4pm"  # not today's Monday
    assert said("2026-10-16T15:00", "2026-10-16T16:00") == "Fri, Oct 16, 3pm-4pm"  # last Friday, not the next
    assert said("2027-03-09T22:00", "2027-03-10T01:00") == "Tue, Mar 9, 10pm-Wed, Mar 10, 1am"
    added = render.added({"item": event("2027-03-09T15:00", "2027-03-09T16:00")})
    assert added == ["Added T2  Dentist   Tue, Mar 9, 3pm-4pm"]


def test_a_day_with_no_time_known_isnt_given_one() -> None:
    """A project that finishes past the days planned in detail has only a day: it "finished at 12am"."""

    def finishes(at: str) -> str:
        item = {"id": 3, "title": "Thesis", "area": None, "of": None, "due": "2026-11-20T17:00"}
        project = {"item": item, "planned_finish": at, "done_min": 0, "remaining_min": 600, "status": "on_track",
                   "children": []}  # fmt: skip
        return render.projects([project])[0]

    assert finishes("2026-11-19").endswith("on track, finishes Thu, Nov 19")
    assert finishes("2026-11-19T00:00").endswith("finishes Thu, Nov 19, 12am")  # midnight, when it's known to be
    assert finishes("2026-11-19T14:30").endswith("finishes Thu, Nov 19, 2:30pm")


# 24 Dec, the second audit


def now_until(monkeypatch: pytest.MonkeyPatch, clock: str, end: str) -> str:
    class Clock(datetime):
        @classmethod
        def now(cls, tz: object = None) -> datetime:
            return datetime.fromisoformat(clock)

    monkeypatch.setattr(render, "datetime", Clock)
    current = {"title": "Essay", "start": "2026-10-19T09:00", "end": end}
    return render.now({"current": current, "gap_minutes": 0, "next": None, "swaps": [], "alerts": [], "fits": []})[0]


def test_time_left_is_never_below_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """It said "-1:59 left" of work timed past its length."""
    assert now_until(monkeypatch, "2026-10-19T10:30:20", "2026-10-19T10:30").endswith("9am-10:30am  past its time")
    assert now_until(monkeypatch, "2026-10-19T10:29:30", "2026-10-19T10:30").endswith("0:00 left")
    assert now_until(monkeypatch, "2026-10-19T09:15", "2026-10-19T10:30").endswith("1:15 left")


def test_what_is_next_on_another_day_says_which() -> None:
    """Tomorrow's first block read as this morning's."""
    answer = {"current": None, "gap_minutes": 0, "swaps": [], "alerts": [], "fits": []}

    def next_at(day: str) -> str:
        block = {"title": "Reading", "start": f"{day}T09:00", "end": f"{day}T10:00"}
        return render.now(answer | {"next": block})[0]

    assert next_at("2026-10-19") == "Next  Reading  9am-10am"  # today
    assert next_at("2026-10-20") == "Next  Reading  Tue 9am-10am"
    assert next_at("2026-11-02") == "Next  Reading  Mon, Nov 2, 9am-10am"


def test_a_block_weeks_away_says_its_date_wherever_its_named() -> None:
    far, moved = ("2026-11-09T19:00", "2026-11-09T20:00"), ("2026-11-10T19:00", "2026-11-10T20:00")
    block = {"title": "essay", "start": far[0], "end": far[1], "key": "T4@2026-11-09T19:00", "item_id": 4}
    none = {"moved": [], "added": [], "removed": [], "inputs": [], "notices": []}
    assert render.changes(none | {"added": [block]}) == ["Added    essay  Mon, Nov 9, 7pm-8pm"]
    assert render.changes(none | {"removed": [block]}) == ["Removed  essay  Mon, Nov 9, 7pm-8pm"]
    both = {"title": "essay", "before": [far], "after": [moved]}
    assert render.changes(none | {"moved": [both]}) == ["Moved    essay  Mon, Nov 9, 7pm-8pm -> Tue, Nov 10, 7pm-8pm"]
    item = {"id": 4, "title": "essay", "when": "window", "remaining_min": 60, "status": "todo"}
    said = render.item_detail({"item": item, "blocks": [block], "progress": [], "depends_on": []})
    assert "  planned  Mon, Nov 9, 7pm-8pm" in said[1]
    assert render.ghost_line("add", {"result": {"item": item}, "provisional": [block]}) == [
        "Probably Mon, Nov 9, 7pm-8pm (planning…)"
    ]


def test_triage_names_what_doesnt_fit_though_nothing_is_late() -> None:
    """`friday now` said "Doesn't fit before its due: Bio reading" and `friday triage` "Nothing is late."."""
    after = {"item_id": 4, "title": "Bio reading", "due": "2026-10-19T13:00", "hours": 20.5, "waits_for": None}
    unplanned = after | {"title": "Essay", "hours": 0, "planned": False, "waits_for": "Outline"}
    option = {"action": "Skip Poker night", "late_hours_saved": 2, "side_effects": []}
    assert render.triage({"late": {}, "slipping": [after, unplanned], "options": [option]}) == [
        "! Bio reading: planned 20.5 h after its due",
        "! Essay: doesn't fit before its due (waits for Outline)",
        "Skip Poker night  saves 2 h",
    ]
    assert render.triage({"late": {"Lab": 3}, "slipping": [], "options": []}) == ["! Lab: 3 h late"]
    assert render.triage({"late": {}, "slipping": [], "options": []}) == ["Nothing is late."]
