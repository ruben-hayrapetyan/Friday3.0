"""How much work an assignment is, counted from its instructions in Canvas (change 7, 24 Dec, the user's choice: "On
this computer only: Friday counts problems, pages, words and chapters itself. Nothing new is sent"). Most titles say
nothing of the size; the instructions do. Only the count is kept (test_instructions_stay_here.py), and asking for them
never holds up, breaks or repeats itself on the ordinary read of Canvas."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from friday.integrations import sync
from friday.planner.store import kv_set, load_settings
from friday.server import jobs
from tests.integrations.contract import World
from tests.integrations.fake_canvas import HARNESS, FakeCanvas

THE_SET = "<p>Do <b>problems 1–8 and 12</b> of section 4.2.</p><p>Before class, read pp. 188–201. 20 points.</p>"
ITS_SIZE = {"problems": 9, "pages": 14}
ITS_LENGTH = 180  # nine problems at 15 minutes and 14 pages at 3, to the next quarter hour
USUAL = 120  # an Assignment's own length


class Told:
    """The server's hub: what the open pages were told, and how many requests Canvas had had by then."""

    def __init__(self, fake: FakeCanvas):
        self.fake, self.said = fake, []

    def publish(self, event: str) -> None:
        self.said.append((event, len(self.fake.asked())))


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
    fake = FakeCanvas(HARNESS.token)
    monkeypatch.setitem(sync.TRANSPORTS, "canvas", fake.transport)
    from tests.commands.helpers import new_app

    return World(HARNESS, new_app(tmp_path), fake)


def read(w: World, minutes: int = 0) -> list[tuple[str, int]]:
    """Canvas read as the server does it, `minutes` on from the last time; what the open pages were told."""
    w.app.now_utc += minutes
    kv_set(w.app.conn, "integrations_now", True)
    told = Told(w.fake)  # type: ignore[arg-type]
    jobs.sync_integrations(w.app.conn, w.app.now_utc, load_settings(w.app.conn), told, None, Path(), 1)  # type: ignore[arg-type]
    assert w.source()["last_error"] is None, w.source()["last_error"]  # type: ignore[index]
    return told.said


def length(w: World, title: str) -> tuple[int, dict[str, float] | None]:
    """How long it is, and the size it's from; Friday's to decide."""
    found = w.app.do("item", id=w.item(title)["id"])["item"]
    assert found["length_by"] == "friday"
    return found["duration_min"], found["estimate"].get("size")


# ---- its length ----


def test_what_comes_in_is_as_long_as_its_instructions_say(world: World) -> None:
    world.fake.add("PSET 4", "2026-10-22", instructions=THE_SET)
    world.fake.add("PSET 5", "2026-10-29", instructions="<p>Posted on the course website. 20 points.</p>")
    world.fake.add("PSET 6", "2026-10-30")
    world.connect()
    read(world)
    assert length(world, "PSET 4") == (ITS_LENGTH, ITS_SIZE)
    assert length(world, "PSET 5") == length(world, "PSET 6") == (USUAL, None)


def test_the_inbox_says_the_length_it_will_have(world: World) -> None:
    world.fake.add("PSET 4", "2026-10-22", instructions=THE_SET)
    world.connect("inbox_first")
    read(world)
    (waiting,) = world.app.do("inbox")["suggestions"]
    assert waiting["guess_min"] == ITS_LENGTH
    world.app.do("suggestion_accept", id=waiting["id"])
    assert length(world, "PSET 4") == (ITS_LENGTH, ITS_SIZE)
    before = len(world.app.table("command_log"))
    read(world, 10)
    assert len(world.app.table("command_log")) == before, "decided twice"


@pytest.mark.parametrize("kind", ["quiz", "discussion_topic"])
def test_a_graded_discussion_has_its_own_and_a_quizs_questions_are_answered_there(world: World, kind: str) -> None:
    asked = "<p>Read pp. 1–20 first. Then answer 10 questions.</p>"
    world.fake.add("Response 3", "2026-10-22", kind=kind, instructions=asked)
    world.connect()
    read(world)
    size = {"pages": 20} | ({"problems": 10} if kind == "discussion_topic" else {})
    assert length(world, "Response 3")[1] == size


