"""Notion (C101), glass box against its stand-in: which shared databases are to-do lists, what says done in each
(a checkbox, or Notion's Status and its Complete group), which date is the due and which number the length, a range
due at its end, a time in a workspace zone, nothing shared said in words, done and opened again through a Status.
And the sync's own part: a due with an offset or in UTC is put on your clock (Todoist's fixed-zone times too)."""

from pathlib import Path

import pytest

from friday.core.items import FieldError
from friday.integrations import notion, sync
from friday.integrations.base import ConnectorError
from friday.integrations.sync import local_due
from tests.commands.helpers import new_app
from tests.integrations.contract import World
from tests.integrations.fake_notion import HARNESS, ME, SOURCES, STATUS, FakeNotion, notion_date, rich
from tests.integrations.odd import odd


def connector(fake: FakeNotion, lists: dict[str, bool] | None = None) -> notion.Notion:
    return notion.Notion(HARNESS.token, {"lists": lists or {}}, fake.transport)


@pytest.fixture
def fake() -> FakeNotion:
    return FakeNotion(HARNESS.token, shared=("ds-tasks", "ds-projects", "ds-reading"))


def test_only_shared_databases_that_say_done_are_read_each_its_own_way(fake: FakeNotion) -> None:
    lists = {t.name: t for t in connector(fake).lists()}
    assert set(lists) == {"Tasks", "Projects"}  # the reading list has nothing that says done
    tasks, projects = lists["Tasks"], lists["Projects"]
    assert (tasks.title, tasks.done.kind, tasks.due, tasks.length) == ("Name", "checkbox", "Due", ("Estimate (min)", 1))
    assert projects.done == notion.Done("Status", "status", ("Done", "Dropped"), "Not started")
    assert projects.due == "Deadline" and projects.length == ("Hours", 60)  # Deadline over Kickoff, by its name


def test_check_names_the_workspace_and_its_lists_or_says_how_to_share_one(fake: FakeNotion) -> None:
    assert connector(fake).check() == "Maria's Notion, 2 to-do lists: choose which in its box"
    fake.shared = []
    said = connector(fake).check()
    assert said.startswith("Maria's Notion, with no to-do list Friday can see yet") and "Connections" in said
    with pytest.raises(ConnectorError, match="can't see a to-do list") as error:
        connector(fake).read()
    assert error.value.problem == "access"


def test_open_pages_only_with_their_due_length_and_list(fake: FakeNotion) -> None:
    fake.add("Write the report", "2026-10-22", 90)
    done = fake.add("Old thing", "2026-10-01")
    fake.pages[done]["properties"]["Done"]["checkbox"] = True
    fake.add("Ship v2", hours=1.5, date={"start": "2026-10-20", "end": "2026-10-30", "time_zone": None},
             source="ds-projects")  # fmt: skip
    fake.add("Abandoned", "2026-10-25", source="ds-projects", status=3)  # Dropped: in the Complete group
    fake.add("Plan launch", "2026-10-23T17:00", source="ds-projects", status=1)
    found = {r.title: r for r in connector(fake).read()}
    assert set(found) == {"Write the report", "Ship v2", "Plan launch"}
    assert (found["Write the report"].due, found["Write the report"].minutes) == ("2026-10-22", 90)
    assert found["Ship v2"].due == "2026-10-30" and found["Ship v2"].minutes == 90  # a range: due at its end
    assert found["Plan launch"].due == "2026-10-23T17:00-04:00"
    assert found["Plan launch"].notes == "In Notion: Projects" and found["Plan launch"].url.startswith(
        "https://www.notion.so/"
    )


def test_a_time_kept_with_its_zone_is_read_in_that_zone() -> None:
    assert notion.due_of({"start": "2026-11-20T09:00:00.000", "end": None, "time_zone": "Europe/Paris"}) == (
        "2026-11-20T09:00+01:00"
    )
    assert notion.due_of({"start": "2026-11-20T14:00:00.000Z", "end": None}) == "2026-11-20T14:00+00:00"
    assert notion.due_of(None) is None and notion.due_of({"start": None}) is None


