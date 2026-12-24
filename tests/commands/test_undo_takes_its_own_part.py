"""An undo of a change kept in a row other changes and Friday's own jobs write too takes back its own part (24 Dec, the
audit: "They're different" said of two pairs, or two optional events gone to, and the first's Undo answered "it changed
since. Undo that first"; a category merged came back only until Friday had rated the next event). A part of it changed
again since is still refused. Monday 19 Oct 2026."""

import json
from pathlib import Path
from typing import Any

import pytest

from friday.commands import writer
from friday.commands.rating import keep_ratings
from friday.commands.tokens import agent
from friday.core.items import FieldError
from friday.integrations import sync
from friday.planner.store import kv_get, kv_set, load_settings
from tests.commands.helpers import App, new_app
from tests.commands.test_registry import connected_todoist


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def did(app: App, name: str, /, **payload: Any) -> int:
    return app.full(name, payload=payload, provisional=False).command_id or 0


def kept(app: App, key: str) -> Any:
    return kv_get(app.conn, key, None, 1)


def event(app: App, title: str, day: int, **more: Any) -> int:
    return int(app.do("add", title=title, when="fixed", start=f"2026-10-{day}T18:00", end=f"2026-10-{day}T19:00",
                      **more)["item"]["id"])  # fmt: skip


def categories(app: App) -> list[str]:
    return [c.name for c in load_settings(app.conn, 1)["categories"].categories]


def refused(app: App, command_id: int) -> str:
    with pytest.raises(FieldError) as said:
        app.do("undo", command_id=command_id)
    return str(said.value).removeprefix("command_id: ")


# Black box: two changes side by side, the first undone, then that undo undone.


def test_two_pairs_said_to_be_different(app: App) -> None:
    ids = [app.do("add", title=f"HW {n}", duration_min=60)["item"]["id"] for n in range(4)]
    first = did(app, "not_duplicates", ids=ids[:2])
    did(app, "not_duplicates", ids=ids[2:])
    undone = did(app, "undo", command_id=first)
    assert kept(app, "not_duplicates") == [ids[2:]]
    app.do("undo", command_id=undone)
    assert sorted(kept(app, "not_duplicates")) == [ids[:2], ids[2:]]


@pytest.mark.parametrize("choice", ["going", "through"])
def test_two_events_chosen_one_after_the_other(app: App, choice: str) -> None:
    gym, club = event(app, "Gym", 21), event(app, "Club fair", 22)
    first = did(app, "event_choice", id=gym, choice=choice)
    did(app, "event_choice", id=club, choice=choice)
    undone = did(app, "undo", command_id=first)
    key = {"going": "events_kept", "through": "events_through"}[choice]
    assert kept(app, key) == [club]
    app.do("undo", command_id=undone)
    assert sorted(kept(app, key)) == [gym, club]


def test_and_two_marked_free_in_their_calendar(app: App) -> None:
    talk, fair = event(app, "Talk", 21, free=True), event(app, "Club fair", 22, free=True)
    first = did(app, "event_choice", id=talk, choice="going")
    did(app, "event_choice", id=fair, choice="going")
    app.do("undo", command_id=first)
    assert kept(app, "events_going") == [fair] and kept(app, "events_kept") == [fair]


def test_two_events_whose_time_is_for_a_to_do(app: App) -> None:
    essay = app.do("add", title="Essay", duration_min=120)["item"]["id"]
    first_event, second_event = event(app, "Library", 21), event(app, "Study room", 22)
    first = did(app, "event_hold", id=first_event, task_id=essay)
    did(app, "event_hold", id=second_event, task_id=essay)
    app.do("undo", command_id=first)
    assert kept(app, "event_holds") == {str(second_event): essay}


def test_two_events_you_go_to_and_two_categories_chosen(app: App) -> None:
    gym, club = event(app, "Gym", 21), event(app, "Club fair", 22)
    goes = did(app, "event_going", title="Gym")
    app.do("event_going", title="Club fair")
    app.do("undo", command_id=goes)
    assert kept(app, "events_you_go_to") == ["club fair"]
    names = categories(app)[:2]
    chosen = did(app, "event_category", id=gym, category=names[0])
    app.do("event_category", id=club, category=names[1])
    app.do("undo", command_id=chosen)
    assert list(kept(app, "event_categories").values()) == [names[1]]


def test_a_step_added_to_each_of_two_projects(app: App) -> None:
    paper, robot = (
        app.do("add", title=title, preset="Project", duration_min=600)["item"]["id"] for title in ("Paper", "Robot")
    )
    first = did(app, "add", title="Outline", parent_id=paper, duration_min=60)
    app.do("add", title="Wiring", parent_id=robot, duration_min=60)
    assert set(kept(app, "project_rest")) == {str(paper), str(robot)}
    app.do("undo", command_id=first)
    assert set(kept(app, "project_rest")) == {str(robot)}
    assert [i["title"] for i in app.table("items") if i["parent_id"] == paper] == []


# The same part changed again since: refused, and said as something a person did.


def test_the_same_event_chosen_again_since_is_undone_first(app: App) -> None:
    library, essay, lab = event(app, "Library", 21), *(app.do("add", title=t, duration_min=60)["item"]["id"]
                                                        for t in ("Essay", "Lab"))  # fmt: skip
    first = did(app, "event_hold", id=library, task_id=essay)
    later = did(app, "event_hold", id=library, task_id=lab)
    assert refused(app, first) == "That can't be undone any more: the same thing was changed since. Undo that first"
    app.do("undo", command_id=later)
    app.do("undo", command_id=first)
    assert not kept(app, "event_holds")


