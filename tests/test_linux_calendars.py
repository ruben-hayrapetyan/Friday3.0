"""Friday for Linux's reader of the desktop's own calendars (Linux/calendars.py; 22 Dec, the user: "why don't the
linux ppl js sign into google the same way as mac does"): what it sends Friday and what it does with Friday's changes,
with a stand-in desktop and a stand-in Friday, so any computer can run them. The desktop's own part (Evolution Data
Server) runs in real Ubuntu and Fedora containers: tests/linux/calendars.sh.

Glass box over its small parts (times, repeats' ends, alarms, colors), black box over what reaches Friday."""

import ast
import heapq
import importlib.util
import json
import sys
import time
import urllib.error
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any
from zoneinfo import ZoneInfo

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "Linux" / "calendars.py"
HERE = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 22, 15, 30, tzinfo=HERE).timestamp()
HOUR = 3600


@pytest.fixture(scope="module")
def calendars() -> ModuleType:
    spec = importlib.util.spec_from_file_location("friday_linux_calendars", SCRIPT)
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


def at(*parts: int) -> int:
    return int(datetime(*parts, tzinfo=HERE).timestamp())  # type: ignore[arg-type]


# The small parts


def test_it_reads_from_yesterdays_start_a_year_on_and_ten_years_for_one_offs(calendars: ModuleType) -> None:
    since, until, far = calendars.window(NOW)
    assert calendars.stamp(since) == "2026-12-21T00:00:00-05:00"
    assert calendars.stamp(until) == "2027-12-20T00:00:00-05:00"  # 52 weeks, as the Mac app reads
    assert calendars.stamp(far)[:10] == "2036-12-21"


def test_yesterday_starts_at_midnight_where_the_clocks_change(calendars: ModuleType) -> None:
    since, _, _ = calendars.window(datetime(2026, 11, 2, 0, 30, tzinfo=HERE).timestamp())
    assert calendars.stamp(since) == "2026-11-01T00:00:00-04:00"  # midnight itself, before that day's change
    since, _, _ = calendars.window(datetime(2026, 11, 2, 23, 30, tzinfo=HERE).timestamp())
    assert calendars.stamp(since) == "2026-11-01T00:00:00-04:00"


def test_ten_years_from_a_leap_day(calendars: ModuleType) -> None:
    _, _, far = calendars.window(datetime(2028, 3, 1, 12, tzinfo=HERE).timestamp())
    assert calendars.stamp(far)[:10] == "2038-02-28"


def test_times_carry_this_computers_offset(calendars: ModuleType) -> None:
    assert calendars.stamp(at(2026, 10, 20, 10)) == "2026-10-20T10:00:00-04:00"
    assert calendars.stamp(at(2026, 12, 20, 10)) == "2026-12-20T10:00:00-05:00"


@pytest.mark.parametrize(
    ("given", "shown"),
    [
        ("#62a0ea", "#62a0ea"),
        ("#62A0EA", "#62a0ea"),
        ("#6ae", "#66aaee"),
        ("#62a0eaff", "#62a0ea"),  # with its opacity
        ("#6262a0a0eaea", "#62a0ea"),  # sixteen bits each, GDK's older way
        ("#62a0e", None),
        ("rgb(98,160,234)", "#62a0ea"),
        ("rgba(98, 160, 234, 0.5)", "#62a0ea"),
        ("tomato", None),
        ("", None),
        (None, None),
    ],
)  # fmt: skip
def test_a_calendars_color(calendars: ModuleType, given: str | None, shown: str | None) -> None:
    assert calendars.hex_color(given) == shown


@pytest.mark.parametrize(
    ("backend", "kind"),
    [("local", "local"), ("caldav", "caldav"), ("google", "caldav"), ("ews", "exchange"), ("microsoft365", "exchange"),
     ("webcal", "subscription"), ("http", "subscription"), ("weather", "subscription"), ("contacts", "birthday"),
     ("kolab", "other")],
)  # fmt: skip
def test_what_kind_of_calendar_it_is(calendars: ModuleType, backend: str, kind: str) -> None:
    assert calendars.kind_of(backend) == kind