def test_done_and_opened_again_through_a_status(fake: FakeNotion) -> None:
    page = fake.add("Plan launch", "2026-10-23", source="ds-projects", status=1)
    connector(fake).write(f"ds-projects/{page}", "done")
    assert fake.pages[page]["properties"]["Status"]["status"]["name"] == "Done"
    connector(fake).write(f"ds-projects/{page}", "reopen")
    assert fake.pages[page]["properties"]["Status"]["status"]["name"] == "Not started"
    assert fake.writes() == [f"PATCH /pages/{page}"] * 2


def test_a_page_deleted_in_notion_since_is_left_alone(fake: FakeNotion) -> None:
    page = fake.add("Gone", "2026-10-23")
    fake.pages[page]["in_trash"] = True
    connector(fake).write(f"ds-tasks/{page}", "done")
    assert fake.writes() == []


def test_a_list_unshared_since_is_said_when_its_page_is_ticked(fake: FakeNotion) -> None:
    page = fake.add("Write", "2026-10-23")
    fake.shared = ["ds-projects"]
    with pytest.raises(ConnectorError):
        connector(fake).write(f"ds-tasks/{page}", "done")


def test_a_personal_tokens_you_is_its_person_and_a_workspace_secret_has_no_one(fake: FakeNotion) -> None:
    person = {"object": "user", "id": "u-person", "type": "person", "person": {"email": "maria@acme.test"}}
    assert notion.Notion(HARNESS.token, {}, odd(fake, "/users/me", person)).my_id() == "u-person"
    assert connector(fake).my_id() == ME  # the bot's owner
    assert connector(FakeNotion(HARNESS.token, personal=False)).my_id() is None


def test_a_list_that_no_longer_says_done_is_said_when_its_page_is_ticked(fake: FakeNotion) -> None:
    page = fake.add("Write", "2026-10-23")
    plain = {"object": "data_source", "id": "ds-tasks", "properties": {"Name": {"id": "title", "type": "title"}}}
    with pytest.raises(ConnectorError, match="no longer has a Done checkbox or a Status") as said:
        notion.Notion(HARNESS.token, {}, odd(fake, "/data_sources/ds-tasks", plain)).write(f"ds-tasks/{page}", "done")
    assert said.value.problem == "answer" and fake.writes() == []


def test_a_number_that_isnt_minutes_or_hours_isnt_a_length() -> None:
    assert notion.length_of({"Points": {"type": "number"}, "Name": {"type": "title"}}) is None
    assert notion.length_of({"Points": {"type": "number"}, "Time (hrs)": {"type": "number"}}) == ("Time (hrs)", 60)


def test_a_status_without_a_to_do_option_can_be_done_but_not_opened_again() -> None:
    d = notion.Done("Stage", "status", ("Shipped",), None)
    assert notion.done_value(d, "done") == {"status": {"name": "Shipped"}}
    with pytest.raises(ConnectorError, match="“Stage” has no To-do option"):
        notion.done_value(d, "reopen")


@pytest.mark.parametrize(("names", "found"), [
    ({"Due date": "date"}, "Due date"), ({"do_date": "date", "Created on": "date"}, "do_date"),
    ({"When": "date"}, "When"), ({"Start": "date", "End": "date"}, None), ({"Anything": "date"}, "Anything"),
])  # fmt: skip
def test_the_due_is_the_date_named_like_one_else_the_only_date(names: dict[str, str], found: str | None) -> None:
    assert notion.named({n: {"type": t} for n, t in names.items()}, "date", notion.DUE_NAMES) == found


def test_a_status_without_a_complete_option_doesnt_make_a_to_do_list() -> None:
    status = {"options": STATUS["options"][:2], "groups": [g | {"option_ids": []} if g["name"] == "Complete" else g
                                                          for g in STATUS["groups"]]}  # fmt: skip
    assert (
        notion.todo_list({"id": "x", "properties": {"T": {"type": "title"}, "S": {"type": "status", "status": status}}})
        is None
    )


def test_notion_is_asked_in_its_current_version_and_nothing_else(fake: FakeNotion) -> None:
    fake.add("Task", notion_date("2026-10-22")["start"])
    connector(fake).read()
    assert {r.headers["notion-version"] for r in fake.requests} == {notion.VERSION}