def test_and_one_let_go_of_since(app: App) -> None:
    gym = event(app, "Gym", 21)
    first = did(app, "event_keep", id=gym, going=True)
    app.do("event_keep", id=gym, going=False)
    assert "the same thing was changed since" in refused(app, first)


# Friday's own jobs, writing beside you.


def test_a_merged_category_comes_back_after_friday_rated_more_events(app: App) -> None:
    app.do("settings_set", key="categories", value={"categories": [
        {"name": "Clubs", "pattern": "chess", "color": "green"},
        {"name": "Social", "pattern": "party", "color": "pink"}]})  # fmt: skip
    rated = {"chess night": {"category": "Clubs", "score": 3}, "party": {"category": "Social", "score": 4}}
    keep_ratings(app.conn, rated, 1)
    merged = did(app, "category_merge", name="Clubs", into="Social")
    assert kept(app, "event_ratings")["chess night"]["category"] == "Social"
    keep_ratings(app.conn, {"film": {"category": "Social", "score": 2}}, 1)  # the next minute's job
    app.do("undo", command_id=merged)
    assert categories(app) == ["Clubs", "Social"]
    assert kept(app, "event_ratings") == rated | {"film": {"category": "Social", "score": 2}}


def test_one_rated_again_since_keeps_its_new_rating(app: App) -> None:
    app.do("settings_set", key="categories", value={"categories": [
        {"name": "Clubs", "pattern": "chess", "color": "green"},
        {"name": "Social", "pattern": "party", "color": "pink"}]})  # fmt: skip
    keep_ratings(app.conn, {"chess night": {"category": "Clubs", "score": 3}}, 1)
    merged = did(app, "category_merge", name="Clubs", into="Social")
    keep_ratings(app.conn, {"chess night": {"category": "Social", "score": 5}}, 1)
    app.do("undo", command_id=merged)
    assert kept(app, "event_ratings") == {"chess night": {"category": "Social", "score": 5}}


def test_a_token_comes_back_after_another_was_used(app: App) -> None:
    claude, script = (app.do("token_add", name=n, scope="read")["token"] for n in ("claude", "script"))
    removed = did(app, "token_remove", name="script")
    assert agent(app.conn, 1, claude, app.now_utc + 5) == ("claude", "read")
    undone = did(app, "undo", command_id=removed)
    assert agent(app.conn, 1, script, app.now_utc + 6) == ("script", "read")
    assert kept(app, "agent_tokens")["claude"]["last_used"] is not None  # when it was used stays
    app.do("undo", command_id=undone)  # used since it came back: gone again all the same
    assert set(kept(app, "agent_tokens")) == {"claude"}


def test_one_made_again_under_its_name_isnt_replaced(app: App) -> None:
    app.do("token_add", name="script", scope="read")
    removed = did(app, "token_remove", name="script")
    again = app.do("token_add", name="script", scope="read")["token"]
    assert "the same thing was changed since" in refused(app, removed)
    assert agent(app.conn, 1, again, app.now_utc) == ("script", "read")


class Nothing:
    """A to-do service with no to-dos, whose read learned something of a list."""

    caps = sync.CONNECTORS["todoist"].caps
    remember: dict[str, Any] = {"teams": {"list1": False}}

    def read(self) -> list[Any]:
        return []


def test_how_a_services_to_dos_arrive_is_undone_after_it_was_read(app: App) -> None:
    """24 Dec, the audit: "Todoist changed since", when only Friday's first read of it had ended."""
    source = connected_todoist(app)
    was = config(app, source)
    chosen = did(app, "integration_set", id=source, arrival="straight")
    read = next(s for s in app.table("sources") if s["id"] == source)
    sync.sync_source(app.conn, read, Nothing(), load_settings(app.conn, 1), app.now_utc + 1, 1)  # type: ignore[arg-type]
    learned = {k: config(app, source)[k] for k in ("synced", "teams")}
    undone = did(app, "undo", command_id=chosen)
    assert config(app, source) == was | learned  # yours back, and what the read noted kept: not "first" again
    app.do("undo", command_id=undone)
    assert config(app, source) == was | learned | {"arrival": "straight"}


def test_but_a_later_choice_of_yours_is_undone_first(app: App) -> None:
    source = connected_todoist(app)
    chosen = did(app, "integration_set", id=source, arrival="straight")
    app.do("integration_set", id=source, arrival="inbox")
    assert "changed since. Undo that first" in refused(app, chosen)


def config(app: App, source: int) -> dict[str, Any]:
    return dict(json.loads(next(s["config"] for s in app.table("sources") if s["id"] == source)))


# Glass box: the rows written this way are the ones known to.


def test_every_row_several_commands_write_in_is_shared() -> None:
    """A list or a dict of things, each its own: one added to a command later belongs in one of the two."""
    assert {"events_kept", "events_through", "events_going", "events_skipped", "events_you_go_to", "not_duplicates",
            "event_holds_loose", "friday_only_events"} <= set(writer.SHARED)  # fmt: skip
    assert {"project_rest", "series_calendars", "event_holds", "event_ratings", "event_categories",
            "agent_tokens"} <= set(writer.ENTRIES)  # fmt: skip


def test_a_row_written_twice_by_one_command_is_undone_as_one(app: App) -> None:
    gym, club = event(app, "Gym", 21), event(app, "Club fair", 22)
    kv_set(app.conn, "events_through", [gym], 1)
    kv_set(app.conn, "event_holds", {str(gym): 1}, 1)
    first = did(app, "event_choice", id=gym, choice="going")  # out of two rows, into a third
    app.do("event_choice", id=club, choice="through")
    app.do("undo", command_id=first)
    assert sorted(kept(app, "events_through")) == [gym, club]
    assert kept(app, "event_holds") == {str(gym): 1} and not kept(app, "events_kept")