@pytest.mark.parametrize(
    ("trigger", "from_end", "minutes"),
    [
        ("-PT15M", False, 15),
        ("-PT1H30M", False, 90),
        ("-P1D", False, 1440),
        ("-P1W", False, 10080),
        ("-P1DT2H", False, 1560),
        ("PT0S", False, 0),
        ("-PT90S", False, 2),  # to the nearest minute (Python's own rounding: 1.5 is 2)
        ("PT10M", False, 0),  # after it starts: told as it starts
        ("-PT15M", True, 0),  # before its end, an hour on: after its start
        ("-PT75M", True, 15),
        ("20261020T133000Z", False, 30),  # at a moment
        ("20261020T150000Z", False, 0),
        ("sometime", False, None),
    ],
)
def test_an_alarms_minutes_before_it(calendars: ModuleType, trigger: str, from_end: bool, minutes: int | None) -> None:
    start, end = at(2026, 10, 20, 10), at(2026, 10, 20, 11)
    assert calendars.minutes_before(trigger, from_end, start, end) == minutes


def test_an_occurrences_id_and_back(calendars: ModuleType) -> None:
    assert calendars.occurrence("abc@google.com", 1792418400) == "abc@google.com@1792418400"
    assert calendars.apart("abc@google.com@1792418400") == ("abc@google.com", 1792418400)
    assert calendars.apart("abc@google.com") == ("abc@google.com", None)
    assert calendars.apart("no at sign") == ("no at sign", None)


@pytest.mark.parametrize(
    ("rule", "all_day", "kept"),
    [
        ("FREQ=WEEKLY;BYDAY=FR", False, "FREQ=WEEKLY;BYDAY=FR"),
        ("FREQ=WEEKLY;INTERVAL=2;BYDAY=TH;COUNT=4", False, "FREQ=WEEKLY;INTERVAL=2;BYDAY=TH;COUNT=4"),
        # Friday's end is in this computer's own time; a timed event's rule says it in UTC
        ("FREQ=WEEKLY;BYDAY=MO,WE;UNTIL=20261211T235959", False, "FREQ=WEEKLY;BYDAY=MO,WE;UNTIL=20261212T045959Z"),
        ("FREQ=WEEKLY;UNTIL=20261212T045959Z", False, "FREQ=WEEKLY;UNTIL=20261212T045959Z"),
        ("FREQ=WEEKLY;UNTIL=20261211", False, "FREQ=WEEKLY;UNTIL=20261212T045959Z"),  # that day's times kept
        ("FREQ=DAILY;UNTIL=20261211T235959", True, "FREQ=DAILY;UNTIL=20261211"),  # a whole day's rule: a day
        ("FREQ=DAILY;UNTIL=20261212T045959Z", True, "FREQ=DAILY;UNTIL=20261211"),
    ],
)
def test_a_repeats_rule_as_the_calendar_keeps_it(calendars: ModuleType, rule: str, all_day: bool, kept: str) -> None:
    assert calendars.rule_here(rule, all_day) == kept


@pytest.mark.parametrize(
    ("rule", "end", "all_day", "kept"),
    [
        ("FREQ=WEEKLY;UNTIL=20270101T045959Z;BYDAY=MO,WE", "UNTIL=20261211", False,
         "FREQ=WEEKLY;BYDAY=MO,WE;UNTIL=20261212T045959Z"),
        ("FREQ=WEEKLY;COUNT=10;INTERVAL=2", "UNTIL=20261211", False, "FREQ=WEEKLY;INTERVAL=2;UNTIL=20261212T045959Z"),
        ("FREQ=YEARLY", "UNTIL=20301103", True, "FREQ=YEARLY;UNTIL=20301103"),
        ("FREQ=WEEKLY;UNTIL=20270101T045959Z;BYDAY=MO", "", False, "FREQ=WEEKLY;BYDAY=MO"),  # never
    ],
)  # fmt: skip
def test_only_a_repeats_end_changes(calendars: ModuleType, rule: str, end: str, all_day: bool, kept: str) -> None:
    assert calendars.ended(rule, end, all_day) == kept


