"""The contract every integration keeps (C96, written from what any of them must do, not from how one works): each
check drives Friday through its commands and an integration's fake, and fails with what went wrong. The same checks
run against every integration (test_contract.py) and against connectors broken on purpose
(test_contract_catches.py), so a check that can't catch its bug fails too."""

import json
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

import pytest

from friday.core.items import FieldError
from friday.integrations import sync
from friday.planner.store import load_settings
from tests.commands.helpers import App
from tests.integrations.kit import FakeService, Harness

MON = "2026-10-19"  # new_app's Monday, 09:00 in New York
THU, FRI_5PM = "2026-10-22", "2026-10-23T17:00"


@dataclass
class World:
    h: Harness
    app: App
    fake: FakeService
    source_id: int | None = None
    errors: list[str] = field(default_factory=list)

    def connect(self, arrival: str = "straight", token: str | None = None) -> int:
        out = self.app.do("integration_connect", kind=self.h.kind, token=token or self.h.token, fields=self.h.fields)
        self.source_id = int(out["source"]["id"])
        if arrival != "inbox_first":
            self.app.do("integration_set", id=self.source_id, arrival=arrival)
        return self.source_id

    def sync(self) -> int:
        if hasattr(self.fake, "push"):  # the Mac app sends what it reads first (Apple Reminders)
            self.fake.push(self.app)
        made = sync.sync_all(self.app.conn, load_settings(self.app.conn), self.app.now_utc, asked=True)
        if (s := self.source()) and s["last_error"]:
            self.errors.append(s["last_error"])
        return made

    def send(self) -> int:
        sent = sync.send_writes(self.app.conn, self.app.now_utc)
        if hasattr(self.fake, "deliver"):  # the Mac app does what waits for it
            sent += self.fake.deliver(self.app)
        return sent

    def source(self) -> dict[str, Any] | None:
        found = [s for s in self.app.table("sources") if s["id"] == self.source_id]
        return found[0] if found else None

    def items(self, status: str = "todo") -> list[dict[str, Any]]:
        return [i for i in self.app.table("items") if i["status"] == status]

    def item(self, title: str) -> dict[str, Any]:
        found = [i for i in self.app.do("items") if i["title"] == title]
        assert len(found) == 1, f"{title!r} is in Friday {len(found)} times"
        return found[0]

    def writes(self) -> list[str]:
        return self.fake.writes()

    def bring_in(self, arrival: str = "straight") -> None:
        """Connected and read, what it brought accepted when the first read waits in the Inbox."""
        self.connect(arrival)
        self.sync()
        if arrival == "inbox_first":
            for batch in {s["batch"] for s in self.app.table("suggestions") if s["status"] == "pending"}:
                self.app.do("batch_accept", batch=batch)

    def ticked_off(self) -> list[int]:
        return [c["item_id"] for c in self.app.table("completions")]

    def did(self, command: str, title: str) -> int:
        """A command on the to-do of that title, as you do it; its number, to undo it."""
        found = next(i for i in self.app.table("items") if i["title"] == title)
        out = self.app.full(command, payload={"id": found["id"]}, provisional=False)
        assert out.command_id is not None
        return out.command_id

    def box(self) -> dict[str, Any]:
        """What its box in Settings shows."""
        (found,) = [c for c in self.app.do("integrations") if c["id"] == self.source_id]
        return found

    @contextmanager
    def while_adding(self, nth: int, do: Callable[[], Any]) -> Iterator[None]:
        """`do` happens while the next read is being brought in, once its `nth` to-do is in."""
        adding, count = sync.accept_trusted, 0

        def accept(*args: Any) -> None:
            nonlocal count
            adding(*args)
            count += 1
            if count == nth:
                do()

        sync.accept_trusted = accept
        try:
            yield
        finally:
            sync.accept_trusted = adding

    @contextmanager
    def while_reading(self, do: Callable[[], Any]) -> Iterator[None]:
        """`do` happens while the service is answering the next read: after what it answers was gathered."""
        make = sync.CONNECTORS[self.h.kind]
        reading = make.read

        def read(connector: Any) -> Any:
            found = reading(connector)
            do()
            return found

        make.read = read
        try:
            yield
        finally:
            make.read = reading


# Connecting


def check_a_good_token_connects_and_a_bad_one_is_refused_in_words(w: World) -> None:
    if w.h.on_mac:
        pytest.skip("no token: macOS asks instead")
    with pytest.raises(FieldError) as refused:
        w.connect(token="not-the-token")
    assert w.h.token_word in str(refused.value).lower(), refused.value
    assert w.h.token not in str(refused.value)
    assert not [s for s in w.app.table("sources") if s["kind"] == w.h.kind], "a refused token left a source"
    w.connect()
    assert w.source() and w.source()["enabled"] == 1


# Coming in


def check_each_to_do_comes_in_once_with_its_title_due_and_length(w: World) -> None:
    w.h.add(w.fake, "Write the report", THU, 90)
    w.h.add(w.fake, "Call the landlord", FRI_5PM)
    w.h.add(w.fake, "Someday: learn Rust")
    w.connect()
    w.sync()
    report, call = w.item("Write the report"), w.item("Call the landlord")
    assert report["due"].startswith(THU), report["due"]
    assert call["due"] == (FRI_5PM if w.h.times else f"{FRI_5PM[:10]}T23:59"), call["due"]
    w.item("Someday: learn Rust")
    if w.h.lengths:
        assert report["duration_min"] == 90, report["duration_min"]


