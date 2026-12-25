"""Friday for Linux and the desktop's own calendars: what the Mac app's CalendarBridge is to a Mac (22 Dec, the user:
"why don't the linux ppl js sign into google the same way as mac does"). Google, Microsoft, Nextcloud, whatever you
added to the computer in its Settings → Online Accounts, and the calendars kept on the computer itself: the desktop
(GNOME's Evolution Data Server) holds them all, and this reads them for Friday and makes Friday's changes there, so
they reach Google through the desktop's own sync.

    calendars.py --port PORT --state FILE --parent PID

Friday's server starts it with the system's own Python (server/desktop_calendars.py), since the desktop's library
(gir1.2-ecal-2.0, python3-gi) is the system's; it ends when Friday does. It says on its output how it stands, a word a
line, for Settings: "reading"; "none", a desktop without calendars of its own; "package", one that has them and lacks
the library to read them.

As the Mac app does: every calendar's events from yesterday's start to a year out, one-off ones ten years, sent as
`mac_sync` when Friday starts, two seconds after a change and every ten minutes, only when they changed; Friday's
changes (`mac_writes`) made every twenty seconds, each answered (`mac_written`) before the next. Unlike a Mac's, a
desktop's calendars come and go: an online account's are listed once it's up, and its copy may be cleared. So one
that can't be read, has gone or is suddenly empty is sent as `unread` (Friday keeps what it had) until it has been so
for an hour."""

from __future__ import annotations

import argparse
import calendar
import contextlib
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple  # noqa: UP035 (Ubuntu 20.04's Python is 3.8)

SEND_EVERY = 600  # seconds, as the Mac app's
SETTLE = 2
WRITE_EVERY = 20
AGAIN = 5  # Friday didn't answer
BROKE = 60  # the calendars couldn't be read
HOUR = 3600
UTC = timezone.utc  # noqa: UP017 (the system's Python: 3.8 and newer)

Event = Dict[str, Any]  # noqa: UP006 (an alias is worked out as it runs)
# a calendar and its events; None: it couldn't be read
Reading = Tuple[Event, Optional[List[Event]]]  # noqa: UP006, UP045


# Times, repeats, alarms, colors: no desktop needed


def window(now: float) -> tuple[int, int, int]:
    """From yesterday's start: a year on, for every event; ten years, for the ones that don't repeat."""
    today = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0)
    start = today - timedelta(days=1)
    leap = start.month == 2 and start.day == 29
    far = start.replace(year=start.year + 10, day=28 if leap else start.day)
    return int(start.timestamp()), int((start + timedelta(weeks=52)).timestamp()), int(far.timestamp())


def stamp(seconds: float) -> str:
    """ "2026-10-20T10:00:00-04:00", with this computer's offset, so Friday needn't know its zone."""
    return datetime.fromtimestamp(seconds).astimezone().isoformat(timespec="seconds")


def day(seconds: float) -> str:
    """A whole day's date; it's known by its midnight in UTC, the same wherever the computer goes."""
    return datetime.fromtimestamp(seconds, UTC).date().isoformat()


def seconds_of(text: str, all_day: bool) -> int:
    """The other way: "2026-10-25T19:30:00Z" (or with an offset), a whole day's "2026-10-25"."""
    if all_day:
        return calendar.timegm(time.strptime(text[:10], "%Y-%m-%d"))
    return int(datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp())