def test_a_repeat_ended_just_before_one_of_its_times(calendars: ModuleType) -> None:
    """Deleted from a time on: Evolution's own "this and later" kept that time itself, on Ubuntu 24.04 and Fedora 41."""
    monday = at(2026, 11, 2, 10)
    assert calendars.ended_before("FREQ=WEEKLY;COUNT=9", monday, False) == "FREQ=WEEKLY;UNTIL=20261102T145959Z"
    day = int(datetime(2026, 11, 3, tzinfo=UTC).timestamp())  # a whole day is known by its midnight in UTC
    assert calendars.ended_before("FREQ=DAILY", day, True) == "FREQ=DAILY;UNTIL=20261102"


def test_a_desktop_with_online_accounts(calendars: ModuleType, tmp_path: Path) -> None:
    assert not calendars.accounts_service([tmp_path])
    (tmp_path / "dbus-1" / "services").mkdir(parents=True)
    (tmp_path / "dbus-1" / "services" / "org.gnome.OnlineAccounts.service").write_text("[D-BUS Service]\n")
    assert calendars.accounts_service([tmp_path / "none", tmp_path])


# The whole of it, with a desktop and a Friday played


class Desktop:
    """The desktop's calendars: each one's events, or None where it can't be read; what Friday's changes did."""

    def __init__(self) -> None:
        self.calendars: dict[str, list[dict[str, Any]] | None] = {}
        self.stock: set[str] = set()
        self.applied: list[tuple[int, Any]] = []
        self.answers: dict[int, dict[str, Any] | None] = {}
        self.read_windows: list[tuple[int, int, int]] = []

    def read(self, since: int, until: int, far: int) -> list[tuple[dict[str, Any], list[dict[str, Any]] | None]]:
        self.read_windows.append((since, until, far))
        return [(calendar(uid), events) for uid, events in self.calendars.items()]

    def only_stock(self) -> bool:
        return set(self.calendars) <= self.stock

    def apply(self, job: dict[str, Any], memory: Any) -> dict[str, Any] | None:
        self.applied.append((job["id"], memory.made(job["id"])))
        if job["op"] == "create":
            memory.make(job["id"], job["calendar"], "uid-1")
        return self.answers.get(job["id"], {"id": job["id"], "ok": True})


class Friday:
    def __init__(self) -> None:
        self.posts: list[tuple[str, dict[str, Any]]] = []
        self.jobs: list[dict[str, Any]] = []
        self.taken_back: set[int] = set()  # the changes you've undone since it gave them out
        self.down = False
        self.lose_answers = False

    def ask(self, verb: str) -> Any:
        if self.down:
            raise OSError("refused")
        assert verb == "mac_writes"
        return list(self.jobs)

    def tell(self, verb: str, body: dict[str, Any]) -> None:
        if self.down:
            raise OSError("refused")
        self.posts.append((verb, json.loads(json.dumps(body))))
        if verb == "mac_write_start" and body["id"] in self.taken_back:
            self.jobs = [j for j in self.jobs if j["id"] != body["id"]]
            raise urllib.error.HTTPError("", 422, "refused", None, None)  # type: ignore[arg-type]
        if verb == "mac_written":
            if self.lose_answers:
                raise OSError("reset")
            self.jobs = [j for j in self.jobs if j["id"] != body["id"] or body.get("later")]

    @property
    def syncs(self) -> list[dict[str, Any]]:
        return [body for verb, body in self.posts if verb == "mac_sync"]


def calendar(uid: str) -> dict[str, Any]:
    return {"id": uid, "name": uid.title(), "account": "me@example.com", "type": "caldav", "writable": True}


def event(eid: str, cid: str = "work") -> dict[str, Any]:
    return {"id": f"{eid}@1792418400", "calendar": cid, "title": eid, "start": "2026-12-23T10:00:00-05:00",
            "end": "2026-12-23T11:00:00-05:00"}  # fmt: skip


class World:
    def __init__(self, module: ModuleType, folder: Path) -> None:
        self.module, self.state = module, folder / "linux-calendars.json"
        self.desktop, self.friday, self.now, self.said = Desktop(), Friday(), NOW, []  # type: ignore[var-annotated]
        self.start()

    def start(self) -> None:
        """Friday started (again): only what's kept in its folder is known."""
        memory = self.module.Memory(self.state)
        self.bridge = self.module.Bridge(self.desktop, self.friday, memory, lambda: self.now, self.said.append, True)


