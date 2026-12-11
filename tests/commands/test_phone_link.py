"""Friday on your iPhone, the Mac's side (C94, C143–C145, 9 Dec): what the phone shows is `phone_snapshot`, the Mac's
own answers put together, so it can't say anything the Mac's pages don't; what it changes comes back as Friday's own
commands from actor `phone`, only those registry.PHONE_COMMANDS lists, each once however often it's sent.

Glass box: the snapshot's parts against the queries they come from, the allowlist against the registry. Black box: a
scratch Friday driven as the phone would drive it."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from friday.commands.phone_link import VERSION, WEEK_DAYS
from friday.commands.registry import PHONE, PHONE_COMMANDS, REGISTRY, run
from friday.core.items import FieldError
from friday.planner.service import replan
from tests.commands.helpers import App, new_app
from tests.commands.test_hidden_calendars import CALENDARS, EVENTS, FRIENDS, INVITES, hide, post


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path)  # Mon 19 Oct, 9am, a week's plan
    app.do("add", title="Essay", duration_min=120, due="2026-10-21T23:00")
    app.do("add", title="Lab", start="2026-10-19T13:00", end="2026-10-19T15:00")
    replan(app.conn, app.now_utc)
    return app


def as_phone(app: App) -> App:
    app.actor = PHONE
    return app


def week_of(app: App) -> dict:
    """The Plan page's week as its calendar reads it: with hidden calendars' events, marked, for Show."""
    return app.do("plan", start="2026-10-19T04:00", end="2026-10-26T04:00", with_hidden=True)


# glass box: the snapshot is the Mac's own answers


def test_the_snapshot_is_the_macs_own_answers(app: App) -> None:
    said = app.do("phone_snapshot")
    status = app.do("status")
    assert said["now"] == app.do("now")
    assert said["plan"] == week_of(app)  # the Plan page's week, from today's start
    assert said["todos"] == app.do("items")
    assert said["decisions"] == status["decisions"]
    assert (said["suggestions"], said["timer"]) == (status["suggestions"], status["timer"])
    assert (said["generation"], said["plan_id"]) == (status["generation"], status["plan_id"])


def test_its_shape_and_your_settings(app: App) -> None:
    said = app.do("phone_snapshot")
    assert said["version"] == VERSION == 1
    assert (said["timezone"], said["day_start"], said["clock"]) == ("America/New_York", "04:00", "12h")
    assert (said["today"], said["made"]) == ("2026-10-19", "2026-10-19T09:00")
    app.do("settings_set", key="clock", value="24h")
    assert app.do("phone_snapshot")["clock"] == "24h"


def test_the_badge_is_the_docks_count(app: App) -> None:
    """The Mac's Dock shows the Inbox's decisions, counted (Mac/Sources/DecisionsBadge.swift); the phone's badge is
    the same number. A late essay asks a question in the Inbox."""
    app.do("add", title="Huge report", duration_min=60 * 60, due="2026-10-20T09:00", firmness="hard")
    replan(app.conn, app.now_utc)
    said = app.do("phone_snapshot")
    assert said["badge"] == len(said["decisions"]) == len(app.do("status")["decisions"]) > 0


def test_the_week_runs_from_todays_start_for_seven_days(app: App) -> None:
    assert WEEK_DAYS == 7
    app.do("add", title="Six days on", start="2026-10-25T10:00", end="2026-10-25T11:00")
    app.do("add", title="Eight days on", start="2026-10-27T10:00", end="2026-10-27T11:00")
    app.do("add", title="Just before the week ends", start="2026-10-26T03:00", end="2026-10-26T03:30")
    titles = {f["title"] for f in app.do("phone_snapshot")["plan"]["fixed"]}
    assert {"Lab", "Six days on", "Just before the week ends"} <= titles and "Eight days on" not in titles


def test_the_week_ends_at_its_seventh_days_end_however_far_the_plan_goes(tmp_path: Path) -> None:
    """With two weeks planned, the phone's week still ends as the seventh day ends (Monday 4am, a week on): an event
    that Monday at 10am is the next week's (mutation run, 9 Dec: with the plan's horizon a week, nothing noticed the
    week's end left out)."""
    app = new_app(tmp_path, horizon_days=14)
    app.do("add", title="A week and six hours on", start="2026-10-26T10:00", end="2026-10-26T11:00")
    app.do("add", title="The week's last evening", start="2026-10-25T20:00", end="2026-10-25T21:00")
    titles = {f["title"] for f in app.do("phone_snapshot")["plan"]["fixed"]}
    assert "The week's last evening" in titles and "A week and six hours on" not in titles


