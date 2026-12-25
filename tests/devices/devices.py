"""Made-up devices of one person, each with a whole Friday of its own, and what they tell each other."""

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from friday.core.items import FieldError
from friday.core.numbers import begin
from friday.core.time import format_local, to_local
from friday.devices.changes import TABLES, Said, Step
from tests.commands.helpers import MONDAY_9, TZ, App, new_app


@dataclass
class Device:
    app: App
    step: Step
    sent: int = 0
    fast_min: int = 0  # how far ahead its clock is
    heard: list[str] = field(default_factory=list)  # as sent: what a message is read from

    @property
    def conn(self) -> Any:
        return self.app.conn

    @property
    def ms(self) -> int:
        return (self.app.now_utc + self.fast_min) * 60_000

    def do(self, command: str, /, **payload: Any) -> Any:
        out = self.app.do(command, **payload)
        self.step.say(self.ms)
        return out

    def tells(self) -> list[Said]:
        """What it has to say since the last time, by way of the text it's sent as."""
        said, self.sent = self.step.mine_since(self.sent)
        return as_sent(said)

    def hears(self, said: Iterable[Said]) -> int:
        return self.step.hear(said, self.ms)

    # what tests/stress/random_worlds.change asks of a world
    @property
    def now(self) -> int:
        return self.app.now_utc

    def local(self, moment: int) -> str:
        return format_local(to_local(moment, TZ))

    def later(self, minutes: int) -> None:
        self.app.now_utc += minutes

    def try_do(self, command: str, /, **payload: Any) -> Any:
        try:
            return self.do(command, **payload)
        except FieldError as refused:
            return str(refused)


def as_sent(said: Iterable[Said]) -> list[Said]:
    return [Said(*one) for one in json.loads(json.dumps(list(said)))]


def new_device(folder: Path, number: int, now: str = MONDAY_9) -> Device:
    folder.mkdir(parents=True)
    app = new_app(folder, now)
    begin(app.conn, number)
    step = Step(app.conn)
    step.watch()
    device = Device(app, step)
    step.say(device.ms)
    return device


def together(folder: Path, count: int = 2) -> list[Device]:
    """One person's devices, in step, knowing the same settings."""
    first, *others = [new_device(folder / str(n), 7 + n) for n in range(count)]
    for other in others:  # joining: what the first says stands, and the joining one's own first settings go
        for table in ("in_step", *TABLES):
            other.conn.execute(f"DELETE FROM {table}" + (" WHERE key != 'device'" if table == "kv" else ""))
        other.conn.execute("DELETE FROM touched")
        other.hears(as_sent(first.step.everything()))
        other.sent = other.step.last("arrived")
    first.sent = first.step.last("arrived")
    return [first, *others]


def share(devices: list[Device]) -> None:
    """Everyone hears everyone."""
    told = [(d, d.tells()) for d in devices]
    for d, said in told:
        for other in devices:
            if other is not d:
                other.hears(said)


def week(device: Device) -> dict[str, list[Any]]:
    """All that devices keep in step, as it stands in the tables."""
    out = {}
    for name, table in TABLES.items():
        found = []
        for r in device.conn.execute(f"SELECT * FROM {name}"):
            if not table.keeps(r):
                continue
            row = {k: v for k, v in dict(r).items() if k not in table.here}
            if table.by_entry:
                row["value"] = json.loads(row["value"])
            found.append(row)
        out[name] = sorted(found, key=lambda r: json.dumps(r, sort_keys=True))
    return out


def as_it_says(device: Device) -> None:
    """Its tables are what's said of them: nothing was written that isn't said, or said and not written."""
    for name, table in TABLES.items():
        keys = {k for (k,) in device.conn.execute("SELECT DISTINCT key FROM in_step WHERE tbl = ?", [name])}
        for r in device.conn.execute(f"SELECT * FROM {name}").fetchall():
            if table.keeps(r):
                keys.add(json.dumps([r[c] for c in table.key], separators=(",", ":")))
        for key in sorted(keys):
            was, now = device.step.row(name, key), device.step.as_said(name, key)
            assert not device.step.differs(was, now), (name, key, was, now)
    assert device.conn.execute("PRAGMA foreign_key_check").fetchall() == []