@pytest.fixture
def world(calendars: ModuleType, tmp_path: Path) -> World:
    world = World(calendars, tmp_path)
    world.desktop.calendars = {"work": [event("Standup")], "home": []}
    return world


def test_every_calendar_is_sent_in_the_mac_apps_words(world: World) -> None:
    world.bridge.send()
    (body,) = world.friday.syncs
    assert body == {
        "calendars": [calendar("work"), calendar("home")],
        "events": [event("Standup")],
        "since": "2026-12-21T00:00:00-05:00",
        "until": "2027-12-20T00:00:00-05:00",
    }
    assert world.said == ["reading"]


def test_only_a_change_is_sent_again_until_an_hour_has_gone(world: World) -> None:
    world.bridge.send()
    world.now += 600
    world.bridge.send()
    assert len(world.friday.syncs) == 1  # nothing changed
    world.desktop.calendars["home"] = [event("Dinner", "home")]
    world.bridge.send()
    assert len(world.friday.syncs) == 2 and len(world.friday.syncs[1]["events"]) == 2
    world.now += HOUR
    world.bridge.send()
    assert len(world.friday.syncs) == 3  # said again within the hour, so Friday's window moves on


def test_a_friday_that_didnt_answer_is_told_again(world: World) -> None:
    world.friday.down = True
    assert world.bridge.send() is False
    world.friday.down = False
    assert world.bridge.send() is True
    assert len(world.friday.syncs) == 1


def test_a_calendar_that_cant_be_read_is_said_so_and_never_sent_empty(world: World) -> None:
    """Sent with no events, Friday would take them all for deleted; left out, for a calendar that's gone."""
    world.bridge.send()
    world.desktop.calendars["work"] = None
    for _ in range(3):
        world.now += 4 * HOUR
        world.bridge.send()
        assert world.friday.syncs[-1]["calendars"] == [calendar("work") | {"unread": True}, calendar("home")]
        assert world.friday.syncs[-1]["events"] == []


def test_one_never_read_that_cant_be_is_left_out_until_it_can(world: World) -> None:
    world.desktop.calendars = {"work": [event("Standup")], "slow": None}
    world.bridge.send()
    assert [c["id"] for c in world.friday.syncs[-1]["calendars"]] == ["work"]
    world.desktop.calendars["slow"] = []
    world.bridge.send()
    assert [c["id"] for c in world.friday.syncs[-1]["calendars"]] == ["work", "slow"]


def test_a_calendar_gone_from_the_desktop_is_gone_after_an_hour(world: World) -> None:
    """The desktop lists an online account's calendars only once it's up: gone for a minute at login, a calendar must
    not take its events off the plan (Friday stops reading a gone one by itself: commands/fetching.gone_calendars)."""
    world.bridge.send()
    del world.desktop.calendars["work"]
    world.start()  # Friday started again meanwhile, too
    world.bridge.send()
    assert calendar("work") | {"unread": True} in world.friday.syncs[-1]["calendars"]
    world.now += 50 * 60
    world.start()
    world.bridge.send()
    assert calendar("work") | {"unread": True} in world.friday.syncs[-1]["calendars"]
    world.now += 11 * 60
    world.bridge.send()
    assert world.friday.syncs[-1]["calendars"] == [calendar("home")]


def test_one_back_within_the_hour_was_never_gone(world: World) -> None:
    world.bridge.send()
    kept = world.desktop.calendars.pop("work")
    world.bridge.send()
    world.now += 40 * 60
    world.desktop.calendars["work"] = kept
    world.bridge.send()
    del world.desktop.calendars["work"]
    world.now += 40 * 60
    world.bridge.send()  # its hour starts again
    assert calendar("work") | {"unread": True} in world.friday.syncs[-1]["calendars"]