def check_an_overdue_task_comes_in_late_but_one_over_a_year_old_stays_out(w: World) -> None:
    """11 Nov, your answer: a to-do app's open task you missed is still yours to do; one years old isn't."""
    w.h.add(w.fake, "Missed last week", "2026-10-12")
    w.h.add(w.fake, "From long ago", "2024-08-11")
    w.connect()
    w.sync()
    if not sync.CONNECTORS[w.h.kind].caps.late_ok:  # a school's missed deadline stays out (Canvas)
        assert "Missed last week" not in [i["title"] for i in w.items()], "a missed deadline came in"
        return
    assert w.item("Missed last week")["due"].startswith("2026-10-12")
    assert "From long ago" not in [i["title"] for i in w.items()], "a two-year-old task came in"


def check_a_plain_title_comes_in_as_the_integration_s_kind_and_a_school_one_as_itself(w: World) -> None:
    """C97: "Book dentist" from a to-do app is a Task (from a tracker a Work task), not a 2-hour Assignment; a title
    that says what it is keeps that."""
    w.h.add(w.fake, "Book dentist", THU)
    w.h.add(w.fake, "Study guide for prelim 2", THU)
    w.connect()
    w.sync()
    kind = sync.CONNECTORS[w.h.kind].caps.kind
    assert w.item("Book dentist")["preset"] == kind, w.item("Book dentist")["preset"]
    assert w.item("Study guide for prelim 2")["preset"] == "Exam prep"


def check_reading_again_with_nothing_changed_makes_nothing_and_sends_nothing(w: World) -> None:
    for n in range(5):
        w.h.add(w.fake, f"Task {n}", THU)
    w.connect()
    w.sync()
    before, kept = len(w.items()), len(w.app.table("raw_inputs"))
    assert w.sync() == 0
    assert w.sync() == 0
    assert len(w.items()) == before == 5, f"{before} then {len(w.items())}: duplicated on reading again"
    again = len(w.app.table("raw_inputs"))
    assert again == kept, f"{kept} kept then {again}: taken for others on reading again"
    assert w.writes() == [], f"reading sent changes: {w.writes()}"


def check_a_change_there_changes_only_what_the_service_owns(w: World) -> None:
    task = w.h.add(w.fake, "Draft", THU, 60)
    w.connect()
    w.sync()
    mine = w.item("Draft")
    w.app.do("edit", id=mine["id"], duration_min=150)  # yours: the length
    w.h.move(w.fake, task, "2026-10-24")
    w.h.rename(w.fake, task, "Draft v2")
    w.sync()
    now = w.item("Draft v2")
    assert now["id"] == mine["id"], "a change there made a new item"
    assert now["due"].startswith("2026-10-24"), now["due"]
    assert now["duration_min"] == 150, f"your length became {now['duration_min']}"


def check_done_there_is_done_here_and_nothing_echoes_back(w: World) -> None:
    task = w.h.add(w.fake, "Pay rent", THU)
    w.connect()
    w.sync()
    w.h.finish(w.fake, task)
    w.sync()
    assert "Pay rent" in [i["title"] for i in w.items("done")], "done there, still open here"
    w.send()
    assert w.writes() == [], f"Friday sent back what came from there: {w.writes()}"


def check_a_read_that_only_finishes_something_says_the_plan_changed(w: World) -> None:
    """23 Dec, the audit: a to-do completed there was done here, but the pass said nothing changed, so the open page
    still showed it and its time stayed booked until something else happened."""
    task = w.h.add(w.fake, "Pay rent", THU)
    w.connect()
    w.sync()
    w.h.finish(w.fake, task)
    assert w.sync() > 0, "done there, and the pass said nothing changed"
    assert w.sync() == 0


def check_opened_again_there_is_open_here_again(w: World) -> None:
    """23 Dec, the audit: ticked there by mistake and unticked, it stayed done here for good, never planned."""
    task = w.h.add(w.fake, "Pay rent", THU)
    w.connect()
    w.sync()
    mine = w.item("Pay rent")["id"]
    w.h.finish(w.fake, task)
    w.sync()
    assert w.items() == []
    w.h.open_again(w.fake, task)
    assert w.sync() > 0
    assert [(i["id"], i["title"]) for i in w.items()] == [(mine, "Pay rent")], "opened again there, still done here"
    w.send()
    assert w.writes() == [], f"Friday sent back what came from there: {w.writes()}"
    w.h.finish(w.fake, task)  # and done there again is done here again
    w.sync()
    assert w.items() == []


def check_one_you_finished_yourself_stays_done_when_it_is_opened_again_there(w: World) -> None:
    """Beside the one above: only what the service finished is opened again by it."""
    if w.h.two_way:
        pytest.skip("its done goes there too: opened again there, it's yours to open again")
    task = w.h.add(w.fake, "Fix the bug", THU)
    w.connect()
    w.sync()
    w.did("done", "Fix the bug")
    w.h.finish(w.fake, task)
    w.sync()
    w.h.open_again(w.fake, task)
    w.sync()
    assert "Fix the bug" in [i["title"] for i in w.items("done")], "you finished it, and the service opened it again"


