"""A calendar link (an ICS feed) read as the calendar has it (23 Dec, the audit), through the sync, from its text.

- A repeat that began before today has its coming times: a term's classes, from a link pasted mid-term, never came in.
- All-day and due repeats repeat, in the time zone they were made in; cancelled events stay out, free ones are free.
- A link whose server stamps the time of each download (Google's private link, Moodle's) hasn't changed for that: every
  suggestion was made anew at each reading, and what you'd answered was asked again, every half hour."""

import hashlib
from pathlib import Path

import pytest

from friday.commands import suggesting
from friday.commands.fetching import sync
from friday.ingest.ics import Proposed
from friday.planner.store import load_settings
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)  # Monday 19 Oct 2026, 9am


@pytest.fixture(params=[True, False], ids=["trusted", "asking"])
def link(request: pytest.FixtureRequest, app: App) -> App:
    """A link whose events go straight in, or one whose events you're asked about: accepted, they're the same."""
    app.do("source_add", name="School", url="https://example.edu/feed.ics", trusted=request.param)
    return app


def component(uid: str, title: str, *lines: str, kind: str = "VEVENT") -> str:
    return "\r\n".join([f"BEGIN:{kind}", f"UID:{uid}", f"SUMMARY:{title}", *lines, f"END:{kind}"])


ZONES = "\r\n".join(
    f"BEGIN:VTIMEZONE\r\nTZID:{name}\r\nBEGIN:STANDARD\r\nDTSTART:19700101T000000\r\nTZOFFSETFROM:{off}\r\n"
    f"TZOFFSETTO:{off}\r\nEND:STANDARD\r\nEND:VTIMEZONE"
    for name, off in (("America/New_York", "-0500"), ("Asia/Tokyo", "+0900"), ("Europe/London", "+0000"))
)


def feed(*components: str) -> str:
    body = "\r\n".join(components)
    return f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//t//EN\r\n{ZONES}\r\n{body}\r\nEND:VCALENDAR\r\n"


def read(app: App, text: str, minutes: int = 0) -> None:
    sync(app.conn, app.now_utc + minutes, fetch=lambda url: text)


def weeks_of(app: App, title: str) -> list[str]:
    """Its times for the coming weeks, as each night's job makes them."""
    for day in ("2026-10-26T09:00", "2026-11-02T09:00", "2026-11-09T09:00"):
        app.at(day).do("materialize")
    return times(app, title)


def accept_all(app: App) -> None:
    for s in app.do("inbox")["suggestions"]:
        app.do("suggestion_accept", id=s["id"])


def times(app: App, title: str) -> list[str]:
    found = [app.do("item", id=i["id"])["item"] for i in app.table("items") if i["status"] == "todo"]
    return sorted((i["start"] or i["due"]) for i in found if i["title"].startswith(title))


NY = "TZID=America/New_York"
LECTURE = component("lec", "CS 1110 Lecture", f"DTSTART;{NY}:20260901T100000", f"DTEND;{NY}:20260901T111500",
                    "RRULE:FREQ=WEEKLY;UNTIL=20261210T150000Z;BYDAY=TU")  # fmt: skip
TALK = component("talk", "Career talk", f"DTSTART;{NY}:20261022T170000", f"DTEND;{NY}:20261022T180000")
TUESDAYS = ["2026-10-20", "2026-10-27"]


# A repeat already under way


def test_a_class_that_began_before_today_has_its_coming_times(link: App) -> None:
    read(link, feed(LECTURE, TALK))
    accept_all(link)
    found = times(link, "CS 1110")
    assert found[:2] == [f"{day}T10:00" for day in TUESDAYS] and all(t > "2026-10-19" for t in found)


def test_the_inbox_shows_its_next_time_and_adds_it_from_its_first(app: App) -> None:
    """The first counts: "15 times" are fifteen from September, not fifteen from now."""
    app.do("source_add", name="School", url="https://example.edu/feed.ics")
    counted = LECTURE.replace("UNTIL=20261210T150000Z", "COUNT=9")  # the ninth: 27 October
    read(app, feed(counted))
    (asked,) = app.do("inbox")["suggestions"]
    assert (asked["input"]["start"], asked["input"]["end"]) == ("2026-10-20T10:00", "2026-10-20T11:15")
    accept_all(app)
    assert times(app, "CS 1110") == [f"{day}T10:00" for day in TUESDAYS]


