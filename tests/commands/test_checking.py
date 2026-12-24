"""Checking your tasks: copies of one task found and merged (its time logged kept), told apart, and everything
Friday brought in gone over again. The same event on two calendars makes one task."""

from pathlib import Path

import pytest

from friday.commands.fetching import sync
from friday.core.items import FieldError
from tests.commands.helpers import App, new_app
from tests.sync.test_mac_calendars import SINCE, UNTIL, calendar, mac_event


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def add(app: App, title: str, **fields: object) -> int:
    return int(
        app.do("add", title=title, preset="Assignment", due="2026-10-23T23:59", duration_min=120, **fields)["item"][
            "id"
        ]
    )


def test_copies_are_found_and_one_is_kept_with_the_time_logged_on_the_others(app: App) -> None:
    first, second = add(app, "Psych WA7 draft"), add(app, "psych  WA7 Draft")
    other = add(app, "Math HW9")
    app.do("log", id=second, start="2026-10-19T08:00", end="2026-10-19T08:30")
    out = app.do("duplicates")
    assert [(g["key"], g["keep"], [i["id"] for i in g["items"]]) for g in out["groups"]] == [
        ("psych wa 7 draft", second, [first, second])  # the one with time logged on it
    ]
    said = app.full("duplicates_merge", payload={"groups": [{"keep": first, "drop": [second]}]}, provisional=False)
    assert said.result["message"] == "Removed 1 copy; one of each kept"
    assert app.do("duplicates")["groups"] == []
    kept = app.do("item", id=first)["item"]
    assert kept["done_min"] == 30 and app.do("item", id=second)["item"]["status"] == "dropped"
    assert app.do("item", id=other)["item"]["status"] == "todo"
    app.do("undo", command_id=said.command_id)
    assert len(app.do("duplicates")["groups"]) == 1 and app.do("item", id=second)["item"]["done_min"] == 30


def test_ones_you_say_arent_the_same_stop_being_asked_about(app: App) -> None:
    ids = [add(app, "Reading"), add(app, "Reading")]
    app.do("not_duplicates", ids=ids)
    assert app.do("duplicates")["groups"] == []
    add(app, "Reading")  # a third one is a new question
    assert len(app.do("duplicates")["groups"]) == 1


def test_ones_you_said_arent_the_same_are_never_merged(app: App) -> None:
    """23 Dec, the audit: "They're different", then "Keep one of each" before the list was read again, merged the two
    just kept apart: one left the list, its time logged onto the other."""
    reading, lab = [add(app, "Reading"), add(app, "Reading")], [add(app, "Lab 3"), add(app, "Lab 3")]
    app.do("not_duplicates", ids=reading)
    groups = [{"keep": a, "drop": [b]} for a, b in (reading, lab)]
    assert app.do("duplicates_merge", groups=groups)["message"] == "Removed 1 copy; one of each kept"
    assert [app.do("item", id=i)["item"]["status"] for i in (*reading, *lab)] == ["todo", "todo", "todo", "dropped"]


def test_a_suggestion_asked_about_anyway_doesnt_break_the_check_for_copies(app: App) -> None:
    """29 Oct: copies failed to load ('int' object is not iterable): "Add anyway" kept a suggestion's id under the
    same key as the pairs kept apart. Both are kept now, and an old single id there is read as asked about anyway."""
    from friday.commands.duplicates import restored  # noqa: PLC0415

    ids = [add(app, "Reading"), add(app, "Reading")]
    app.conn.execute("INSERT INTO kv (user_id, key, value) VALUES (1, 'not_duplicates', '[2490]')")  # as it was saved
    assert len(app.do("duplicates")["groups"]) == 1
    app.do("not_duplicates", ids=ids)
    assert app.do("duplicates")["groups"] == []
    assert restored(app.conn, 1) == {2490}
    app.conn.execute("INSERT INTO kv (user_id, key, value) VALUES (1, 'suggestions_restored', '[7]')")
    assert restored(app.conn, 1) == {2490, 7}