def check_a_due_taken_away_there_is_taken_away_here(w: World) -> None:
    """23 Dec, the audit: a due removed in the service stayed here, and Friday went on planning toward it."""
    task = w.h.add(w.fake, "Renew passport", THU)
    w.connect()
    w.sync()
    assert w.item("Renew passport")["due"].startswith(THU)
    w.h.move(w.fake, task, None)
    w.sync()
    now = w.item("Renew passport")
    assert now["due"] is None and now["firmness"] != "hard", f"still due {now['due']} ({now['firmness']})"
    w.app.do("edit", id=now["id"], due="2026-10-30T17:00")  # a due of yours, on one that has none there
    w.h.rename(w.fake, task, "Renew my passport")
    w.sync()
    assert w.item("Renew my passport")["due"] == "2026-10-30T17:00", "a new title there took the due you gave it"


# Moved to another list there, or given to someone else: no longer where it was read, and not done


@pytest.mark.parametrize("arrival", ["straight", "inbox_first"])
def check_one_moved_to_another_list_there_is_the_same_open_to_do(w: World, arrival: str) -> None:
    """24 Dec, the audit: these services' ids say the list too, so a task filed from the Inbox into a list was missing
    from the read, and Friday ticked it off for good. Then a done or a reopen went to the list it had left."""
    if w.h.refile is None:
        pytest.skip("its ids don't change with its list")
    task = w.h.add(w.fake, "Lab report", THU)
    w.h.add(w.fake, "Stays put", THU)
    w.bring_in(arrival)
    mine = w.item("Lab report")["id"]
    task = w.h.refile(w.fake, task)
    for _ in range(2):
        w.sync()
        assert w.item("Lab report")["id"] == mine and len(w.items()) == 2, (
            "moved to another list there, ticked off here"
        )
        assert w.ticked_off() == [] and w.app.do("inbox")["suggestions"] == []
    w.did("done", "Lab report")
    w.send()
    assert w.h.is_done(w.fake, task) and w.box()["last_error"] is None, w.box()["last_error"]
    w.sync()
    w.did("reopen", "Lab report")
    w.send()
    assert not w.h.is_done(w.fake, task) and w.box()["last_error"] is None, w.box()["last_error"]
    w.sync()
    assert w.item("Lab report")["id"] == mine
    w.h.finish(w.fake, task)  # and finished in its new list, it's finished here
    w.sync()
    assert mine in w.ticked_off() and [i["title"] for i in w.items()] == ["Stays put"]


def check_one_moved_there_that_you_renamed_here_is_still_the_same(w: World) -> None:
    """Beside the one above: under your own title it isn't told by its looks, so it came in a second time."""
    if w.h.refile is None:
        pytest.skip("its ids don't change with its list")
    task = w.h.add(w.fake, "Lab report", THU)
    w.bring_in()
    mine = w.item("Lab report")["id"]
    w.app.do("edit", id=mine, title="Chem write-up")
    w.h.refile(w.fake, task)
    w.sync()
    assert [i["id"] for i in w.items()] == [mine] and w.ticked_off() == []


def check_two_alike_moved_there_are_not_ticked_off(w: World) -> None:
    """Which became which can't be told when a service gives both new ids; neither was done."""
    if w.h.refile is None:
        pytest.skip("its ids don't change with its list")
    both = [w.h.add(w.fake, "Buy milk", THU) for _ in range(2)]
    w.bring_in()
    here = [i["id"] for i in w.items()]
    both = [w.h.refile(w.fake, task) for task in both]
    for _ in range(2):
        w.sync()
        assert [i["id"] for i in w.items()] == here and w.ticked_off() == []
    w.did("done", "Buy milk")
    w.send()
    assert all(w.h.is_done(w.fake, task) for task in both) and w.box()["last_error"] is None, w.box()["last_error"]


def check_a_tick_waiting_to_go_follows_it_to_its_new_list(w: World) -> None:
    if w.h.refile is None:
        pytest.skip("its ids don't change with its list")
    task = w.h.add(w.fake, "Lab report", THU)
    w.bring_in()
    w.did("done", "Lab report")
    w.fake.fail_next(503)
    w.send()
    task = w.h.refile(w.fake, task)
    w.sync()
    w.send()
    assert w.h.is_done(w.fake, task) and w.box()["last_error"] is None, w.box()["last_error"]


@pytest.mark.parametrize("arrival", ["straight", "inbox_first"])
def check_one_no_longer_yours_there_leaves_your_plan_and_isnt_done(w: World, arrival: str) -> None:
    """24 Dec, the audit: an issue given to a teammate, a card you were taken off, a list you archived: it was missing
    from what's yours, so Friday recorded it as finished by you. Todoist's stayed planned, and ticking it here closed
    the teammate's task."""
    if w.h.give_away is None:
        pytest.skip("nothing there is ever out of its read and still open")
    task = w.h.add(w.fake, "Fix the checkout", THU)
    w.h.add(w.fake, "Still mine", THU)
    w.bring_in(arrival)
    mine = w.item("Fix the checkout")["id"]
    w.h.give_away(w.fake, task)
    assert w.sync() > 0, "it left, and the pass said nothing changed"
    assert w.sync() == 0
    assert [i["title"] for i in w.items()] == ["Still mine"] and w.box()["made"] == 1
    assert w.ticked_off() == [], "someone else's now, and counted as finished by you"
    w.send()
    assert w.writes() == [] and not w.h.is_done(w.fake, task)
    w.h.give_back(w.fake, task)  # yours again: the same to-do, back in the plan
    w.sync()
    assert w.item("Fix the checkout")["id"] == mine and len(w.items()) == 2
    w.h.finish(w.fake, task)
    w.sync()
    assert w.ticked_off() == [mine]