def test_its_own_words_go_before_its_instructions(world: World) -> None:
    world.fake.add("PSET 4, problems 1-2", "2026-10-22", instructions=THE_SET)
    world.connect()
    read(world)
    assert length(world, "PSET 4, problems 1-2")[1] == {"problems": 2}


def test_the_one_you_had_already_has_them_too(world: World) -> None:
    """You added it yourself, and Canvas's is set aside as the same: its instructions are that one's."""
    world.app.do("add", title="Problem set 4", due="2026-10-22T23:59", preset="Assignment")
    world.fake.add("Problem set 4", "2026-10-22", instructions=THE_SET)
    world.connect()
    read(world)
    assert length(world, "Problem set 4") == (ITS_LENGTH, ITS_SIZE)


def test_a_length_of_yours_never_changes(world: World) -> None:
    key = world.fake.add("PSET 4", "2026-10-22", instructions=THE_SET)
    world.connect()
    read(world)
    mine = world.item("PSET 4")["id"]
    world.app.do("edit", id=mine, duration_min=30)
    world.fake.rewrite(key, "<p>Do problems 1–20.</p>")
    read(world, 70)
    now = world.app.do("item", id=mine)
    assert (now["item"]["duration_min"], now["item"]["length_by"]) == (30, "you")
    assert now["guess"]["detail"]["size"] == {"problems": 20}  # what Friday would say
    given_back = world.app.do("edit", id=mine, duration_min=None)["item"]
    assert (given_back["duration_min"], given_back["estimate"]["size"]) == (300, {"problems": 20})


def test_changed_instructions_decide_it_again(world: World) -> None:
    key = world.fake.add("PSET 4", "2026-10-22", instructions=THE_SET)
    world.connect()
    read(world)
    for instructions, now in ((None, (USUAL, None)), ("Do problems 1–20", (300, {"problems": 20}))):
        world.fake.rewrite(key, instructions)
        read(world, 70)
        assert length(world, "PSET 4") == now
    said = [c["actor"] for c in world.app.table("command_log") if c["command"] == "edit"]
    assert said == ["sync:Canvas"] * 3


def test_undone_it_stays_until_the_instructions_change(world: World) -> None:
    key = world.fake.add("PSET 4", "2026-10-22", instructions=THE_SET)
    world.connect()
    read(world)
    decided = max(c["id"] for c in world.app.table("command_log") if c["command"] == "edit")
    world.app.do("undo", command_id=decided)
    for _ in range(3):
        read(world, 70)
        assert length(world, "PSET 4") == (USUAL, None)
    world.fake.touch(key)  # its due, say, not its size
    read(world, 70)
    assert length(world, "PSET 4") == (USUAL, None)
    world.fake.rewrite(key, "Do problems 1–20")
    read(world, 70)
    assert length(world, "PSET 4") == (300, {"problems": 20})


def test_what_you_finish_teaches_by_the_size_its_instructions_said(world: World) -> None:
    """Five problems took an hour and a quarter, four times: twenty take about five hours, not another hour and a
    quarter."""
    for n in range(1, 5):
        world.fake.add(f"PSET {n}", "2026-10-22", instructions="<p>Do problems 1–5.</p>")
    world.fake.add("PSET 8", "2026-10-29", instructions="<p>Do problems 1–20.</p>")
    world.connect()
    read(world)
    for n in range(1, 5):
        world.app.now_utc += 60
        world.app.do("done", id=world.item(f"PSET {n}")["id"], actual_min=75)
    guess = world.app.do("item", id=world.item("PSET 8")["id"])["guess"]
    assert guess["minutes"] >= 240


# ---- asking as little as possible ----