@pytest.mark.parametrize("ended", ["UNTIL=20261013T235959Z", "COUNT=7", "UNTIL=20261020T235959Z;WKST=MO"])
def test_one_with_no_time_left_doesnt_come_in(link: App, ended: str) -> None:
    text = LECTURE.replace("UNTIL=20261210T150000Z", ended)
    if "20261020" in ended:  # its last time is taken out
        text = text.replace("RRULE", f"EXDATE;{NY}:20261020T100000\r\nRRULE")
    read(link, feed(text, TALK))
    accept_all(link)
    assert times(link, "CS 1110") == [] and times(link, "Career") != []


def test_one_you_have_already_by_its_next_time_isnt_asked(app: App) -> None:
    app.do("add", title="CS 1110 Lecture", preset="Class", start="2026-10-20T10:00", end="2026-10-20T11:15",
           every="tue until 12-10")  # fmt: skip
    app.do("source_add", name="School", url="https://example.edu/feed.ics")
    read(app, feed(LECTURE))
    assert app.do("inbox")["suggestions"] == []


def test_one_left_out_before_comes_in_though_the_link_hasnt_changed(link: App) -> None:
    """Read by a Friday from before: kept, with nothing suggested. What rightly gave nothing stays that way."""
    text = feed(LECTURE, component("old", "Old talk", "DTSTART:20260901T100000Z", "DTEND:20260901T110000Z"))
    read(link, text)
    link.conn.execute("DELETE FROM items")
    link.conn.execute("DELETE FROM series")
    link.conn.execute("DELETE FROM suggestions")
    old_way(link)
    read(link, text, 60)
    accept_all(link)
    assert times(link, "CS 1110")[:1] == ["2026-10-20T10:00"]
    n = len(link.table("suggestions"))
    read(link, text, 120)
    assert len(link.table("suggestions")) == n


def test_a_syllabus_class_that_began_before_today_too(app: App) -> None:
    app.do("document_add", name="Syllabus.txt", content="CS 1110 meets Tue and Thu")
    raw = app.table("raw_inputs")[-1]["id"]
    said = [{"title": "CS 1110 Lecture", "preset": "Class", "start": "2026-08-25T10:00", "end": "2026-08-25T11:15",
             "every": every} for every in ("tue,thu until 12-11", "tue,thu until 10-15")]  # fmt: skip
    proposals = [Proposed("add", f, fixed=True) for f in said]
    assert suggesting.suggest(app.conn, load_settings(app.conn), app.now_utc, 1, raw, proposals, False, "Uploads") == 1
    accept_all(app)
    assert times(app, "CS 1110")[:2] == ["2026-10-20T10:00", "2026-10-22T10:00"]


# All day, due, and elsewhere in the world


def test_all_day_repeats_repeat(link: App) -> None:
    read(link, feed(
        component("b", "Sam's birthday", "DTSTART;VALUE=DATE:19991025", "RRULE:FREQ=YEARLY"),
        component("t", "Trash day", "DTSTART;VALUE=DATE:20261020", "DTEND;VALUE=DATE:20261021",
                  "RRULE:FREQ=WEEKLY;BYDAY=TU;UNTIL=20261117", "EXDATE;VALUE=DATE:20261103"),
        component("t", "Trash day", "RECURRENCE-ID;VALUE=DATE:20261110", "DTSTART;VALUE=DATE:20261111",
                  "DTEND;VALUE=DATE:20261112"),
    ))  # fmt: skip
    accept_all(link)
    assert times(link, "Sam's")[:1] == ["2026-10-25T00:00"]
    found = weeks_of(link, "Trash")
    assert found[:2] == ["2026-10-20T00:00", "2026-10-27T00:00"]
    assert "2026-11-03T00:00" not in found and "2026-11-10T00:00" not in found and "2026-11-11T00:00" in found
    busy = {i["title"]: i["blocks_time"] for i in link.table("items") if i["status"] == "todo"}
    assert not any(busy.values())  # a day, not hours taken