def check_one_waiting_in_the_inbox_goes_when_it_is_no_longer_yours(w: World) -> None:
    if w.h.give_away is None:
        pytest.skip("nothing there is ever out of its read and still open")
    task = w.h.add(w.fake, "Fix the checkout", THU)
    w.connect("inbox")
    w.sync()
    w.h.give_away(w.fake, task)
    w.sync()
    assert w.app.do("inbox")["suggestions"] == [] and w.items() == []
    w.h.give_back(w.fake, task)
    w.sync()
    assert [s["input"]["title"] for s in w.app.do("inbox")["suggestions"]] == ["Fix the checkout"]


@pytest.mark.parametrize("failure", [429, 503])
def check_when_it_cant_say_whether_one_was_finished_nothing_changes(w: World, failure: int) -> None:
    """Asked about one missing from the read, the service was busy: it's asked again at the next read."""
    if w.h.give_away is None or w.h.kind == "todoist":
        pytest.skip("its read says it all")
    tasks = [w.h.add(w.fake, title, THU) for title in ("Finished", "Given away")]
    w.bring_in()
    w.h.finish(w.fake, tasks[0])
    w.h.give_away(w.fake, tasks[1])
    with w.while_reading(lambda: w.fake.fail_next(failure, 2)):
        w.sync()
    w.fake.failures.clear()
    assert len(w.items()) == 2 and w.ticked_off() == [] and w.box()["last_error"] is None
    w.sync()
    assert w.items() == [] and len(w.ticked_off()) == 1


def check_one_deleted_there_is_done_here_as_before(w: World) -> None:
    """Beside those: gone altogether is as good as done (your answer, 10 Nov)."""
    if w.h.on_mac or w.h.kind == "canvas":
        pytest.skip("its fake has nothing to delete")
    task = w.h.add(w.fake, "Old idea", THU)
    w.bring_in()
    delete(w, task)
    w.sync()
    assert w.items() == [] and len(w.ticked_off()) == 1


def delete(w: World, task: str) -> None:
    """Deleted there: gone from the fake; Notion keeps a page in its trash."""
    if w.h.kind == "notion":
        w.fake.pages[task]["in_trash"] = True
        return
    kept = next(v for k in ("tasks", "cards", "issues", "items") if isinstance(v := getattr(w.fake, k, None), dict))
    del kept[task]


# Going back


@pytest.mark.parametrize("when", ["before it went", "after a failed try", "after it went", "after the next read"])
def check_an_undone_done_is_open_in_both_and_stays_open(w: World, when: str) -> None:
    """23 Dec, the audit: Undo opened it here only. The done went out (or had gone) all the same, and the next read
    found it done there and ticked it off here again."""
    if not w.h.two_way or (w.h.on_mac and when == "after a failed try"):
        pytest.skip("read only, or tried by the Mac app")
    task = w.h.add(w.fake, "Send invoice", THU)
    w.connect()
    w.sync()
    did = w.did("done", "Send invoice")
    if when == "after a failed try":
        w.fake.fail_next(503)
    if when != "before it went":
        w.send()
    if when == "after the next read":
        w.sync()
    w.app.do("undo", command_id=did)
    w.send()
    for _ in range(2):
        w.sync()
        assert not w.h.is_done(w.fake, task), "undone here, still done there"
        assert [i["title"] for i in w.items()] == ["Send invoice"], "undone here, then ticked off again by the read"
    if when == "before it went" and not w.h.on_mac:
        assert w.writes() == [], f"nothing had gone out, so there was nothing to take back: {w.writes()}"


def check_an_undone_reopen_is_done_in_both(w: World) -> None:
    if not w.h.two_way:
        pytest.skip("read only")
    task = w.h.add(w.fake, "Send invoice", THU)
    w.connect()
    w.sync()
    w.did("done", "Send invoice")
    w.send()
    opened = w.did("reopen", "Send invoice")
    w.send()
    w.app.do("undo", command_id=opened)
    w.send()
    w.sync()
    assert w.h.is_done(w.fake, task) and w.items() == []
    undone = [c["id"] for c in w.app.table("command_log") if c["command"] == "undo"]
    w.app.do("undo", command_id=undone[-1])  # and the undo undone: open in both
    w.send()
    w.sync()
    assert not w.h.is_done(w.fake, task) and [i["title"] for i in w.items()] == ["Send invoice"]


def check_done_while_offline_is_sent_once_back(w: World) -> None:
    """23 Dec, the audit: each minute offline used up a try; after five the done was never sent, and the first good
    read took away the only words about it."""
    if not w.h.two_way or w.h.on_mac:
        pytest.skip("read only, or not over the internet")
    task = w.h.add(w.fake, "Book flights", THU)
    w.connect()
    w.sync()
    w.did("done", "Book flights")
    w.fake.time_out_next(5)
    w.fake.fail_next(503, 5)
    w.fake.fail_next(429, 5)
    for _ in range(15):
        assert w.send() == 0
    assert not w.h.is_done(w.fake, task)
    assert w.send() == 1 and w.h.is_done(w.fake, task), "back online, never sent"