@pytest.mark.parametrize(("due", "local"), [
    ("2026-10-23T21:00Z", "2026-10-23T17:00"),  # Todoist's fixed-zone time
    ("2026-10-23T17:00-04:00", "2026-10-23T17:00"), ("2026-10-23T23:00+02:00", "2026-10-23T17:00"),
    ("2026-10-23T17:00", "2026-10-23T17:00"), ("2026-10-23", "2026-10-23"), (None, None),
    ("2026-10-23Tnoon", "2026-10-23Tnoon"),  # not a time Friday can read: kept as it came
])  # fmt: skip
def test_a_due_with_an_offset_is_put_on_your_clock(due: str | None, local: str | None) -> None:
    assert local_due(due, "America/New_York") == local


def test_a_page_is_known_with_its_list_so_a_list_switched_off_can_let_go_of_its_own(fake: FakeNotion) -> None:
    page = fake.add("Write", "2026-10-23")
    assert [r.external_id for r in connector(fake).read()] == [f"ds-tasks/{page}"]
    assert connector(fake, {"ds-tasks": False}).read() == []


def test_a_team_list_starts_off_and_then_brings_only_your_pages() -> None:
    fake = FakeNotion(HARNESS.token, shared=("ds-tasks", "ds-team"))
    lists = {t.name: t for t in connector(fake).lists()}
    assert lists["Team board"].people == "Assignee" and lists["Team board"].team and not lists["Tasks"].team
    fake.add("Mine", "2026-10-23", source="ds-team", people=[ME, "u-sam"])
    fake.add("Sam's", "2026-10-23", source="ds-team", people=["u-sam"])
    fake.add("No one's", "2026-10-23", source="ds-team")
    assert connector(fake).read() == []  # off until you switch it on
    assert [r.title for r in connector(fake, {"ds-team": True}).read()] == ["Mine"]


def test_with_an_integration_secret_a_shared_team_list_is_read_whole() -> None:
    """A workspace's integration has no "you" to assign to: you shared that list with it on purpose."""
    fake = FakeNotion(HARNESS.token, shared=("ds-team",), personal=False)
    fake.add("Sam's", "2026-10-23", source="ds-team", people=["u-sam"])
    assert [r.title for r in connector(fake, {"ds-team": True}).read()] == ["Sam's"]


# Black box: the lists in the box, through the commands


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
    fake = FakeNotion(HARNESS.token, shared=("ds-tasks", "ds-projects", "ds-team"))
    monkeypatch.setitem(sync.TRANSPORTS, "notion", fake.transport)
    return World(HARNESS, new_app(tmp_path), fake)


def test_the_box_lists_each_list_with_its_switch_and_what_it_brought(world: World) -> None:
    world.fake.add("Write", "2026-10-22")
    world.fake.add("Plan launch", "2026-10-23", source="ds-projects", status=1)
    world.fake.add("Mine", "2026-10-23", source="ds-team", people=[ME])
    source = world.connect()
    world.sync()
    assert {i["title"] for i in world.items()} == {"Write", "Plan launch"}  # the team's is off until switched on
    assert [c["lists"] for c in world.app.do("integrations")] == [True]
    lists = {t["name"]: t for t in world.app.do("integration_lists", id=source)}
    assert {n: (t["on"], t["team"], t["made"]) for n, t in lists.items()} == {
        "Tasks": (True, False, 1), "Projects": (True, False, 1), "Team board": (False, True, 0),
    }  # fmt: skip
    world.app.do("integration_list_set", id=source, list="ds-team", on=True)
    world.sync()
    assert "Mine" in {i["title"] for i in world.items()}


def test_a_list_switched_off_keeps_its_to_dos_as_they_are_and_never_takes_them_as_done(world: World) -> None:
    world.fake.add("Plan launch", "2026-10-23", source="ds-projects", status=1)
    source = world.connect()
    world.sync()
    world.app.do("integration_list_set", id=source, list="ds-projects", on=False, keep=True)
    world.sync()
    world.sync()
    assert [i["title"] for i in world.items()] == ["Plan launch"], "a list switched off was taken as done"
    world.fake.pages[next(iter(world.fake.pages))]["properties"]["Project"]["title"] = rich("Plan the launch")
    world.app.do("integration_list_set", id=source, list="ds-projects", on=True)
    world.sync()
    assert [i["title"] for i in world.items()] == ["Plan the launch"], "switched back on, not in step again"