def test_something_due_every_week_is_due_every_week(link: App) -> None:
    due = component("q", "Reading quiz due", f"DTSTART;{NY}:20260904T170000", f"DTEND;{NY}:20260904T170000",
                    "RRULE:FREQ=WEEKLY;UNTIL=20261204T235959Z")  # fmt: skip
    read(link, feed(due))
    accept_all(link)
    found = weeks_of(link, "Reading quiz")
    assert found[0] == "2026-10-23T17:00" and set(found) <= {f"2026-{d}T17:00" for d in (
        "10-23", "10-30", "11-06", "11-13", "11-20", "11-27", "12-04")}  # fmt: skip


def test_a_repeat_that_ends_on_a_date_has_its_last_time(link: App) -> None:
    """24 Dec, the audit: the usual way to write a whole-day repeat's end lost its last homework, and a class its last
    lecture, though Repeating said "until Nov 13"."""
    read(link, feed(
        component("h", "Lab report due", "DTSTART;VALUE=DATE:20261023", "RRULE:FREQ=WEEKLY;UNTIL=20261113"),
        component("l", "CS 2110 Lecture", f"DTSTART;{NY}:20261022T090000", f"DTEND;{NY}:20261022T100000",
                  "RRULE:FREQ=WEEKLY;UNTIL=20261112"),
        component("r", "Reading day", "DTSTART;VALUE=DATE:20261020", "RRULE:FREQ=WEEKLY;UNTIL=20261110"),
    ))  # fmt: skip
    accept_all(link)
    assert {t[:10] for t in weeks_of(link, "Lab report")} == {f"2026-{d}" for d in ("10-23", "10-30", "11-06", "11-13")}
    assert [t[:10] for t in times(link, "CS 2110")] == [f"2026-{d}" for d in ("10-22", "10-29", "11-05", "11-12")]
    assert [t[:10] for t in times(link, "Reading day")] == [f"2026-{d}" for d in ("10-20", "10-27", "11-03", "11-10")]


def weekly(uid: str, title: str, zone: str, start: str, days: str, *more: str) -> str:
    end = f"{start[:9]}{int(start[9:11]) + 1:02}{start[11:]}"
    return component(uid, title, f"DTSTART;TZID={zone}:{start}", f"DTEND;TZID={zone}:{end}",
                     f"RRULE:FREQ=WEEKLY;BYDAY={days}", *more)  # fmt: skip


def test_a_call_in_tokyo_keeps_tokyos_day_and_time(link: App) -> None:
    read(link, feed(weekly("tk", "Tokyo call", "Asia/Tokyo", "20261021T090000", "WE",
                           "EXDATE;TZID=Asia/Tokyo:20261104T090000")))  # fmt: skip
    accept_all(link)
    found = weeks_of(link, "Tokyo")
    assert found[:2] == ["2026-10-20T20:00", "2026-10-27T20:00"]  # Tuesday evening here
    assert "2026-11-03T19:00" not in found and not any(t.endswith("T20:00") and t > "2026-11-01" for t in found)


def test_a_call_in_london_follows_londons_clock(link: App) -> None:
    """London's clocks go back a week before New York's: that week it's an hour later here."""
    read(link, feed(weekly("ld", "London call", "Europe/London", "20261020T150000", "TU")))
    accept_all(link)
    assert times(link, "London")[:2] == ["2026-10-20T10:00", "2026-10-27T11:00"]


def test_one_time_of_a_tokyo_call_moved_isnt_there_twice(link: App) -> None:
    moved = component("tk", "Tokyo call", "RECURRENCE-ID;TZID=Asia/Tokyo:20261028T090000",
                      "DTSTART;TZID=Asia/Tokyo:20261029T090000", "DTEND;TZID=Asia/Tokyo:20261029T100000")  # fmt: skip
    read(link, feed(weekly("tk", "Tokyo call", "Asia/Tokyo", "20261021T090000", "WE"), moved))
    accept_all(link)
    assert times(link, "Tokyo")[:2] == ["2026-10-20T20:00", "2026-10-28T20:00"]