def test_a_calendar_empty_when_friday_starts_isnt_believed_at_once(world: World) -> None:
    """The desktop's own copy cleared, or not fetched yet: it had events, and none have been seen since Friday
    started. The last one deleted while Friday runs is believed at once."""
    world.bridge.send()
    world.desktop.calendars["work"] = []
    world.start()
    world.bridge.send()
    assert calendar("work") | {"unread": True} in world.friday.syncs[-1]["calendars"]
    world.desktop.calendars["work"] = [event("Standup")]
    world.bridge.send()
    assert calendar("work") in world.friday.syncs[-1]["calendars"]
    world.desktop.calendars["work"] = []
    world.bridge.send()
    assert calendar("work") in world.friday.syncs[-1]["calendars"] and world.friday.syncs[-1]["events"] == []


def test_empty_for_an_hour_is_empty(world: World) -> None:
    world.bridge.send()
    world.desktop.calendars["work"] = []
    world.start()
    world.bridge.send()
    world.now += HOUR + 60
    world.bridge.send()
    assert calendar("work") in world.friday.syncs[-1]["calendars"]


def test_no_calendars_at_all_says_nothing_to_friday(world: World) -> None:
    world.desktop.calendars = {}
    world.bridge.send()
    assert world.friday.posts == [] and world.said == ["none"]


def test_a_desktop_without_accounts_whose_own_calendars_are_empty_has_none(world: World) -> None:
    """KDE with Evolution's service there and unused: its empty Personal calendar isn't yours to see."""
    world.desktop.stock = {"system-calendar", "birthdays"}
    world.desktop.calendars = {"system-calendar": [], "birthdays": []}
    world.bridge.accounts = False
    world.bridge.send()
    assert world.friday.posts == [] and world.said == ["none"]
    world.desktop.calendars["system-calendar"] = [event("Dentist", "system-calendar")]  # used after all
    world.bridge.send()
    assert len(world.friday.syncs) == 1 and world.said == ["none", "reading"]


@pytest.mark.parametrize("restarted", [False, True])
def test_the_last_event_deleted_there_leaves_friday_too(world: World, restarted: bool) -> None:
    """22 Dec, the review: with no events left its calendar was taken for one never used, and nothing was sent, so
    "Dentist" stayed on the plan for good."""
    world.desktop.stock = {"system-calendar"}
    world.desktop.calendars = {"system-calendar": [event("Dentist", "system-calendar")]}
    world.bridge.accounts = False
    world.bridge.send()
    world.desktop.calendars["system-calendar"] = []
    if restarted:
        world.start()
        world.bridge.accounts = False
        world.bridge.send()
        world.now += HOUR + 60  # not believed at once as Friday starts
    world.bridge.send()
    last = world.friday.syncs[-1]
    assert last["calendars"] == [calendar("system-calendar")] and last["events"] == []


def test_one_that_cant_be_opened_is_still_yours_to_change(world: World) -> None:
    """22 Dec, the review: said to take no changes while it couldn't be opened, a change made in Friday then was
    never sent, and the two disagreed from then on."""
    world.bridge.send()
    read = world.desktop.read

    def closed(*window: int) -> list[Any]:  # as calendars.py's own Desktop says one it couldn't open
        return [({**listed, "writable": False}, None) if listed["id"] == "work" else (listed, events)
                for listed, events in read(*window)]  # fmt: skip

    world.desktop.read = closed  # type: ignore[method-assign]
    world.start()
    world.bridge.send()
    assert calendar("work") | {"unread": True} in world.friday.syncs[-1]["calendars"]


def test_late_at_two_logins_its_never_been_gone(world: World) -> None:
    """Not listed for a minute, listed but offline all day, late again at the next login (22 Dec, the review): the hour
    counted from the first."""
    world.bridge.send()
    work = world.desktop.calendars.pop("work")
    world.bridge.send()
    world.desktop.calendars["work"] = None
    world.bridge.send()
    world.now += 9 * HOUR
    del world.desktop.calendars["work"]
    world.start()
    world.bridge.send()
    assert calendar("work") | {"unread": True} in world.friday.syncs[-1]["calendars"]
    world.desktop.calendars["work"] = work