def test_going_over_what_friday_brought_in_again(app: App) -> None:
    home = calendar("home", "Home")
    due = [mac_event(f"d{n}", "home", f"PS {n} due", f"2026-10-2{n}T23:59", f"2026-10-2{n}T23:59") for n in (2, 3)]
    app.do("mac_sync", calendars=[home], events=due, since=SINCE, until=UNTIL)
    sync(app.conn, app.now_utc)
    for s in app.do("inbox")["suggestions"]:
        app.do("suggestion_accept", id=s["id"])
    mine = add(app, "Typed by hand")
    assert app.do("to_review") == {"items": [], "sources": {}, "started": False}
    assert app.do("review_again")["message"] == "2 tasks to go over"
    listed = app.do("to_review")
    ids = [i["id"] for i in listed["items"]]
    assert mine not in ids and set(listed["sources"].values()) == {"Home"} and listed["started"]
    app.do("reviewed", ids=ids[:1])
    app.do("reviewed", ids=ids[1:], keep=False)
    assert app.do("to_review")["items"] == [] and app.do("item", id=ids[1])["item"]["status"] == "dropped"
    assert app.do("item", id=ids[0])["item"]["status"] == "todo"


def test_the_same_deadline_on_two_calendars_makes_one_task(app: App) -> None:
    google, icloud = calendar("g", "Gmail"), calendar("i", "Calendar")
    twin = [mac_event(f"{cal}:EVT", cal, "Psych WA7 due", "2026-10-23T23:59", "2026-10-23T23:59") for cal in ("g", "i")]
    app.do("mac_sync", calendars=[google, icloud], events=twin, since=SINCE, until=UNTIL)
    sync(app.conn, app.now_utc)
    assert len([s for s in app.do("inbox")["suggestions"] if s["command"] == "add"]) == 1


def test_a_copy_cant_be_both_kept_and_removed(app: App) -> None:
    first, second = add(app, "Psych WA7 draft"), add(app, "psych WA7 Draft")
    with pytest.raises(FieldError, match="can't be both kept and removed"):
        app.do("duplicates_merge", groups=[{"keep": first, "drop": [first, second]}])


@pytest.mark.parametrize("gone", ["keep", "drop"])
def test_a_copy_thats_gone_is_said_and_nothing_is_merged(app: App, gone: str) -> None:
    """24 Dec, the simulated crowd: merging into one that isn't there broke in the database."""
    first, second, third = (add(app, "Psych WA7 draft") for _ in range(3))
    app.do("log", id=second, start="2026-10-19T08:00", end="2026-10-19T08:30")
    group = {"keep": 987654, "drop": [second]} if gone == "keep" else {"keep": first, "drop": [987654]}
    before = app.table("items"), app.table("progress")
    with pytest.raises(FieldError, match="isn't there any more"):
        app.do("duplicates_merge", groups=[{"keep": first, "drop": [third]}, group])
    assert (app.table("items"), app.table("progress")) == before


def test_a_removed_copys_ties_move_to_the_kept_one_once_and_its_pins_go(app: App) -> None:
    kept, copy = add(app, "Essay draft"), add(app, "essay  draft")
    outline, reading, final, review = add(app, "Outline"), add(app, "Reading"), add(app, "Final"), add(app, "Review")
    app.do("depend", item_id=copy, depends_on_id=outline)  # the copy waits on the outline: moved to the kept one
    app.do("depend", item_id=kept, depends_on_id=reading)
    app.do("depend", item_id=copy, depends_on_id=reading)  # the kept one waits on it already: dropped
    app.do("depend", item_id=final, depends_on_id=copy)  # the final waits on the copy: now on the kept one
    app.do("depend", item_id=review, depends_on_id=kept)
    app.do("depend", item_id=review, depends_on_id=copy)  # waits on the kept one already: dropped
    app.do("depend", item_id=copy, depends_on_id=kept)  # the copy waits on the kept one: nothing waits on itself
    app.do("pin", id=copy, start="2026-10-20T14:00")
    app.do("duplicates_merge", groups=[{"keep": kept, "drop": [copy]}])
    assert [p for p in app.table("pins") if p["item_id"] == copy] == []  # its pin goes with it
    ties = sorted((d["item_id"], d["depends_on_id"]) for d in app.table("dependencies"))
    assert ties == sorted([(kept, outline), (kept, reading), (final, kept), (review, kept)])