# Cancelled, and free


def test_a_cancelled_event_doesnt_come_in_and_one_here_goes(link: App) -> None:
    off = TALK.replace("END:VEVENT", "STATUS:CANCELLED\r\nEND:VEVENT")
    gone = component("lec", "CS 1110 Lecture", f"RECURRENCE-ID;{NY}:20261020T100000", "STATUS:CANCELLED",
                     f"DTSTART;{NY}:20261020T100000", f"DTEND;{NY}:20261020T111500")  # fmt: skip
    read(link, feed(LECTURE, gone, off))
    accept_all(link)
    assert times(link, "Career") == [] and times(link, "CS 1110")[:1] == ["2026-10-27T10:00"]
    read(link, feed(LECTURE, gone, TALK), 60)  # on after all
    accept_all(link)
    assert times(link, "Career") == ["2026-10-22T17:00"]
    read(link, feed(LECTURE, gone, off), 120)  # and off
    accept_all(link)
    assert times(link, "Career") == []


def test_one_marked_free_leaves_your_time_free(link: App) -> None:
    free = component("ooo", "Out of office", f"DTSTART;{NY}:20261021T090000", f"DTEND;{NY}:20261021T170000",
                     "TRANSP:TRANSPARENT")  # fmt: skip
    read(link, feed(free, TALK.replace("END:VEVENT", "TRANSP:OPAQUE\r\nEND:VEVENT")))
    accept_all(link)
    assert {i["title"]: bool(i["free"]) for i in link.table("items")} == {"Out of office": True, "Career talk": False}


# The time of the download


def stamped(minute: int, *components: str) -> str:
    """The same calendar, downloaded another minute."""
    lines = (f"DTSTAMP:20261019T13{minute:02}00Z\r\nLAST-MODIFIED:20261019T13{minute:02}00Z\r\n"
             f"CREATED:20261019T13{minute:02}00Z\r\nSEQUENCE:{minute}")  # fmt: skip
    return feed(*(c.replace("\r\nSUMMARY", f"\r\n{lines}\r\nSUMMARY") for c in components))


HOMEWORK = component("hw", "HW 5 due", f"DTSTART;{NY}:20261023T235900", f"DTEND;{NY}:20261023T235900")
NEXT_CLUB = component("club", "Chess club", f"DTSTART;{NY}:20261021T190000", f"DTEND;{NY}:20261021T200000",
                      "RRULE:FREQ=WEEKLY")  # fmt: skip


def kept(app: App) -> list[tuple[int, str]]:
    return [(s["id"], s["status"]) for s in app.table("suggestions")]


def test_downloaded_again_nothing_has_changed(link: App, monkeypatch: pytest.MonkeyPatch) -> None:
    sorted_: list[int] = []
    ordinary = suggesting.sort_fresh
    monkeypatch.setattr(suggesting, "sort_fresh", lambda *a, **k: sorted_.append(len(a[2])) or ordinary(*a, **k))
    read(link, stamped(1, HOMEWORK, NEXT_CLUB, TALK))
    before = kept(link)
    assert before
    for minute in (2, 3):
        read(link, stamped(minute, HOMEWORK, NEXT_CLUB, TALK), minute * 30)
        assert kept(link) == before
    accept_all(link)
    before = kept(link)
    read(link, stamped(4, HOMEWORK, NEXT_CLUB, TALK), 150)
    assert kept(link) == before
    assert sorted_ == [3, 0, 0, 0]  # nothing for the AI to sort again, out of the day's fifty calls


def test_a_real_change_is_still_seen(link: App) -> None:
    read(link, stamped(1, TALK))
    accept_all(link)
    read(link, stamped(2, TALK.replace("T17", "T16").replace("T18", "T17")), 60)
    accept_all(link)
    assert times(link, "Career") == ["2026-10-22T16:00"]


