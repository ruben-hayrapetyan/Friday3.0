"""A calendar's event written another way is the same event: what you changed or deleted of it in Friday stays.

24 Dec, the audit: a reading was compared by its text, times and all. So when the Mac flew to another time zone (every
time came with another offset), or the Mac app began to say whose clock a repeat keeps, every timed event counted as
changed there: on a calendar Friday only reads, the ones you had moved went back to the calendar's times, and a time of
a repeat you had deleted came back. Two readings with the same moments, title, place and free or busy are one now."""

import json
from pathlib import Path
from typing import Any

import pytest

from friday.commands.fetching import sync
from friday.commands.lastread import same_event
from friday.sim.fakes import FakeGoogle, event
from tests.commands.helpers import App, new_app
from tests.sync.test_mac_calendars import calendar, mac_event, post

READ_ONLY = calendar("home", "Home", writable=False)


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def at(offset: str, hours: int, found: dict[str, Any]) -> dict[str, Any]:
    """The same moments as a Mac `hours` west of New York writes them."""
    moved = dict(found)
    for side in ("start", "end"):
        day, clock = found[side][:19].split("T")
        moved[side] = f"{day}T{int(clock[:2]) - hours:02d}{clock[2:]}{offset}"
    return moved


def reading(**repeat: Any) -> list[dict[str, Any]]:
    rule = {"series": "lab", "rule": "FREQ=WEEKLY;BYDAY=TU"} | repeat
    return [
        mac_event("lab@1", "home", "Chem Lab", "2026-10-20T14:00", "2026-10-20T15:00", **rule),
        mac_event("lab@2", "home", "Chem Lab", "2026-10-27T14:00", "2026-10-27T15:00", **rule),
        mac_event("dentist@5", "home", "Dentist", "2026-10-21T14:00", "2026-10-21T15:00"),
    ]


def shown(app: App) -> dict[tuple[str, str], str]:
    return {(i["title"], i["start_utc"][5:16]): i["status"] for i in app.table("items")}


def changed_in_friday(app: App) -> dict[tuple[str, str], str]:
    """The lab of the 27th deleted, the one of the 20th and the dentist moved half an hour."""
    post(app, [READ_ONLY], reading())
    by_start = {i["start_utc"][5:10]: i["id"] for i in app.table("items")}
    app.do("drop", id=by_start["10-27"])
    app.do("edit", id=by_start["10-20"], start="2026-10-20T14:30", end="2026-10-20T16:00")
    app.do("edit", id=by_start["10-21"], start="2026-10-21T14:30", end="2026-10-21T16:00")
    post(app, [READ_ONLY], reading(), minutes_later=5)
    mine = shown(app)
    assert mine == {("Chem Lab", "10-20T18:30"): "todo", ("Dentist", "10-21T18:30"): "todo",
                    ("Chem Lab", "10-27T18:00"): "dropped"}  # fmt: skip
    return mine


NEW_YORK = reading(zone="America/New_York")
WAYS = {
    "whose clock it keeps, said for the first time": NEW_YORK,
    "from Los Angeles": [at("-07:00", 3, e) for e in reading()],
    "from Los Angeles, its clock said too": [at("-07:00", 3, e) for e in NEW_YORK],
    "in UTC": [at("+00:00", -4, e) for e in reading()],
}


@pytest.mark.parametrize("way", WAYS)
def test_what_you_changed_stays_when_only_the_way_its_written_changed(app: App, way: str) -> None:
    mine = changed_in_friday(app)
    post(app, [READ_ONLY], WAYS[way], minutes_later=10)
    assert shown(app) == mine
    post(app, [READ_ONLY], reading(), minutes_later=20)  # and home again
    assert shown(app) == mine
    assert app.do("inbox")["suggestions"] == []


def test_a_change_there_still_comes_in_whichever_way_its_written(app: App) -> None:
    changed_in_friday(app)
    lab, second, dentist = WAYS["from Los Angeles, its clock said too"]
    post(app, [READ_ONLY], [lab | {"title": "Chem Lab, room 210"}, second,
                            dentist | {"start": "2026-10-21T13:00:00-07:00", "end": "2026-10-21T14:00:00-07:00"}],
         minutes_later=10)  # fmt: skip
    now = shown(app)
    assert ("Dentist", "10-21T20:00") in now, now
    assert "Chem Lab, room 210" in {title for title, _ in now}, now