def test_the_same_name_for_two_courses_or_two_days_isnt_a_copy(app: App) -> None:
    """20 Nov, a user's notes: "HW 12" (CHEM 2090, due Mon) and "hw 12" (MATH 1920, due Tue) were offered as copies:
    "different tags and due dates would generally imply these are different". One without a tag, or without a due,
    can still be the other's copy (a calendar's copy of a Canvas assignment often has neither)."""

    def task(title: str, **fields: object) -> int:
        return int(app.do("add", title=title, preset="Assignment", duration_min=120, **fields)["item"]["id"])

    chem = task("HW 12", area="CHEM 2090", due="2026-11-23T23:59")
    task("hw 12", area="MATH 1920", due="2026-11-24T23:59")
    assert app.do("duplicates")["groups"] == []
    task("HW 12", area="CHEM 2090", due="2026-11-26T23:59")  # its tag, three days later: the next one
    assert app.do("duplicates")["groups"] == []
    untagged = task("HW 12", due="2026-11-23T00:00")  # a calendar's copy: no tag, its date
    undated = task("Hw 12", area="CHEM 2090")
    groups = app.do("duplicates")["groups"]
    assert [[i["id"] for i in g["items"]] for g in groups] == [[chem, untagged, undated]]


def test_steps_of_two_projects_arent_copies_nor_a_step_of_a_to_do(app: App) -> None:
    """23 Dec, the audit: "Outline" and "Draft" in the History essay and in the Psych essay were offered as copies, and
    "Keep one of each" took a step out of one of them."""
    history, psych = add(app, "History essay"), add(app, "Psych essay")
    steps = [add(app, title, parent_id=p) for p in (history, psych) for title in ("Outline", "Draft")]
    add(app, "Outline")
    assert app.do("duplicates")["groups"] == []
    second = add(app, "outline")  # two loose ones are copies still, without the steps
    [group] = app.do("duplicates")["groups"]
    assert second in {i["id"] for i in group["items"]} and not {i["id"] for i in group["items"]} & set(steps)


def two_courses(app: App) -> tuple[list[int], list[int]]:
    """ "HW 5" twice for each of two courses: each deadline is on two calendars."""
    chem, math = ([add(app, "HW 5", area=tag) for _ in range(2)] for tag in ("CHEM 2090", "MATH 1920"))
    return chem, math


def test_two_sets_of_copies_with_one_title_are_told_apart(app: App) -> None:
    """23 Dec, the audit: both had the key "homework 5", so the Inbox opened the first for either, hid both once one was
    answered, and "Keep one of each" sent both sets with the first's kept one: MATH's homework was gone."""
    chem, math = two_courses(app)
    groups = app.do("duplicates")["groups"]
    assert [[i["id"] for i in g["items"]] for g in groups] == [chem, math]
    keys = [g["key"] for g in groups]
    assert len(set(keys)) == 2 and all(k.startswith("homework 5") for k in keys)
    app.do("duplicates_merge", groups=[{"keep": chem[0], "drop": chem[1:]}])
    assert [g["key"] for g in app.do("duplicates")["groups"]] == keys[1:]  # the other's stays its own once answered


def test_what_isnt_a_copy_of_the_kept_one_is_never_taken_off(app: App) -> None:
    """The same slip from a page open since before: refused whole, with nothing changed."""
    chem, math = two_courses(app)
    with pytest.raises(FieldError, match="isn't a copy of"):
        app.do("duplicates_merge", groups=[{"keep": chem[0], "drop": chem[1:]}, {"keep": chem[0], "drop": math}])
    assert {app.do("item", id=i)["item"]["status"] for i in (*chem, *math)} == {"todo"}