def test_what_you_changed_here_stays_through_another_download(link: App) -> None:
    read(link, stamped(1, TALK))
    accept_all(link)
    its = next(i["id"] for i in link.table("items"))
    link.do("edit", id=its, start="2026-10-22T19:00", end="2026-10-22T20:00")
    read(link, stamped(2, TALK), 60)
    assert times(link, "Career") == ["2026-10-22T19:00"] and link.do("inbox")["suggestions"] == []


def old_way(app: App) -> None:
    """As a Friday from before kept them: the hash of the whole text, the time of the download in it."""
    for r in app.table("raw_inputs"):
        digest = hashlib.sha256(r["content"].encode()).hexdigest()
        app.conn.execute("UPDATE raw_inputs SET content_hash = ? WHERE id = ?", [digest, r["id"]])


def test_what_was_kept_the_old_way_isnt_asked_once_more(link: App) -> None:
    read(link, stamped(1, HOMEWORK, NEXT_CLUB, TALK))
    accept_all(link)
    old_way(link)
    before = kept(link)
    read(link, stamped(2, HOMEWORK, NEXT_CLUB, TALK), 60)
    assert kept(link) == before
    old_way(link)
    read(link, stamped(3, HOMEWORK, NEXT_CLUB, TALK.replace("Career talk", "Career talk (moved)")), 90)
    assert len(kept(link)) == len(before) + 1  # what did change is seen


def test_a_repeat_you_took_isnt_a_change_to_itself(app: App) -> None:
    """Only its place changed: that's asked, not that it repeats."""
    app.do("source_add", name="School", url="https://example.edu/feed.ics")
    read(app, feed(NEXT_CLUB))
    accept_all(app)
    app.conn.execute("UPDATE raw_inputs SET content_hash = ''")
    read(app, feed(NEXT_CLUB), 60)
    assert app.do("inbox")["suggestions"] == []
    read(app, feed(NEXT_CLUB.replace("END:VEVENT", "LOCATION:Willard Straight\r\nEND:VEVENT")), 90)
    (asked,) = app.do("inbox")["suggestions"]
    assert (asked["command"], asked["input"]["location"]) == ("edit", "Willard Straight")


def test_a_change_you_turned_down_isnt_asked_again(app: App) -> None:
    app.do("source_add", name="School", url="https://example.edu/feed.ics")
    read(app, feed(HOMEWORK))
    accept_all(app)
    its = next(i["id"] for i in app.table("items"))
    app.do("edit", id=its, due="2026-10-25T23:59")
    later = HOMEWORK.replace("20261023", "20261024").replace("END:VEVENT", "DESCRIPTION:Problems 1 to 4\r\nEND:VEVENT")
    read(app, feed(later), 60)
    (asked,) = app.do("inbox")["suggestions"]
    app.do("suggestion_reject", id=asked["id"])
    for minute, text in ((90, later.replace("4\r", "5\r")), (120, later)):  # the page changes, not what it asks
        read(app, feed(text), minute)
        assert app.do("inbox")["suggestions"] == []
    read(app, feed(later.replace("20261024", "20261026")), 150)  # another due is another question
    (asked,) = app.do("inbox")["suggestions"]
    assert asked["input"]["due"] == "2026-10-26T23:59"


# One time of a repeat, changed after Friday first read it (24 Dec, the audit: only what was changed before that was
# seen, so the old time stayed on the calendar beside the new one, and a cancelled class stayed)


def one_time(*lines: str) -> str:
    return component("lec", "CS 1110 Lecture", f"RECURRENCE-ID;{NY}:20261027T100000", *lines)


MOVED = one_time(f"DTSTART;{NY}:20261028T150000", f"DTEND;{NY}:20261028T161500")
OFF = one_time(f"DTSTART;{NY}:20261027T100000", f"DTEND;{NY}:20261027T111500", "STATUS:CANCELLED")
WHOLE = [f"2026-{day}T10:00" for day in ("10-20", "10-27", "11-03", "11-10")]
WITHOUT = [t for t in WHOLE if "10-27" not in t]


def lectures(app: App) -> list[str]:
    return [t for t in weeks_of(app, "CS 1110") if t < "2026-11-11"]