def test_an_older_linuxs_python_can_run_it(calendars: ModuleType) -> None:
    """Ubuntu 20.04 has Python 3.8, Debian 11 and AlmaLinux 9 have 3.9 (22 Dec, the review: it ended there at its first
    line of types, and nothing said so). Nor what those lack as it runs (23 Dec, the audit: two dicts joined with |
    ended every reading there)."""
    source = SCRIPT.read_text()
    tree = ast.parse(source, feature_version=(3, 8))
    assert any(isinstance(n, ast.ImportFrom) and n.module == "__future__" and n.names[0].name == "annotations"
               for n in tree.body)  # types are never worked out as it runs  # fmt: skip
    for alias in (n for n in tree.body if isinstance(n, ast.Assign)):
        for part in ast.walk(alias.value):
            assert not (isinstance(part, ast.Subscript) and getattr(part.value, "id", "") in ("tuple", "list", "dict"))
    types = {id(part) for node in ast.walk(tree) for name in ("annotation", "returns")
             if isinstance(kind := getattr(node, name, None), ast.expr) for part in ast.walk(kind)}  # fmt: skip
    ran = [n for n in ast.walk(tree) if id(n) not in types]
    joined = [n for n in ran if isinstance(n, ast.BinOp) and isinstance(n.op, ast.BitOr)]
    assert [ast.unparse(n) for n in joined if not all(part.strip().startswith("os.O_") for part in
            ast.unparse(n).split("|"))] == []  # fmt: skip
    assert not any(isinstance(n, ast.AugAssign) and isinstance(n.op, ast.BitOr) for n in ran)
    later = {"removeprefix", "removesuffix", "is_relative_to", "pairwise", "batched", "to_thread", "randbytes", "UTC"}
    assert [n.attr for n in ran if isinstance(n, ast.Attribute) and n.attr in later] == []
    brought = {a.name for n in ran if isinstance(n, ast.Import) for a in n.names} | {
        n.module for n in ran if isinstance(n, ast.ImportFrom)
    }
    assert not brought & {"zoneinfo", "graphlib", "tomllib"}


def test_a_reading_that_breaks_is_said_and_tried_again(world: World, calendars: ModuleType) -> None:
    """23 Dec, the audit: only the program ending was said. One that broke at every reading (as on Ubuntu 20.04) left
    Settings saying nothing, its calendars never there."""
    works = world.desktop.read
    world.desktop.read = lambda *_: {}["nothing"]  # type: ignore[method-assign, assignment]
    assert world.bridge.look() == calendars.BROKE, "again in a while, not only at the next change"
    assert world.said == ["failed"] and world.friday.syncs == []
    world.bridge.look()
    assert world.said == ["failed"], "said once"
    world.desktop.read = works  # type: ignore[method-assign]
    assert world.bridge.look() == 0
    assert world.said == ["failed", "reading"] and len(world.friday.syncs) == 1
    world.friday.down = True
    world.now += 2 * HOUR
    assert world.bridge.look() == calendars.AGAIN and world.said[-1] == "reading", "it's Friday that is away"


class MainLoop:
    """The desktop's main loop, its timers on a pretend clock, for so many hours."""

    def __init__(self, hours: int) -> None:
        self.end, self.now, self.made = hours * HOUR, 0, 0
        self.timers: list[tuple[int, int, int, Any]] = []

    def timeout_add_seconds(self, seconds: int, call: Any) -> int:
        self.made += 1
        heapq.heappush(self.timers, (self.now + seconds, self.made, seconds, call))
        return self.made

    def MainLoop(self) -> "MainLoop":
        return self

    def run(self) -> None:
        while self.timers and self.timers[0][0] <= self.end:
            self.now, _, seconds, call = heapq.heappop(self.timers)
            if call():
                self.timeout_add_seconds(seconds, call)


