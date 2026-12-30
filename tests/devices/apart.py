"""One person's Friday as two: a laptop, which has the calendars, and a phone where every command is given. What passes
on one device (tests/commands, tests/sync) is to pass with the two of them: run those with FRIDAY_TWO_DEVICES=1."""

import re
from typing import Any

from friday.api.types import CommandResult
from friday.core.db import connect
from friday.core.numbers import begin
from friday.core.problems import kept
from friday.core.time import format_utc
from friday.devices.changes import OWN
from friday.server.events import Hub
from friday.server.link import Link
from tests.commands.helpers import App

# What only the device that has your calendars, your mail and what they brought can be asked
LAPTOPS = re.compile(
    r"suggestion|mac_|google|calendar_set|calendar_link|source|sync|inbox|mail|integration|service|phone|backup|"
    r"restore|update|repeats_|merge|status|upload|canvas|reread|series_accept|series_reject"
)
PHONES = 100_000  # what the phone does is numbered from here on


class Apart(App):
    """`conn` is the laptop's; what's asked is asked of the phone."""

    def begin(self, folder: Any) -> "Apart":
        self.phone = App(connect(folder / "phone.db"), self.now_utc)
        self.links = {id(a): Link(Hub(), None, self.ms) for a in (self, self.phone)}
        self.n = 0
        begin(self.conn, 7)
        begin(self.phone.conn, 8)
        # numbered apart, so an undo is asked of the device that did it
        log = (
            "INSERT INTO command_log (id, command, input, result, actor, at_utc) VALUES (?, 'x', '{}', '{}', 'you', ?)"
        )
        self.phone.conn.execute(log, [PHONES, format_utc(self.now_utc)])
        first, second = self.links[id(self)], self.links[id(self.phone)]
        invited = first.invite(self.conn, "Laptop")
        second.look(self.phone.conn, invited.said)
        letter = first.to_send(self.conn)
        assert letter is not None
        self.n += 1
        first.arrived(self.conn, self.n, "box")
        second.join(self.phone.conn, "box", [(self.n, letter.said)], "Phone", False)
        self.share()
        return self

    def ms(self) -> int:
        return self.now_utc * 60_000

    def share(self) -> None:
        """Until neither has anything to say."""
        self.phone.now_utc = self.now_utc
        for _ in range(8):
            said = False
            for a, b in ((self, self.phone), (self.phone, self)):
                if (letter := self.links[id(a)].to_send(a.conn)) is None:
                    continue
                said, self.n = True, self.n + 1
                self.links[id(a)].arrived(a.conn, self.n, "box")
                self.links[id(b)].came(b.conn, "box", [(self.n, letter.said)])
                unread = [p for p in kept(b.conn, 1) if p["where"] == "Devices"]
                assert unread == [], unread
            if not said:
                return
        raise AssertionError("they never stop talking")

    def whose(self, command: str, payload: dict[str, Any]) -> App:
        if LAPTOPS.match(command) or (command == "settings_set" and payload.get("key") in {*OWN, "gcal"}):
            return self
        if command == "undo":
            return self if (payload.get("command_id") or PHONES) < PHONES else self.phone
        return self.phone

    def do(self, command: str, /, **payload: Any) -> Any:
        return self.asked(command, payload, App.do, payload)

    def full(self, command: str, /, **options: Any) -> CommandResult:
        return self.asked(command, options.get("payload", {}), App.full, options)

    def asked(self, command: str, payload: dict[str, Any], how: Any, given: dict[str, Any]) -> Any:
        self.share()
        of = self.whose(command, payload)
        of.actor = self.actor
        out = how(of, command, **given)
        result = out if isinstance(out, CommandResult) else of.results[-1]
        if of is not self and how is App.do:
            self.results.append(result)
        self.share()
        return out
