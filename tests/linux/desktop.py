"""Friday for Linux held to a real desktop's calendars, inside a container (tests/linux/calendars.sh), as the person at
the desktop: events made, changed and deleted with the desktop's own library, as its Calendar app does, and asked of
Friday over HTTP; and the other way, made in Friday and looked for on the desktop and on the CalDAV server behind it.
Run with the system's Python. Says OK or FAIL for each thing held."""

import importlib.util
import json
import os
import signal
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

HOME = Path.home()
ROOT = HOME / ".local/share/friday-app"
DAV = HOME / "dav/kept/collection-root/person"
NY = ZoneInfo("America/New_York")
PORT = 8765

spec = importlib.util.spec_from_file_location("friday_calendars", (ROOT / "current/calendars.py").resolve())
reader = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = reader
spec.loader.exec_module(reader)

TODAY = datetime.now(NY).replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)
MONDAY = TODAY + timedelta(days=7 - TODAY.weekday())  # next week's


def on(days: int, hour: int = 0, minute: int = 0) -> datetime:
    """A time in the week from next Monday, here."""
    return MONDAY + timedelta(days=days, hours=hour, minutes=minute)


def ical(at: datetime) -> str:
    return at.strftime("%Y%m%dT%H%M%S")


def secs(at: datetime) -> int:
    return int(at.replace(tzinfo=NY).timestamp())


# Friday, as its page asks it


