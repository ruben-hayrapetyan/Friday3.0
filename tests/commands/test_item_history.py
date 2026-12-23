"""A block's History (`log_list` with an item) is what was done to that to-do or event, and nothing else (23 Dec, the
audit: a break, a repeat or an Inbox suggestion with the same number put "vacation_edit · You" in a to-do's)."""

from pathlib import Path

import pytest

from friday.commands.all import REGISTRY
from friday.commands.queries import NAMES_AN_ITEM
from tests.commands.helpers import App, new_app

# Commands whose `id` is something else's: an area's, a calendar's, a comparison's, a document's, a message's, a meal's…
NOT_AN_ITEM = {
    "area_edit", "calendar_set", "compare_answer", "document_retry", "integration_disconnect", "integration_list_set",
    "integration_set", "mac_written", "mail_retry", "meal_edit", "meal_remove", "nap_edit", "nap_remove",
    "ongoing_delete", "ongoing_set", "phone_forget", "project_archive", "project_delete", "project_set",
    "project_unarchive", "reminder_written", "series_delete", "series_edit", "series_end", "series_resume",
    "series_spacing", "series_stop", "sleep_mark_edit", "sleep_mark_remove", "source_edit", "source_remove",
    "suggestion_accept", "suggestion_reject", "suggestion_restore", "tip_shown", "vacation_delete", "vacation_edit",
}  # fmt: skip


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def history(app: App, item_id: int) -> list[str]:
    return [e["command"] for e in app.do("log_list", item_id=item_id)]


def test_a_breaks_changes_arent_in_the_history_of_the_to_do_with_its_number(app: App) -> None:
    essay = app.do("add", title="Essay", duration_min=60)["item"]["id"]
    trip = app.do("vacation_add", name="Fall break", start="2026-10-21", end="2026-10-23")["vacation"]["id"]
    assert trip == essay  # the first of each, so both are number 1
    app.do("vacation_edit", id=trip, name="Fall trip")
    app.do("edit", id=essay, duration_min=90)
    app.do("done", id=essay)
    app.do("vacation_delete", id=trip)
    assert history(app, essay) == ["done", "edit", "add"]


def test_a_repeats_changes_arent_either(app: App) -> None:
    first = app.do("add", title="Essay", duration_min=60)["item"]["id"]
    app.do("add", text="chem problem set 45m every week /assignment")
    (series,) = (s["id"] for s in app.table("series"))
    assert series == first  # the first of each
    app.do("series_stop", id=series)
    assert history(app, first) == ["add"]


def test_what_names_it_another_way_is_still_there(app: App) -> None:
    draft = app.do("add", title="Draft", duration_min=60)["item"]["id"]
    final = app.do("add", title="Final", duration_min=60)["item"]["id"]
    app.do("depend", item_id=final, depends_on_id=draft)
    assert history(app, draft) == history(app, final) == ["depend", "add"]


def test_every_command_with_an_id_says_whether_its_an_items() -> None:
    """A new command with an `id` goes in one list or the other, or its changes are missing from History, or in the
    wrong one."""
    logged = {n: spec.input_type.model_fields for n, spec in REGISTRY.items() if spec.mutates and spec.logged}
    with_id = {n for n, fields in logged.items() if "id" in fields}
    assert with_id - NAMES_AN_ITEM - NOT_AN_ITEM == set()
    assert not NAMES_AN_ITEM & NOT_AN_ITEM
    assert NAMES_AN_ITEM - set(REGISTRY) == set()