def test_before_your_day_turns_today_is_still_yesterday(app: App) -> None:
    app.at("2026-10-20T02:30")  # Tuesday 2:30am: still Monday's day, which turns at 4am
    said = app.do("phone_snapshot")
    assert said["today"] == "2026-10-19"
    assert said["plan"] == week_of(app)


def test_what_youre_timing_shows(app: App) -> None:
    essay = app.do("items")[0]["id"]
    app.do("start", id=essay)
    timer = app.do("phone_snapshot")["timer"]
    assert timer["item_id"] == essay and timer["started"] == "2026-10-19T09:00"


# what the calendar draws: the Plan page's Show, its calendars and switches


@pytest.fixture
def calendars(tmp_path: Path) -> App:
    """The hidden-calendar tests' Mac calendars (Home, Clubs, Friends, Invites), Clubs and Invites hidden in Setup's
    walk (tests/commands/test_hidden_calendars.py)."""
    app = new_app(tmp_path)
    post(app, CALENDARS, [])
    for c in (FRIENDS, INVITES):
        app.do("calendar_set", id=c["id"], mac=True, trusted=False)
    post(app, CALENDARS, EVENTS, minutes_later=1)
    hide(app)
    return app


def test_hidden_calendars_events_come_marked_as_the_calendar_reads_them(calendars: App) -> None:
    said = calendars.do("phone_snapshot")
    fixed = {f["title"]: f for f in said["plan"]["fixed"]}
    assert fixed["Rocketry meeting"]["hidden_calendar"] == "Clubs" and fixed["Dentist"]["hidden_calendar"] is None
    assert said["plan"] == week_of(calendars)  # what the Plan page's calendar asks for, Show switched off or on


def test_each_calendar_with_its_paint_and_whether_you_hid_it_on_the_mac(calendars: App) -> None:
    look = calendars.do("settings")["calendar_look"]
    colors = look["colors"] | {"Home": "blue", "aj452@cornell.edu": "pink"}  # a calendar known by its paint alone
    hidden = [*look["toolbar"], "Gone"]  # one known only as hidden on the Mac (its calendar since disconnected)
    calendars.do("settings_set", key="calendar_look", value=look | {"colors": colors, "toolbar": hidden})
    found = {c["name"]: c for c in calendars.do("phone_snapshot")["calendars"]}
    assert {"Home", "Clubs", "Friends", "Invites", "aj452@cornell.edu", "Gone"} <= set(found)  # Friends: a source
    assert found["Clubs"]["hidden"] and found["Gone"]["hidden"] and not found["Home"]["hidden"]
    assert found["Home"]["color"] == "blue" and found["aj452@cornell.edu"] == {
        "name": "aj452@cornell.edu",
        "color": "pink",
        "hidden": False,
    }
    names = [c["name"] for c in calendars.do("phone_snapshot")["calendars"]]
    assert names[0] == "aj452@cornell.edu" and names == sorted(names, key=str.casefold)  # case aside, as you'd read


def test_friday_s_past_plan_and_the_filter_as_the_mac_shows_them(app: App) -> None:
    said = app.do("phone_snapshot")
    assert said["show_past_plan"] is True and said["filter"] is None and said["calendars"] == []
    look = app.do("settings")["calendar_look"]
    app.do("settings_set", key="calendar_look", value=look | {"show_past_plan": False})
    cats = app.do("settings")["categories"]
    app.do(
        "settings_set",
        key="categories",
        value=cats | {"filter": {"label": "TA & Advising Hours", "pattern": "office hours"}},
    )
    said = app.do("phone_snapshot")
    assert said["show_past_plan"] is False and said["filter"] == "TA & Advising Hours"


# glass box: what the phone may change


def test_every_command_the_phone_may_send_is_a_change_friday_has() -> None:
    assert set(REGISTRY) >= PHONE_COMMANDS
    assert all(REGISTRY[name].mutates for name in PHONE_COMMANDS)


