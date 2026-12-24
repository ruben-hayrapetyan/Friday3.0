"""Apple Reminders through the Mac app (C100), glass box: what a reminder reads as, macOS saying no, the Mac app asked
only while Reminders is connected, a change the Mac app couldn't make retried and then said, and the server never
sending Reminders' changes itself."""

from pathlib import Path

import pytest

from friday.commands.reminders import DENIED, SAID
from friday.core.items import FieldError
from friday.integrations import sync
from friday.integrations.reminders import Reminders, list_of, remote
from friday.planner.store import load_settings
from tests.commands.helpers import new_app
from tests.integrations.contract import THU, World
from tests.integrations.fake_mac_reminders import HARNESS
from tests.integrations.fake_mac_things import HARNESS as THINGS


@pytest.fixture
def w(tmp_path: Path) -> World:
    return World(HARNESS, new_app(tmp_path), HARNESS.fake(""))


def test_a_reminder_reads_with_its_list_in_its_notes_and_its_due_to_the_minute() -> None:
    r = remote({"id": "x-1", "title": " Pay rent ", "notes": "Landlord's account", "due": "2026-11-01T09:00:00",
                "list": "Home", "url": "https://bank.example"})  # fmt: skip
    assert (r.title, r.due, r.url, r.firm) == ("Pay rent", "2026-11-01T09:00", "https://bank.example", True)
    assert r.notes == "Landlord's account\n\nIn Reminders: Home"
    assert remote({"id": "x-2", "title": "Laundry", "due": "2026-11-02"}).due == "2026-11-02"


def test_it_is_a_to_do_app_on_the_mac_with_no_token_and_both_ways() -> None:
    caps = Reminders.caps
    assert caps.on_mac and caps.two_way and caps.kind == "Task" and not caps.lengths
    assert Reminders().check() == "this Mac's Reminders"


def test_the_mac_app_is_asked_to_read_only_while_reminders_is_connected(w: World) -> None:
    nothing = {"wanted": False, "unread": False, "jobs": [], "problem": None}
    assert w.app.do("reminder_writes") == nothing
    with pytest.raises(FieldError, match="isn't connected"):
        w.app.do("reminders_sync", reminders=[])
    source = w.connect()
    assert w.app.do("reminder_writes")["wanted"] is True
    w.app.do("integration_disconnect", id=source, keep=True)
    assert w.app.do("reminder_writes")["wanted"] is False


def test_macos_saying_no_is_said_on_the_box_with_where_to_allow_it(w: World) -> None:
    source = w.connect()
    w.app.do("reminders_sync", denied=True)
    (said,) = [c["last_error"] for c in w.app.do("integrations") if c["id"] == source]
    assert said == DENIED and "Privacy & Security → Reminders" in said


@pytest.fixture(params=["reminders", "things"])
def either(request: pytest.FixtureRequest, tmp_path: Path) -> World:
    h = HARNESS if request.param == "reminders" else THINGS
    return World(h, new_app(tmp_path), h.fake(""))


def read_here(w: World) -> None:
    """The server's own read, with nothing new from the Mac app."""
    sync.sync_all(w.app.conn, load_settings(w.app.conn), w.app.now_utc, asked=True)


@pytest.mark.parametrize("why", ["denied", "missing", "failed"])
def test_why_it_cant_be_read_stays_said_until_it_is_read_again(either: World, why: str) -> None:
    """24 Dec, the audit: ten minutes after macOS's no (or at once, with Sync now), Friday read what the Mac app had
    sent before, said "Read" at that minute, and the reason was gone while nothing came in any more."""
    w = either
    w.h.add(w.fake, "Call mom", THU)
    w.connect()
    w.sync()
    read = w.box()["last_sync"]
    assert read == "2026-10-19T09:00"
    w.app.now_utc += 30
    w.app.do("reminders_sync", kind=w.h.kind, **{why: True})
    said = w.box()["last_error"]
    assert said in SAID[w.h.kind]
    for _ in range(3):
        w.app.now_utc += 10
        read_here(w)
        assert (w.box()["last_error"], w.box()["last_sync"]) == (said, read)
    assert [i["title"] for i in w.items()] == ["Call mom"]
    w.sync()  # allowed again: the Mac app sends them
    assert (w.box()["last_error"], w.box()["last_sync"]) == (None, "2026-10-19T10:00")
    w.app.now_utc += 10
    read_here(w)
    assert w.box()["last_sync"] == "2026-10-19T10:00", "read here again, the Mac's were from ten minutes before"