def test_a_course_is_asked_once_and_not_again_while_nothing_changes(world: World) -> None:
    for n in range(120):
        world.fake.add(f"Homework {n}", "2026-10-22", instructions=f"Do {n + 2} problems")
    other = world.fake.add("Essay 1", "2026-10-22", course="ENGL 1105", course_id=302, instructions="Write 5 pages")
    world.connect()
    read(world)
    assert sorted((course, len(ids)) for course, ids in world.fake.asked()) == [(301, 20), (301, 100), (302, 1)]
    for _ in range(12):
        read(world, 10)
    assert len(world.fake.asked()) == 3
    world.fake.rewrite(other, "Write 6 pages")
    read(world, 10)
    assert world.fake.asked()[3:] == [(302, [world.fake.assignment(other)["id"]])]


def test_a_discussion_with_a_reply_a_minute_is_asked_for_once_an_hour(world: World) -> None:
    key = world.fake.add("Response 3", "2026-10-30", kind="discussion_topic", instructions="Write 300 words.")
    world.connect()
    read(world)
    for _ in range(18):  # three hours of it
        world.fake.touch(key)
        read(world, 10)
    assert len(world.fake.asked()) == 1 + 3


def test_with_no_word_of_changes_its_asked_for_once_a_day(world: World) -> None:
    """Canvas's reference doesn't promise when a planner item last changed, though every Canvas says it."""
    key = world.fake.add("PSET 4", "2026-10-30", instructions=THE_SET)
    del world.fake.items[key]["plannable"]["updated_at"]
    world.connect()
    for _ in range(24 * 3):
        read(world, 60)
    assert 3 <= len(world.fake.asked()) <= 4


def test_only_open_ones_are_asked_for(world: World) -> None:
    done = world.fake.add("PSET 3", "2026-10-22", instructions=THE_SET)
    world.fake.items[done]["submissions"]["submitted"] = True
    key = world.fake.add("PSET 4", "2026-10-22", instructions=THE_SET)
    world.fake.add("Ungraded chat", "2026-10-22", kind="discussion_topic")  # no assignment behind it
    world.connect()
    read(world)
    assert world.fake.asked() == [(301, [world.fake.assignment(key)["id"]])]
    world.fake.items[key]["submissions"]["submitted"] = True
    world.fake.touch(key)
    read(world, 70)
    assert len(world.fake.asked()) == 1


# ---- never in the way of the ordinary read ----


def test_the_read_is_told_before_any_instructions_are_asked_for(world: World) -> None:
    """A slow answer to them holds up nothing: the to-dos are in, the page is told, then they're asked for."""
    world.fake.add("PSET 4", "2026-10-22", instructions=THE_SET)
    world.connect()
    assert read(world) == [("items.changed", 0), ("items.changed", 1)]


def test_a_school_that_refuses_a_course_is_asked_again_a_day_later(world: World) -> None:
    world.fake.add("PSET 4", "2026-10-30", instructions=THE_SET)
    world.fake.add("PSET 2", "2026-10-30", course_id=302, instructions="Do problems 1–20")
    world.fake.closed = {301}
    world.connect()
    read(world)
    assert length(world, "PSET 4") == (USUAL, None)
    assert length(world, "PSET 2") == (300, {"problems": 20})
    asked = len(world.fake.asked())
    for _ in range(20):
        read(world, 60)
    assert len(world.fake.asked()) == asked
    world.fake.closed = set()
    read(world, 5 * 60)
    assert length(world, "PSET 4") == (ITS_LENGTH, ITS_SIZE)


def failing(world: World, how: Callable[[httpx.Request], httpx.Response], monkeypatch: pytest.MonkeyPatch) -> None:
    """Canvas's lists of assignments answered `how`; the rest of it well."""
    well = world.fake.respond

    def respond(request: httpx.Request) -> httpx.Response:
        return how(request) if world.fake.path(request).endswith("/assignments") else well(request)

    monkeypatch.setattr(world.fake, "respond", respond)


def slow(request: httpx.Request) -> httpx.Response:
    assert request.extensions["timeout"]["read"] <= 10, "a to-do list's answer may take longer than this one is worth"
    raise httpx.ReadTimeout("no answer", request=request)


OUT = {
    "slow": slow,
    "down": lambda request: httpx.Response(503),
    "asked to slow down": lambda request: httpx.Response(429, headers={"retry-after": "30"}),
}