def test_the_phone_may_send_what_c94_lists_and_no_more() -> None:
    """Quick add, the timer, done, moving or skipping a block and the Inbox's answers; nothing that's the Mac's."""
    assert {
        "add", "start", "stop", "started_at", "done", "reopen", "pin", "unpin", "skip",
        "late_accept", "lock_keep", "resolve", "suggestion_accept", "suggestion_reject", "undo",
    } == PHONE_COMMANDS  # fmt: skip


# black box: driven as the phone drives it


def test_what_the_phone_sends_is_done_and_kept_as_the_phones(app: App) -> None:
    added = as_phone(app).do("add", text="Call Sam ~15m")  # quick add: typed words, read as the add box reads them
    assert added["item"]["title"] == "Call Sam"
    [logged] = [r for r in app.table("command_log") if r["command"] == "add" and r["actor"] == PHONE]
    assert '"Call Sam ~15m"' in logged["input"]


@pytest.mark.parametrize(
    ("name", "body"),
    [
        ("settings_set", {"key": "clock", "value": "24h"}),
        ("rule_add", {"text": "no work after 10pm"}),
        ("phone_set", {"on": True}),
        ("token_add", {"name": "x"}),
        ("drop", {"id": 1}),
        ("edit", {"id": 1, "title": "Essay 2"}),
        ("replan", {}),
    ],
)
def test_what_isnt_the_phones_is_refused_in_words(app: App, name: str, body: dict) -> None:
    with pytest.raises(FieldError) as refused:
        as_phone(app).do(name, **body)
    assert refused.value.field == "command"
    assert "That's done in Friday on your Mac, not on your phone" in str(refused.value)


def test_the_phone_reads_what_it_likes(app: App) -> None:
    assert as_phone(app).do("phone_snapshot")["version"] == VERSION
    assert as_phone(app).do("items")


def test_you_and_an_assistant_are_not_held_to_the_phones_list(app: App) -> None:
    app.do("settings_set", key="clock", value="24h")  # you, on the Mac
    app.actor = "cli"
    app.do("edit", id=app.do("items")[0]["id"], title="Essay 2")


def test_the_phone_undoes_what_it_did_and_nothing_else(app: App) -> None:
    essay = app.do("items")[0]["id"]
    app.do("edit", id=essay, title="Essay draft")  # yours, on the Mac
    yours = app.results[-1].command_id
    as_phone(app).do("done", id=essay)
    its_own = app.results[-1].command_id
    app.do("undo", command_id=its_own)
    assert app.do("item", id=essay)["item"]["status"] == "todo"
    with pytest.raises(FieldError) as refused:
        app.do("undo", command_id=yours)
    assert refused.value.field == "command_id" and "only what it did" in str(refused.value)
    with pytest.raises(FieldError):
        app.do("undo", command_id=99999)  # nothing by that id: nothing it did


def test_a_change_sent_twice_is_made_once(app: App) -> None:
    """The phone sends each change with its own id; the link may send it again (the Mac slept between running it and
    saying so): the second time is the first's answer, nothing new."""
    phone = as_phone(app)
    first = phone.full("add", payload={"title": "Buy milk"}, idempotency_key="phone-1")
    again = phone.full("add", payload={"title": "Buy milk"}, idempotency_key="phone-1")
    assert again.repeated and again.command_id == first.command_id and again.result == first.result
    assert [i["title"] for i in app.do("items")].count("Buy milk") == 1


def test_the_phones_changes_reach_the_snapshot(app: App) -> None:
    phone = as_phone(app)
    phone.do("add", text="Buy milk ~20m due tue 6pm")
    replan(app.conn, app.now_utc)
    said = phone.do("phone_snapshot")
    assert "Buy milk" in {t["title"] for t in said["todos"]}
    assert "Buy milk" in {b["title"] for b in said["plan"]["blocks"]}


# the link's own word on how it's going (Settings → Phone): what the Mac app said, and when it stopped saying


def link(app: App) -> dict | None:
    return app.do("phone_status")["iphone"]


def test_before_the_mac_app_says_anything_there_is_no_line(app: App) -> None:
    """A Friday that doesn't link to an iPhone (yours, until the release) shows no iPhone line at all."""
    assert link(app) is None