def test_connected_again_it_waits_for_what_the_mac_has_now(either: World) -> None:
    """24 Dec, the audit: connected again weeks later, the reminders of then were offered, finished ones too, and that
    counted as the first read: the ones made since went into the plan without the review."""
    w = either
    old = w.h.add(w.fake, "Old one", None)
    w.h.add(w.fake, "Still open", None)
    w.bring_in("inbox_first")
    w.app.do("integration_disconnect", id=w.source_id, keep=False)
    w.app.now_utc += 30 * 24 * 60
    w.h.finish(w.fake, old)
    for title in ("New since A", "New since B"):
        w.h.add(w.fake, title, None)
    w.connect("inbox_first")
    read_here(w)
    assert w.app.do("inbox")["suggestions"] == [] and w.box()["reading"], "read from what the Mac had a month ago"
    assert w.app.do("reminder_writes", kind=w.h.kind)["unread"] is True  # so the Mac app sends it whole
    w.sync()
    assert {s["input"]["title"] for s in w.app.do("inbox")["suggestions"]} == {
        "Still open",
        "New since A",
        "New since B",
    }
    assert w.items() == [] and w.app.do("reminder_writes", kind=w.h.kind)["unread"] is False


def test_undoing_a_disconnect_keeps_the_last_reading(either: World) -> None:
    w = either
    w.h.add(w.fake, "Call mom", THU)
    w.connect()
    w.sync()
    out = w.app.full("integration_disconnect", payload={"id": w.source_id, "keep": True}, provisional=False)
    w.app.do("undo", command_id=out.command_id)
    assert w.app.do("reminder_writes", kind=w.h.kind)["unread"] is False
    read_here(w)
    assert [i["title"] for i in w.items()] == ["Call mom"] and w.ticked_off() == []


def test_the_mac_app_is_told_what_its_box_says_so_a_refusal_is_said_again_once_its_cleared(w: World) -> None:
    """24 Dec, the audit: disconnected and connected again with macOS still refusing, the box read "Reading for the
    first time…" for up to ten minutes. The Mac app had said it and couldn't know the box was cleared."""
    source = w.connect()
    assert w.app.do("reminder_writes")["problem"] is None
    for kind_of in ("denied", "failed"):
        w.app.do("reminders_sync", **{kind_of: True})
        assert w.app.do("reminder_writes")["problem"] == kind_of
    w.app.do("integration_disconnect", id=source, keep=True)
    assert w.app.do("reminder_writes")["problem"] is None
    w.connect()
    now = {"wanted": True, "unread": True, "jobs": [], "problem": None}
    assert w.app.do("reminder_writes") == now, "to be said again, now"
    w.app.do("reminders_sync", denied=True)
    w.h.add(w.fake, "Call mom", THU)
    w.sync()
    assert w.app.do("reminder_writes")["problem"] is None  # read since: nothing wrong
    w.app.conn.execute("UPDATE sources SET last_error = 'Something else'")
    assert w.app.do("reminder_writes")["problem"] is None, "another's words aren't the Mac app's"


@pytest.mark.parametrize("home", ["America/New_York", "Europe/Vienna"])
def test_a_timed_due_is_its_moment_wherever_you_are(w: World, home: str) -> None:
    """24 Dec, the audit: the Mac app sent a reminder due at 5pm in New York as "17:00", so read in Vienna it was due
    six hours early. It says whose 5pm now; one without a time zone, and a whole day, are as they were."""
    w.app.do("settings_set", key="time", value={"timezone": home})
    w.h.add(w.fake, "Send the form", "2026-10-22T17:00:00-04:00")
    w.h.add(w.fake, "Take the pills", "2026-10-22T17:00")
    w.h.add(w.fake, "Pay rent", "2026-10-22")
    w.connect()
    w.sync()
    due = {
        title: w.app.do("item", id=w.item(title)["id"])["item"]["due"]
        for title in ("Send the form", "Take the pills", "Pay rent")
    }
    form = "2026-10-22T17:00" if home == "America/New_York" else "2026-10-22T23:00"
    assert due == {"Send the form": form, "Take the pills": "2026-10-22T17:00", "Pay rent": "2026-10-22T23:59"}


def test_a_timed_due_with_its_zone_said_for_the_first_time_changes_nothing(w: World) -> None:
    rid = w.h.add(w.fake, "Send the form", "2026-10-22T17:00")
    w.connect()
    w.sync()
    w.app.do("edit", id=w.item("Send the form")["id"], due="2026-10-22T12:00")
    w.h.move(w.fake, rid, "2026-10-22T17:00:00-04:00")
    w.sync()
    assert w.app.do("item", id=w.item("Send the form")["id"])["item"]["due"] == "2026-10-22T12:00"


