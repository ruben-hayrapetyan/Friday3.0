"""Friday on your iPhone, the Mac's side (C94, C143–C145, 9 Dec): what the phone shows is `phone_snapshot`, the Mac's
own answers put together, so it can't say anything the Mac's pages don't; what it changes comes back as Friday's own
commands from actor `phone`, only those registry.PHONE_COMMANDS lists, each once however often it's sent.

Glass box: the snapshot's parts against the queries they come from, the allowlist against the registry. Black box: a
scratch Friday driven as the phone would drive it."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from friday.commands.phone_link import VERSION, WEEK_DAYS, next_starts
from friday.commands.registry import PAGE_COMMANDS, PHONE, PHONE_COMMANDS, REGISTRY, SETTINGS_KEPT, run
from friday.core.items import FieldError
from friday.core.paints import AUTO_PAINTS, kind_paints, tag_paints
from friday.core.settings import SETTINGS_TYPES
from friday.planner.service import replan
from tests.commands.helpers import App, new_app
from tests.commands.test_hidden_calendars import CALENDARS, EVENTS, FRIENDS, INVITES, hide, post
from tests.phone.pages import commands_of_pages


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
    assert (said["generation"], said["plan_id"]) == (said["plan"]["generation"], status["plan_id"])
    assert said["generation"] == status["plan_generation"] == status["generation"]  # planned: it has seen every change


def test_the_snapshot_says_the_changes_its_plan_has_seen_not_the_ones_made(app: App) -> None:
    """12 Dec: the snapshot said it had seen every change (the count of them) even when its plan hadn't: a change with
    no quick placement of its own (as when a calendar's sync changes things too) left the plan as it was until Friday
    planned again, and the phone, told its change was in, showed a moved block back where it was. Now it says its
    plan's, and the answer says the change's, so the phone keeps its change until a plan that has it."""
    essay = item_id(app, "Essay")
    at = lambda s: any(b["start"] == "2026-10-20T08:00" for b in s["plan"]["blocks"] if b["item_id"] == essay)  # noqa: E731
    block = next(b for b in week_of(app)["blocks"] if b["item_id"] == essay)
    pin = {"id": essay, "start": "2026-10-20T08:00", "end": "2026-10-20T09:00", "kind": "preferred",
           "from_start": block["start"], "from_end": block["end"]}  # fmt: skip
    made = as_phone(app).full("pin", payload=pin, provisional=False).generation
    app.actor = "you"
    assert made is not None and made > 0  # the answer: the change's
    stale = app.do("phone_snapshot")
    assert stale["generation"] < made and not at(stale)  # its plan hasn't seen it, and says so
    replan(app.conn, app.now_utc)
    planned = app.do("phone_snapshot")
    assert planned["generation"] >= made and at(planned)
    # with the quick placement a command makes, the snapshot right after has it, and says so
    later = dict(pin, start="2026-10-20T10:00", end="2026-10-20T11:00", from_start=pin["start"], from_end=pin["end"])
    made = as_phone(app).full("pin", payload=later).generation
    app.actor = "you"
    quick = app.do("phone_snapshot")
    assert made is not None and quick["generation"] >= made
    covers = [
        b for b in quick["plan"]["blocks"] if b["item_id"] == essay and b["start"] <= "2026-10-20T10:00" < b["end"]
    ]
    assert covers and covers[0]["pinned"] == "preferred"  # where the phone put it (a pinned block may grow around it)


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
    assert set(REGISTRY) >= PHONE_COMMANDS | PAGE_COMMANDS
    assert all(REGISTRY[name].mutates for name in PHONE_COMMANDS | PAGE_COMMANDS)
    assert not PHONE_COMMANDS & PAGE_COMMANDS  # each said once
    assert set(SETTINGS_TYPES) >= SETTINGS_KEPT


def test_the_phone_may_send_what_c94_lists_and_no_more() -> None:
    """Quick add, the timer, done, moving or skipping a block, every Inbox answer (a learned rule's and a break's,
    11 Dec), a block's card as the Mac's (11 Dec), a break day's list ticked off and another way picked (17 Dec)."""
    assert {
        "add", "start", "stop", "started_at", "done", "reopen", "pin", "unpin", "skip",
        "late_accept", "lock_keep", "resolve", "suggestion_accept", "suggestion_reject", "undo",
        "conflict_resolve", "break_suggestion",
        "settle", "edit", "drop", "series_delete", "series_end", "event_choice", "event_keep", "event_calendar",
        "meal_start", "meal_end", "meal_skip", "sleep_mark", "nap_start", "nap_end",
        "vacation_tick", "other_way_pick",
    } == PHONE_COMMANDS  # fmt: skip


# black box: driven as the phone drives it


def test_settings_behind_the_phones_eye_changes_what_the_macs_does(app: App) -> None:
    """26 Dec, the user, of Settings on the iPhone: "Behind the eye, top left". It's the Mac's own page, so what it
    changes is the phone's to change, and to undo."""
    phone = as_phone(app)
    phone.do("settings_set", key="clock", value="24h")
    assert app.do("settings")["clock"] == "24h"
    [saved] = [r for r in app.table("command_log") if r["command"] == "settings_set" and r["actor"] == PHONE]
    phone.do("undo", command_id=saved["id"])
    assert app.do("settings")["clock"] == "12h"


def test_what_the_phones_pages_send_is_what_the_phone_may() -> None:
    """Held to the pages themselves: a button added to one that sends a command the Mac refuses from the phone would say
    "That's done in Friday on your Mac" on the phone, and nothing else would notice."""
    sent = {name for name in commands_of_pages() if name not in PHONE_COMMANDS | PAGE_COMMANDS}
    assert sent == set(), "add each to registry.PAGE_COMMANDS, or leave it out of the phone's pages"
    assert PAGE_COMMANDS - set(commands_of_pages()) == {"report"}, "the phone sends no other, so it may not"


def test_what_the_phone_sends_is_done_and_kept_as_the_phones(app: App) -> None:
    added = as_phone(app).do("add", text="Call Sam ~15m")  # quick add: typed words, read as the add box reads them
    assert added["item"]["title"] == "Call Sam"
    [logged] = [r for r in app.table("command_log") if r["command"] == "add" and r["actor"] == PHONE]
    assert '"Call Sam ~15m"' in logged["input"]


@pytest.mark.parametrize(
    ("name", "body"),
    [
        ("phone_set", {"on": True}),
        ("token_add", {"name": "x"}),
        ("backup_restore", {"file": "friday-2026-10-18.db"}),
        ("update_install", {}),
        ("ai_key_set", {"provider": "openai", "key": "x"}),
        ("replan", {}),
        # Projects, Rules and Insights are for sitting down at the Mac (28 Dec, the user)
        ("rule_add", {"text": "no work after 10pm"}),
        ("project_set", {"id": 1, "pacing": "front"}),
        ("week_note", {"week": "2026-10-19", "notes": "x"}),
        ("meal_edit", {"id": 1}),
        # what connects the Mac to anything, or is this computer's own
        ("settings_set", {"key": "llm", "value": {"base_url": "https://example.com"}}),
        ("settings_set", {"key": "webhooks", "value": []}),
        ("settings_set", {"key": "sources", "value": []}),
        ("settings_set", {"key": "server", "value": {}}),
    ],
)
def test_what_isnt_the_phones_is_refused_in_words(app: App, name: str, body: dict) -> None:
    with pytest.raises(FieldError) as refused:
        as_phone(app).do(name, **body)
    assert refused.value.field == "command"
    assert "That's done in Friday on your Mac, not on your phone" in str(refused.value)


def test_the_phone_moves_and_edits_events_and_moves_and_locks_work_as_the_mac_does(app: App) -> None:
    """12 Dec, the user: "you should be able to do the same kinds of event manipulations as mac (locking, making,
    moving etc)": an event's title, time, place and notes, as the Mac's event editor; work dragged (pinned where it's
    let go) or locked. Since 26 Dec a to-do's details too, as Projects, behind the phone's eye, edits its steps."""
    phone = as_phone(app)
    lab = next(
        f for f in phone.do("plan", start="2026-10-19T04:00", end="2026-10-20T04:00")["fixed"] if f["title"] == "Lab"
    )
    moved = phone.do("edit", id=lab["id"], title="Lab (room 204)", start="2026-10-19T15:00", end="2026-10-19T17:00",
                     location="Baker 204", notes="bring goggles")["item"]  # fmt: skip
    assert (moved["title"], moved["start"], moved["end"], moved["location"], moved["notes"]) == (
        "Lab (room 204)", "2026-10-19T15:00", "2026-10-19T17:00", "Baker 204", "bring goggles")  # fmt: skip
    essay = item_id(app, "Essay")
    edited = phone.do("edit", id=essay, title="Essay 2", notes="two pages", due="2026-10-22T23:00")["item"]
    assert (edited["title"], edited["notes"], edited["due"]) == ("Essay 2", "two pages", "2026-10-22T23:00")
    block = next(b for b in phone.do("plan", start="2026-10-19T04:00", end="2026-10-26T04:00")["blocks"]
                 if b["item_id"] == essay)  # fmt: skip
    phone.do("pin", id=essay, start="2026-10-20T08:00", end="2026-10-20T09:00", kind="locked",
             from_start=block["start"], from_end=block["end"])  # fmt: skip
    replan(app.conn, app.now_utc)  # as the Mac plans again after it
    pinned = [
        b for b in app.do("plan", start="2026-10-19T04:00", end="2026-10-26T04:00")["blocks"] if b["item_id"] == essay
    ]
    assert any((b["start"], b["pinned"]) == ("2026-10-20T08:00", "locked") for b in pinned)


@pytest.mark.parametrize(
    ("change", "alert"),
    [
        ({"alert_min": 30}, 30),
        ({"alert_min": None}, None),
        ({"alert_min": 60, "title": "Lab (room 204)", "start": "2026-10-19T15:00", "end": "2026-10-19T17:00"}, 60),
        # All-day switched on in the phone's editor changes a usual alert by itself, to the day before at 9am
        ({"alert_min": 900, "start": "2026-10-20T00:00", "end": "2026-10-21T00:00"}, 900),
    ],
)
def test_the_phone_changes_an_events_alert(app: App, change: dict, alert: int | None) -> None:
    """23 Dec, the audit: the phone's event editor has an Alert row, and the Mac refused it with everything else saved
    beside it ("That's done in Friday on your Mac, not on your phone")."""
    phone = as_phone(app)
    lab = next(r["id"] for r in app.table("items") if r["title"] == "Lab")
    out = phone.do("edit", id=lab, **change)["item"]
    assert out["alert_min"] == alert and out["title"] == change.get("title", "Lab")


def test_a_change_sent_twice_says_which_plan_it_is_in(app: App) -> None:
    """23 Dec, the audit: the second answer had no plan number, so the phone took any snapshot for one with the change
    in it, and a moved block jumped back until the next plan. A change that isn't about the plan has none."""
    phone = as_phone(app)
    first = phone.full("add", payload={"title": "Buy milk"}, idempotency_key="phone-1")
    again = phone.full("add", payload={"title": "Buy milk"}, idempotency_key="phone-1")
    assert again.repeated and first.generation is not None and (again.generation or 0) >= first.generation
    app.actor = "you"
    app.full("kind_add", payload={"name": "Alpha", "like": "Errand"}, idempotency_key="k")
    assert app.full("kind_add", payload={"name": "Alpha", "like": "Errand"}, idempotency_key="k").generation is None


def test_the_phone_may_do_what_a_blocks_card_offers(app: App) -> None:
    """11 Dec, the user: "when i click an event it should give be basically all the options as in mac": Might not
    happen, Delete, an event gone to or skipped, a past block settled."""
    essay = item_id(app, "Essay")
    phone = as_phone(app)
    assert phone.do("edit", id=essay, certainty="tentative")["item"]["certainty"] == "tentative"
    lab = next(
        f for f in phone.do("plan", start="2026-10-19T04:00", end="2026-10-20T04:00")["fixed"] if f["title"] == "Lab"
    )
    phone.do("event_choice", id=lab["id"], choice="skip")
    assert app.do("item", id=lab["id"])["item"]["left_out"] == "skipped"
    phone.do("drop", id=essay)
    assert app.do("item", id=essay)["item"]["status"] == "dropped"
    assert {r["actor"] for r in app.table("command_log") if r["command"] in ("edit", "event_choice", "drop")} == {PHONE}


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


# what else the Mac's pages draw (11 Dec, the user on the phone: two timers, timed sittings, breakfast eaten, the
# colors, the Inbox's answers), and To-do as the Mac lists it


def snap(app: App) -> dict:
    return app.do("phone_snapshot")


def item_id(app: App, title: str) -> int:
    return next(i["id"] for i in app.do("items") if i["title"] == title)


def test_both_timers_as_the_dock_has_them(app: App) -> None:
    app.do("add", title="Laundry", duration_min=60)
    app.do("start", id=item_id(app, "Laundry"))
    app.do("start", id=item_id(app, "Essay"), alongside=True)
    said, status = snap(app), app.do("status")
    assert (said["timer"], said["alongside"]) == (status["timer"], status["alongside"])
    assert len(said["alongside"]) == 1 and said["timer"]["item_id"] != said["alongside"][0]["item_id"]


def test_a_sitting_you_timed_is_in_the_week(app: App) -> None:
    app.do("start", id=item_id(app, "Essay"))
    app.at("2026-10-19T09:40").do("stop")
    (sitting,) = snap(app)["plan"]["sessions"]
    assert (sitting["item_id"], sitting["start"], sitting["end"]) == (item_id(app, "Essay"), "2026-10-19T09:00",
                                                                      "2026-10-19T09:40")  # fmt: skip


def test_todays_meals_as_insights_has_them_and_the_one_being_eaten(app: App) -> None:
    assert snap(app)["meals"] == {**snap(app)["meals"], "on": False, "days": [], "eating": None}  # tracking off
    app.do("settings_set", key="meal_tracking", value={"on": True})
    app.do("meal_log", kind="dinner", start="2026-10-18T18:30", end="2026-10-18T19:00")  # yesterday's
    app.do("meal_log", kind="breakfast", start="2026-10-19T07:40", end="2026-10-19T08:00")
    app.do("meal_start", kind="snack")
    said, insights = snap(app)["meals"], app.do("meals")
    assert said["days"] == [d for d in insights["days"] if d["date"] == "2026-10-19"]
    assert [m["kind"] for m in said["days"][0]["meals"]] == ["breakfast", "snack"]
    assert said["eating"] == insights["eating"] and said["eating"]["kind"] == "snack"
    assert said["on"] and said["learned"] == [] and said["next"] is None  # nothing of Insights'; eating: none offered


def test_the_meals_and_sleep_tab_offers_what_the_macs_now_bar_does(app: App) -> None:
    """11 Dec, the user: "start and stop meals and sleep from the app": the meal to eat now, the sleep tap, the nap."""
    assert snap(app)["sleep"] is None  # sleep not tracked: no tab's worth
    app.do("settings_set", key="meal_tracking", value={"on": True})
    app.do("settings_set", key="sleep_tracking", value={"on": True})
    meals, sleep = snap(app)["meals"], snap(app)["sleep"]
    assert meals["next"] == app.do("meals")["next"] and meals["again"] == app.do("meals")["again"]
    assert sleep["on"] and sleep["next"] == app.do("sleep")["next"]
    app.do("sleep_mark", kind="bed")
    assert snap(app)["sleep"]["next"] == app.do("sleep")["next"]
    app.do("nap_start")
    assert snap(app)["sleep"]["napping"]["start"] == app.do("sleep")["napping"]["start"]
    app.do("nap_end")
    assert snap(app)["sleep"]["napping"] is None
    assert len(snap(app)["sleep"]["nights"]) <= 7  # the last week's


def test_paints_as_the_macs_pages_decide_them(app: App) -> None:
    app.do("area_add", name="Biology")
    app.do("area_add", name="Chem", color="sapgreen")
    app.do("settings_set", key="calendar_look", value={"colors": {"Work": "purple"}})
    paints = snap(app)["paints"]
    said = {part: {p["name"]: p["paint"] for p in paints[part]} for part in ("tags", "kinds")}  # lists: see PhonePaints
    assert [p["name"] for p in paints["tags"]] == [a["name"] for a in app.do("areas")]  # in the areas query's order
    assert said["tags"] == tag_paints((a["name"], a["color"]) for a in app.do("areas"))
    assert said["tags"]["Chem"] == "sapgreen" and said["tags"]["Biology"] in AUTO_PAINTS
    settings = app.do("settings")
    worn = {c["color"] for c in settings["categories"]["categories"]} | set(
        settings["calendar_look"]["colors"].values()
    )
    assert "purple" in worn and said["kinds"] == kind_paints(worn)  # by your events' categories and calendars
    assert said["kinds"]["Side project"] == "graphite"  # violet is a category's: moved to the first spare


def test_the_todo_pages_choice_and_changing_it_never_replans(app: App) -> None:
    assert snap(app)["todo_view"] == {"group": "Kind", "sort": "Next up", "show_done": False}
    before = app.do("status")["generation"]
    app.do("settings_set", key="todo_view", value={"group": "Tag", "sort": "Title", "show_done": True})
    assert snap(app)["todo_view"] == {"group": "Tag", "sort": "Title", "show_done": True}
    assert app.do("status")["generation"] == before  # how a list is shown: nothing planned moves
    app.do("settings_set", key="clock", value="24h")
    assert app.do("status")["generation"] > before  # any other setting still replans
    with pytest.raises(FieldError, match="todo_view.group"):
        app.do("settings_set", key="todo_view", value={"group": "Due"})  # the Mac's page has no Due grouping


def test_the_macs_look_and_week_go_to_the_phone_and_changing_the_look_never_replans(app: App) -> None:
    """17 Dec, the user: "does the app copy over display settings from the real friday or not. if not it should" (the
    Mac's theme, accent, blocks, heading face, hours shown, deadlines and to-do rows; the week's first day): kept with
    your settings, not in one window, so the phone can start out as they are (it has a look of its own from there, 29
    Dec). None until the Mac's window sends its own."""
    assert snap(app)["look"] is None and snap(app)["week_start"] == "mon"
    before = app.do("status")["generation"]
    look = {"theme": "Dark", "accent_hue": 30, "blocks": "Solid", "head_font": "Archivo", "head_weight": "Black",
            "hours": "All day", "deadlines": "Lanes", "todo_rows": "Detailed"}  # fmt: skip
    app.do("settings_set", key="look", value=look)
    assert snap(app)["look"] == look
    assert app.do("status")["generation"] == before  # how things look: nothing planned moves
    app.do("settings_set", key="time", value={**app.do("settings")["time"], "week_start": "sun"})
    assert snap(app)["week_start"] == "sun"
    for wrong, field in ((("theme", "Sepia"), "look.theme"), (("accent_hue", 400), "look.accent_hue"),
                         (("chrome", "Flat"), "look.chrome")):  # fmt: skip
        with pytest.raises(FieldError, match=field):  # one window's chrome stays in that window
            app.do("settings_set", key="look", value={**look, wrong[0]: wrong[1]})


def test_the_phone_gets_each_days_sleep_and_break_and_the_deadlines_as_the_plan_page_draws_them(app: App) -> None:
    """17 Dec, the user chose the Mac's breaks, deadlines and sleep and wind-down bands for the phone: each day's sleep
    (bedtime, core, wake) and break from the four weeks back to the end of the plan's weeks, as the calendar query
    says them, and the deadlines a year ahead, as its due markers say them."""
    app.do("vacation_add", name="Long weekend", start="2026-10-23", end="2026-10-25", mode="off")
    app.do("add", title="Thesis", duration_min=60, due="2027-05-03T17:00")  # far past the plan's weeks
    s = snap(app)
    days, dues = s["days"], s["dues"]
    assert days[0]["date"] == s["past_from"] == "2026-09-21"
    ends = max(b["end"] for b in s["later"]["blocks"])[:10] if s["later"]["blocks"] else s["today"]
    assert days[-1]["date"] >= ends, (days[-1]["date"], ends)  # the plan's weeks, every day of them
    assert [d["date"] for d in days] == sorted({d["date"] for d in days})  # each once, in order
    for start in range(0, len(days), 42):  # each as the calendar query says it, six weeks at a time
        said = app.do("calendar", start=days[start]["date"], days=min(42, len(days) - start))
        assert days[start : start + 42] == said["days"]
    off = {d["date"]: d["vacation"] for d in days if d["vacation"]}
    assert sorted(off) == ["2026-10-23", "2026-10-24", "2026-10-25"] and off["2026-10-23"]["name"] == "Long weekend"
    week = app.do("calendar", start="2026-10-19", days=7)["dues"]
    assert [d for d in dues if "2026-10-19" <= d["due"][:10] < "2026-10-26"] == week  # as the week's due markers
    assert any(d["title"] == "Thesis" and d["due"] == "2027-05-03T17:00" for d in dues)  # a year ahead


def test_the_phone_gets_each_break_days_list_and_ticks_it_off_as_the_mac_does(app: App) -> None:
    """17 Dec, the user on breaks: "Show + tick off": the phone shows the break and opens the day's list, to tick
    things off or time them; making and editing breaks stays on the Mac."""
    app.do("vacation_add", name="Long weekend", start="2026-10-23", end="2026-10-25", mode="light")
    lists = {d["date"]: d for d in snap(app)["break_days"]}
    assert sorted(lists) == ["2026-10-23", "2026-10-24", "2026-10-25"]
    for date, day in lists.items():
        assert day == app.do("vacation_day", date=date)  # as the Mac's break day lists it
    essay = item_id(app, "Essay")
    as_phone(app).do("vacation_tick", date="2026-10-23", item_id=essay)  # ticked off the day's list on the phone
    after = {d["date"]: d for d in snap(app)["break_days"]}["2026-10-23"]
    assert after == app.do("vacation_day", date="2026-10-23")
    assert [(i["title"], i["ticked"]) for i in after["items"]] == [("Essay", True)] and after["vacation"]["ticked"] == 1


def test_the_phone_names_each_rule_as_the_rules_page_does(app: App) -> None:
    """17 Dec: Try elsewhere on the phone says what another place costs rule by rule, each by its sentence on the Rules
    page ("Wind down before bed"), never its name, as the Mac's does."""
    rules = app.do("rules")
    assert rules and snap(app)["rules"] == {r["name"]: r["sentence"] for r in rules}


def test_the_phone_picks_another_way_as_the_mac_does(app: App) -> None:
    """17 Dec, the user chose the Mac's Other ways for the phone: the ways are the Mac's planner's to find (the phone
    asks, PhoneLink.questions), and the phone picks one as the Mac's Pick this does."""
    for title, minutes, due in (
        ("Problem set", 180, "2026-10-23T17:00"),
        ("Reading notes", 90, "2026-10-22T12:00"),
        ("Slides", 120, "2026-10-24T17:00"),
        ("Review", 60, "2026-10-20T20:00"),
    ):
        app.do("add", title=title, duration_min=minutes, due=due)  # a week with more than one way to plan it
    replan(app.conn, app.now_utc)
    way = next(w for seed in range(1, 7) if (w := app.do("other_way", seed=seed)["way"]))
    before = app.do("status")["generation"]
    as_phone(app).do("other_way_pick", weights=way["weights"], seed=way["seed"], rule_totals=way["rule_totals"])
    assert app.do("status")["generation"] > before  # planned again, its way


def test_each_todos_next_start_as_the_todo_page_reads_the_horizon(app: App) -> None:
    said = snap(app)["next"]
    horizon = sorted(app.do("plan")["blocks"], key=lambda b: b["start"])
    assert said == {str(b["item_id"]): b["start"] for b in reversed(horizon)}  # each one's soonest
    assert said[str(item_id(app, "Essay"))] >= "2026-10-19T09:00"


def test_a_projects_next_start_is_its_steps_soonest_and_a_loop_ends() -> None:
    blocks = [
        SimpleNamespace(item_id=3, start="2026-10-20T10:00"),
        SimpleNamespace(item_id=2, start="2026-10-19T15:00"),
    ]
    todos = [
        SimpleNamespace(id=1, parent_id=None),
        SimpleNamespace(id=2, parent_id=1),
        SimpleNamespace(id=3, parent_id=1),
    ]
    assert next_starts(blocks, todos) == {"2": "2026-10-19T15:00", "1": "2026-10-19T15:00", "3": "2026-10-20T10:00"}
    looped = [SimpleNamespace(id=1, parent_id=2), SimpleNamespace(id=2, parent_id=1)]
    at = "2026-10-19T15:00"
    assert next_starts([SimpleNamespace(item_id=1, start=at)], looped) == {"1": at, "2": at}
    assert next_starts([], todos) == {}


def test_what_you_finished_today_and_not_before(app: App) -> None:
    assert snap(app)["done_today"] == []
    app.do("add", title="Old reading", duration_min=30)
    app.at("2026-10-19T03:30").do("done", id=item_id(app, "Old reading"))  # before your day began (4am)
    app.at("2026-10-19T09:00").do("add", title="Quiz review", duration_min=30)
    app.do("done", id=item_id(app, "Quiz review"))
    assert [i["title"] for i in snap(app)["done_today"]] == ["Quiz review"]


def test_the_late_and_slipping_work_as_the_status_says(app: App) -> None:
    app.do("add", title="Huge report", duration_min=40 * 60, due="2026-10-20T12:00")
    replan(app.conn, app.now_utc)
    status = app.do("status")
    said = snap(app)["late"]
    assert said == [*status["late_items"], *status["slipping"]] and any(x["title"] == "Huge report" for x in said)


@pytest.mark.parametrize(("name", "body"), [("break_suggestion", {"key": "break:2026-12-20:2026-12-27"}),
                                            ("conflict_resolve", {"key": "sleep:mon", "option": "rule"})])  # fmt: skip
def test_the_phone_may_answer_a_break_or_what_friday_learned(app: App, name: str, body: dict) -> None:
    """Past the phone's gate: none waits by that key, so it's the key that's refused, not the phone."""
    with pytest.raises(FieldError) as refused:
        as_phone(app).do(name, **body)
    assert refused.value.field != "command"


# The phone's past (17 Dec, the owner: its week strip goes back, "4 weeks back")


def test_the_snapshot_carries_the_four_weeks_before_today_as_the_plan_page_draws_them(app: App) -> None:
    """The Plan page's answer for the 28 days before today's start: the events, Friday's past plan, what you timed; and
    from which day, so the phone goes back exactly that far."""
    app.do("add", title="Ten days ago", start="2026-10-09T10:00", end="2026-10-09T11:00")
    app.do("add", title="Five weeks ago", start="2026-09-14T10:00", end="2026-09-14T11:00")
    said = app.do("phone_snapshot")
    assert said["past_from"] == "2026-09-21"
    assert said["past"] == app.do("plan", start="2026-09-21T04:00", end="2026-10-19T04:00", with_hidden=True)
    titles = [f["title"] for f in said["past"]["fixed"]]
    assert "Ten days ago" in titles and "Five weeks ago" not in titles
    assert said["plan"] == week_of(app)  # the week as it was: the past is beside it


# 23 Dec, the audit: the phone's side of the link


def test_the_snapshot_says_when_it_was_made_for_any_clock_and_that_taps_are_taken(app: App) -> None:
    """Its moment in UTC: an hour the clocks turn back has two 1:30am's, and a phone that reached two Macs couldn't say
    which plan was newer. And that Add and Done take when they were tapped (`taps`), so a phone sends it only here."""
    said = snap(app)
    assert (said["made"], said["made_utc"], said["taps"]) == ("2026-10-19T09:00", "2026-10-19T13:00Z", True)


def test_a_minute_later_with_timers_running_only_their_time_has_changed(app: App) -> None:
    """The Mac saves the snapshot when it changed, each time waking the phone: with a timer running that was every
    minute. What changes with the clock alone is what Mac/Sources/PhoneLink.swift `steady` leaves out; anything new that
    does belongs there too."""
    app.do("add", title="Laundry", duration_min=60)
    app.do("add", title="Club meeting", start="2026-10-19T10:00", end="2026-10-19T11:00")
    app.do("start", id=item_id(app, "Laundry"))
    app.do("start", id=item_id(app, "Essay"), alongside=True)
    replan(app.conn, app.now_utc)

    def steady(said: dict) -> dict:
        still = lambda timer: {k: v for k, v in timer.items() if k not in ("minutes", "elapsed_s")}  # noqa: E731
        left = {k: v for k, v in said.items() if k not in ("made", "made_utc")}
        return left | {"timer": still(said["timer"]), "alongside": [still(t) for t in said["alongside"]],
                       "now": {k: said["now"][k] for k in ("current", "next")}}  # fmt: skip

    first, then = snap(app.at("2026-10-19T09:20")), snap(app.at("2026-10-19T09:21"))
    assert first["timer"]["minutes"] != then["timer"]["minutes"]  # it does run
    assert steady(first) == steady(then)


def test_a_timers_start_is_said_to_the_second(app: App) -> None:
    """24 Dec: said to the minute, a timer just started read up to 59 seconds on the phone. The same however long it
    has run, so it never wakes the phone by itself."""
    app.do("add", title="Laundry", duration_min=60)
    app.do("start", id=item_id(app, "Essay"), at="2026-10-19T08:57:12")  # a phone's tap that came three minutes late
    app.do("start", id=item_id(app, "Laundry"), alongside=True)
    said = snap(app)
    assert (said["timer"]["started"], said["timer"]["began"]) == ("2026-10-19T09:00", "2026-10-19T13:00:00Z")
    (essay,) = said["alongside"]
    assert (essay["started"], essay["began"]) == ("2026-10-19T08:57", "2026-10-19T12:57:12Z")
    later = snap(app.at("2026-10-19T09:20"))
    assert [t["began"] for t in later["alongside"]] == ["2026-10-19T12:57:12Z"]
    assert app.do("stop")["began"] is None  # nothing runs on from it


def spans(app: App, wanted: int) -> list[tuple[str, str]]:
    return [(b["start"], b["end"]) for b in week_of(app)["blocks"] if b["item_id"] == wanted]


def resized(app: App, wanted: int, end: str) -> list[tuple[str, str]]:
    """Its (one) block's bottom edge dragged to `end` on the phone, and the plan Friday then makes."""
    ((start, was),) = spans(app, wanted)
    as_phone(app).full("pin", payload={"id": wanted, "start": start, "end": end, "kind": "preferred",
                                       "from_start": start, "from_end": was})  # fmt: skip
    app.actor = "you"
    replan(app.conn, app.now_utc)
    return spans(app, wanted)


def placed(app: App, title: str = "Call", minutes: int = 60) -> int:
    made = app.do("add", title=title, duration_min=minutes)["item"]["id"]
    app.do("pin", id=made, start="2026-10-20T14:00", end="2026-10-20T15:00", kind="preferred")
    replan(app.conn, app.now_utc)
    assert spans(app, made) == [("2026-10-20T14:00", "2026-10-20T15:00")]
    return made


@pytest.mark.parametrize(("end", "minutes"), [("16:00", 120), ("14:30", 30)])
def test_a_blocks_edge_dragged_on_the_phone_changes_its_length_as_on_the_mac(app: App, end: str, minutes: int) -> None:
    """The Mac's page sends the length and then the pin (web/src/hooks/useDrop.ts `lengthen`); the phone sends the pin,
    and the next plan put the old length back."""
    call = placed(app)
    assert resized(app, call, f"2026-10-20T{end}") == [("2026-10-20T14:00", f"2026-10-20T{end}")]
    kept = next(r for r in app.table("items") if r["id"] == call)
    assert (kept["duration_units"] * 15, kept["duration_source"]) == (minutes, "you")


def test_one_undo_takes_the_length_and_the_pin_back(app: App) -> None:
    call = placed(app)
    before = app.table("pins")
    as_phone(app)
    made = app.full("pin", payload={"id": call, "start": "2026-10-20T14:00", "end": "2026-10-20T16:00",
                                    "kind": "preferred", "from_start": "2026-10-20T14:00",
                                    "from_end": "2026-10-20T15:00"}).command_id  # fmt: skip
    app.do("undo", command_id=made)
    assert app.do("item", id=call)["item"]["duration_min"] == 60
    assert [(p["start_utc"], p["end_utc"]) for p in app.table("pins")] == [
        (p["start_utc"], p["end_utc"]) for p in before
    ]


def test_one_block_of_several_changes_the_whole_by_as_much_and_never_under_a_quarter_hour(app: App) -> None:
    as_phone(app)
    essay = item_id(app, "Essay")  # two hours: one of its blocks, an hour, made an hour and a half
    app.do("pin", id=essay, start="2026-10-20T14:00", end="2026-10-20T15:30", from_start="2026-10-20T14:00",
           from_end="2026-10-20T15:00")  # fmt: skip
    assert app.do("item", id=essay)["item"]["duration_min"] == 150
    app.do("pin", id=essay, start="2026-10-20T14:00", end="2026-10-20T14:15", from_start="2026-10-20T14:00",
           from_end="2026-10-20T18:00")  # fmt: skip
    assert app.do("item", id=essay)["item"]["duration_min"] == 15


def test_moving_it_or_the_macs_own_pin_leaves_the_length(app: App) -> None:
    essay = item_id(app, "Essay")
    # the Mac's page has sent the length itself, before
    app.do("pin", id=essay, start="2026-10-20T14:00", end="2026-10-20T16:00", from_start="2026-10-20T14:00",
           from_end="2026-10-20T15:00")  # fmt: skip
    as_phone(app)  # moved
    app.do("pin", id=essay, start="2026-10-21T14:00", end="2026-10-21T16:00", from_start="2026-10-20T14:00",
           from_end="2026-10-20T16:00")  # fmt: skip
    app.do("pin", id=essay, start="2026-10-21T14:00", end="2026-10-21T16:00", kind="locked")  # Lock here
    assert app.do("item", id=essay)["item"]["duration_min"] == 120


def test_open_ended_work_has_no_length_to_change(app: App) -> None:
    novel = app.do("add", title="Write a novel", preset="Side project")["item"]
    as_phone(app).do("pin", id=novel["id"], start="2026-10-20T14:00", end="2026-10-20T16:00",
                     from_start="2026-10-20T14:00", from_end="2026-10-20T15:00")  # fmt: skip
    after = app.do("item", id=novel["id"])["item"]
    assert (after["amount"], after["duration_min"]) == (novel["amount"], novel["duration_min"])


@pytest.mark.parametrize(("asked", "minutes"), [("14:50", 120), ("15:20", 120), ("14:01", 120)])
def test_whats_left_of_a_block_under_way_moved_on_the_phone_keeps_its_length(
    app: App, asked: str, minutes: int
) -> None:
    """24 Dec, the audit: "Move there" on the phone, for a two-hour block already begun, sent what's left of it (3:15 to
    4:15pm) beside the whole block it was, and the to-do was cut to an hour as if its edge had been dragged: the other
    hour was never planned. A move changes both its start and its end; only an edge dragged changes how long it is."""
    busy = app.do("add", title="Office", start="2026-10-20T08:00", end="2026-10-20T14:00")
    assert busy["item"]["id"]
    call = app.do("add", title="Draft", duration_min=120)["item"]["id"]
    app.do("pin", id=call, start="2026-10-20T14:00", end="2026-10-20T16:00", kind="preferred")
    replan(app.conn, app.now_utc)
    ((start, end),) = spans(app, call)
    app.at(f"2026-10-20T{asked}")
    found = app.do("why_not", key=f"T{call}@{start}")  # the Try elsewhere button's question
    assert found["to_start"] and (found["to_start"], found["to_end"]) != (start, end)
    as_phone(app).do("pin", id=call, start=found["to_start"], end=found["to_end"], kind="preferred",
                     from_start=start, from_end=end)  # fmt: skip
    app.actor = "you"
    assert app.do("item", id=call)["item"]["duration_min"] == minutes
    replan(app.conn, app.now_utc)
    assert found["to_start"] in [s for s, _ in spans(app, call)]


def test_either_edge_dragged_on_the_phone_changes_the_length_and_a_move_doesnt(app: App) -> None:
    essay = item_id(app, "Essay")  # two hours
    as_phone(app)

    def length_after(start: str, end: str) -> int:
        app.do("pin", id=essay, start=f"2026-10-20T{start}", end=f"2026-10-20T{end}",
               from_start="2026-10-20T14:00", from_end="2026-10-20T16:00")  # fmt: skip
        return app.do("item", id=essay)["item"]["duration_min"]

    assert length_after("13:30", "16:00") == 150  # its top edge, half an hour up
    assert length_after("14:00", "15:30") == 120  # its bottom edge, half an hour up
    assert length_after("17:00", "18:00") == 120  # moved, an hour of it left
    assert length_after("14:00", "16:00") == 120  # held where it is


@pytest.mark.parametrize("held", ["a lock", "an event's time"])
def test_a_lock_let_move_is_answered_at_once_not_when_friday_has_planned_again(app: App, held: str) -> None:
    """The Mac saves a snapshot in the round that made the phone's change, before it has planned again: "Keep Call where
    you locked it?" came back with its badge for the half minute that took, and answering again was refused."""
    app.do("add", text="Report due mon 12:00 ~3h one-sitting")
    app.do("add", title="Trip", start="2026-10-19T12:00", end="2026-10-19T23:30")
    call = app.do("add", title="Call the bank", duration_min=60)["item"]["id"]
    app.do("pin", id=call, start="2026-10-19T10:00", end="2026-10-19T11:00")
    replan(app.conn, app.now_utc)
    lock = next(d for d in snap(app)["decisions"] if d["kind"] == "lock")
    pin = lock["pin_id"]
    if held == "an event's time":  # as the plan's report names one: the event's id, negative (planner/holds.py)
        pin = -next(r["id"] for r in app.table("items") if r["title"] == "Trip")
        app.do("event_hold", id=-pin, task_id=call)  # one that holds nothing isn't asked about at all (24 Dec)
        app.conn.execute("UPDATE plans SET report = replace(report, ?, ?)",
                         [f'"pin_id": {lock["pin_id"]}', f'"pin_id": {pin}'])  # fmt: skip
    before = snap(app)
    assert f"lock:{pin}" in [d["key"] for d in before["decisions"]]
    as_phone(app).full("resolve", payload={"unlock_pin_ids": [pin]}, provisional=False)
    after = snap(app)
    assert "lock" not in {d["kind"] for d in after["decisions"]}
    assert after["badge"] == before["badge"] - 1