def test_a_round_through_icloud_is_linked_and_synced_then(app: App) -> None:
    app.do("phone_link_report", state="linked", said="ignored when linked")
    assert link(app) == {"state": "linked", "said": None, "at": "2026-10-19T09:00", "synced": "2026-10-19T09:00"}


def test_a_failed_round_says_why_and_keeps_when_one_last_went_through(app: App) -> None:
    app.do("phone_link_report", state="linked")
    app.at("2026-10-19T09:02").do("phone_link_report", state="failed", said="This Mac isn't online.")
    assert link(app) == {"state": "failed", "said": "This Mac isn't online.", "at": "2026-10-19T09:02",
                         "synced": "2026-10-19T09:00"}  # fmt: skip
    app.at("2026-10-19T09:03").do("phone_link_report", state="linked")
    assert link(app) == {"state": "linked", "said": None, "at": "2026-10-19T09:03", "synced": "2026-10-19T09:03"}


def test_not_linked_says_why_and_never_synced_before_the_first_round(app: App) -> None:
    said = "Sign in to iCloud in System Settings on this Mac, with the Apple ID your iPhone uses."
    app.do("phone_link_report", state="unlinked", said=said)
    assert link(app) == {"state": "unlinked", "said": said, "at": "2026-10-19T09:00", "synced": None}
    app.at("2026-10-19T09:01").do("phone_link_report", state="failed", said="iCloud can't be reached right now.")
    assert link(app)["synced"] is None  # no round ever went through: still none


def test_three_minutes_without_a_word_the_link_has_stopped(app: App) -> None:
    app.do("phone_link_report", state="linked")
    assert link(app.at("2026-10-19T09:02"))["state"] == "linked"  # two quiet minutes: a report is due any moment
    stopped = link(app.at("2026-10-19T09:03"))
    assert stopped == {"state": "stopped", "said": None, "at": "2026-10-19T09:00", "synced": "2026-10-19T09:00"}
    app.do("phone_link_report", state="failed", said="iCloud is busy.")  # stopped saying as it failed: still stopped
    assert link(app.at("2026-10-19T09:06"))["state"] == "stopped"
    app.do("phone_link_report", state="linked")
    assert link(app)["state"] == "linked"


def test_the_times_are_yours(app: App) -> None:
    """Stored in UTC, shown in your time zone (New York here: 9am is 13:00Z)."""
    app.do("phone_link_report", state="linked")
    [row] = [r for r in app.table("kv") if r["key"] == "iphone_link"]
    assert '"at": "2026-10-19T13:00Z"' in row["value"]
    assert link(app)["at"] == "2026-10-19T09:00"


def test_each_user_has_their_own_link(app: App) -> None:
    """Friday's test users share a Mac's Friday (H224): one's iPhone link isn't another's."""
    app.do("phone_link_report", state="linked")
    assert run(app.conn, "phone_status", {}, now_utc=app.now_utc, user_id=2).result["iphone"] is None
    run(app.conn, "phone_link_report", {"state": "failed", "said": "Not yours."}, now_utc=app.now_utc, user_id=2)
    assert link(app)["state"] == "linked"


def test_a_report_is_a_reading_not_a_change(app: App) -> None:
    """Every minute, so nothing in your history, nothing to undo, and the plan isn't asked to change."""
    before = app.do("status")["generation"]
    for minute in range(3):
        app.at(f"2026-10-19T09:0{minute}").do("phone_link_report", state="linked")
    assert [r for r in app.table("command_log") if r["command"] == "phone_link_report"] == []
    assert app.do("status")["generation"] == before


def test_only_the_mac_app_says_how_the_link_is_going(app: App) -> None:
    """The phone can't (registry.PHONE_COMMANDS): it would only be saying it's fine."""
    assert "phone_link_report" not in PHONE_COMMANDS
    with pytest.raises(FieldError) as refused:
        as_phone(app).do("phone_link_report", state="linked")
    assert refused.value.field == "command"
    assert link(app) is None


@pytest.mark.parametrize("body", [{"state": "fine"}, {"state": "failed", "said": "x" * 301}, {}])
def test_a_report_says_one_of_three_things_briefly(app: App, body: dict) -> None:
    with pytest.raises(ValidationError):
        app.do("phone_link_report", **body)
    assert link(app) is None