def test_two_kept_apart_stay_two_when_the_others_like_them_change(app: App) -> None:
    """24 Dec, the audit: "They're different" held for exactly that set. One of three done, the other two were copies
    again; a third one added, all three were one task, and "Keep one of each" took off one you'd said to keep."""
    loads = [add(app, "Laundry load") for _ in range(3)]
    app.do("not_duplicates", ids=loads)
    app.do("done", id=loads[2])
    assert app.do("duplicates")["groups"] == []
    said = app.do("duplicates_merge", groups=[{"keep": loads[0], "drop": [loads[1]]}])  # as an older page asks
    assert said["message"] == "Removed 0 copies; one of each kept"
    fourth = add(app, "Laundry load")
    (group,) = app.do("duplicates")["groups"]
    assert [i["id"] for i in group["items"]] == [loads[0], fourth]  # a new question, against one of them
    app.do("duplicates_merge", groups=[{"keep": fourth, "drop": loads[:2]}])  # both of them, from an older page
    assert [app.do("item", id=i)["item"]["status"] for i in (*loads[:2], fourth)] == ["dropped", "todo", "todo"]


def test_a_copy_youre_timing_leaves_the_timer_on_the_kept_one(app: App) -> None:
    """24 Dec, the audit: the timer went on on a task off your list, and its hour was never the kept one's."""
    first, second = add(app, "HW 5"), add(app, "HW 5")
    app.do("start", id=second)
    app.now_utc += 60
    merged = app.full("duplicates_merge", payload={"groups": [{"keep": first, "drop": [second]}]}, provisional=False)
    app.now_utc += 30
    app.do("stop")
    assert [app.do("item", id=i)["item"]["done_min"] for i in (first, second)] == [90, 0]
    assert app.table("timer") == [] and merged.result["message"] == "Removed 1 copy; one of each kept"


def test_undone_the_timer_is_on_the_copy_again(app: App) -> None:
    first, second = add(app, "HW 5"), add(app, "HW 5")
    app.do("start", id=second)
    merged = app.full("duplicates_merge", payload={"groups": [{"keep": first, "drop": [second]}]}, provisional=False)
    app.do("undo", command_id=merged.command_id)
    assert [t["item_id"] for t in app.table("timer")] == [second]


def test_both_timed_the_copys_time_is_kept(app: App) -> None:
    first, second = add(app, "HW 5"), add(app, "HW 5")
    app.do("start", id=first)
    app.do("start", id=second, alongside=True)
    app.now_utc += 60
    app.do("duplicates_merge", groups=[{"keep": first, "drop": [second]}])
    assert [t["item_id"] for t in app.table("timer")] == [first]
    assert app.do("item", id=first)["item"]["done_min"] == 60


def test_taken_off_when_gone_over_again_its_timer_stops(app: App) -> None:
    task = add(app, "HW 5")
    app.do("start", id=task)
    app.now_utc += 45
    app.do("reviewed", ids=[task], keep=False)
    assert app.table("timer") == [] and app.do("item", id=task)["item"]["done_min"] == 45


def test_the_steps_of_a_copy_go_to_the_kept_one(app: App) -> None:
    """24 Dec, the audit: they stayed planned, in a project no longer there, beside the whole of the one kept."""
    paper = {"title": "History paper", "preset": "Assignment", "due": "2026-10-23T23:59", "duration_min": 240}
    first, second = (app.do("add", **paper)["item"]["id"] for _ in range(2))
    outline, draft = (app.do("add", title=t, parent_id=second, duration_min=60)["item"]["id"]
                      for t in ("Outline", "Draft"))  # fmt: skip
    app.do("done", id=outline)
    (group,) = app.do("duplicates")["groups"]
    assert group["keep"] == second  # the one you've worked out
    app.do("duplicates_merge", groups=[{"keep": first, "drop": [second]}])  # you chose the other all the same
    steps = {i["title"]: i for i in app.table("items") if i["parent_id"] == first and i["status"] != "dropped"}
    assert set(steps) == {"Outline", "Draft", "More on History paper"} and steps["Draft"]["id"] == draft
    assert steps["Outline"]["status"] == "done" and steps["More on History paper"]["duration_units"] * 15 == 120
    assert not [i for i in app.table("items") if i["parent_id"] == second and i["status"] != "dropped"]