def check_a_change_it_refuses_stays_said_until_it_is_settled(w: World) -> None:
    """23 Dec, the audit: given up on, the one message about it went with the next good read."""
    if not w.h.two_way or w.h.on_mac:
        pytest.skip("read only, or not over the internet")
    task = w.h.add(w.fake, "Book flights", THU)
    w.h.add(w.fake, "Another", THU)
    w.connect()
    w.sync()
    w.did("done", "Book flights")
    w.fake.fail_next(403, sync.MAX_TRIES)
    for _ in range(sync.MAX_TRIES):
        w.send()
    assert w.send() == 0 and not w.h.is_done(w.fake, task)  # given up: not tried forever
    w.sync()
    said = w.box()["last_error"] or ""
    assert said.startswith("Couldn't mark it done in "), f"after a good read: {said!r}"
    w.h.finish(w.fake, task)  # done there by hand: nothing left to say
    w.sync()
    assert w.box()["last_error"] is None


def check_the_last_choice_wins_when_a_send_fails(w: World) -> None:
    """23 Dec, the audit: a done that failed was tried again after the reopen that followed it had gone."""
    if not w.h.two_way or w.h.on_mac:
        pytest.skip("read only, or not over the internet")
    task = w.h.add(w.fake, "Pay rent", THU)
    w.connect()
    w.sync()
    w.did("done", "Pay rent")
    w.fake.fail_next(503)
    w.send()
    w.did("reopen", "Pay rent")
    w.fake.fail_next(503)
    for _ in range(3):
        w.send()
    w.sync()
    assert not w.h.is_done(w.fake, task) and [i["title"] for i in w.items()] == ["Pay rent"]


def check_opened_again_while_it_is_being_read_it_stays_open(w: World) -> None:
    """23 Dec, the audit: the read had begun with it done there; its end ticked it off here again."""
    if not w.h.two_way:
        pytest.skip("read only")
    task = w.h.add(w.fake, "Pay rent", THU)
    w.connect()
    w.sync()
    w.did("done", "Pay rent")
    w.send()
    with w.while_reading(lambda: w.did("reopen", "Pay rent")):
        w.sync()
    assert [i["title"] for i in w.items()] == ["Pay rent"], "opened again during the read, ticked off by it"
    w.send()
    w.sync()
    assert not w.h.is_done(w.fake, task) and [i["title"] for i in w.items()] == ["Pay rent"]


def check_a_to_do_you_had_already_is_finished_there_too(w: World) -> None:
    """23 Dec, the audit: one Friday knew as the same as yours was done here when done there, not the other way."""
    if not w.h.two_way:
        pytest.skip("read only")
    w.app.do("add", title="Pay rent", due=f"{THU}T17:00")
    task = w.h.add(w.fake, "Pay rent", THU)
    w.connect()
    w.sync()
    assert len(w.items()) == 1, "the same to-do came in twice"
    w.did("done", "Pay rent")
    w.send()
    assert w.h.is_done(w.fake, task), "finished here, still open there"


def check_done_here_goes_back_exactly_once_and_reopen_too(w: World) -> None:
    if not w.h.two_way:
        pytest.skip("read only")
    task = w.h.add(w.fake, "Send invoice", THU)
    w.connect()
    w.sync()
    mine = w.item("Send invoice")
    w.app.do("done", id=mine["id"])
    w.send()
    w.send()
    assert w.h.is_done(w.fake, task), "done here, still open there"
    assert len(w.writes()) == 1, f"sent {w.writes()}"
    w.sync()  # it's done there now: nothing changes back
    w.app.do("reopen", id=mine["id"])
    w.send()
    assert not w.h.is_done(w.fake, task), "opened again here, still done there"
    assert len(w.writes()) == 2, f"sent {w.writes()}"


def check_a_read_only_service_is_sent_nothing(w: World) -> None:
    """GitHub (C106): done or opened again here stays here."""
    if w.h.two_way:
        pytest.skip("both ways")
    task = w.h.add(w.fake, "Fix the bug", THU)
    w.connect()
    w.sync()
    w.app.do("done", id=w.item("Fix the bug")["id"])
    w.send()
    assert w.writes() == [] and not w.h.is_done(w.fake, task), "a read-only service was changed"
    assert w.app.table("source_writes") == [], "a change waits for a service that takes none"
    w.sync()
    assert "Fix the bug" in [i["title"] for i in w.items("done")], "read again, the open issue reopened it here"


def check_a_failed_send_is_kept_and_sent_later_once(w: World) -> None:
    if not w.h.two_way:
        pytest.skip("read only")
    task = w.h.add(w.fake, "Book flights", THU)
    w.connect()
    w.sync()
    w.app.do("done", id=w.item("Book flights")["id"])
    w.fake.fail_next(503)
    w.send()
    assert not w.h.is_done(w.fake, task)
    w.send()
    assert w.h.is_done(w.fake, task), "a failed send was lost"
    assert w.send() == 0


