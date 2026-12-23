"""Lists that leave the Mac for a while (signed out of iCloud, Reminders switched off there) don't finish your to-dos.

23 Dec, the audit: one reading of Reminders with nothing in it marked every to-do from there done in Friday, and they
stayed done when the reminders came back. A reading that has lost every list says nothing now; one that has lost some
takes those lists' to-dos out as a list switched off does, and they come back with their list."""

from pathlib import Path

import pytest

from tests.commands.helpers import new_app
from tests.integrations.contract import World
from tests.integrations.fake_mac_reminders import HARNESS


@pytest.fixture
def w(tmp_path: Path) -> World:
    world = World(HARNESS, new_app(tmp_path), HARNESS.fake(""))
    world.fake.add("Call mom", "2026-10-22", where="Home")
    world.fake.add("Pay rent", "2026-10-25", where="Home")
    world.fake.add("Milk", where="Shopping")
    world.connect()
    world.sync()
    return world


def status(w: World) -> dict[str, str]:
    found = {i["title"]: i["status"] for i in w.app.table("items")}
    assert len(found) == len(w.app.table("items")), "one twice"
    return found


def send(w: World, reminders: list[dict], lists: list[dict]) -> None:
    w.app.do("reminders_sync", reminders=reminders, lists=lists)
    w.fake.push = lambda app: None  # what the Mac app just sent, nothing newer
    w.sync()


def there(w: World, *titles: str) -> tuple[list[dict], list[dict]]:
    """The reading with only these lists on the Mac."""
    lists = [x for x in w.fake.sent_lists() if x["title"] in titles]
    return [dict(r) for r in w.fake.reminders.values() if r["list"] in titles and not r["completed"]], lists


OPEN = {"Call mom": "todo", "Pay rent": "todo", "Milk": "todo"}


def test_a_reading_with_no_lists_left_says_nothing(w: World) -> None:
    assert status(w) == OPEN
    send(w, [], [])
    assert status(w) == OPEN
    assert w.app.do("integrations")[0]["last_error"] is None
    send(w, *there(w, "Home", "Shopping"))
    assert status(w) == OPEN and w.app.do("inbox")["suggestions"] == []


def test_every_reminder_ticked_off_with_the_lists_still_there_is_done(w: World) -> None:
    send(w, [], w.fake.sent_lists())
    assert set(status(w).values()) == {"done"}


def test_a_list_gone_takes_its_to_dos_out_not_done_and_brings_them_back(w: World) -> None:
    rent = w.item("Pay rent")["id"]
    w.app.do("edit", id=rent, notes="ask about the deposit")
    send(w, *there(w, "Shopping"))
    assert status(w) == {"Call mom": "dropped", "Pay rent": "dropped", "Milk": "todo"}
    send(w, *there(w, "Shopping"))  # still away at the next reading
    assert status(w)["Pay rent"] == "dropped"
    send(w, *there(w, "Home", "Shopping"))
    assert status(w) == OPEN
    assert w.app.do("item", id=rent)["item"]["notes"] == "ask about the deposit"


def test_all_gone_after_some_were_still_says_nothing_and_all_come_back(w: World) -> None:
    send(w, *there(w, "Shopping"))
    send(w, [], [])
    assert status(w) == {"Call mom": "dropped", "Pay rent": "dropped", "Milk": "todo"}
    send(w, *there(w, "Home", "Shopping"))
    assert status(w) == OPEN


def test_an_account_added_again_gives_its_lists_and_reminders_new_ids(w: World) -> None:
    send(w, *there(w, "Shopping"))
    reminders, lists = there(w, "Home", "Shopping")
    new = {x["id"]: f"NEW-{x['id']}" for x in lists if x["title"] == "Home"}
    lists = [x | {"id": new.get(x["id"], x["id"])} for x in lists]
    reminders = [
        r | {"id": f"new-{r['id']}", "list_id": new[r["list_id"]]} if r["list_id"] in new else r for r in reminders
    ]
    send(w, reminders, lists)
    assert status(w) == OPEN and w.app.do("inbox")["suggestions"] == []
    # and they're the same to-dos from now on: ticked there, done here
    send(w, [r for r in reminders if r["title"] != "Pay rent"], lists)
    assert status(w) == OPEN | {"Pay rent": "done"}


def test_one_done_here_while_its_list_was_away_is_ticked_under_its_new_id(w: World) -> None:
    w.app.do("done", id=w.item("Call mom")["id"])
    send(w, *there(w, "Shopping"))
    reminders, _ = there(w, "Home", "Shopping")
    lists = [{"id": "NEW", "title": "Home"}, *there(w, "Shopping")[1]]
    reminders = [r | {"id": f"new-{r['id']}", "list_id": "NEW"} if r["list"] == "Home" else r for r in reminders]
    send(w, reminders, lists)
    waiting = [j["external_id"] for j in w.app.do("reminder_writes")["jobs"]]
    assert waiting == [next(r["id"] for r in reminders if r["title"] == "Call mom")]


def test_one_moved_to_another_list_as_its_own_goes_is_that_lists(w: World) -> None:
    rent = next(i for i, r in w.fake.reminders.items() if r["title"] == "Pay rent")
    w.fake.move_to(rent, "Shopping")
    send(w, *there(w, "Shopping"))
    assert status(w) == {"Call mom": "dropped", "Pay rent": "todo", "Milk": "todo"}


def test_a_mac_app_that_never_sent_lists_is_read_as_it_was(tmp_path: Path) -> None:
    w = World(HARNESS, new_app(tmp_path), HARNESS.fake(""))
    w.fake.add("Call mom", "2026-10-22")
    w.connect()
    send(w, [{"id": "r1", "title": "Call mom", "list": "Home"}], [])
    assert status(w) == {"Call mom": "todo"}
    send(w, [], [])
    assert status(w) == {"Call mom": "done"}
