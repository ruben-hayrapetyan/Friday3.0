"""Things 3 through the Mac app (C108), glass box: a deadline is the deadline, a When date alone is a soft due, the
list it's in said in the notes; Things missing from the Mac, or macOS saying no to Automation, said on the box in
words with what to do; the Mac app asked to read Things only while it's connected, Reminders' asks kept apart."""

from pathlib import Path

import pytest

from friday.integrations.reminders import Things
from tests.commands.helpers import new_app
from tests.integrations.contract import World
from tests.integrations.fake_mac_things import HARNESS


@pytest.fixture
def w(tmp_path: Path) -> World:
    return World(HARNESS, new_app(tmp_path), HARNESS.fake(""))


def test_a_deadline_is_firm_and_a_when_date_alone_is_the_day_you_meant() -> None:
    firm = Things.remote({"id": "a", "title": "File taxes", "due": "2026-11-20", "when": "2026-11-18", "list": "Today"})
    assert (firm.due, firm.firm, firm.notes) == ("2026-11-20", True, "In Things: Today")
    soft = Things.remote({"id": "b", "title": "Call mom", "when": "2026-11-18", "list": "Upcoming"})
    assert (soft.due, soft.firm) == ("2026-11-18", False)
    assert Things.remote({"id": "c", "title": "Someday-ish", "list": "Anytime"}).due is None


def test_things_missing_or_automation_refused_is_said_with_what_to_do(w: World) -> None:
    source = w.connect()
    w.app.do("reminders_sync", kind="things", missing=True)
    assert "install Things 3" in w.app.do("integrations")[0]["last_error"]
    w.app.do("reminders_sync", kind="things", denied=True)
    assert "Privacy & Security → Automation" in w.app.do("integrations")[0]["last_error"]
    w.fake.add("Write", "2026-10-22")
    w.sync()
    assert [c["last_error"] for c in w.app.do("integrations") if c["id"] == source] == [None]  # allowed: cleared


def test_the_mac_app_is_told_which_of_its_words_the_box_has(w: World) -> None:
    """24 Dec, the audit: "isn't on this Mac", then macOS's refusal, was held back up to ten minutes."""
    w.connect()
    for what in ("missing", "denied", "failed"):
        assert w.app.do("reminder_writes", kind="things")["problem"] != what
        w.app.do("reminders_sync", kind="things", **{what: True})
        assert w.app.do("reminder_writes", kind="things")["problem"] == what


def test_things_not_answering_is_said_until_a_reading_comes(w: World) -> None:
    """23 Dec, the audit: any answer but a refusal was kept to itself, and the box read "Reading Things for the first
    time…" with no end."""
    w.connect()
    w.app.do("reminders_sync", kind="things", failed=True)
    (box,) = w.app.do("integrations")
    assert box["last_error"].startswith("Friday couldn't read Things") and box["reading"] is False
    w.fake.add("Write", "2026-10-22")
    w.sync()
    assert w.app.do("integrations")[0]["last_error"] is None and w.item("Write")


def test_a_failed_reading_finishes_nothing(w: World) -> None:
    w.fake.add("Write", "2026-10-22")
    w.connect()
    w.sync()
    w.app.do("reminders_sync", kind="things", failed=True)
    w.fake.push = lambda app: None
    w.sync()
    assert w.item("Write")["status"] == "todo"


def test_no_open_to_dos_in_things_is_a_reading(w: World) -> None:
    """Its lists are views, always there: none open in them means they're done."""
    w.fake.add("Write", "2026-10-22")
    w.connect()
    w.sync()
    w.app.do("reminders_sync", kind="things", reminders=[], lists=["Inbox", "Today", "Upcoming", "Anytime"])
    w.fake.push = lambda app: None
    w.sync()
    assert [i["status"] for i in w.app.table("items")] == ["done"]


def test_the_mac_app_is_asked_for_things_only_while_things_is_connected(w: World) -> None:
    assert w.app.do("reminder_writes", kind="things")["wanted"] is False
    w.connect()
    assert w.app.do("reminder_writes", kind="things")["wanted"] is True
    assert w.app.do("reminder_writes")["wanted"] is False  # Reminders' own ask is apart: not connected


def test_connected_again_its_one_box_stays_the_one(w: World) -> None:
    """23 Dec, the audit: Connect pressed twice made "Things 2" beside it, each reading and ticking the same to-dos."""
    first = w.connect()
    again = w.app.do("integration_connect", kind="things", token="")
    assert again["source"]["id"] == first and again["message"] == "Things is connected"
    assert [c["name"] for c in w.app.do("integrations")] == ["Things"]
    w.app.do("integration_disconnect", id=first, keep=True)
    assert w.app.do("integration_connect", kind="things", token="")["message"].startswith("Things connected:")
    assert len(w.app.do("integrations")) == 1
