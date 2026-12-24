"""A repeat from a calendar link, changed on its Inbox card before it's accepted (24 Dec, the audit). The card shows its
next time, days on from the one kept with it: only its end changed, each time lasted a week and two hours; only its
start, it ended a week before it began. And one that had begun, counted ("10 times"), counted again from your start."""

from pathlib import Path
from typing import Any

import pytest

from friday.core.items import FieldError
from tests.commands.helpers import App, new_app
from tests.sync.test_a_calendar_link_read_right import NY, component, feed, read, weeks_of

CLUB = component("club", "Chess club", f"DTSTART;{NY}:20260908T180000", f"DTEND;{NY}:20260908T190000",
                 "RRULE:FREQ=WEEKLY")  # fmt: skip


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path)  # Monday 19 Oct 2026, 9am
    app.do("source_add", name="Club", url="https://example.edu/feed.ics")
    return app


def spans(app: App, title: str = "Chess") -> list[tuple[str, str]]:
    ids = [i["id"] for i in app.table("items") if i["title"].startswith(title) and i["status"] == "todo"]
    return sorted((i["start"], i["end"]) for i in (app.do("item", id=n)["item"] for n in ids))


def accept(app: App, how: str, **edits: Any) -> None:
    (s,) = app.do("inbox")["suggestions"]
    if how == "batch":
        app.conn.execute("UPDATE suggestions SET batch = 'doc:1' WHERE id = ?", [s["id"]])
        app.do("batch_accept", batch="doc:1", edits=edits)
    else:
        app.do("suggestion_accept", id=s["id"], edits=edits)


@pytest.mark.parametrize("how", ["one", "batch"])
@pytest.mark.parametrize(("edits", "first"), [
    ({"end": "2026-10-27T20:00"}, ("2026-10-27T18:00", "2026-10-27T20:00")),
    ({"start": "2026-10-27T17:30"}, ("2026-10-27T17:30", "2026-10-27T19:00")),
    ({"start": "2026-10-28T17:30", "end": "2026-10-28T19:30"}, ("2026-10-28T17:30", "2026-10-28T19:30")),
    ({"title": "Chess"}, ("2026-10-27T18:00", "2026-10-27T19:00")),
    ({}, ("2026-10-27T18:00", "2026-10-27T19:00")),
])  # fmt: skip
def test_a_time_changed_after_the_card_moved_on(app: App, how: str, edits: dict, first: tuple[str, str]) -> None:
    read(app, feed(CLUB))
    app.at("2026-10-22T09:00")  # Thursday: Tuesday's is over, and the card shows next Tuesday's
    accept(app, how, **edits)
    found = spans(app)
    assert found[0] == first
    lasts = {(a[11:], b[11:], b[:10] == a[:10]) for a, b in found}
    assert lasts == {(first[0][11:], first[1][11:], True)}


@pytest.mark.parametrize("edits", [{"end": "2026-10-20T20:00"}, {"start": "2026-11-04T17:30"}])
def test_a_time_that_leaves_it_ending_before_it_starts_is_refused(app: App, edits: dict) -> None:
    """The page was open while the time shown passed: what it sends is another week's."""
    read(app, feed(CLUB))
    app.at("2026-10-22T09:00")
    with pytest.raises(FieldError, match="after the start|after its start"):
        accept(app, "one", **edits)
    assert app.table("items") == [] and app.table("series") == []


def test_a_repeat_that_ends_before_it_starts_is_refused_wherever_its_made(app: App) -> None:
    when = {"start": "2026-10-20T18:00", "end": "2026-10-20T17:00"}
    with pytest.raises(FieldError):
        app.do("add", title="Chess", when="fixed", every="tue", **when)
    assert app.table("series") == []


LAB = component("lab", "Chem lab", f"DTSTART;{NY}:20260901T100000", f"DTEND;{NY}:20260901T120000",
                "RRULE:FREQ=WEEKLY;COUNT=10")  # fmt: skip


def days(app: App, title: str = "Chem") -> list[str]:
    return [t[5:10] for t in weeks_of(app, title)]


@pytest.mark.parametrize(("edits", "left"), [
    ({}, ["10-20", "10-27", "11-03"]),
    ({"start": "2026-10-20T10:10"}, ["10-20", "10-27", "11-03"]),
    ({"start": "2026-10-21T10:00", "end": "2026-10-21T12:00"}, ["10-21", "10-28", "11-04"]),
])  # fmt: skip
def test_one_begun_keeps_the_times_it_has_left(app: App, edits: dict[str, str], left: list[str]) -> None:
    read(app, feed(LAB))
    accept(app, "one", **edits)
    assert days(app) == left


def test_one_begun_in_another_time_zone_too(app: App) -> None:
    """Counted on Tokyo's clock: Wednesday morning there, Tuesday evening here; the fifth is 17 November."""
    tokyo = "TZID=Asia/Tokyo"
    call = component("tk", "Tokyo call", f"DTSTART;{tokyo}:20260923T090000", f"DTEND;{tokyo}:20260923T100000",
                     "RRULE:FREQ=WEEKLY;COUNT=6")  # fmt: skip
    read(app, feed(call))
    accept(app, "one", start="2026-10-20T20:15")
    assert days(app, "Tokyo") == ["10-20", "10-27"]


def test_a_due_that_repeats_counts_on_too(app: App) -> None:
    due = component("q", "Reading quiz due", f"DTSTART;{NY}:20260904T170000", f"DTEND;{NY}:20260904T170000",
                    "RRULE:FREQ=WEEKLY;COUNT=9")  # fmt: skip
    read(app, feed(due))
    accept(app, "one", due="2026-10-23T18:00")
    assert days(app, "Reading quiz") == ["10-23", "10-30"]