@pytest.fixture
def lived(calendars: ModuleType, world: World, monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """The reader's own `main`, run for so many pretend hours: when it read the calendars, hour by hour."""

    def live(hours: int, at_second: dict[int, Any] | None = None) -> list[int]:
        loop, reads, works = MainLoop(hours), [], world.desktop.read
        world.desktop.GLib = loop  # type: ignore[attr-defined]

        def read(*window: int) -> Any:
            reads.append(loop.now)
            return works(*window)

        monkeypatch.setattr(world.desktop, "read", read)
        monkeypatch.setattr(calendars, "Desktop", lambda: world.desktop)
        monkeypatch.setattr(calendars, "Friday", lambda _: world.friday)
        monkeypatch.setattr(calendars, "accounts_service", lambda _: True)
        monkeypatch.setattr(calendars, "ends_with", lambda _: None)
        monkeypatch.setattr(
            sys, "argv", ["calendars.py", "--port", "1", "--state", str(tmp_path / "s"), "--parent", "1"]
        )
        for second, happens in (at_second or {}).items():
            loop.timeout_add_seconds(second, lambda happens=happens: happens(world.desktop))
        calendars.main()
        return [sum(hour * HOUR <= at < (hour + 1) * HOUR for at in reads) for hour in range(hours)]

    return live


def test_calendars_that_cant_be_read_are_tried_once_a_minute_however_long(world: World, lived: Any) -> None:
    """23 Dec, the audit: each ten minutes' look added a chain of retries beside those there: a day on, more than two
    readings of every calendar a second."""
    world.desktop.read = lambda *_: {}["the library broke"]  # type: ignore[method-assign, assignment]
    hours = lived(24)
    assert min(hours) >= 50 and max(hours) <= 61, hours


def test_a_friday_that_takes_nothing_is_asked_no_more_often_a_day_on(world: World, lived: Any) -> None:
    world.friday.down = True
    hours = lived(24)
    assert max(hours) <= HOUR / 5 + 1 and min(hours) >= HOUR / 5 - 20, hours


def test_calendars_that_can_be_read_are_every_ten_minutes_and_after_a_change(world: World, lived: Any) -> None:
    changes = {second: lambda desktop: desktop.changed() for second in (3700, 3701, 3702)}  # one change, said thrice
    assert lived(3, changes) == [6, 7, 6]


def test_once_they_can_be_read_again_its_back_to_every_ten_minutes(world: World, lived: Any) -> None:
    works, world.desktop.read = world.desktop.read, lambda *_: {}["the disk is full"]  # type: ignore[method-assign, assignment]
    real = {"it": world.desktop.read}
    world.desktop.read = lambda *window: real["it"](*window)  # type: ignore[method-assign]
    first, second, third = lived(3, {HOUR: lambda _: real.update(it=works)})
    assert first >= 50 and second <= 8 and third == 6


def test_the_next_changes_are_made_whatever_broke_before(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """23 Dec, the audit: a full disk, or an answer cut short, ended the timer that makes Friday's changes, for good."""

    def full(_: int) -> None:
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(world.bridge.memory, "answered", full)
        world.friday.jobs = [job(1)]
        world.bridge.write()  # nothing raised: the timer goes on
    with monkeypatch.context() as patch:
        patch.setattr(world.friday, "ask", lambda _: {}["cut short"])
        world.bridge.write()
    world.friday.jobs = [job(2)]
    world.bridge.write()
    assert [n for n, _ in world.desktop.applied] == [1, 2] and world.friday.jobs == []


def test_the_same_calendars_on_a_desktop_with_accounts_are_sent(world: World) -> None:
    world.desktop.stock = {"system-calendar", "birthdays"}
    world.desktop.calendars = {"system-calendar": [], "birthdays": []}
    world.bridge.send()
    assert len(world.friday.syncs) == 1 and world.said == ["reading"]


# Friday's changes


def job(n: int, op: str = "create", **more: Any) -> dict[str, Any]:
    return {"id": n, "op": op, "calendar": "work", "event": "", "title": "Dentist"} | more


def test_each_change_is_answered_before_the_next(world: World) -> None:
    world.friday.jobs = [job(1), job(2, "delete", event="x@1")]
    world.bridge.write()
    assert [body for verb, body in world.friday.posts if verb == "mac_written"] == [
        {"id": 1, "ok": True}, {"id": 2, "ok": True}]  # fmt: skip


def test_an_answer_that_was_lost_never_makes_the_event_twice(world: World) -> None:
    world.friday.jobs, world.friday.lose_answers = [job(1)], True
    world.bridge.write()
    assert world.desktop.applied == [(1, None)]
    world.start()  # and Friday started again meanwhile
    world.friday.lose_answers = False
    world.bridge.write()
    assert world.desktop.applied[1] == (1, ("work", "uid-1"))  # told which event it made the first time
    assert world.friday.jobs == []


def test_what_it_made_is_forgotten_once_friday_has_the_answer(world: World) -> None:
    world.friday.jobs = [job(1)]
    world.bridge.write()
    assert json.loads(world.state.read_text())["made"] == {}


def test_a_change_the_desktop_cant_make_yet_waits(world: World) -> None:
    """Offline: an answer of "couldn't" five times would give up on it."""
    world.friday.jobs = [job(1, "save", event="x@1"), job(2, "save", event="y@1")]
    world.desktop.answers = {1: None}
    world.bridge.write()
    assert [body for verb, body in world.friday.posts if verb == "mac_written"] == [
        {"id": 1, "ok": False, "later": True}, {"id": 2, "ok": True}]  # fmt: skip
    assert [j["id"] for j in world.friday.jobs] == [1]


# 24 Dec, the audit: a change undone just as it was made there went through all the same, and the next reading took it
# for the calendar's own


def test_each_change_is_asked_about_as_its_made(world: World) -> None:
    world.friday.jobs = [job(1), job(2, "delete", event="x@1")]
    world.bridge.write()
    assert [(verb, body["id"]) for verb, body in world.friday.posts] == [
        ("mac_write_start", 1), ("mac_written", 1), ("mac_write_start", 2), ("mac_written", 2)]  # fmt: skip


def test_one_taken_back_since_isnt_made_and_the_rest_are(world: World) -> None:
    world.friday.jobs, world.friday.taken_back = [job(1), job(2)], {1}
    world.bridge.write()
    assert [n for n, _ in world.desktop.applied] == [2]
    assert [body["id"] for verb, body in world.friday.posts if verb == "mac_written"] == [2]


def test_none_is_made_while_friday_doesnt_answer(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    world.friday.jobs = [job(1), job(2)]
    monkeypatch.setattr(world.friday, "ask", lambda _: list(world.friday.jobs))
    world.friday.down = True
    world.bridge.write()
    assert world.desktop.applied == []


def test_a_change_that_breaks_is_answered_and_the_rest_go_on(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    whole = world.desktop.apply

    def broken(job: dict[str, Any], memory: Any) -> dict[str, Any] | None:
        if job["id"] == 1:
            raise RuntimeError("the calendar went away")
        return whole(job, memory)

    monkeypatch.setattr(world.desktop, "apply", broken)
    world.friday.jobs = [job(1), job(2)]
    world.bridge.write()
    answers = [b for verb, b in world.friday.posts if verb == "mac_written"]
    assert answers == [{"id": 1, "ok": False, "error": "the calendar went away"}, {"id": 2, "ok": True}]


def test_what_it_keeps_is_only_yours_to_read_and_a_broken_file_starts_over(world: World, calendars: ModuleType) -> None:
    world.bridge.send()
    assert world.state.stat().st_mode & 0o777 == 0o600
    world.state.write_text("{not json")
    world.start()
    world.bridge.send()
    assert world.friday.syncs[-1]["calendars"][0] == calendar("work")


def test_without_the_desktops_library_it_says_which_and_ends(tmp_path: Path) -> None:
    """Run as Friday runs it, on a computer whose Python has no `gi` (this one, or a server): one line, no error."""
    import subprocess

    fake = tmp_path / "share"
    for services, said in ((False, "none"), (True, "package")):
        if services:
            (fake / "dbus-1" / "services").mkdir(parents=True)
            (fake / "dbus-1" / "services" / "org.gnome.OnlineAccounts.service").write_text("")
        blocked = "import sys; sys.modules['gi'] = None; sys.argv = sys.argv[1:]; import runpy; "
        ran = subprocess.run(
            [sys.executable, "-c", blocked + "runpy.run_path(sys.argv[0], run_name='__main__')", str(SCRIPT),
             "--port", "9", "--state", str(tmp_path / "s.json"), "--parent", "1"],
            capture_output=True, text=True, timeout=30, env={"XDG_DATA_DIRS": str(fake), "PATH": "/usr/bin:/bin"},
        )  # fmt: skip
        assert (ran.returncode, ran.stdout.split()) == (0, [said]), ran.stderr
