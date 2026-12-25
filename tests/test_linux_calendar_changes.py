"""Friday's changes on the desktop's own calendars, and an event's alert as they have it: Linux/calendars.py's Desktop
itself, over a small stand-in for the desktop's library (Evolution Data Server's, and iCalendar's), so any computer can
run it. The real library is tests/linux/calendars.sh's, in containers."""

import copy
import importlib.util
import sys
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "Linux" / "calendars.py"
NOW = datetime(2026, 12, 24, 15, 0, tzinfo=UTC).timestamp()


@pytest.fixture(scope="module")
def calendars() -> ModuleType:
    spec = importlib.util.spec_from_file_location("friday_linux_calendar_changes", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(autouse=True)
def new_york(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


# The desktop's library, as much of it as Desktop asks for


class Names:
    """Its lists of kinds: PropertyKind.DTSTART_PROPERTY is "DTSTART" here."""

    def __getattr__(self, name: str) -> str:
        return name.rsplit("_", 1)[0]


class DesktopError(Exception):
    def __init__(self, message: str, domain: str = "g-io-error-quark", code: int = 0) -> None:
        super().__init__(message)
        self.message, self.domain, self.code = message, domain, code


class Prop:
    def __init__(self, line: str) -> None:
        head, _, self.value = line.partition(":")
        self.name, *given = head.split(";")
        self.given = dict(part.split("=", 1) for part in given)

    def get_value_as_string(self) -> str:
        return self.value

    def get_parameter_as_string(self, name: str) -> str | None:
        return self.given.get(name)


class Comp:
    def __init__(
        self, *lines: str, kind: str = "VEVENT", parts: tuple["Comp", ...] = (), description: str = ""
    ) -> None:
        self.kind, self.parts, self.description = kind, list(parts), description
        self.props = [Prop(line) for line in lines]

    @staticmethod
    def new_vevent() -> "Comp":
        return Comp()

    @staticmethod
    def new_from_string(text: str) -> "Comp":
        first, *lines, _ = text.splitlines()
        return Comp(*lines, kind=first.removeprefix("BEGIN:"))

    def clone(self) -> "Comp":
        return copy.deepcopy(self)

    def get_first_property(self, kind: str) -> Prop | None:
        self.left = [p for p in self.props if p.name.replace("-", "") == kind]
        return self.get_next_property(kind)

    def get_next_property(self, _kind: str) -> Prop | None:
        return self.left.pop(0) if self.left else None

    def add_property(self, prop: Prop) -> None:
        self.props.append(prop)

    def remove_property(self, prop: Prop) -> None:
        self.props.remove(prop)

    def get_first_component(self, kind: str) -> "Comp | None":
        self.inside = [p for p in self.parts if p.kind == kind]
        return self.get_next_component(kind)

    def get_next_component(self, _kind: str) -> "Comp | None":
        return self.inside.pop(0) if self.inside else None

    def add_component(self, part: "Comp") -> None:
        self.parts.append(part)

    def remove_component(self, part: "Comp") -> None:
        self.parts.remove(part)

    def said(self, name: str) -> str | None:
        return next((p.value for p in self.props if p.name == name), None)

    def says(self, name: str, value: str) -> None:
        self.props = [*(p for p in self.props if p.name != name), Prop(f"{name}:{value}")]

    def get_uid(self) -> str | None:
        return self.said("UID")

    def set_uid(self, uid: str) -> None:
        self.says("UID", uid)

    def get_summary(self) -> str | None:
        return self.said("SUMMARY")

    def set_summary(self, title: str) -> None:
        self.says("SUMMARY", title)

    def get_location(self) -> str | None:
        return self.said("LOCATION")

    def set_location(self, place: str) -> None:
        self.says("LOCATION", place)

    def get_description(self) -> str | None:
        return self.description or None  # as text, not as its file writes it

    def set_description(self, words: str) -> None:
        self.description = words

    def get_icalcomponent(self) -> "Comp":
        return self


class Moment:
    def __init__(self, text: str) -> None:
        self.day, self.utc = len(text) == 8, text.endswith("Z")
        self.at = datetime.strptime(text[:15], "%Y%m%d" if self.day else "%Y%m%dT%H%M%S").replace(tzinfo=UTC)

    def is_date(self) -> bool:
        return self.day

    def is_utc(self) -> bool:
        return self.utc

    def as_timet(self) -> int:
        return int(self.at.timestamp())

    def get_year(self) -> int:
        return self.at.year

    def get_month(self) -> int:
        return self.at.month

    def get_day(self) -> int:
        return self.at.day


class Client:
    """One calendar: its events, whether it's in reach, and whether it takes changes."""

    def __init__(self) -> None:
        self.kept: dict[str, Comp] = {}
        self.online, self.readonly, self.refuses = True, False, ""

    def is_online(self) -> bool:
        return self.online

    def is_readonly(self) -> bool:
        return self.readonly

    def set_default_timezone(self, _zone: Any) -> None: ...

    def add_timezone_sync(self, *_: Any) -> None: ...

    def get_view_sync(self, *_: Any) -> None:
        raise DesktopError("no views here")

    def get_backend_property_sync(self, *_: Any) -> tuple[bool, str]:
        return True, "me@example.com"

    def get_objects_for_uid_sync(self, uid: str, _: None) -> tuple[bool, list[Comp]]:
        if uid not in self.kept:
            raise DesktopError("Object not found", "e-cal-client-error-quark", 1)
        return True, [self.kept[uid]]

    def takes(self) -> None:
        if self.refuses:
            raise DesktopError(self.refuses)

    def create_object_sync(self, comp: Comp, *_: Any) -> tuple[bool, str]:
        self.takes()
        self.kept[str(comp.get_uid())] = comp.clone()
        return True, str(comp.get_uid())

    def modify_object_sync(self, comp: Comp, *_: Any) -> None:
        self.takes()
        self.kept[str(comp.get_uid())] = comp.clone()

    def remove_object_sync(self, uid: str, *_: Any) -> None:
        self.takes()
        del self.kept[uid]


class Source:
    def __init__(self, uid: str) -> None:
        self.uid = uid

    def get_uid(self) -> str:
        return self.uid

    def get_display_name(self) -> str:
        return self.uid.title()

    def get_extension(self, _name: str) -> "Source":
        return self

    def get_backend_name(self) -> str:
        return "caldav"


class World:
    """A desktop with a calendar for work and one for home, Friday's reader over it, and Friday's changes made there."""

    def __init__(self, module: ModuleType, folder: Path) -> None:
        self.module, self.file = module, folder / "linux-calendars.json"
        self.calendars = {"work": Client(), "home": Client()}
        self.unopened: set[str] = set()
        self.off: set[str] = set()
        self.desk = desk = object.__new__(module.Desktop)

        def connect(source: Source, *_: Any) -> Client:
            if source.uid in self.unopened:
                raise DesktopError("backend is busy")
            return self.calendars[source.uid]

        kinds = SimpleNamespace(VALARM_COMPONENT="VALARM")
        zone = SimpleNamespace(get_tzid=lambda: "UTC")
        desk.ECal = SimpleNamespace(
            ClientSourceType=Names(), OperationFlags=Names(), ClientError=SimpleNamespace(OBJECT_NOT_FOUND=1),
            Client=SimpleNamespace(connect_sync=connect), util_get_system_timezone=lambda: zone)  # fmt: skip
        desk.Gio = SimpleNamespace(NetworkMonitor=SimpleNamespace(
            get_default=lambda: SimpleNamespace(get_network_available=lambda: True)))  # fmt: skip
        desk.GLib = SimpleNamespace(Error=DesktopError)
        desk.GObject = SimpleNamespace(Object=SimpleNamespace(connect=lambda *_: None))
        desk.ICal = SimpleNamespace(ComponentKind=kinds, Component=Comp, Time=SimpleNamespace(new_from_string=Moment),
                                    Property=SimpleNamespace(new_from_string=Prop))  # fmt: skip
        desk.P, desk.MOD, desk.changed = Names(), Names(), lambda: None
        desk.clients, desk.views, desk.looks = {}, {}, {}
        desk.registry = SimpleNamespace(
            ref_source=lambda uid: Source(uid) if uid in self.calendars and uid not in self.off else None,
            check_enabled=lambda _: True, find_extension=lambda *_: None)  # fmt: skip
        self.memory = module.Memory(self.file)
        for uid in self.calendars:  # each read once, so Friday has it
            self.memory.seen[uid] = {"calendar": {"id": uid}, "events": 1, "away": None}
        self.memory.save()

    def again(self) -> None:
        """Friday started again: only what's kept in its folder is known."""
        self.memory = self.module.Memory(self.file)

    def has(self, comp: Comp, calendar: str = "work") -> str:
        self.calendars[calendar].kept[str(comp.get_uid())] = comp
        return str(comp.get_uid())

    def apply(self, op: str, **more: Any) -> dict[str, Any] | None:
        return self.desk.apply({"id": 5, "op": op, "calendar": "work", "event": "trip", **more}, self.memory)


@pytest.fixture
def world(calendars: ModuleType, tmp_path: Path) -> World:
    return World(calendars, tmp_path)


def alarm(trigger: str) -> Comp:
    return Comp(f"TRIGGER:{trigger}", "ACTION:DISPLAY", kind="VALARM")


TIMED = ("DTSTART:20261224T180000Z", "DTEND:20261224T190000Z")  # 1pm in New York
WHOLE = ("DTSTART;VALUE=DATE:20261224", "DTEND;VALUE=DATE:20261225")
LINK = "Agenda: a, b; c\nhttps://zoom.us/j/1?pwd=x"


def trip(*triggers: str, when: tuple[str, ...] = TIMED, description: str = "") -> Comp:
    parts = tuple(alarm(trigger) for trigger in triggers)
    return Comp("UID:trip", "SUMMARY:Trip", *when, parts=parts, description=description)


# An event taken off the desktop's calendar to live elsewhere


def test_an_event_moved_off_the_desktops_calendar_brings_its_description(world: World) -> None:
    """24 Dec, the audit: the only copy of a meeting's link and notes went with it, and nothing said so; the Mac app
    had sent it along since 23 Dec (CalendarBridge.leaving)."""
    world.has(trip(description=LINK))
    assert world.apply("delete", moving=True) == {"id": 5, "ok": True, "notes": LINK}
    assert world.calendars["work"].kept == {}


def test_one_with_no_description_and_one_you_deleted_say_nothing_of_it(world: World) -> None:
    world.has(trip())
    assert world.apply("delete", moving=True) == {"id": 5, "ok": True}
    world.has(trip(description=LINK))
    assert world.apply("delete") == {"id": 5, "ok": True}
    world.has(trip(description=LINK))
    assert world.apply("delete", moving=False) == {"id": 5, "ok": True}
    assert "zoom" not in world.file.read_text(), "nothing kept of what you deleted"


class Friday:
    """Friday's server, whose answers get lost while `deaf`."""

    def __init__(self, *jobs: dict[str, Any]) -> None:
        self.jobs, self.heard, self.deaf = list(jobs), [], False  # type: ignore[var-annotated]

    def ask(self, _verb: str) -> list[dict[str, Any]]:
        return list(self.jobs)

    def tell(self, verb: str, body: dict[str, Any]) -> None:
        if verb == "mac_write_start":  # asked before each change (24 Dec): it's the answer after it that gets lost
            return
        if self.deaf:
            raise OSError("reset")
        self.heard.append(body)
        self.jobs = [job for job in self.jobs if job["id"] != body["id"]]


def test_the_description_outlives_an_answer_that_was_lost(world: World, calendars: ModuleType) -> None:
    """Asked again, the event is gone already: its description is said all the same, Friday started again meanwhile or
    not, and forgotten once Friday has it."""
    world.has(trip(description=LINK))
    friday = Friday({"id": 5, "op": "delete", "moving": True, "calendar": "work", "event": "trip"})

    def round_() -> None:
        calendars.Bridge(world.desk, friday, world.memory, lambda: NOW, print, True).make_changes()

    friday.deaf = True
    round_()
    round_()
    assert world.calendars["work"].kept == {} and friday.heard == []
    world.again()
    friday.deaf = False
    round_()
    assert friday.heard == [{"id": 5, "ok": True, "notes": LINK}] and friday.jobs == []
    assert "zoom" not in world.file.read_text()
    world.again()
    assert world.apply("delete", moving=True) == {"id": 5, "ok": True}


def test_what_an_earlier_friday_kept_is_still_read(world: World, calendars: ModuleType) -> None:
    world.file.write_text('{"made": {"7": ["work", "uid-1"]}, "seen": {}}')
    assert calendars.Memory(world.file).made(7) == ("work", "uid-1")


# A whole day's alert


def alert(world: World, comp: Comp) -> int | None:
    """Its alert as the desktop's calendar has it, read as Friday's reader reads every event."""
    client = world.calendars["work"]
    event = world.desk.event("work", client, comp, world.desk.times(client, comp), None, set())
    return event["alert_min"]


@pytest.mark.parametrize(
    ("triggers", "minutes"),
    [
        (["PT9H"], -540),  # on the day at 9am
        (["PT0S"], 0),
        (["-PT15H"], 900),  # the day before at 9am
        (["-P1W"], 10080),
        (["-PT15H", "PT9H"], -540),  # the nearest it
        (["PT9H", "-PT15H"], -540),
        (["PT23H59M"], -1439),
        (["PT30H"], -1439),  # after its day: as late as Friday says one, as on the Mac
        (["20261224T140000Z"], -540),  # at a moment: 9am here that day, whatever the hour is in UTC
        (["20261223T140000Z"], 900),
        ([], None),
    ],
)
def test_a_whole_days_alert_is_when_the_calendar_has_it(world: World, triggers: list[str], minutes: int | None) -> None:
    """24 Dec, the audit: an alert at 9am on the day read "On the day at 12am" in Friday on Linux, as it had on the Mac
    until 23 Dec (Mac/Sources/CalendarBridge.swift minutes)."""
    assert alert(world, trip(*triggers, when=WHOLE)) == minutes


@pytest.mark.parametrize(("trigger", "minutes"), [("PT10M", 0), ("PT9H", 0), ("-PT15M", 15), ("20261224T173000Z", 30)])
def test_a_timed_events_alert_is_never_after_it_starts(world: World, trigger: str, minutes: int) -> None:
    assert alert(world, trip(trigger, when=TIMED)) == minutes


@pytest.mark.parametrize("wanted", [-540, -1439, 0, 900, 10080])
@pytest.mark.parametrize("had", ["PT9H", "-PT20H"])
def test_an_alert_chosen_in_friday_reads_back_the_same(world: World, wanted: int, had: str) -> None:
    """Written as "-PT-540M" it would have been no alert at all."""
    world.has(trip(had, when=WHOLE))
    answer = world.apply("save", alerts=[wanted])
    assert answer is not None and answer["ok"] and answer["event"]["alert_min"] == wanted
    assert world.apply("save", alerts=[])["event"]["alert_min"] is None  # type: ignore[index]


def test_a_whole_day_made_in_friday_has_its_alert_on_the_day(world: World) -> None:
    day = {"title": "Move out", "start": "2026-12-30", "end": "2026-12-31", "all_day": True}
    answer = world.apply("create", event="", alerts=[-540], **day)
    assert answer is not None and answer["event"]["alert_min"] == -540
    assert answer["event"]["start"] == "2026-12-30"


# To another of the desktop's calendars


def test_a_move_takes_all_of_the_event_and_leaves_none_behind(world: World) -> None:
    world.has(trip("-PT45M", description=LINK))
    answer = world.apply("move", to="home")
    assert answer is not None and answer["ok"] and answer["event"]["calendar"] == "home"
    assert answer["event"]["alert_min"] == 45 and world.calendars["work"].kept == {}
    assert world.calendars["home"].kept["trip"].get_description() == LINK


def not_listed(world: World) -> None:
    world.off.add("home")


def not_opened(world: World) -> None:
    world.unopened.add("home")


def offline_and_closed(world: World) -> None:
    world.calendars["home"].online, world.calendars["home"].readonly = False, True


def offline_as_its_put_there(world: World) -> None:
    world.calendars["home"].online, world.calendars["home"].refuses = False, "Couldn't connect to the server"


@pytest.mark.parametrize("away", [not_listed, not_opened, offline_and_closed, offline_as_its_put_there])
def test_a_move_waits_for_a_calendar_out_of_reach(world: World, away: Any) -> None:
    """24 Dec, the audit: with the other calendar's account still coming up after login, or its server down, a move was
    refused each try and given up in under two minutes; every other change waits."""
    world.has(trip(description=LINK))
    away(world)
    for _ in range(8):
        assert world.apply("move", to="home") is None
    assert list(world.calendars["work"].kept) == ["trip"] and world.calendars["home"].kept == {}
    world.off.clear()
    world.unopened.clear()
    world.calendars["home"] = Client()
    world.desk.clients.clear()
    answer = world.apply("move", to="home")
    assert answer is not None and answer["ok"] and list(world.calendars["home"].kept) == ["trip"]
    assert world.calendars["work"].kept == {}


def test_a_move_that_never_can_be_is_refused(world: World) -> None:
    world.has(trip())
    there = "That calendar isn't on this computer, or doesn't take changes"
    assert world.apply("move", to="gone") == {"id": 5, "ok": False, "error": there}
    world.calendars["home"].readonly = True
    assert world.apply("move", to="home") == {"id": 5, "ok": False, "error": there}
    world.calendars["home"].readonly, world.calendars["home"].refuses = False, "Quota exceeded"
    assert world.apply("move", to="home") == {"id": 5, "ok": False, "error": "Quota exceeded"}
    assert list(world.calendars["work"].kept) == ["trip"]


def test_a_move_from_a_calendar_out_of_reach_waits_as_before(world: World) -> None:
    world.calendars["work"].online = False
    assert world.apply("move", to="home") is None  # not found there: it may well be
    world.off.add("work")
    assert world.apply("move", to="home") is None