def test_a_change_the_mac_app_couldnt_make_is_kept_tried_again_then_said(w: World) -> None:
    rid = w.h.add(w.fake, "Call mom", THU)
    source = w.connect()
    w.sync()
    w.app.do("done", id=w.item("Call mom")["id"])
    w.fake.fail_next(times=sync.MAX_TRIES)
    for _ in range(sync.MAX_TRIES):
        w.send()
    assert not w.h.is_done(w.fake, rid)
    (said,) = [c["last_error"] for c in w.app.do("integrations") if c["id"] == source]
    assert said and "couldn't be saved" in said
    assert w.app.do("reminder_writes")["jobs"] == []  # given up after MAX_TRIES, not asked forever


def test_the_server_never_sends_reminders_changes_itself(w: World) -> None:
    w.h.add(w.fake, "Call mom", THU)
    w.connect()
    w.sync()
    w.app.do("done", id=w.item("Call mom")["id"])
    assert sync.send_writes(w.app.conn, w.app.now_utc) == 0  # left for the Mac app
    assert len(w.app.do("reminder_writes")["jobs"]) == 1
    with pytest.raises(AssertionError, match="the Mac app sends Reminders' changes"):
        Reminders().write("x-1", "done")  # were it ever asked to, it refuses rather than sending nothing silently


def test_a_report_on_a_change_that_isnt_reminders_is_refused(w: World) -> None:
    with pytest.raises(FieldError, match="no such change"):
        w.app.do("reminder_written", id=999, ok=True)


# Which lists come in (13 Nov), glass box: the connector's own reading of the lists the Mac app sent


def sent(*reminders: dict, lists: list | None = None) -> Reminders:
    """A connector as `load` leaves it, the Mac app having sent these, with `config` set on it by the caller."""
    connector = Reminders()
    connector.sent = {"reminders": list(reminders), "lists": lists or []}
    return connector


HOME = {"id": "CAL-HOME", "title": "Home"}
SHOPPING = {"id": "CAL-SHOP", "title": "Shopping List"}
MILK = {"id": "r-1", "title": "Milk", "list": "Shopping List", "list_id": "CAL-SHOP"}
RENT = {"id": "r-2", "title": "Pay rent", "list": "Home", "list_id": "CAL-HOME"}


def test_lists_are_known_by_eventkits_id_and_by_title_from_a_mac_app_that_sent_no_ids() -> None:
    assert [(t.id, t.name, t.team) for t in sent(lists=[HOME, SHOPPING]).lists()] == [
        ("CAL-HOME", "Home", False), ("CAL-SHOP", "Shopping List", False)]  # fmt: skip
    assert [(t.id, t.name) for t in sent(lists=["Home"]).lists()] == [("Home", "Home")]
    assert sent().lists() == []
    assert list_of(MILK) == "CAL-SHOP"
    assert list_of({"id": "r", "list": "Home"}) == "Home"  # no id sent: its title
    assert list_of({"id": "r"}) == ""


def test_every_list_is_read_until_switched_off_and_a_new_one_is_on() -> None:
    connector = sent(MILK, RENT, lists=[HOME, SHOPPING])
    assert {r.title for r in connector.read()} == {"Milk", "Pay rent"}
    connector.chosen = {"CAL-SHOP": False}
    assert [r.title for r in connector.read()] == ["Pay rent"]
    assert connector.held_back() == {"r-1"}
    assert connector.members("CAL-SHOP") == {"r-1"} and connector.members("CAL-HOME") == {"r-2"}
    assert [connector.on(t) for t in connector.lists()] == [True, False]


def test_a_list_back_under_a_new_id_keeps_the_choice_made_for_its_name() -> None:
    connector = sent(dict(MILK, list_id="CAL-NEW"), lists=[HOME, {"id": "CAL-NEW", "title": "Shopping List"}])
    connector.chosen, connector.names = {"CAL-SHOP": False}, {"CAL-SHOP": "Shopping List"}
    assert [r.title for r in connector.read()] == []  # iCloud rebuilt it: still off
    renamed = sent(lists=[{"id": "CAL-SHOP", "title": "Groceries"}, {"id": "CAL-2", "title": "Shopping List"}])
    renamed.chosen, renamed.names = {"CAL-SHOP": False}, {"CAL-SHOP": "Shopping List"}
    # the list switched off is still there, renamed: a new list that took its old name is a new list, on
    assert [renamed.on(t) for t in renamed.lists()] == [False, True]


def test_things_reads_every_list_whatever_is_switched() -> None:
    from friday.integrations.reminders import Things

    things = Things(config={"lists": {"Today": False}})
    things.sent = {"reminders": [{"id": "t-1", "title": "Call", "list": "Today"}], "lists": ["Today"]}
    assert [r.title for r in things.read()] == ["Call"] and things.held_back() == set()
    assert not Things.caps.lists and Reminders.caps.lists and Reminders.caps.off_removes