# Going wrong


def check_a_refused_sign_in_asks_for_it_again_and_the_same_connection_goes_on(w: World) -> None:
    """23 Dec, the audit: a token that ran out or was taken back said "press Sign in again" over a box with no such
    button. Disconnecting and connecting again made a second one, and what the first brought never went back."""
    if w.h.on_mac:
        pytest.skip("no token")
    task = w.h.add(w.fake, "Pay rent", THU)
    source = w.connect()
    w.sync()
    assert not w.box()["needs_sign_in"]
    w.fake.fail_next(401)
    w.sync()
    assert w.box()["needs_sign_in"] and w.box()["last_error"], "refused, and its box doesn't ask to sign in again"
    assert w.connect() == source, "signing in again made a second connection"
    assert not w.box()["needs_sign_in"] and w.box()["last_error"] is None
    w.sync()
    assert w.box()["last_error"] is None and [i["title"] for i in w.items()] == ["Pay rent"]
    if w.h.two_way:
        w.did("done", "Pay rent")
        w.send()
        assert w.h.is_done(w.fake, task)


def check_a_failure_that_passes_doesnt_ask_to_sign_in_again(w: World) -> None:
    if w.h.on_mac:
        pytest.skip("no token")
    w.h.add(w.fake, "Pay rent", THU)
    w.connect()
    w.sync()
    for status in (429, 500):
        w.fake.fail_next(status)
        w.sync()
        assert w.box()["last_error"] and not w.box()["needs_sign_in"], status


@pytest.mark.parametrize("pasted", ["••••••••••••", "tökén-with-an-accent"])
def check_a_token_that_cant_be_one_is_refused_in_words(w: World, pasted: str) -> None:
    """23 Dec, the audit: a token copied while it showed as dots was "Something went wrong inside Friday
    (UnicodeEncodeError)"."""
    if w.h.on_mac:
        pytest.skip("no token")
    with pytest.raises(FieldError) as refused:
        w.connect(token=pasted)
    assert pasted not in str(refused.value)
    assert w.app.do("integrations") == []


@pytest.mark.parametrize("failure", ["token", "rate", "down", "timeout"])
def check_a_failure_is_said_in_words_and_loses_nothing(w: World, failure: str) -> None:
    if w.h.on_mac:
        pytest.skip("nothing over the internet")
    for n in range(3):
        w.h.add(w.fake, f"Task {n}", THU)
    w.connect()
    w.sync()
    if failure == "timeout":
        w.fake.time_out_next()
    else:
        w.fake.fail_next({"token": 401, "rate": 429, "down": 500}[failure], headers={"retry-after": "30"})
    w.sync()
    said = (w.source() or {})["last_error"] or ""
    words = {"token": w.h.token_word, "rate": "slow down", "down": "again", "timeout": "in time"}[failure]
    assert words in said.lower(), f"{failure}: said {said!r}"
    assert len(w.items()) == 3, "a failed read lost to-dos"
    w.sync()
    assert not (w.source() or {})["last_error"], "the error stayed after a good read"


def check_a_sign_in_taken_back_asks_you_to_sign_in_never_for_a_token(w: World) -> None:
    """24 Dec, the audit: "make a new one and paste it again" over a Sign in button, with nowhere to paste it."""
    if not hasattr(sync.CONNECTORS[w.h.kind], "provider"):
        pytest.skip("connected by a token, or on the Mac")
    w.h.add(w.fake, "Task", THU)
    w.connect()
    w.sync()
    w.fake.fail_next(401)
    w.sync()
    said = (w.source() or {})["last_error"] or ""
    assert said.endswith("'s sign-in ran out or was taken back: press Sign in again"), said
    assert w.box()["needs_sign_in"] and w.box()["signs_in"]


def check_the_token_is_never_kept_outside_its_secret(w: World) -> None:
    if w.h.on_mac:
        pytest.skip("no token")
    w.h.add(w.fake, "Task", THU)
    w.connect()
    w.sync()
    for status in (401, 429, 500):
        w.fake.fail_next(status)
        w.sync()
    w.app.do("done", id=w.item("Task")["id"])
    w.fake.fail_next(500)
    w.send()
    dump = "\n".join(w.app.conn.iterdump())
    assert w.h.token not in dump, "the token is in the database"
    assert all(w.h.token not in e for e in w.errors), "the token is in an error"


def check_requests_go_only_to_the_service(w: World) -> None:
    if w.h.on_mac:
        assert w.fake.requests == [], "the Mac's Reminders went over the internet"
        return
    w.h.add(w.fake, "Task", THU)
    w.connect()
    w.sync()
    w.app.do("done", id=w.item("Task")["id"])
    w.send()
    hosts = {r.url.host for r in w.fake.requests}
    assert hosts <= getattr(w.fake, "hosts", {w.fake.host}) and w.fake.host in hosts, f"requests went to {hosts}"
    assert all(r.url.scheme == "https" for r in w.fake.requests), "a request wasn't https"


def check_a_thousand_to_dos_come_in_once_and_in_time(w: World) -> None:
    for n in range(1000):
        w.h.add(w.fake, f"Task {n:04}", "2026-11-20")
    w.connect()
    began = time.process_time()  # Friday's own work, not the wait for a busy computer (23 Dec: 65 s beside another run)
    w.sync()
    took = time.process_time() - began
    assert len(w.items()) == 1000, len(w.items())
    assert took < 60, f"the first read took {took:.0f}s"