@pytest.mark.parametrize("stamp", [False, True], ids=["as it was", "stamped anew"])
@pytest.mark.parametrize(("change", "then"), [(MOVED, sorted([*WITHOUT, "2026-10-28T15:00"])), (OFF, WITHOUT)],
                         ids=["moved", "cancelled"])  # fmt: skip
def test_one_time_changed_later_leaves_its_repeat(link: App, change: str, then: list[str], stamp: bool) -> None:
    read(link, stamped(1, LECTURE, TALK) if stamp else feed(LECTURE, TALK))
    accept_all(link)
    read(link, stamped(2, LECTURE, change, TALK) if stamp else feed(LECTURE, change, TALK), 60)
    accept_all(link)
    n = len(link.table("suggestions"))
    read(link, stamped(3, LECTURE, change, TALK) if stamp else feed(LECTURE, change, TALK), 120)
    assert len(link.table("suggestions")) == n  # read again, nothing has changed
    assert lectures(link) == then


@pytest.mark.parametrize("change", [MOVED, OFF], ids=["moved", "cancelled"])
def test_one_time_put_back_there_is_back_in_its_repeat(link: App, change: str) -> None:
    read(link, feed(LECTURE, change, TALK))
    accept_all(link)
    read(link, feed(LECTURE, TALK), 60)
    accept_all(link)
    assert lectures(link) == WHOLE


def test_one_time_changed_asks_once_about_the_repeat(app: App) -> None:
    app.do("source_add", name="School", url="https://example.edu/feed.ics")
    read(app, feed(LECTURE, TALK))
    accept_all(app)
    read(app, feed(LECTURE, OFF, TALK), 60)
    (asked,) = app.do("inbox")["suggestions"]
    assert asked["command"] == "edit" and "20261027T100000" in asked["input"]["every"]


def test_the_list_of_time_zones_is_made_once(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """24 Dec, the audit: made anew for every event of a link, it held the other jobs up on a big one."""
    from friday.ingest import ics

    made: list[int] = []
    ordinary = ics.available_timezones
    monkeypatch.setattr(ics, "available_timezones", lambda: made.append(1) or ordinary())
    app.do("source_add", name="School", url="https://example.edu/feed.ics", trusted=True)
    calls = [weekly(f"tk{n}", f"Tokyo call {n}", "Asia/Tokyo", "20261021T090000", "WE") for n in range(5)]
    read(app, feed(*calls, TALK))
    assert len(made) <= 1 and times(app, "Tokyo call 3")[:1] == ["2026-10-20T20:00"]


# What's due, named (24 Dec, the audit: Moodle's "Lab report 3 is due" came in as "Lab report 3 is")


@pytest.mark.parametrize(("summary", "title"), [
    ("Lab report 3 is due", "Lab report 3"),
    ("Essay is due today", "Essay"),
    ("Essay is due today!", "Essay"),
    ("HW13 due", "HW13"),
    ("Math 1920 HW13 Due", "Math 1920 HW13"),
    ("Due: Problem set 2", "Problem set 2"),
    ("DUE - Problem set 2", "Problem set 2"),
    ("Deadline: housing form", "housing form"),
    ("Housing form deadline", "Housing form"),
    ("Reading due by Friday", "Reading"),
    ("Reading due on Oct 23 at 5pm", "Reading"),
    ("Lab reports are due tomorrow", "Lab reports"),
    ("Essay (due)", "Essay"),
    ("Essay - due 11:59pm", "Essay"),
    ("Books due back at Olin Library", "Books due back at Olin Library"),
    ("Pay what is due to the landlord", "Pay what is due to the landlord"),
    ("Residue due", "Residue"),
    ("Due", "Due"),
    ("Due date for the lease", "Due date for the lease"),
])  # fmt: skip
def test_what_is_due_keeps_its_name(app: App, summary: str, title: str) -> None:
    app.do("source_add", name="School", url="https://example.edu/feed.ics")
    read(app, feed(component("d", summary, f"DTSTART;{NY}:20261023T170000", f"DTEND;{NY}:20261023T170000")))
    assert [s["input"]["title"] for s in app.do("inbox")["suggestions"]] == [title]