@pytest.mark.parametrize("how", OUT.values(), ids=OUT)
def test_out_of_reach_nothing_more_is_asked_for_an_hour(
    world: World, monkeypatch: pytest.MonkeyPatch, how: Callable[[httpx.Request], httpx.Response]
) -> None:
    for course in (301, 302, 303):
        world.fake.add(f"PSET {course}", "2026-10-30", course_id=course, instructions=THE_SET)
    with monkeypatch.context() as during:
        failing(world, how, during)
        world.connect()
        for _ in range(5):
            read(world, 10)
        assert len(world.fake.asked()) == 1
        assert length(world, "PSET 302") == (USUAL, None)
    read(world, 60)
    assert length(world, "PSET 302") == (ITS_LENGTH, ITS_SIZE)


ODD: dict[str, Any] = {
    "not a list": {"errors": [{"message": "x"}]},
    "not JSON": b"<html>Service Unavailable</html>",
    "a list of anything": [None, 7, {"id": "x"}, {"id": None, "description": "Do problems 1–8"}, {"description": 4}],
    "a number for text": [{"id": 51001, "description": 12}],
}


@pytest.mark.parametrize("answer", ODD.values(), ids=ODD)
def test_an_odd_answer_counts_nothing_and_breaks_nothing(
    world: World, monkeypatch: pytest.MonkeyPatch, answer: Any
) -> None:
    world.fake.add("PSET 4", "2026-10-30", instructions=THE_SET)
    odd = {"content": answer} if isinstance(answer, bytes) else {"json": answer}
    failing(world, lambda request: httpx.Response(200, **odd), monkeypatch)
    world.connect()
    for _ in range(5):
        read(world, 10)
    assert length(world, "PSET 4") == (USUAL, None)
    assert len(world.fake.asked()) <= 2


def test_one_canvas_no_longer_shows_leaves_the_others_read(world: World) -> None:
    """Canvas refuses a request that names one of them, all of it: the course's list is read whole then, once."""
    world.fake.add("PSET 4", "2026-10-30", instructions=THE_SET)
    hidden = world.fake.add("PSET 5", "2026-10-30", instructions=THE_SET)
    del world.fake.assignments[world.fake.assignment(hidden)["id"]]
    world.connect()
    for _ in range(12):
        read(world, 60)
    assert length(world, "PSET 4") == (ITS_LENGTH, ITS_SIZE)
    assert length(world, "PSET 5") == (USUAL, None)
    assert [len(ids) for _, ids in world.fake.asked()] == [2, 0]


def test_locked_its_read_once_it_opens(world: World) -> None:
    """Locked, Canvas gives none of its instructions; opening it changes no `updated_at`."""
    key = world.fake.add("PSET 4", "2026-10-30", instructions=THE_SET)
    world.fake.lock(key, "2026-10-19T17:00:00Z")  # 1 p.m., four hours on
    world.connect()
    for _ in range(3):
        read(world, 60)
    assert length(world, "PSET 4") == (USUAL, None)
    assert len(world.fake.asked()) == 1
    world.fake.lock(key, None)
    read(world, 60)
    assert length(world, "PSET 4") == (ITS_LENGTH, ITS_SIZE)


def test_disconnected_while_they_were_asked_for_nothing_is_kept(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.fake.add("PSET 4", "2026-10-30", instructions=THE_SET)
    world.connect()
    well = world.fake.course_list

    def meanwhile(request: httpx.Request, course: int) -> httpx.Response:
        world.app.do("integration_disconnect", id=world.source_id)
        return well(request, course)

    monkeypatch.setattr(world.fake, "course_list", meanwhile)
    kv_set(world.app.conn, "integrations_now", True)
    told = Told(world.fake)  # type: ignore[arg-type]
    jobs.sync_integrations(world.app.conn, world.app.now_utc, load_settings(world.app.conn), told, None, Path(), 1)  # type: ignore[arg-type]
    assert [i["duration_units"] for i in world.app.table("items")] == [USUAL // 15]