def friday(verb: str, **body):
    asks = verb in ("status", "events", "mac_calendars", "mac_writes", "settings", "item", "plan", "phone_snapshot")
    address = f"http://127.0.0.1:{PORT}/api/{'q' if asks else 'c'}/{verb}"
    if asks:
        address += "?" + urllib.parse.urlencode(body)
    request = urllib.request.Request(
        address, None if asks else json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as answer:
            said = json.loads(answer.read())
    except urllib.error.HTTPError as error:
        raise AssertionError(f"{verb}: {error.read().decode()[:500]}") from None
    return said if asks else said["result"]


def reader_context():
    from gi.repository import GLib  # noqa: PLC0415 - once calendars.py has chosen the versions

    return GLib.MainContext.default()


def until(check, what: str, seconds: float = 150):
    end, last = time.monotonic() + seconds, None
    context = reader_context()
    while time.monotonic() < end:
        while context.pending():  # the desktop's news to this script, as a program's own loop takes it
            context.iteration(False)
        try:
            if found := check():
                return found
        except (OSError, AssertionError) as error:
            last = error
        time.sleep(0.5)
    raise AssertionError(f"{what}: it never came ({last})")


def titled(title: str) -> dict | None:
    return next((e for e in friday("events", text=title) if e["title"] == title), None)


def start_friday() -> subprocess.Popen:
    out = (HOME / "server.log").open("a")
    server = subprocess.Popen(
        [str(ROOT / "start.sh")],
        stdout=out,
        stderr=out,
        start_new_session=True,
    )
    until(lambda: friday("status")["server_pid"], "Friday's first answer", 300)
    return server


def readers() -> list[str]:
    ran = subprocess.run(["pgrep", "-f", "calendars.py --port"], capture_output=True, text=True)
    return ran.stdout.split()


# The desktop, as its Calendar app has it


class Person:
    def __init__(self) -> None:
        self.desk = reader.Desktop()
        self.MOD, self.NONE = self.desk.MOD, self.desk.ECal.OperationFlags.NONE

    def client(self, cid: str):
        """A calendar's connection, waited for: the first after the desktop starts takes a while on a busy machine."""
        end = time.monotonic() + 120
        while True:
            try:
                return self.desk.client(self.desk.registry.ref_source(cid))
            except self.desk.GLib.Error:
                if time.monotonic() > end:
                    raise
                time.sleep(1)

    def make(self, cid: str, uid: str, *lines: str) -> None:
        text = "\n".join(["BEGIN:VEVENT", f"UID:{uid}", *lines, "END:VEVENT"])
        self.client(cid).create_object_sync(self.desk.ICal.Component.new_from_string(text), self.NONE, None)

    def edit(self, cid: str, uid: str, change) -> None:
        (comp,) = [c for c in self.desk.components(self.client(cid), uid)]
        change(comp)
        self.client(cid).modify_object_sync(comp, self.MOD.ALL, self.NONE, None)

    def delete(self, cid: str, uid: str) -> None:
        self.client(cid).remove_object_sync(uid, None, self.MOD.ALL, self.NONE, None)

    def seen(self, cid: str, uid: str | None = None) -> list[dict]:
        """What Friday's reader reads of a calendar now."""
        source = self.desk.registry.ref_source(cid)
        since, until_, far = reader.window(time.time())
        found = self.desk.events(source, self.client(cid), since, until_, far)
        return [e for e in found if uid is None or reader.apart(e["id"])[0] == uid]

    def called(self, cid: str, title: str) -> list[dict]:
        return [e for e in self.seen(cid) if e["title"] == title]


def here(e: dict) -> str:
    return e["start"][:16]


def held(what: str, got, want) -> None:
    assert got == want, f"{what}:\n  got  {got}\n  want {want}"


# What's held


def fill(me: Person) -> None:
    NYC = "TZID=America/New_York"
    me.make(
        "work",
        "class@example.com",
        f"DTSTART;{NYC}:{ical(on(-7, 10))}",
        f"DTEND;{NYC}:{ical(on(-7, 11))}",
        "RRULE:FREQ=WEEKLY;BYDAY=MO,WE",
        "SUMMARY:Weekly class",
        "LOCATION:Hall 1",
        "BEGIN:VALARM",
        "ACTION:DISPLAY",
        "DESCRIPTION:x",
        "TRIGGER:-PT15M",
        "END:VALARM",
    )
    me.make(
        "work",
        "break",
        f"DTSTART;VALUE=DATE:{on(3):%Y%m%d}",
        f"DTEND;VALUE=DATE:{on(5):%Y%m%d}",
        "SUMMARY:Retreat",
        "TRANSP:TRANSPARENT",
    )
    me.make(
        "work",
        "moving-out",
        f"DTSTART;VALUE=DATE:{on(4):%Y%m%d}",
        "SUMMARY:Move out",
        *(
            line
            for hours in ("-PT15H", "PT9H")
            for line in ("BEGIN:VALARM", "ACTION:DISPLAY", f"TRIGGER:{hours}", "END:VALARM")
        ),
    )
    me.make(
        "work",
        "paris",
        f"DTSTART;TZID=Europe/Paris:{ical(on(1, 15))}",
        f"DTEND;TZID=Europe/Paris:{ical(on(1, 16))}",
        "SUMMARY:Paris call",
    )
    me.make("work", "dentist", f"DTSTART;{NYC}:{ical(on(2, 14))}", "DURATION:PT45M", "SUMMARY:Dentist")
    me.make(
        "work",
        "invite",
        f"DTSTART;{NYC}:{ical(on(2, 18))}",
        f"DTEND;{NYC}:{ical(on(2, 19))}",
        "SUMMARY:Not going",
        "ORGANIZER:mailto:boss@example.com",
        "ATTENDEE;PARTSTAT=DECLINED:mailto:Person@example.com",
        "ATTENDEE;PARTSTAT=ACCEPTED:mailto:other@example.com",
    )
    me.make(
        "work",
        "off",
        f"DTSTART;{NYC}:{ical(on(2, 20))}",
        f"DTEND;{NYC}:{ical(on(2, 21))}",
        "SUMMARY:Called off",
        "STATUS:CANCELLED",
    )
    far = TODAY.replace(year=TODAY.year + 3, month=6, day=5)
    me.make("work", "wedding", f"DTSTART;VALUE=DATE:{far:%Y%m%d}", "SUMMARY:Wedding")
    me.make(
        "system-calendar", "bday", f"DTSTART;VALUE=DATE:1990{on(4):%m%d}", "RRULE:FREQ=YEARLY", "SUMMARY:Sam's birthday"
    )
    me.make(
        "system-calendar", "floating", f"DTSTART:{ical(on(1, 12))}", f"DTEND:{ical(on(1, 13))}", "SUMMARY:Lunch out"
    )


def test_what_is_read(me: Person) -> None:
    first = me.seen("work", "class@example.com")[0]
    held(
        "a repeat's first time",
        first | {"id": ""},
        {
            "id": "",
            "calendar": "work",
            "title": "Weekly class",
            "all_day": False,
            "free": False,
            "declined": False,
            "alert_min": 15,
            "location": "Hall 1",
            "series": "class@example.com",
            "rule": "FREQ=WEEKLY;BYDAY=MO,WE",
            "series_start": reader.stamp(secs(on(-7, 10))),
            "start": first["start"],
            "end": first["end"],
        },
    )
    times = {here(e) for e in me.seen("work", "class@example.com")}
    assert {f"{on(0, 10):%Y-%m-%dT%H:%M}", f"{on(2, 10):%Y-%m-%dT%H:%M}"} <= times and len(times) > 100, len(times)
    assert all(t.endswith("T10:00") for t in times), "an hour off after the clocks change"
    (retreat,) = me.seen("work", "break")
    held(
        "whole days",
        (retreat["all_day"], retreat["start"], retreat["end"], retreat["free"], retreat["alert_min"]),
        (True, f"{on(3):%Y-%m-%d}", f"{on(5):%Y-%m-%d}", True, None),
    )
    # 24 Dec, the audit: it read midnight
    held("9am on the day itself", [e["alert_min"] for e in me.seen("work", "moving-out")], [-540])
    (paris,) = me.seen("work", "paris")
    at = on(1, 15).replace(tzinfo=ZoneInfo("Europe/Paris")).astimezone(NY)
    held("another time zone's", here(paris), f"{at:%Y-%m-%dT%H:%M}")
    (dentist,) = me.seen("work", "dentist")
    held("a length for its end", dentist["end"][:16], f"{on(2, 14, 45):%Y-%m-%dT%H:%M}")
    held("one you declined", [e["declined"] for e in me.seen("work", "invite")], [True])
    held("one called off", me.seen("work", "off"), [])
    held("one three years on", [e["start"][5:] for e in me.seen("work", "wedding")], ["06-05"])
    (birthday,) = me.seen("system-calendar", "bday")
    held(
        "a birthday",
        (birthday["start"], birthday["rule"], birthday["series_start"][:4]),
        (f"{on(4):%Y-%m-%d}", "FREQ=YEARLY", "1990"),
    )
    held(
        "no zone at all: here",
        [here(e) for e in me.seen("system-calendar", "floating")],
        [f"{on(1, 12):%Y-%m-%dT%H:%M}"],
    )


def test_they_reach_friday(me: Person) -> None:
    until(lambda: friday("status")["desktop_calendars"] == "reading", "the reader's word")
    listed = {c["name"]: c for c in until(lambda: friday("mac_calendars"), "its calendars")}
    assert {"Work", "Family", "Personal"} <= set(listed), listed
    assert listed["Work"]["on"] and listed["Work"]["writable"] and listed["Personal"]["on"], listed["Work"]
    birthdays = [c for c in listed.values() if "irthday" in c["name"]]
    assert birthdays and not birthdays[0]["on"], birthdays  # as the Mac app leaves them off
    dentist = until(lambda: titled("Dentist"), "the dentist on Friday's plan")
    held(
        "in Friday",
        (dentist["start"], dentist["end"], dentist["calendar"]),
        (f"{on(2, 14):%Y-%m-%dT%H:%M}", f"{on(2, 14, 45):%Y-%m-%dT%H:%M}", "Work"),
    )
    assert titled("Weekly class")["start"].endswith("T10:00") and titled("Lunch out") and not titled("Called off")


def test_a_change_on_the_desktop_reaches_friday(me: Person) -> None:
    before = titled("Dentist")["id"]

    def later(comp) -> None:
        me.desk.place(me.client("work"), comp, False, secs(on(2, 15)), secs(on(2, 16)))

    me.edit("work", "dentist", later)
    until(lambda: titled("Dentist")["start"] == f"{on(2, 15):%Y-%m-%dT%H:%M}", "the dentist an hour later in Friday")
    assert titled("Dentist")["id"] == before, "taken for another event"
    me.make("family", "new", f"DTSTART;TZID=America/New_York:{ical(on(3, 18))}", "DURATION:PT1H", "SUMMARY:Recital")
    until(lambda: titled("Recital"), "a new event in Friday")
    me.delete("family", "new")
    until(lambda: titled("Recital") is None, "a deleted event gone from Friday")


def test_fridays_events_reach_the_desktop_and_its_server(me: Person) -> None:
    made = friday(
        "add",
        title="Study group",
        when="fixed",
        start=f"{on(3, 16):%Y-%m-%dT%H:%M}",
        end=f"{on(3, 17):%Y-%m-%dT%H:%M}",
        calendar="work",
        location="Library",
    )["item"]
    until(lambda: me.called("work", "Study group"), "Friday's event on the desktop")
    (event,) = me.called("work", "Study group")
    held(
        "as Friday made it",
        (here(event), event["end"][:16], event["location"]),
        (f"{on(3, 16):%Y-%m-%dT%H:%M}", f"{on(3, 17):%Y-%m-%dT%H:%M}", "Library"),
    )
    kept = [p.read_text() for p in (DAV / "work").glob("*.ics") if "Study group" in p.read_text()]
    assert len(kept) == 1 and "America/New_York" in kept[0], kept  # on the server, in this time zone
    until(lambda: friday("mac_writes") == [], "Friday has the answer")
    friday(
        "edit",
        id=made["id"],
        start=f"{on(4, 9):%Y-%m-%dT%H:%M}",
        end=f"{on(4, 10):%Y-%m-%dT%H:%M}",
        title="Study group (Olin)",
    )
    until(
        lambda: [here(e) for e in me.called("work", "Study group (Olin)")] == [f"{on(4, 9):%Y-%m-%dT%H:%M}"],
        "Friday's change on the desktop",
    )
    held("the same event, moved", me.called("work", "Study group"), [])
    time.sleep(75)  # the next readings: still one event here, the same one
    held("still the one", (titled("Study group (Olin)") or {}).get("id"), made["id"])
    friday("drop", id=made["id"])
    until(lambda: not me.called("work", "Study group (Olin)"), "deleted in Friday, gone from the desktop")


def test_one_time_of_a_repeat_changed_in_friday(me: Person) -> None:
    one = next(i for i in friday("events", text="Weekly class"))
    day_ = one["start"][:10]
    friday("edit", id=one["id"], start=f"{day_}T12:00", end=f"{day_}T13:00")
    until(lambda: f"{day_}T12:00" in {here(e) for e in me.seen("work", "class@example.com")}, "that time moved")
    times = [here(e) for e in me.seen("work", "class@example.com")]
    assert f"{day_}T10:00" not in times and sum(t.endswith("T12:00") for t in times) == 1, times[:6]
    until(lambda: friday("mac_writes") == [], "answered")


def jobs(me: Person, memory, *work: dict, fine: bool = True) -> list:
    """Changes as Friday asks for them, each made unless `fine` says otherwise."""
    said = [me.desk.apply({"id": n, "event": "", **job}, memory) for n, job in enumerate(work, 900)]
    assert not fine or all(s and s["ok"] for s in said), said
    return said


def test_every_kind_of_change(me: Person) -> None:
    """Each op as Friday words it (api/views.py MacWriteOut), on the computer's own calendar and an online one."""
    for cid in ("system-calendar", "family"):
        memory = reader.Memory(HOME / f"{cid}.json")
        utc = lambda at: f"{datetime.fromtimestamp(secs(at), reader.UTC):%Y-%m-%dT%H:%M:%SZ}"  # noqa: E731
        create = {
            "op": "create",
            "calendar": cid,
            "title": "Salsa",
            "start": utc(on(4, 18)),
            "end": utc(on(4, 19)),
            "all_day": False,
            "location": "Studio",
            "notes": "Shoes",
            "alerts": [30],
        }
        (made,) = jobs(me, memory, create)
        event = made["event"]
        held(
            "made", (here(event), event["alert_min"], event["location"]), (f"{on(4, 18):%Y-%m-%dT%H:%M}", 30, "Studio")
        )
        (again,) = jobs(me, reader.Memory(HOME / f"{cid}.json"), create)  # its answer lost, Friday started again
        held("made once", (again, len(me.called(cid, "Salsa"))), (made, 1))

        (moved,) = jobs(
            me,
            memory,
            {
                "op": "save",
                "calendar": cid,
                "event": event["id"],
                "title": "Salsa night",
                "start": utc(on(4, 20)),
                "end": utc(on(4, 21)),
                "all_day": False,
                "location": "",
                "alerts": [10],
            },
        )
        event = moved["event"]
        held(
            "changed",
            (event["title"], here(event), event.get("location"), event["alert_min"]),
            ("Salsa night", f"{on(4, 20):%Y-%m-%dT%H:%M}", None, 10),
        )
        (weekly,) = jobs(
            me, memory, {"op": "repeat", "calendar": cid, "event": event["id"], "rule": "FREQ=WEEKLY;BYDAY=FR"}
        )
        uid = weekly["event"]["series"]
        held("made to repeat", (weekly["event"]["id"], weekly["event"]["rule"]), (event["id"], "FREQ=WEEKLY;BYDAY=FR"))
        year = me.seen(cid, uid)
        assert len(year) > 45 and all(here(e).endswith("T20:00") for e in year), [here(e) for e in year][:60]

        second, third, fourth, fifth = year[1:5]
        jobs(
            me,
            memory,
            {
                "op": "save",
                "calendar": cid,
                "event": second["id"],
                "title": None,
                "start": utc(on(12, 9)),
                "end": utc(on(12, 10)),
                "all_day": False,
                "alerts": [],
            },
        )
        found = me.seen(cid, uid)
        changed = next(e for e in found if e["id"] == second["id"])  # known by when it was to be
        held(
            "one time of it",
            (here(changed), changed["alert_min"], changed["series"], len(found)),
            (f"{on(12, 9):%Y-%m-%dT%H:%M}", None, uid, len(year)),
        )
        jobs(
            me,
            memory,
            {
                "op": "save",
                "calendar": cid,
                "event": second["id"],
                "title": "Practice",
                "start": utc(on(12, 11)),
                "end": utc(on(12, 12)),
                "all_day": False,
            },
        )
        changed = next(e for e in me.seen(cid, uid) if e["id"] == second["id"])
        held("changed twice", (changed["title"], here(changed)), ("Practice", f"{on(12, 11):%Y-%m-%dT%H:%M}"))
        jobs(me, memory, {"op": "delete", "calendar": cid, "event": third["id"]})
        held("one time deleted", {e["id"] for e in found} - {e["id"] for e in me.seen(cid, uid)}, {third["id"]})

        last = datetime.fromisoformat(year[8]["start"])
        jobs(me, memory, {"op": "end_repeat", "calendar": cid, "event": fourth["id"], "rule": f"UNTIL={last:%Y%m%d}"})
        left = me.seen(cid, uid)
        held(
            "ended after a day's times",
            (len(left), left[-1]["id"], "Practice" in {e["title"] for e in left}),
            (8, year[8]["id"], True),
        )
        jobs(
            me,
            memory,
            {
                "op": "save",
                "calendar": cid,
                "event": year[7]["id"],
                "title": "Last but one",
                "start": utc(on(53, 9)),
                "end": utc(on(53, 10)),
                "all_day": False,
            },
        )
        jobs(me, memory, {"op": "delete_from", "calendar": cid, "event": fifth["id"]})
        held(
            "deleted from a time on", {e["id"] for e in me.seen(cid, uid)}, {year[0]["id"], second["id"], fourth["id"]}
        )
        jobs(me, memory, {"op": "delete_from", "calendar": cid, "event": year[0]["id"]})
        held("from its first time: all of it", me.seen(cid, uid), [])
        (gone, already) = jobs(
            me,
            memory,
            {"op": "save", "calendar": cid, "event": fifth["id"], "title": "x"},
            {"op": "delete", "calendar": cid, "event": fifth["id"]},
            fine=False,
        )
        assert gone["ok"] is False and gone["gone"] is True and already["ok"] is True, (gone, already)

        whole = {
            "op": "create",
            "calendar": cid,
            "title": "Trip",
            "start": f"{on(8):%Y-%m-%d}",
            "end": f"{on(10):%Y-%m-%d}",
            "all_day": True,
            "alerts": [-540],
        }
        memory = reader.Memory(HOME / f"{cid}-days.json")
        (trip,) = jobs(me, memory, whole)
        held("its alert at 9am that day", trip["event"]["alert_min"], -540)
        held(
            "whole days",
            (trip["event"]["start"], trip["event"]["end"], trip["event"]["all_day"]),
            (whole["start"], whole["end"], True),
        )
        (daily,) = jobs(
            me,
            memory,
            {
                "op": "repeat",
                "calendar": cid,
                "event": trip["event"]["id"],
                "rule": f"FREQ=WEEKLY;UNTIL={on(23):%Y%m%d}T235959",
            },
        )
        held(
            "whole days repeated",
            [e["start"] for e in me.seen(cid, daily["event"]["series"])],
            [f"{on(8 + 7 * n):%Y-%m-%d}" for n in range(3)],
        )
        jobs(me, memory, {"op": "delete", "calendar": cid, "event": me.seen(cid, daily["event"]["series"])[1]["id"]})
        held("one of them deleted", len(me.seen(cid, daily["event"]["series"])), 2)
        me.delete(cid, daily["event"]["series"])


def test_deleted_from_a_time_on_with_times_of_its_own(me: Person) -> None:
    """22 Dec, the review: a repeat's times added one by one (RDATE) stayed after the day it was ended, and one made
    only of those went whole, the earlier times too."""
    memory = reader.Memory(HOME / "from.json")
    nyc = "TZID=America/New_York"
    extras = [f"RDATE;{nyc}:{ical(on(day, 18))}" for day in (2, 9, 16)]
    for uid, rule in (("with-rule", ["RRULE:FREQ=WEEKLY;COUNT=4"]), ("own-times", [])):
        me.make("system-calendar", uid, f"DTSTART;{nyc}:{ical(on(1, 9))}", "DURATION:PT1H", f"SUMMARY:{uid}", *rule,
                *extras)  # fmt: skip
        times = me.seen("system-calendar", uid)
        held(f"{uid}: all of them", len(times), 7 if rule else 4)
        from_ = next(e for e in times if here(e) == f"{on(9, 18):%Y-%m-%dT%H:%M}")
        jobs(me, memory, {"op": "delete_from", "calendar": "system-calendar", "event": from_["id"]})
        before = sorted([on(1, 9), on(2, 18), *([on(8, 9)] if rule else [])])
        held(f"{uid}: the ones before", sorted(here(e) for e in me.seen("system-calendar", uid)),
             [f"{at:%Y-%m-%dT%H:%M}" for at in before])  # fmt: skip
        me.delete("system-calendar", uid)


def test_moved_to_another_calendar(me: Person) -> None:
    memory = reader.Memory(HOME / "move.json")
    me.make(
        "system-calendar",
        "trip-uid",
        f"DTSTART;TZID=America/New_York:{ical(on(5, 9))}",
        "DURATION:PT2H",
        "SUMMARY:Hike",
        "DESCRIPTION:Bring water\\, and shoes\\nhttps://example.com/x",
        "BEGIN:VALARM",
        "ACTION:DISPLAY",
        "TRIGGER:-PT45M",
        "END:VALARM",
    )
    (event,) = me.called("system-calendar", "Hike")
    job = {"op": "move", "calendar": "system-calendar", "event": event["id"], "to": "family"}
    (moved,) = jobs(me, memory, job)
    held(
        "there, whole",
        (moved["event"]["calendar"], here(moved["event"]), moved["event"]["alert_min"]),
        ("family", here(event), 45),
    )
    held("not here", me.called("system-calendar", "Hike"), [])
    (again,) = jobs(me, memory, job)  # the answer lost
    held("once", (again, len(me.called("family", "Hike"))), (moved, 1))
    back = {"op": "move", "calendar": "family", "event": moved["event"]["id"], "to": "work"}
    (made,) = jobs(me, reader.Memory(HOME / "back.json"), back)
    assert made["ok"] and len(me.called("work", "Hike")) == 1 and not me.called("family", "Hike"), made
    # taken off to live only in Friday: its description comes along (24 Dec, the audit: it was lost)
    off = {"op": "delete", "moving": True, "calendar": "work", "event": made["event"]["id"]}
    memory = reader.Memory(HOME / "off.json")
    (gone,) = jobs(me, memory, off)
    held("with its description", gone["notes"], "Bring water, and shoes\nhttps://example.com/x")
    held("off the calendar", me.called("work", "Hike"), [])
    held("its answer lost", jobs(me, reader.Memory(HOME / "off.json"), off), [gone])


def net(want: str) -> None:
    Path("/tmp/net").write_text(want + "\n")
    until(lambda: Path("/tmp/net-is").read_text().strip() == want, f"the network {want}", 10)


def test_offline_and_back(me: Person) -> None:
    """Offline, the desktop's copy is still read, what isn't found there isn't taken for deleted, and a change waits."""
    before = {e["id"] for e in me.seen("work")}
    net("down")
    try:
        until(
            lambda: me.desk.offline(me.desk.registry.ref_source("work"), me.client("work")), "the desktop offline", 60
        )
        held("read offline", {e["id"] for e in me.seen("work")}, before)
        memory = reader.Memory(HOME / "offline.json")
        elsewhere = {"op": "save", "calendar": "work", "event": "elsewhere@1"}
        held("what isn't there now", jobs(me, memory, elsewhere, fine=False), [None])
        (lunch,) = me.called("system-calendar", "Lunch out")
        there = {"op": "move", "calendar": "system-calendar", "event": lunch["id"], "to": "work"}
        held("a move there", jobs(me, memory, there, fine=False), [None])
        made = friday(
            "add",
            title="Made offline",
            when="fixed",
            start=f"{on(6, 9):%Y-%m-%dT%H:%M}",
            end=f"{on(6, 10):%Y-%m-%dT%H:%M}",
            calendar="work",
        )["item"]
        time.sleep(45)  # two rounds of the reader's
    finally:
        net("up")
    until(
        lambda: any("Made offline" in p.read_text() for p in (DAV / "work").glob("*.ics")),
        "on the server once back",
        240,
    )
    until(lambda: friday("mac_writes") == [], "answered")
    held("made once", len(me.called("work", "Made offline")), 1)
    friday("drop", id=made["id"])
    until(lambda: not me.called("work", "Made offline"), "dropped")


def test_a_calendar_added_while_friday_runs(me: Person) -> None:
    """As an account added in Settings → Online Accounts brings its calendars; one taken away stays for a while."""
    from gi.repository import EDataServer  # noqa: PLC0415 - as reader_context

    source = EDataServer.Source.new_with_uid("added", None)
    source.set_parent("local-stub")
    source.set_display_name("Rowing")
    source.get_extension("Calendar").set_backend_name("local")
    me.desk.registry.commit_source_sync(source, None)
    until(lambda: "Rowing" in {c["name"] for c in friday("mac_calendars")}, "the new calendar in Friday", 60)
    me.make("added", "row", f"DTSTART;TZID=America/New_York:{ical(on(5, 7))}", "DURATION:PT1H", "SUMMARY:Regatta")
    until(lambda: titled("Regatta"), "its event in Friday")
    me.desk.registry.ref_source("added").remove_sync(None)
    time.sleep(20)
    assert "Rowing" in {c["name"] for c in friday("mac_calendars")} and titled("Regatta"), "gone at once"


def test_the_desktops_services_restarted(me: Person) -> None:
    for service in ("evolution-calendar-factory", "evolution-source-registry"):
        subprocess.run(["pkill", "-9", "-f", service], check=False)
    time.sleep(3)
    again = Person()
    again.make(
        "work", "after", f"DTSTART;TZID=America/New_York:{ical(on(5, 13))}", "DURATION:PT1H", "SUMMARY:After a crash"
    )
    until(lambda: titled("After a crash"), "an event made after the desktop's services crashed", 700)
    assert titled("Dentist") and titled("Weekly class")
    me.desk = again.desk  # this one's connections went with the services


def main() -> int:
    subprocess.run(
        [
            str(ROOT / "current/friday/python/bin/python3.12"),
            "-m",
            "friday.server.main",
            "init",
            "--timezone",
            "America/New_York",
        ],
        check=True,
    )
    me = Person()
    fill(me)
    server = start_friday()
    failed = 0
    # every one in this file, in its order: one was left out of a list kept by hand (22 Dec)
    tests = [test for name, test in globals().items() if name.startswith("test_")]
    for test in tests:
        name, began = test.__name__.removeprefix("test_").replace("_", " "), time.monotonic()
        try:
            test(me)
            print(f"OK {name} ({time.monotonic() - began:.0f}s)")
        except Exception:
            failed += 1
            print(f"FAIL {name}")
            traceback.print_exc(file=sys.stdout)
    before = readers()
    try:
        held("one reader beside Friday", len(before), 1)
        events = sorted(e["id"] for e in me.seen("work"))
        for how in (signal.SIGTERM, signal.SIGKILL):
            os.kill(friday("status")["server_pid"], how)
            server.wait(30)
            until(lambda: not readers(), "the reader ended with Friday", 15)
            server = start_friday()
            until(lambda: friday("status")["desktop_calendars"] == "reading", "read again")
            time.sleep(25)
        held("nothing made twice by stops and starts", sorted(e["id"] for e in me.seen("work")), events)
        assert titled("Dentist")["start"] == f"{on(2, 15):%Y-%m-%dT%H:%M}" and friday("mac_writes") == []
        print("OK it ends with Friday, stopped or killed, and starts with it, nothing made twice")
    except Exception:
        failed += 1
        print("FAIL stops and starts")
        traceback.print_exc(file=sys.stdout)
    server.kill()
    return failed


if __name__ == "__main__":
    sys.exit(main())