# Arrival and disconnecting


def check_the_first_read_waits_in_the_inbox_then_new_ones_come_straight_in(w: World) -> None:
    w.h.add(w.fake, "First one", THU)
    w.h.add(w.fake, "Second one", THU)
    w.connect(arrival="inbox_first")
    w.sync()
    assert w.items() == [], "the first read went straight in"
    batch = {s["batch"] for s in w.app.table("suggestions") if s["status"] == "pending"}
    assert len(batch) == 1 and None not in batch, f"not one batch to review together: {batch}"
    w.app.do("batch_accept", batch=batch.pop())
    assert len(w.items()) == 2
    w.h.add(w.fake, "Third one", THU)
    w.sync()
    w.item("Third one")  # straight in


def check_inbox_always_means_every_new_one_waits(w: World) -> None:
    w.h.add(w.fake, "One", THU)
    w.connect(arrival="inbox")
    w.sync()
    assert w.items() == []
    w.app.do("batch_accept", batch=next(s["batch"] for s in w.app.table("suggestions") if s["status"] == "pending"))
    w.h.add(w.fake, "Two", THU)
    w.sync()
    assert [i["title"] for i in w.items()] == ["One"], "a new one went straight in"


@pytest.mark.parametrize("keep", [True, False])
def check_disconnecting_keeps_or_drops_what_it_brought_and_forgets_the_token(w: World, keep: bool) -> None:
    w.h.add(w.fake, "Kept or not", THU)
    source_id = w.connect()
    w.sync()
    assert w.h.on_mac or sync.token_of(source_id), "the token wasn't kept"
    w.app.do("integration_disconnect", id=source_id, keep=keep)
    assert not sync.token_of(source_id), "the token outlived the connection"
    titles = [i["title"] for i in w.items()]
    assert ("Kept or not" in titles) == keep, f"keep={keep}: {titles}"
    asked = len(w.fake.requests)
    w.sync()
    assert len(w.fake.requests) == asked, "a disconnected integration was still read"


def check_connected_again_it_is_the_same_connection(w: World) -> None:
    """23 Dec, the audit: disconnected keeping its to-dos (to replace the token, say) and connected again, it was a
    second "Todoist 2", and one of the kept to-dos ticked off here stayed open there."""
    task = w.h.add(w.fake, "Pay rent", THU)
    source = w.connect()
    w.sync()
    name = w.box()["name"]
    w.app.do("integration_disconnect", id=source, keep=True)
    assert w.connect(arrival="inbox_first") == source and w.box()["name"] == name
    w.sync()
    assert [i["title"] for i in w.items()] == ["Pay rent"], "the kept to-do was finished, or came in twice"
    w.h.add(w.fake, "New one", THU)
    w.sync()
    assert "New one" in [i["title"] for i in w.items()]
    if w.h.two_way:
        w.did("done", "Pay rent")
        w.send()
        assert w.h.is_done(w.fake, task), "kept, connected again, ticked off here: still open there"


@pytest.mark.parametrize("keep", [True, False])
def check_disconnecting_takes_what_waits_in_the_inbox_with_it(w: World, keep: bool) -> None:
    """23 Dec, the audit: its first read still waited in the Inbox after Disconnect, to accept from nowhere."""
    w.h.add(w.fake, "Write essay", THU)
    source = w.connect(arrival="inbox_first")
    w.sync()
    assert len(w.app.do("inbox")["suggestions"]) == 1
    out = w.app.full("integration_disconnect", payload={"id": source, "keep": keep}, provisional=False)
    assert w.app.do("inbox")["suggestions"] == [], "disconnected, and its suggestion still waits"
    w.app.do("undo", command_id=out.command_id)
    assert len(w.app.do("inbox")["suggestions"]) == 1, "undone, and its suggestion didn't come back"
    w.app.do("integration_disconnect", id=source, keep=keep)
    w.connect(arrival="inbox_first")
    w.sync()
    assert len(w.app.do("inbox")["suggestions"]) == 1, "connected again, it wasn't suggested afresh"


def check_removed_with_its_to_dos_and_connected_again_they_are_offered_again(w: World) -> None:
    """24 Dec, the audit: "its to-dos come to your Inbox within the minute", and none came: Friday took what its own
    Disconnect had removed for things you had deleted, and set each aside."""
    w.h.add(w.fake, "Read chapter 4", "2026-11-19")
    w.h.add(w.fake, "Buy paper", None)
    w.bring_in("inbox_first")
    source = w.source_id
    w.app.do("integration_disconnect", id=source, keep=False)
    w.app.now_utc += 10 * 24 * 60
    w.h.add(w.fake, "Since", "2026-11-20")
    assert w.connect("inbox_first") == source
    for _ in range(2):  # the next read, and what else runs meanwhile, leave them there
        w.sync()
        found = {s["input"]["title"] for s in w.app.do("inbox")["suggestions"]}
        assert found == {"Read chapter 4", "Buy paper", "Since"}
    assert w.app.do("inbox")["set_aside"] == []
    for batch in {s["batch"] for s in w.app.table("suggestions") if s["status"] == "pending"}:
        w.app.do("batch_accept", batch=batch)
    assert {i["title"] for i in w.items()} == found