def hex_color(text: str | None) -> str | None:
    """ "#rrggbb" from the ways a desktop writes a color, or None for one it only names."""
    text = (text or "").strip().lower()
    if m := re.match(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", text):
        return "#" + "".join(f"{min(int(part), 255):02x}" for part in m.groups())
    if not re.fullmatch(r"#[0-9a-f]+", text):
        return None
    digits = text[1:]
    if len(digits) == 3:
        return "#" + "".join(d * 2 for d in digits)
    if len(digits) in (6, 8):
        return "#" + digits[:6]
    return f"#{digits[:2]}{digits[4:6]}{digits[8:10]}" if len(digits) == 12 else None


KINDS = {
    "local": "local", "caldav": "caldav", "google": "caldav", "ews": "exchange", "microsoft365": "exchange",
    "webcal": "subscription", "http": "subscription", "weather": "subscription", "contacts": "birthday",
}  # fmt: skip


def kind_of(backend: str) -> str:
    return KINDS.get(backend, "other")


SPAN = re.compile(r"([+-]?)P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?")


def minutes_before(trigger: str, from_end: bool, start: int, end: int, all_day: bool = False) -> int | None:
    """An alarm's minutes before the event starts ("-PT15M" of its start or end, or a moment); 0 for one after. A whole
    day's count from its midnight, below 0 on the day itself (-540: 9am), as the Mac app's (24 Dec, the audit: that one
    read "On the day at 12am")."""
    if m := SPAN.fullmatch(trigger):
        weeks, days, hours, minutes, seconds = (int(n or 0) for n in m.groups()[1:])
        away = ((weeks * 7 + days) * 24 + hours) * 3600 + minutes * 60 + seconds
        rings = (end if from_end else start) + (-away if m[1] == "-" else away)
    else:
        try:
            rings = int(datetime.strptime(trigger, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC).timestamp())
        except ValueError:
            return None
        if all_day:  # a whole day is known by its midnight in UTC (`day`); a moment is hours from the one here
            start = int(datetime.fromtimestamp(start, UTC).replace(tzinfo=None).timestamp())
    return max(1 - 24 * 60 if all_day else 0, round((start - rings) / 60))


def occurrence(identifier: str, at: int) -> str:
    """Every time of a repeat shares its event's identifier; Friday needs one for each (commands/mac.OCCURRENCE)."""
    return f"{identifier}@{at}"


def apart(text: str) -> tuple[str, int | None]:
    head, _, seconds = text.rpartition("@")
    return (head, int(seconds)) if head and seconds.isdigit() else (text, None)


def rule_parts(rule: str) -> list[str]:
    return [part for part in rule.split(";") if part]


def until_text(day_text: str, all_day: bool) -> str:
    """The end of a day here as a rule says it: a whole day's as the day, a timed one's in UTC."""
    if all_day:
        return day_text
    last = datetime.strptime(day_text, "%Y%m%d").replace(hour=23, minute=59, second=59)
    return last.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def rule_here(rule: str, all_day: bool) -> str:
    """Friday's rule as a calendar keeps it: Friday's UNTIL is this computer's own time, a calendar's in UTC."""
    out = []
    for part in rule_parts(rule):
        if part.startswith("UNTIL="):
            text = part[len("UNTIL=") :]
            if text.endswith("Z"):
                local = datetime.strptime(text, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC).astimezone()
                part = "UNTIL=" + (local.strftime("%Y%m%d") if all_day else text)
            elif len(text) == 8 or all_day:
                part = "UNTIL=" + until_text(text[:8], all_day)
            else:
                local = datetime.strptime(text, "%Y%m%dT%H%M%S").astimezone(UTC)
                part = "UNTIL=" + local.strftime("%Y%m%dT%H%M%SZ")
        out.append(part)
    return ";".join(out)


def endless(rule: str) -> list[str]:
    return [part for part in rule_parts(rule) if not part.startswith(("UNTIL=", "COUNT="))]


def ended(rule: str, end: str, all_day: bool) -> str:
    """The rule with another end, "UNTIL=YYYYMMDD" (that day's times kept) or "" for never; the rest as it was."""
    last = end.replace("UNTIL=", "")[:8]
    return ";".join(endless(rule) + ([f"UNTIL={until_text(last, all_day)}"] if last else []))


def ended_before(rule: str, at: int, all_day: bool) -> str:
    """The rule ending just before one of its times: deleted from that time on."""
    if all_day:
        last = (datetime.fromtimestamp(at, UTC) - timedelta(days=1)).strftime("%Y%m%d")
    else:
        last = datetime.fromtimestamp(at - 1, UTC).strftime("%Y%m%dT%H%M%SZ")
    return ";".join([*endless(rule), f"UNTIL={last}"])


def data_dirs() -> list[Path]:
    found = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    return [Path(d) for d in found.split(":") if d]


def accounts_service(folders: list[Path]) -> bool:
    """Whether this desktop has Settings → Online Accounts (GNOME and the ones built on it)."""
    return any((d / "dbus-1" / "services" / "org.gnome.OnlineAccounts.service").exists() for d in folders)


# What's kept between runs, and what goes to and fro


class Memory:
    """Kept beside Friday's data, for when Friday starts again: the events made for Friday whose answer it hasn't
    had yet, so a change asked for again never makes one twice; the descriptions of those taken off a calendar to live
    elsewhere, until it has them; and the calendars it has been sent."""

    def __init__(self, path: Path) -> None:
        self.path = path
        try:
            kept = json.loads(path.read_text())
            self._made, self.seen = dict(kept["made"]), dict(kept["seen"])
            self._left = dict(kept.get("left", {}))
        except (OSError, ValueError, KeyError, TypeError):
            self._made, self.seen, self._left = {}, {}, {}
        self.had: set[str] = set()  # the calendars some event has been read from since Friday started

    def save(self) -> None:
        new = self.path.with_name(self.path.name + ".new")
        with contextlib.suppress(OSError):
            new.unlink()
        with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as out:
            json.dump({"made": self._made, "seen": self.seen, "left": self._left}, out)
        new.replace(self.path)

    def make(self, job: int, calendar_id: str, uid: str) -> None:
        """Written down before the event is made."""
        self._made[str(job)] = [calendar_id, uid]
        self.save()

    def made(self, job: int) -> tuple[str, str] | None:
        kept = self._made.get(str(job))
        return (kept[0], kept[1]) if kept else None

    def leave(self, job: int, notes: str) -> None:
        """Written down before the event is taken off its calendar."""
        self._left[str(job)] = notes
        self.save()

    def left(self, job: int) -> dict[str, str]:
        notes = self._left.get(str(job))
        return {"notes": notes} if notes else {}

    def answered(self, job: int) -> None:
        kept = [notes.pop(str(job), None) for notes in (self._made, self._left)]
        if any(kept):
            self.save()

    def believe(self, readings: list[Reading], now: float) -> tuple[list[dict[str, Any]], list[Event]]:
        """The calendars and events to send. One that can't be read stays as Friday has it; one gone, or empty since
        Friday started though it had events, does for an hour."""
        calendars: list[dict[str, Any]] = []
        events: list[Event] = []
        for listed, found in readings:
            uid = listed["id"]
            known = self.seen.get(uid)
            emptied = found == [] and known is not None and known["events"] and uid not in self.had
            if found is None or emptied:
                if known is None:
                    continue  # Friday has nothing of it to keep
                if found is None:
                    known["away"] = None  # it's here, if out of reach: not on its way to being gone
                if found is None or self.lately(known, now):
                    # whether it takes changes is as it was: one that can't be opened now says it doesn't
                    calendars.append({**listed, "writable": known["calendar"]["writable"], "unread": True})
                    continue
            assert found is not None
            calendars.append(listed)
            events += found
            self.seen[uid] = {"calendar": listed, "events": len(found), "away": None}
            if found:
                self.had.add(uid)
        here = {listed["id"] for listed, _ in readings}
        for uid, known in list(self.seen.items()):
            if uid in here:
                continue
            if self.lately(known, now):
                calendars.append({**known["calendar"], "unread": True})
            else:
                del self.seen[uid]
        return calendars, events

    @staticmethod
    def lately(known: dict[str, Any], now: float) -> bool:
        if known["away"] is None or known["away"] > now:
            known["away"] = now
        return now - known["away"] < HOUR


class Friday:
    """Friday's server, on this computer."""

    def __init__(self, port: int) -> None:
        self.base = f"http://127.0.0.1:{port}/api"
        self.open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open  # never through a proxy

    def ask(self, verb: str) -> Any:
        with self.open(urllib.request.Request(f"{self.base}/q/{verb}", headers=self.headers()), timeout=30) as answer:
            return json.loads(answer.read())

    def tell(self, verb: str, body: dict[str, Any]) -> None:
        data = json.dumps(body).encode()
        with self.open(urllib.request.Request(f"{self.base}/c/{verb}", data, self.headers()), timeout=60) as answer:
            answer.read()

    @staticmethod
    def headers() -> dict[str, str]:
        return {"Content-Type": "application/json", "X-Friday-Client": "linux"}


class Bridge:
    """Between the desktop's calendars and Friday."""

    def __init__(self, desktop: Any, friday: Any, memory: Memory, clock: Callable[[], float],
                 say: Callable[[str], None], accounts: bool) -> None:  # fmt: skip
        self.desktop, self.friday, self.memory, self.clock, self.accounts = desktop, friday, memory, clock, accounts
        self._say, self.stands = say, ""
        self.sent: tuple[str, float] = ("", 0)
        self.broke = ""

    def say(self, stands: str) -> None:
        if stands != self.stands:
            self.stands = stands
            self._say(stands)

    def look(self) -> int:
        """`send`, whatever breaks: said, for Settings (23 Dec, the audit: only logged, so on a Linux where every
        reading broke there were no calendars, and no word why). The seconds until it's to be tried again, 0 for when
        something changes."""
        try:
            sent = self.send()
        except Exception as error:
            if repr(error) != self.broke:
                self.broke = repr(error)
                log(f"the calendars couldn't be read: {self.broke}")
            self.say("failed")
            return BROKE
        self.broke = ""
        return 0 if sent else AGAIN

    def send(self) -> bool:
        """The calendars as they are now, if they changed or it's been an hour; False when Friday didn't answer."""
        now = self.clock()
        since, until, far = window(now)
        readings = self.desktop.read(since, until, far)
        unused = not self.accounts and self.desktop.only_stock() and not any(found for _, found in readings)
        unused = unused and not self.memory.seen  # emptied since, it's one that's used: Friday has its events to let go
        calendars, events = ([], []) if unused else self.memory.believe(readings, now)
        if not calendars:  # an empty list would have nothing to say either
            self.say("none")
            return True
        self.say("reading")
        body = {"calendars": calendars, "events": events, "since": stamp(since), "until": stamp(until)}
        text = json.dumps(body, sort_keys=True)
        if text == self.sent[0] and now - self.sent[1] < HOUR:
            self.memory.save()
            return True
        try:
            self.friday.tell("mac_sync", body)
        except OSError as error:
            log(f"Friday didn't take the calendars: {told(error)}")
            return False
        self.sent = (text, now)
        self.memory.save()
        return True

    def write(self) -> None:
        """Friday's waiting changes made, whatever breaks: what's left is asked for again in twenty seconds."""
        try:
            self.make_changes()
        except Exception as error:  # a full disk, an answer cut short: raised, it ended the timer that calls this
            log(f"Friday's changes couldn't be made now: {error!r}")

    def make_changes(self) -> None:
        """One at a time, each answered before the next. Each is asked about once more as it's made: one you've taken
        back since isn't, and undone from then on the calendar is told how it is instead (24 Dec, the audit: undone just
        then, the event stayed gone). One that can't be made now (offline) is given back, for twenty seconds on."""
        try:
            jobs = self.friday.ask("mac_writes")
        except (OSError, ValueError):
            return
        for job in jobs:
            try:
                self.friday.tell("mac_write_start", {"id": job["id"]})
            except urllib.error.HTTPError:
                continue
            except OSError:
                return
            try:
                answer = self.desktop.apply(job, self.memory)
            except Exception as error:  # one change that breaks is said, and the others still made
                answer = {"id": job["id"], "ok": False, "error": str(error) or type(error).__name__}
            try:
                self.friday.tell("mac_written", answer or {"id": job["id"], "ok": False, "later": True})
            except OSError as error:
                log(f"Friday didn't take the answer to change {job['id']}: {told(error)}")
                return
            if answer is not None:
                self.memory.answered(job["id"])


def told(error: OSError) -> str:
    """What Friday said of it, when it answered at all."""
    read = getattr(error, "read", None)
    return f"{error} {read()[:500].decode(errors='replace')}" if read else str(error)


def log(text: str) -> None:
    print(f"calendars: {text}", file=sys.stderr, flush=True)


# The desktop's calendars (Evolution Data Server), through the system's own library


class Found:
    """An event the desktop has, as a change to it needs it: its component (for a repeat's time, that time's alone),
    what of the repeat a change is to, the time's id there, and the repeat it's one of."""

    def __init__(self, comp: Any, mod: Any, rid: str | None = None, master: Any = None, at: int | None = None) -> None:
        self.comp, self.mod, self.rid, self.master, self.at = comp, mod, rid, master, at


class Desktop:
    WAIT = 2  # seconds for an online calendar to answer as it's opened; it's read from the desktop's copy meanwhile
    STOCK = ("local-stub", "contacts-stub")  # "On This Computer" and the contacts' birthdays: every desktop's

    def __init__(self) -> None:
        import gi

        for name, version in (("ECal", "2.0"), ("EDataServer", "1.2"), ("ICalGLib", "3.0")):
            gi.require_version(name, version)
        from gi.repository import ECal, EDataServer, Gio, GLib, GObject, ICalGLib

        self.ECal, self.Gio, self.GLib, self.GObject, self.ICal = ECal, Gio, GLib, GObject, ICalGLib
        self.P, self.MOD = ICalGLib.PropertyKind, ECal.ObjModType
        self.changed: Callable[[], None] = lambda: None
        self.clients: dict[str, Any] = {}
        self.views: dict[str, Any] = {}
        self.looks: dict[str, tuple[Any, ...]] = {}
        self.stock_only = False
        self.registry = EDataServer.SourceRegistry.new_sync(None)
        for signal in ("source-added", "source-removed", "source-enabled", "source-disabled"):
            self.registry.connect(signal, lambda *_: self.changed())
        self.registry.connect("source-changed", self.source_changed)

    # Reading

    def sources(self) -> list[Any]:
        found = [s for s in self.registry.list_sources("Calendar") if self.registry.check_enabled(s)]
        return sorted(found, key=lambda s: s.get_uid())

    def look(self, source: Any) -> tuple[Any, ...]:
        return (source.get_display_name(), source.get_extension("Calendar").get_color())

    def source_changed(self, _registry: Any, source: Any) -> None:
        """A calendar renamed or painted; not its connection coming and going, which this says too."""
        if source.get_uid() in self.looks and self.looks[source.get_uid()] != self.look(source):
            self.changed()

    def only_stock(self) -> bool:
        return self.stock_only

    def read(self, since: int, until: int, far: int) -> list[Reading]:
        time.tzset()  # the computer may have moved since
        out: list[Reading] = []
        sources = self.sources()
        self.stock_only = all(s.get_parent() in self.STOCK for s in sources)
        for source in sources:
            uid = source.get_uid()
            self.looks[uid] = self.look(source)
            try:
                client = self.client(source)
                events = self.events(source, client, since, until, far)
            except self.GLib.Error as error:
                log(f"{source.get_display_name()} can't be read: {error.message}")
                self.close(uid)
                out.append((self.calendar(source, None), None))
                continue
            offline = self.offline(source, client) and not events
            out.append((self.calendar(source, client), None if offline else events))
        return out

    def calendar(self, source: Any, client: Any) -> dict[str, Any]:
        looks = source.get_extension("Calendar")
        above = self.registry.find_extension(source, "Collection")  # the online account, else what it's listed under
        above = above or self.registry.ref_source(source.get_parent() or "")
        out = {
            "id": source.get_uid(),
            "name": source.get_display_name(),
            "account": above.get_display_name() if above else "",
            "type": kind_of(looks.get_backend_name() or ""),
            "writable": client is not None and not client.is_readonly(),
        }
        color = hex_color(looks.get_color())
        return {**out, "color": color} if color else out  # no dict | dict: Ubuntu 20.04's Python is 3.8

    def client(self, source: Any) -> Any:
        """The calendar, opened once and kept so: the desktop fetches an online one's changes while it's open."""
        uid = source.get_uid()
        client = self.clients.get(uid)
        if client is None:
            client = self.ECal.Client.connect_sync(source, self.ECal.ClientSourceType.EVENTS, self.WAIT, None)
            self.clients[uid] = client
            # GObject's own connect: a calendar's client has another of the name
            self.GObject.Object.connect(client, "backend-died", lambda *_: (self.close(uid), self.changed()))
            with contextlib.suppress(self.GLib.Error):  # without it, a change is found at the next ten minutes
                _, view = client.get_view_sync("#t", None)
                view.set_flags(self.ECal.ClientViewFlags.NONE)  # what changes from now on, not all there is
                for signal in ("objects-added", "objects-modified", "objects-removed"):
                    view.connect(signal, lambda *_: self.changed())
                view.start()
                self.views[uid] = view
        client.set_default_timezone(self.zone_here())
        return client

    def close(self, uid: str) -> None:
        self.clients.pop(uid, None)
        self.views.pop(uid, None)

    def offline(self, source: Any, client: Any) -> bool:
        """An online calendar out of reach now: what isn't found on it may well be there."""
        if source.get_extension("Calendar").get_backend_name() == "local":
            return False
        return not client.is_online() or not self.Gio.NetworkMonitor.get_default().get_network_available()

    def away(self, uid: str) -> bool:
        """A calendar out of reach now: gone from the desktop's list, not to be opened, or offline."""
        source, client = self.registry.ref_source(uid), self.clients.get(uid)
        return source is None or client is None or self.offline(source, client)

    def events(self, source: Any, client: Any, since: int, until: int, far: int) -> list[Event]:
        _, repeating = client.get_object_list_sync("(has-recurrences?)", None)
        masters, changed = {}, {}  # each repeat, and its times changed on their own, by when they were to be
        for comp in repeating:
            if (rid := comp.get_first_property(self.P.RECURRENCEID_PROPERTY)) is None:
                masters[comp.get_uid()] = comp
            else:
                changed[comp.get_uid(), self.moment(client, rid)[1]] = comp
        mine = self.addresses(source, client)
        found: dict[str, Event] = {}

        def take(comp: Any, times: Callable[[], tuple[bool, int, int]]) -> None:
            try:
                whole, start, end = times()
                last = until if self.has(comp, self.P.RECURRENCEID_PROPERTY) else far
                if start >= last or end < since or (self.repeats(comp) and (comp.get_uid(), start) in changed):
                    return
                event = self.event(
                    source.get_uid(), client, comp, (whole, start, end), masters.get(comp.get_uid()), mine
                )
                if event is not None:
                    found.setdefault(event["id"], event)
            except Exception as error:  # one event that can't be read doesn't hide the rest
                log(f"an event on {source.get_display_name()} can't be read: {error!r}")

        def each(comp: Any, start: Any, end: Any, *_: Any) -> bool:
            take(comp, lambda: (start.is_date(), self.seconds(start), self.seconds(end)))
            return True

        # these as they're kept: the library gives one moved to another day at its old time (22 Dec, both desktops)
        for comp in changed.values():
            take(comp, partial(self.times, client, comp))
        client.generate_instances_sync(since, until, None, each)
        times = " ".join(f'(make-time "{datetime.fromtimestamp(t, UTC):%Y%m%dT%H%M%SZ}")' for t in (until, far))
        _, later = client.get_object_list_sync(f"(and (occur-in-time-range? {times}) (not (has-recurrences?)))", None)
        for comp in later:
            client.generate_instances_for_object_sync(comp, until, far, None, each)
        return sorted(found.values(), key=lambda e: (e["start"], e["id"]))

    def addresses(self, source: Any, client: Any) -> set[str]:
        """Yours on this calendar: which of an event's guests is you."""
        found = {client.get_backend_property_sync("cal-email-address", None)[1]}
        if account := self.registry.find_extension(source, "Collection"):
            found.add(account.get_extension("Collection").get_identity())
        return {address.lower() for address in found if address}

    def event(self, uid: str, client: Any, comp: Any, times: tuple[bool, int, int], master: Any,
              mine: set[str]) -> Event | None:  # fmt: skip
        """An event as `mac_sync` takes it (api/commands.py MacEvent); none for one that's been called off."""
        if (self.text(comp, self.P.STATUS_PROPERTY) or "").upper() == "CANCELLED":
            return None
        all_day, start, end = times
        end = max(end, start + (86400 if all_day else 0))
        own = comp.get_uid()
        repeat = comp if self.repeats(comp) else master
        at, identifier = start, own
        if not self.repeats(comp) and (rid := comp.get_first_property(self.P.RECURRENCEID_PROPERTY)) is not None:
            at = self.moment(client, rid)[1]  # a repeat's time changed on its own: known by when it was to be
            if master is None:  # invited to this time alone: an event of its own
                identifier = f"{own}/RID={at}"
        said = day if all_day else stamp
        out: Event = {
            "id": occurrence(identifier, at),
            "calendar": uid,
            "title": comp.get_summary() or "",
            "all_day": all_day,
            "start": said(start),
            "end": said(end),
            "free": (self.text(comp, self.P.TRANSP_PROPERTY) or "").upper() == "TRANSPARENT",
            "declined": self.declined(comp, mine),
            "alert_min": self.alert(comp, all_day, start, end),
        }
        if place := (comp.get_location() or "").strip():
            out["location"] = place
        if repeat is not None:
            out["series"] = own
            if rule := self.text(repeat, self.P.RRULE_PROPERTY):
                out["rule"] = rule
            if master is not None:
                whole, first = self.moment(client, master.get_first_property(self.P.DTSTART_PROPERTY))
                out["series_start"] = day(first) if whole else stamp(first)
        return out

    def declined(self, comp: Any, mine: set[str]) -> bool:
        guest = comp.get_first_property(self.P.ATTENDEE_PROPERTY)
        while guest is not None:
            address = re.sub(r"^mailto:", "", guest.get_value_as_string() or "", flags=re.IGNORECASE).lower()
            if address in mine:
                return (guest.get_parameter_as_string("PARTSTAT") or "").upper() == "DECLINED"
            guest = comp.get_next_property(self.P.ATTENDEE_PROPERTY)
        return False

    def alarms(self, comp: Any, all_day: bool, start: int, end: int) -> list[tuple[int, Any]]:
        """Its alarms, each with its minutes before it starts; not a calendar app's note that it has none."""
        out = []
        alarm = comp.get_first_component(self.ICal.ComponentKind.VALARM_COMPONENT)
        while alarm is not None:
            trigger = alarm.get_first_property(self.P.TRIGGER_PROPERTY)
            if trigger is not None and (self.text(alarm, self.P.ACTION_PROPERTY) or "").upper() != "NONE":
                from_end = (trigger.get_parameter_as_string("RELATED") or "").upper() == "END"
                minutes = minutes_before(trigger.get_value_as_string(), from_end, start, end, all_day)
                if minutes is not None:
                    out.append((minutes, alarm))
            alarm = comp.get_next_component(self.ICal.ComponentKind.VALARM_COMPONENT)
        return out

    def alert(self, comp: Any, all_day: bool, start: int, end: int) -> int | None:
        """Its alarm nearest it, minutes before it starts; none for none."""
        return min((minutes for minutes, _ in self.alarms(comp, all_day, start, end)), default=None)

    # iCalendar's parts

    def has(self, comp: Any, kind: Any) -> bool:
        return comp.get_first_property(kind) is not None

    def repeats(self, comp: Any) -> bool:
        return self.has(comp, self.P.RRULE_PROPERTY) or self.has(comp, self.P.RDATE_PROPERTY)

    def text(self, comp: Any, kind: Any) -> str | None:
        prop = comp.get_first_property(kind)
        return prop.get_value_as_string() if prop is not None else None

    def all_of(self, comp: Any, kind: Any) -> list[Any]:
        found, prop = [], comp.get_first_property(kind)
        while prop is not None:
            found.append(prop)
            prop = comp.get_next_property(kind)
        return found

    def whole(self, client: Any, uid: str) -> Any:
        """The repeat itself, not one of its times changed on its own."""
        return next(c for c in self.components(client, uid) if not self.has(c, self.P.RECURRENCEID_PROPERTY))

    def strip(self, comp: Any, *kinds: Any) -> None:
        for kind in kinds:
            while (prop := comp.get_first_property(kind)) is not None:
                comp.remove_property(prop)

    def add(self, comp: Any, line: str) -> None:
        comp.add_property(self.ICal.Property.new_from_string(line))

    def zone_here(self) -> Any:
        return self.ECal.util_get_system_timezone() or self.ICal.Timezone.get_utc_timezone()

    def zone(self, client: Any, tzid: str | None) -> Any:
        """The time zone an event names: its calendar's own, or the one everyone calls that."""
        if not tzid:
            return None
        with contextlib.suppress(self.GLib.Error):
            _, found = client.get_timezone_sync(tzid, None)
            if found is not None:
                return found
        return self.ICal.Timezone.get_builtin_timezone(tzid)

    def seconds(self, at: Any) -> int:
        if at.is_date():
            return calendar.timegm((at.get_year(), at.get_month(), at.get_day(), 0, 0, 0))
        return at.as_timet_with_zone(at.get_timezone() or self.zone_here())

    def moment(self, client: Any, prop: Any) -> tuple[bool, int]:
        """A DTSTART, DTEND, RECURRENCE-ID or RDATE: whether it's a whole day, and when."""
        at = self.ICal.Time.new_from_string(prop.get_value_as_string().split("/")[0])  # an RDATE can have its end too
        if at.is_date():
            return True, self.seconds(at)
        if at.is_utc():
            return False, at.as_timet()
        zone = self.zone(client, prop.get_parameter_as_string("TZID")) or self.zone_here()
        return False, at.as_timet_with_zone(zone)

    def times(self, client: Any, comp: Any) -> tuple[bool, int, int]:
        """Whether a component is whole days, its start and its end."""
        all_day, start = self.moment(client, comp.get_first_property(self.P.DTSTART_PROPERTY))
        if (last := comp.get_first_property(self.P.DTEND_PROPERTY)) is not None:
            return all_day, start, self.moment(client, last)[1]
        if self.has(comp, self.P.DURATION_PROPERTY):
            return all_day, start, start + comp.get_duration().as_int()
        return all_day, start, start + (86400 if all_day else 0)

    # Friday's changes

    def apply(self, job: dict[str, Any], memory: Memory) -> dict[str, Any] | None:
        """One of Friday's changes (api/views.py MacWriteOut) made on the desktop's calendar: the answer for
        `mac_written`, with the event as it now is. None for one it can't make now and will: its calendar, or the one
        it's moving to, is offline or not up yet."""
        source = self.registry.ref_source(job["calendar"])
        if source is None or not self.registry.check_enabled(source):
            return None if job["calendar"] in memory.seen else no(job, "That calendar isn't on this computer any more")
        client = None
        try:
            client = self.client(source)
            if job["op"] == "create":
                return self.create(job, source, client, memory)
            if job["op"] == "move":
                return self.move(job, source, client, memory)
            found = self.find(client, job["event"])
            if found is None:
                if self.offline(source, client):
                    return None
                if job["op"] in ("delete", "delete_from"):
                    return {"id": job["id"], "ok": True, **memory.left(job["id"])}  # gone already
                # Friday makes it again, for a change (commands/mac.remake)
                return {**no(job, "The event isn't on that calendar any more"), "gone": True}
            if job.get("moving"):
                return self.send_off(job, client, found, memory)
            return getattr(self, "do_" + job["op"])(job, source, client, found)
        except self.GLib.Error as error:
            if client is None or self.offline(source, client) or (job["op"] == "move" and self.away(job["to"])):
                log(f"{source.get_display_name()} can't take a change now: {error.message}")
                return None
            return no(job, error.message)

    def send_off(self, job: dict[str, Any], client: Any, found: Found, memory: Memory) -> dict[str, Any]:
        """Taken off this calendar to be made elsewhere, or kept only in Friday (`moving`): its description goes along
        in the answer, since Friday never reads one from here (24 Dec, the audit: a meeting's link went with it).
        Written down first, for when the answer is lost and the event gone."""
        if notes := found.comp.get_description():
            memory.leave(job["id"], notes)
        self.remove(client, found)
        return {"id": job["id"], "ok": True, **memory.left(job["id"])}

    def do_save(self, job: dict[str, Any], source: Any, client: Any, found: Found) -> dict[str, Any]:
        if self.change(client, found.comp, job):
            client.modify_object_sync(found.comp, found.mod, self.ECal.OperationFlags.NONE, None)
        return self.done(job, source, client, job["event"])

    def do_delete(self, job: dict[str, Any], source: Any, client: Any, found: Found) -> dict[str, Any]:
        self.remove(client, found)
        return {"id": job["id"], "ok": True}

    def do_delete_from(self, job: dict[str, Any], source: Any, client: Any, found: Found) -> dict[str, Any]:
        """A repeat deleted in Friday goes from this time on: ended just before it, the later times that had been
        changed on their own gone too. (Evolution's own "this and later" left this time there.)"""
        master = found.master
        if master is None or found.at is None:
            return self.do_delete(job, source, client, found)
        uid = master.get_uid()
        all_day, first = self.moment(client, master.get_first_property(self.P.DTSTART_PROPERTY))
        rule = self.text(master, self.P.RRULE_PROPERTY)
        if found.at <= first or not self.repeats(master):
            client.remove_object_sync(uid, None, self.MOD.ALL, self.ECal.OperationFlags.NONE, None)
            return {"id": job["id"], "ok": True}
        for comp in self.components(client, uid):
            rid = comp.get_first_property(self.P.RECURRENCEID_PROPERTY)
            if rid is not None and self.moment(client, rid)[1] >= found.at:
                self.remove(client, Found(comp, self.MOD.THIS, self.rid(comp)))
        comp = self.whole(client, uid)
        for extra in self.all_of(comp, self.P.RDATE_PROPERTY):  # times of its own, beside its rule or with no rule
            if self.moment(client, extra)[1] >= found.at:
                comp.remove_property(extra)
        if rule:
            self.strip(comp, self.P.RRULE_PROPERTY)
            self.add(comp, f"RRULE:{ended_before(rule, found.at, all_day)}")
        client.modify_object_sync(comp, self.MOD.ALL, self.ECal.OperationFlags.NONE, None)
        return {"id": job["id"], "ok": True}

    def do_end_repeat(self, job: dict[str, Any], source: Any, client: Any, found: Found) -> dict[str, Any]:
        """Only its end, on the whole repeat: its days and interval stay the calendar's own."""
        rule = self.text(found.master, self.P.RRULE_PROPERTY) if found.master is not None else None
        if not rule:
            return no(job, "It doesn't repeat on that calendar any more")
        all_day, _ = self.moment(client, found.master.get_first_property(self.P.DTSTART_PROPERTY))
        self.reruled(client, found.master.get_uid(), ended(rule, job.get("rule") or "", all_day))
        return {"id": job["id"], "ok": True}

    def do_repeat(self, job: dict[str, Any], source: Any, client: Any, found: Found) -> dict[str, Any]:
        """A one-off made to repeat."""
        rule = job.get("rule") or ""
        if not re.match(r"FREQ=(DAILY|WEEKLY|MONTHLY|YEARLY)\b", rule):
            return no(job, "Friday's repeat couldn't be read")
        comp = found.master if found.master is not None else found.comp
        all_day, start, end = self.times(client, comp)
        if not all_day and not comp.get_first_property(self.P.DTSTART_PROPERTY).get_parameter_as_string("TZID"):
            self.place(client, comp, all_day, start, end)  # in a time zone, so it stays at its hour as clocks change
        self.reruled(client, comp.get_uid(), rule_here(rule, all_day), comp)
        return self.done(job, source, client, job["event"])

    def reruled(self, client: Any, uid: str, rule: str, comp: Any = None) -> None:
        """The whole repeat with this rule; the times changed on their own stay as they are."""
        if comp is None:
            comp = self.whole(client, uid)
        self.strip(comp, self.P.RRULE_PROPERTY)
        self.add(comp, f"RRULE:{rule}")
        client.modify_object_sync(comp, self.MOD.ALL, self.ECal.OperationFlags.NONE, None)

    def create(self, job: dict[str, Any], source: Any, client: Any, memory: Memory) -> dict[str, Any] | None:
        """A new event. Its id there is written down before it's made, and kept until Friday has the answer: a change
        asked for again (the answer lost, Friday stopped in between) answers with the event made the first time."""
        before = memory.made(job["id"])
        if before is not None:
            if self.find(client, before[1]) is not None:
                return self.done(job, source, client, before[1])
            if self.offline(source, client):
                return None
        if client.is_readonly():
            return no(job, f"{source.get_display_name()} can't be changed from this computer")
        if not job.get("start") or not job.get("end"):
            return no(job, "Friday's new event didn't say when")
        uid = before[1] if before is not None else str(uuid.uuid4())
        comp = self.ICal.Component.new_vevent()
        comp.set_uid(uid)
        if notes := job.get("notes"):
            comp.set_description(notes)
        self.change(client, comp, job)
        return self.done(job, source, client, self.put(job, source, client, comp, uid, memory))

    def put(self, job: dict[str, Any], source: Any, client: Any, comp: Any, uid: str, memory: Memory) -> str:
        """The event made on the calendar; its id there, which a calendar (Exchange) may choose itself."""
        memory.make(job["id"], source.get_uid(), uid)
        _, given = client.create_object_sync(comp, self.ECal.OperationFlags.NONE, None)
        if given and given != uid:
            memory.make(job["id"], source.get_uid(), given)
        return given or uid

    def move(self, job: dict[str, Any], source: Any, client: Any, memory: Memory) -> dict[str, Any] | None:
        """To another of the desktop's calendars: made there whole, its alarms and notes kept, then taken off this
        one; asked for again halfway, it goes on from where it was. The other calendar offline or not up yet, it waits,
        as any change does for its own (24 Dec, the audit: refused five times in two minutes, the move was given up)."""
        target = self.registry.ref_source(job["to"])
        there = self.client(target) if target is not None and self.registry.check_enabled(target) else None
        if there is None or there.is_readonly():
            waits = job["to"] in memory.seen if there is None else self.offline(target, there)
            return None if waits else no(job, "That calendar isn't on this computer, or doesn't take changes")
        before = memory.made(job["id"])
        found = self.find(client, job["event"])
        if found is not None and found.master is not None:
            return no(job, "It repeats on that calendar: change its calendar there")
        uid = before[1] if before is not None else found.comp.get_uid() if found is not None else None
        if uid is None:  # nothing to move: Friday makes it where it's going
            return None if self.offline(source, client) else {"id": job["id"], "ok": True}
        if self.find(there, uid) is None:
            if found is None or self.offline(target, there):
                return None if self.offline(target, there) else {"id": job["id"], "ok": True}
            comp = found.comp.clone()
            own = comp.get_first_property(self.P.X_PROPERTY)
            while own is not None:  # the old calendar's own notes on it
                following = comp.get_next_property(self.P.X_PROPERTY)
                if (own.get_x_name() or "").startswith("X-EVOLUTION-CALDAV"):
                    comp.remove_property(own)
                own = following
            uid = self.put(job, target, there, comp, uid, memory)
        if found is not None:
            self.remove(client, found)
        return self.done(job, target, there, uid)

    def done(self, job: dict[str, Any], source: Any, client: Any, identifier: str) -> dict[str, Any]:
        """The answer, with the event as it now is."""
        answer: dict[str, Any] = {"id": job["id"], "ok": True}
        found = self.find(client, identifier)
        if found is not None:
            event = self.event(source.get_uid(), client, found.comp, self.times(client, found.comp), found.master,
                               self.addresses(source, client))  # fmt: skip
            if event is not None:
                answer["event"] = event
        return answer

    def components(self, client: Any, uid: str) -> list[Any]:
        """Everything the calendar has by that id: the event, and its times changed on their own."""
        try:
            _, found = client.get_objects_for_uid_sync(uid, None)
        except self.GLib.Error as error:
            if error.domain == "e-cal-client-error-quark" and error.code == int(self.ECal.ClientError.OBJECT_NOT_FOUND):
                return []
            raise
        return [c.get_icalcomponent().clone() for c in found]

    def rid(self, comp: Any) -> str:
        """A repeat's time as this version of the desktop's library names it (in UTC on some, not on others)."""
        return self.ECal.Component.new_from_icalcomponent(comp.clone()).get_recurid_as_string()

    def find(self, client: Any, identifier: str) -> Found | None:
        """The event an id names (`occurrence`): a one-off by its own id, wherever it is now; a repeat's time by when
        it was to be."""
        uid, at = apart(identifier)
        uid, _, alone = uid.partition("/RID=")
        comps = self.components(client, uid)
        if not comps and at is not None:
            uid, at, alone = identifier, None, ""  # an id that itself ends in @ and digits
            comps = self.components(client, uid)
        master = next((c for c in comps if not self.has(c, self.P.RECURRENCEID_PROPERTY)), None)
        if master is not None and not self.repeats(master):
            return Found(master, self.MOD.ALL)
        at = int(alone) if alone else at
        if at is None:
            return None
        for comp in comps:
            rid = comp.get_first_property(self.P.RECURRENCEID_PROPERTY)
            if rid is not None and self.moment(client, rid)[1] == at:
                return Found(comp, self.MOD.THIS, self.rid(comp), master, at)
        if master is None:
            return None
        hits: list[Any] = []

        def each(comp: Any, start: Any, *_: Any) -> bool:
            if self.repeats(comp) and self.seconds(start) == at:
                hits.append(comp.clone())
            return True

        client.generate_instances_for_object_sync(master, at - 2 * 86400, at + 2 * 86400, None, each)
        if not hits:
            return None
        rid_text = self.rid(hits[0])
        for kind in (self.P.RRULE_PROPERTY, self.P.RDATE_PROPERTY, self.P.EXDATE_PROPERTY, self.P.EXRULE_PROPERTY):
            self.strip(hits[0], kind)
        return Found(hits[0], self.MOD.THIS, rid_text, master, at)

    def remove(self, client: Any, found: Found) -> None:
        mod = self.MOD.THIS if found.rid else self.MOD.ALL
        client.remove_object_sync(found.comp.get_uid(), found.rid, mod, self.ECal.OperationFlags.NONE, None)

    def change(self, client: Any, comp: Any, job: dict[str, Any]) -> bool:
        """Puts the job's times, and its title, place and alert if it sends them, on the event; whether that changed
        anything."""
        changed = False
        title = job.get("title")
        if title is not None and (comp.get_summary() or "") != title:
            comp.set_summary(title)
            changed = True
        place = job.get("location")
        if place is not None and (comp.get_location() or "") != place:
            self.strip(comp, self.P.LOCATION_PROPERTY)
            if place:
                comp.set_location(place)
            changed = True
        if job.get("start") and job.get("end"):
            all_day = bool(job.get("all_day"))
            start, end = seconds_of(job["start"], all_day), seconds_of(job["end"], all_day)
            now = self.times(client, comp) if self.has(comp, self.P.DTSTART_PROPERTY) else None
            if now is None or now[0] != all_day or abs(now[1] - start) >= 60 or abs(now[2] - end) >= 60:
                self.place(client, comp, all_day, start, end)
                changed = True
        alerts = job.get("alerts")
        if alerts is not None and self.has(comp, self.P.DTSTART_PROPERTY):
            wanted, alarms = (alerts[0] if alerts else None), self.alarms(comp, *self.times(client, comp))
            nearest = min((minutes for minutes, _ in alarms), default=None)
            if nearest != wanted:
                for minutes, alarm in alarms:  # ones farther out kept, so it stays the nearest; none at all for []
                    if wanted is None or minutes <= wanted or minutes == nearest:
                        comp.remove_component(alarm)
                if wanted is not None:
                    away = f"-PT{wanted}M" if wanted >= 0 else f"PT{-wanted}M"  # on a whole day itself, after it starts
                    alarm = self.ICal.Component.new_from_string(
                        f"BEGIN:VALARM\nACTION:DISPLAY\nTRIGGER;RELATED=START:{away}\nEND:VALARM"
                    )
                    alarm.set_description(comp.get_summary() or "")
                    comp.add_component(alarm)
                changed = True
        return changed

    def place(self, client: Any, comp: Any, all_day: bool, start: int, end: int) -> None:
        """An event's times: whole days as days, others in the event's own time zone, or this computer's."""
        kept = comp.get_first_property(self.P.DTSTART_PROPERTY)
        tzid = kept.get_parameter_as_string("TZID") if kept is not None else None
        zone = self.zone(client, tzid)
        if zone is None:
            zone = self.zone_here()
            tzid = zone.get_tzid()
            with contextlib.suppress(self.GLib.Error):
                client.add_timezone_sync(zone, None)
        self.strip(comp, self.P.DTSTART_PROPERTY, self.P.DTEND_PROPERTY, self.P.DURATION_PROPERTY)
        for name, at in (("DTSTART", start), ("DTEND", end)):
            if all_day:
                self.add(comp, f"{name};VALUE=DATE:{day(at).replace('-', '')}")
                continue
            # its own hour there, which the library then calls UTC: read as that, events landed hours off (22 Dec)
            hour = self.ICal.Time.new_from_timet_with_zone(at, 0, zone)
            local = (
                f"{hour.get_year():04d}{hour.get_month():02d}{hour.get_day():02d}"
                f"T{hour.get_hour():02d}{hour.get_minute():02d}{hour.get_second():02d}"
            )
            if not tzid or tzid == "UTC":
                self.add(comp, f"{name}:{local}Z")
            else:
                named = f'"{tzid}"' if re.search(r"[:;,]", tzid) else tzid
                self.add(comp, f"{name};TZID={named}:{local}")


def no(job: dict[str, Any], why: str) -> dict[str, Any]:
    return {"id": job["id"], "ok": False, "error": why}


def say(stands: str) -> None:
    print(stands, flush=True)


def ends_with(parent: int) -> None:
    """Friday stopped, however it did: so does this."""
    while os.getppid() == parent:
        time.sleep(1)
    os._exit(0)


def main() -> int:
    parser = argparse.ArgumentParser(description="The desktop's calendars, for Friday")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--parent", type=int, required=True)
    given = parser.parse_args()
    accounts = accounts_service(data_dirs())
    try:
        desktop = Desktop()
    except Exception as error:  # no library, no such version of it, or no Evolution Data Server to talk to
        log(f"this desktop's calendars can't be read: {error}")
        say("package" if accounts else "none")
        return 0
    threading.Thread(target=ends_with, args=(given.parent,), daemon=True).start()
    bridge = Bridge(desktop, Friday(given.port), Memory(given.state), time.time, say, accounts)
    glib = desktop.GLib
    due: list[int] = []

    def read() -> bool:
        due.clear()
        again = bridge.look()
        if again and not due:
            due.append(glib.timeout_add_seconds(again, read))
        return False

    def changed() -> None:
        if not due:  # read once, a moment after the first of several changes
            due.append(glib.timeout_add_seconds(SETTLE, read))

    def write() -> bool:
        bridge.write()
        return True

    desktop.changed = changed
    read()
    write()
    # as a change does, so not while a try is waiting already (23 Dec, the audit: each ten minutes that couldn't be read
    # began another chain of tries, until there were several a second)
    glib.timeout_add_seconds(SEND_EVERY, lambda: changed() or True)
    glib.timeout_add_seconds(WRITE_EVERY, write)
    glib.MainLoop().run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