@pytest.mark.parametrize("change", [{"free": True}, {"location": "Baker 200"}])
def test_free_or_busy_and_the_place_are_changes_too(app: App, change: dict[str, Any]) -> None:
    post(app, [READ_ONLY], reading())
    lab, second, dentist = WAYS["from Los Angeles"]
    post(app, [READ_ONLY], [lab, second, dentist | change], minutes_later=5)
    (item,) = [i for i in app.table("items") if i["title"] == "Dentist"]
    assert (item["location"], bool(item["free"])) == (change.get("location"), change.get("free", False))


def test_the_newer_writing_is_kept_so_the_repeat_knows_its_clock(app: App) -> None:
    post(app, [READ_ONLY], reading())
    post(app, [READ_ONLY], NEW_YORK, minutes_later=5)
    kept = [json.loads(r["content"]) for r in app.table("raw_inputs") if r["external_id"] != "dentist"]
    assert [r["start"].get("timeZone") for r in kept] == ["America/New_York"] * 2
    assert {r["status"] for r in app.table("raw_inputs")} == {"extracted"}


def test_google_with_another_time_zone_of_its_own_undoes_nothing_either(app: App) -> None:
    seminar = event("s1", "Seminar", "2026-10-20T14:00", "2026-10-20T15:00")
    google = FakeGoogle({"Classes@group": [seminar]}, roles={"Classes@group": "reader"})
    app.do("settings_set", key="gcal", value={"read": ["Classes"], "trusted": ["Classes"]})
    sync(app.conn, app.now_utc, google=google)
    (mine,) = [i["id"] for i in app.table("items")]
    app.do("edit", id=mine, start="2026-10-20T14:30", end="2026-10-20T16:00")
    vienna = {"start": {"dateTime": "2026-10-20T20:00:00+02:00", "timeZone": "Europe/Vienna"},
              "end": {"dateTime": "2026-10-20T21:00:00+02:00", "timeZone": "Europe/Vienna"}}  # fmt: skip
    google.calendars_by_id["Classes@group"] = [seminar | vienna]
    sync(app.conn, app.now_utc + 30, google=google)
    assert shown(app) == {("Seminar", "10-20T18:30"): "todo"}


def test_the_same_event_by_its_moments() -> None:
    def said(start: dict, end: dict, **more: Any) -> str:
        return json.dumps({"summary": "Lab", "start": start, "end": end} | more)

    ny = said({"dateTime": "2026-10-20T14:00:00-04:00"}, {"dateTime": "2026-10-20T15:00:00-04:00"})
    la = said({"dateTime": "2026-10-20T11:00:00-07:00", "timeZone": "America/Los_Angeles"},
              {"dateTime": "2026-10-20T18:00:00-04:00".replace("18", "15")}, recurrence="FREQ=WEEKLY")  # fmt: skip
    assert same_event(ny, la) and same_event(la, ny)
    assert not same_event(
        ny, said({"dateTime": "2026-10-20T14:00:00-07:00"}, {"dateTime": "2026-10-20T15:00:00-07:00"})
    )
    assert not same_event(ny, said({"date": "2026-10-20"}, {"date": "2026-10-21"}))
    whole = said({"date": "2026-10-20"}, {"date": "2026-10-21"})
    assert same_event(whole, whole) and not same_event(whole, said({"date": "2026-10-20"}, {"date": "2026-10-22"}))
    local = said({"dateTime": "2026-10-20T14:00:00"}, {"dateTime": "2026-10-20T15:00:00"})  # no offset: no moment
    assert same_event(local, local) and not same_event(local, ny)
    for other in (None, "", "a mail's words", "[1]", '{"summary": "Lab"}'):  # not a calendar's event: never the same
        assert not same_event(other, ny) and not same_event(ny, other) and not same_event(other, other)