def check_what_you_deleted_yourself_isnt_offered_when_it_is_connected_again(w: World) -> None:
    """Beside the one above: yours stays deleted."""
    w.h.add(w.fake, "Read chapter 4", THU)
    w.h.add(w.fake, "Buy paper", THU)
    w.bring_in()
    w.did("drop", "Buy paper")
    w.app.do("integration_disconnect", id=w.source_id, keep=False)
    w.connect("inbox_first")
    w.sync()
    assert [s["input"]["title"] for s in w.app.do("inbox")["suggestions"]] == ["Read chapter 4"]


def check_disconnected_while_its_to_dos_are_added_the_rest_dont_come(w: World) -> None:
    """24 Dec, the audit: Disconnect and Remove them pressed while a long first read was being added: those not added
    yet still went into the plan, from a service no longer connected, with no button left to remove them."""
    for n in range(6):
        w.h.add(w.fake, f"Task {n}", THU)
    source = w.connect()
    with w.while_adding(3, lambda: w.app.do("integration_disconnect", id=source, keep=False)):
        w.sync()
    assert w.items() == [], f"disconnected, and {len(w.items())} more came in"
    assert w.app.do("inbox")["suggestions"] == [] and w.ticked_off() == []
    assert w.connect() == source  # and the first read is still to come, reviewed as the first
    assert w.box()["reading"]


def check_disconnected_while_it_is_being_read_it_brings_nothing(w: World) -> None:
    w.h.add(w.fake, "Too late", THU)
    source = w.connect()
    with w.while_reading(lambda: w.app.do("integration_disconnect", id=source, keep=True)):
        w.sync()
    assert w.items() == [] and w.app.do("inbox")["suggestions"] == []


def check_undoing_a_disconnect_asks_to_sign_in_again_then_reconnects_the_same(w: World) -> None:
    """24 Nov (the new pipeline tests; your answer, "Ask to sign in again"): disconnecting forgets the token, and Undo
    can't bring a secret back; Undo brings back the connection and what it brought, and the row asks to sign in again.
    Signing in again fills in that same row (not a second one), and it reads again."""
    w.h.add(w.fake, "Brought in", THU)
    source_id = w.connect()
    w.sync()
    gone = w.app.full("integration_disconnect", payload={"id": source_id, "keep": False})
    w.app.do("undo", command_id=gone.command_id)
    [row] = [c for c in w.app.do("integrations") if c["id"] == source_id]
    assert row["needs_sign_in"] == (not w.h.on_mac), f"needs_sign_in {row['needs_sign_in']} after undo"
    assert "Brought in" in [i["title"] for i in w.items()], "undo didn't bring back what it brought"
    if w.h.on_mac:
        return
    again = w.connect()
    assert again == source_id, f"signing in again made a second connection ({again}, not {source_id})"
    [row] = [c for c in w.app.do("integrations") if c["id"] == source_id]
    assert not row["needs_sign_in"]
    w.errors.clear()
    w.sync()
    assert not w.errors, f"after signing in again it didn't read: {w.errors}"
    assert [i["title"] for i in w.items()].count("Brought in") == 1


@pytest.mark.parametrize("since", ["nothing", "opened again"])
def check_undoing_a_disconnect_sends_the_ticks_that_waited(w: World, since: str) -> None:
    """24 Dec, the audit: a tick made offline waited, Disconnect marked it as sent, and Undo left it so: done here,
    open there for good. One you opened again here meanwhile has nothing left to send."""
    if not w.h.two_way:
        pytest.skip("read only")
    task = w.h.add(w.fake, "Pay rent", THU)
    source = w.connect()
    w.sync()
    w.did("done", "Pay rent")
    out = w.app.full("integration_disconnect", payload={"id": source, "keep": True}, provisional=False)
    if since == "opened again":
        w.did("reopen", "Pay rent")
    w.app.do("undo", command_id=out.command_id)
    if not w.h.on_mac:
        assert w.connect() == source
    w.send()
    w.sync()
    assert w.h.is_done(w.fake, task) == (since == "nothing")
    assert len(w.items()) == (since != "nothing") and w.box()["last_error"] is None


def check_until_the_mac_app_is_heard_from_nothing_is_taken_as_done(w: World) -> None:
    """A Mac-fed integration (Apple Reminders) not yet read: no to-do it brought in is marked done for missing."""
    if not w.h.on_mac:
        pytest.skip("fetched, not fed by the Mac app")
    w.h.add(w.fake, "Water the plants", THU)
    w.connect()
    w.sync()
    assert [i["title"] for i in w.items()] == ["Water the plants"]
    w.app.conn.execute("DELETE FROM kv WHERE key = 'mac_reminders'")  # as before the app's first reading
    sync.sync_all(w.app.conn, load_settings(w.app.conn), w.app.now_utc, asked=True)
    assert [i["title"] for i in w.items()] == ["Water the plants"], "done for want of a reading"


CHECKS = {name: fn for name, fn in dict(globals()).items() if name.startswith("check_")}


def run_check(name: str, w: World, **params: Any) -> None:
    CHECKS[name](w, **params)


__all__ = ["CHECKS", "World", "json", "run_check"]