def test_a_list_switched_off_can_take_its_to_dos_with_it_and_undo_brings_them_back(world: World) -> None:
    world.fake.add("Plan launch", "2026-10-23", source="ds-projects", status=1)
    world.fake.add("Write", "2026-10-22")
    source = world.connect()
    world.sync()
    out = world.app.full("integration_list_set", payload={"id": source, "list": "ds-projects", "on": False,
                                                          "keep": False}, provisional=False)  # fmt: skip
    world.sync()
    assert [i["title"] for i in world.items()] == ["Write"]
    world.app.do("undo", command_id=out.command_id)
    assert {i["title"] for i in world.items()} == {"Write", "Plan launch"}


def test_a_service_without_lists_has_nothing_to_choose(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.integrations.fake_todoist import HARNESS as TODOIST

    monkeypatch.setitem(sync.TRANSPORTS, "todoist", TODOIST.fake(TODOIST.token).transport)
    out = world.app.do("integration_connect", kind="todoist", token=TODOIST.token)
    assert out["source"]["lists"] is False
    with pytest.raises(FieldError, match="no lists"):
        world.app.do("integration_lists", id=out["source"]["id"])
    with pytest.raises(FieldError, match="no lists"):
        world.app.do("integration_list_set", id=out["source"]["id"], list="x", on=False)


def test_a_status_says_done_before_a_checkbox_that_is_about_something_else() -> None:
    """23 Dec, the audit: a list with a Status and one checkbox, "Important", took Important for done: finishing a
    to-do here ticked Important in Notion, and pages whose Status was Complete came in as open."""
    status = {"type": "status", "status": STATUS}
    title, box = {"type": "title"}, {"type": "checkbox"}
    assert notion.done_of({"T": title, "Important": box, "Status": status}).prop == "Status"  # type: ignore[union-attr]
    assert notion.done_of({"T": title, "Done": box, "Status": status}).prop == "Done"  # type: ignore[union-attr]
    assert notion.done_of({"T": title, "Bought": box}).prop == "Bought"  # type: ignore[union-attr]  # nothing else says it


def test_a_person_column_added_since_doesnt_finish_what_the_list_brought(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """23 Dec, the audit: it made the list a team's, which starts off: no longer read, its to-dos were taken as done."""
    world.fake.add("Write", "2026-10-22")
    source = world.connect()
    world.sync()
    tasks = SOURCES["ds-tasks"]
    column = {"Assignee": {"id": "a9", "type": "people", "people": {}}}
    monkeypatch.setitem(SOURCES, "ds-tasks", tasks | {"properties": tasks["properties"] | column})
    world.sync()
    world.sync()
    assert [i["title"] for i in world.items()] == ["Write"]
    lists = {t["name"]: t["on"] for t in world.app.do("integration_lists", id=source)}
    assert lists["Tasks"] is True, "a list you had on was switched off by a new column"


def test_a_list_unshared_since_leaves_its_to_dos_open(world: World) -> None:
    world.fake.add("Write", "2026-10-22")
    world.fake.add("Plan launch", "2026-10-23", source="ds-projects", status=1)
    world.connect()
    world.sync()
    world.fake.shared.remove("ds-projects")
    world.sync()
    assert {i["title"] for i in world.items()} == {"Write", "Plan launch"}, "not read, so nothing says it was done"


def test_a_list_switched_off_while_notion_is_read_keeps_its_to_dos(world: World) -> None:
    """23 Dec, the audit: the read under way brought them back in step, and the next one, without the list, marked them
    done though they were open in Notion and you had said to keep them."""
    world.fake.add("Write", "2026-10-22")
    world.fake.add("Plan launch", "2026-10-23", source="ds-projects", status=1)
    source = world.connect()
    world.sync()
    off = {"id": source, "list": "ds-projects", "on": False, "keep": True}
    with world.while_reading(lambda: world.app.do("integration_list_set", **off)):
        world.sync()
    world.sync()
    world.sync()
    assert {i["title"] for i in world.items()} == {"Write", "Plan launch"}


def test_a_page_given_to_someone_else_in_a_team_list_leaves_and_isnt_done(world: World) -> None:
    """24 Dec, the audit: a team's list is read for your pages only, so one given to a teammate counted as finished."""
    page = world.fake.add("Mine", "2026-10-23", source="ds-team", people=[ME])
    source = world.connect()
    world.app.do("integration_list_set", id=source, list="ds-team", on=True)
    world.sync()
    mine = world.item("Mine")["id"]
    column = world.fake.pages[page]["properties"]["Assignee"]
    column["people"] = [{"object": "user", "id": "u-sam"}]
    world.sync()
    assert world.items() == [] and world.ticked_off() == [] and world.writes() == []
    column["people"] = [{"object": "user", "id": ME}]
    world.sync()
    assert [i["id"] for i in world.items()] == [mine]


def test_a_page_moved_to_a_list_that_is_off_leaves_and_comes_back_when_it_is_switched_on(world: World) -> None:
    world.fake.add("Write", "2026-10-22")
    page = world.fake.add("Plan launch", "2026-10-23")
    source = world.connect()
    world.app.do("integration_list_set", id=source, list="ds-projects", on=False)
    world.sync()
    mine = world.item("Plan launch")["id"]
    there = world.fake.pages.pop(world.fake.add("Plan launch", "2026-10-23", source="ds-projects"))
    world.fake.pages[page] |= {"parent": there["parent"], "properties": there["properties"]}  # Notion fits it in
    world.sync()
    assert [i["title"] for i in world.items()] == ["Write"] and world.ticked_off() == []
    world.app.do("integration_list_set", id=source, list="ds-projects", on=True)
    world.sync()
    assert world.item("Plan launch")["id"] == mine and world.ticked_off() == []


def test_finished_in_notion_while_its_list_was_off_it_is_finished_here_once_it_is_on(world: World) -> None:
    """24 Dec, the audit: only what was finished after the list was on again was ticked off; the rest stayed open and
    planned for good."""
    rent = world.fake.add("Pay rent", "2026-10-22")
    paint = world.fake.add("Buy paint", "2026-10-23")
    source = world.connect()
    world.sync()
    world.app.do("integration_list_set", id=source, list="ds-tasks", on=False, keep=True)
    world.h.finish(world.fake, rent)
    world.sync()
    assert len(world.items()) == 2 and world.ticked_off() == []
    out = world.app.full("integration_list_set", payload={"id": source, "list": "ds-tasks", "on": True},
                         provisional=False)  # fmt: skip
    world.app.do("undo", command_id=out.command_id)  # off again: still nothing said of it
    world.sync()
    assert len(world.items()) == 2
    world.app.do("integration_list_set", id=source, list="ds-tasks", on=True)
    world.sync()
    assert [i["title"] for i in world.items()] == ["Buy paint"], "finished there while its list was off, still planned"
    world.h.finish(world.fake, paint)
    world.sync()
    assert world.items() == []


def test_a_list_removed_with_its_to_dos_and_switched_on_again_offers_them_again(world: World) -> None:
    """24 Dec, the audit: they were set aside as things you had deleted."""
    world.fake.add("Pay rent", "2026-10-22")
    world.fake.add("Plan launch", "2026-10-23", source="ds-projects", status=1)
    source = world.connect()
    world.sync()
    world.app.do("integration_list_set", id=source, list="ds-tasks", on=False, keep=False)
    world.sync()
    assert [i["title"] for i in world.items()] == ["Plan launch"]
    world.app.do("integration_list_set", id=source, list="ds-tasks", on=True)
    world.sync()
    assert {i["title"] for i in world.items()} == {"Pay rent", "Plan launch"}


def test_a_list_switched_off_while_its_to_dos_are_added_brings_no_more(world: World) -> None:
    """24 Dec, the audit: the rest of a list switched off during a long first read still came in."""
    for n in range(4):
        world.fake.add(f"Task {n}", "2026-10-22")
    source = world.connect()
    off = {"id": source, "list": "ds-tasks", "on": False, "keep": False}
    with world.while_adding(2, lambda: world.app.do("integration_list_set", **off)):
        world.sync()
    world.sync()
    assert world.items() == [] and world.ticked_off() == []
