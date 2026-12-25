"""Friday inside a page (change 1): what the web app asks of the server, answered here instead, in the same words. Every
command and question runs through the server's own `execute` and `run` (server/app.py); only what FastAPI does around
them is done here: reading the address and the body, saying what's wrong with them, and writing the answer down.
tests/page/test_serve.py asks both the same and holds them equal.
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
from functools import cache, cached_property
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from pydantic import BaseModel, TypeAdapter, ValidationError, create_model

from friday.api.types import CommandResult
from friday.commands.all import REGISTRY
from friday.commands.backups import CHOSEN, backup
from friday.commands.registry import Spec
from friday.commands.whatif import REPLACED
from friday.core.items import FieldError
from friday.devices.changes import Step
from friday.page.asked import Question, Questions
from friday.page.planner import Other, PagesSupervisor
from friday.planner.store import generation
from friday.server import app as server
from friday.server.app import PREVIEW, Answer, Preview, Services, camel, has_required, query_by_get
from friday.server.events import Hub
from friday.server.jobs import PLANNING, run_due
from friday.server.link import Link

NO_PLUGINS = Path("/nowhere")
LATER = (0, "")  # no answer yet
NEWEST = "whatif"  # only the newest try counts, as on a server (commands/whatif.py)


class Telling(Hub):
    """The server's events, told to the page as they happen (it listens to nothing over a wire)."""

    def __init__(self, tell: Callable[[str, Any], None]) -> None:
        super().__init__()
        self.tell = tell

    def publish(self, event: str, data: Any = None) -> None:
        self.tell(event, {} if data is None else data)


@dataclass
class Asked:
    """A question as the server's own functions read one: its headers, by their small-letter names."""

    headers: Mapping[str, str] = field(default_factory=dict)


class Wrong(Exception):
    """What was sent can't be read as what the command takes: said as FastAPI says it."""

    def __init__(self, where: str, errors: list[Any]) -> None:
        self.detail = [e | {"loc": [where, *e["loc"]]} for e in errors]


class Page:
    def __init__(self, db_path: Path, tell: Callable[[str, Any], None], clock: Callable[[], int] = server.wall_clock,
                 other: Other | None = None) -> None:  # fmt: skip
        """`other`: the page's worker that makes full plans; without one, a plan is made here when it's asked for."""
        self.questions = Questions(self.generation, lambda job: self.supervising().lent().send(job, self.questions),
                                   lambda: self.supervising().spawn())  # fmt: skip
        self.looking = Questions(self.generation, lambda _: None, lambda: None)  # what Friday looks into by itself
        # one asked again with a plan made for it is asked at the same moment
        self.services = Services(
            db_path, lambda: self.questions.now or self.looking.now or clock(), NO_PLUGINS, Telling(tell)
        )
        self.planner: PagesSupervisor | None = None
        if other is not None:
            self.planner = PagesSupervisor(other, db_path, self.services.hub, clock, NO_PLUGINS)
            self.services.supervisor = self.planner
            self.planner.request(0, reason="start")

    def planning(self) -> float | None:
        """Goes on with a full plan: what's due of it is done. In how many seconds there's more, or None when that waits
        for a change or for the other worker."""
        if not self.planner or self.questions.waiting:  # what you asked goes first
            return None
        with self.services.connection() as conn:
            self.planner.turn(conn)
        if self.planner.idle() and (job := self.looking.needs()):  # with nothing of yours to plan
            self.planner.reached.send(job, self.looking)
        return self.planner.more_in()

    def planned(self, answer: bytes) -> float | None:
        """The other worker's answer."""
        if self.planner:
            self.planner.reached.hear(answer)
        return self.planning()

    def generation(self) -> int:
        with self.services.connection() as conn:
            return generation(conn, 1)

    def supervising(self) -> PagesSupervisor:
        assert self.planner is not None  # or no question would wait
        return self.planner

    def planner_gone(self, why: str) -> float | None:
        """The other worker ended by itself, or never began: short of memory, as on a phone; what the browser says of
        it is there for a bug report (Diagnose)."""
        if self.planner:
            self.planner.reached.ended(why)
        return self.planning()

    def minute(self) -> None:
        """What's due by now of the jobs a server runs while you're away: the page calls it when it opens, then each
        minute."""
        with self.services.connection() as conn:
            backups = self.services.db_path.parent / "backups"
            run_due(conn, self.services.clock(), self.services.hub, self.planner, backups, without=PLANNING)
        if self.planner and not self.looking.waiting:
            self.looking.ask(Question("jobs", self.look_into, lambda _: None, self.services.clock()))

    def look_into(self) -> None:
        """The jobs that make plans of their own, for your Inbox."""
        with self.services.connection() as conn:
            backups = self.services.db_path.parent / "backups"
            run_due(conn, self.services.clock(), self.services.hub, self.planner, backups, only=PLANNING)

    def to_save(self) -> str:
        """A copy of the whole week, for the browser to save as a file (Settings → Back up): where it is. (Not `copy`:
        what the browser's Python hands over has one of its own.)"""
        with self.services.connection() as conn:
            return str(backup(conn, self.services.db_path.parent / "copy", 1, date.today()))

    def chosen(self) -> str:
        """Where a backup you chose is put, for `backup_look` and `backup_restore`, which check it."""
        target = self.services.db_path.parent / "backups" / CHOSEN
        target.parent.mkdir(exist_ok=True)
        return str(target)

    # ---- your other devices (server/link.py): what's to send them, and what they sent ----

    @cached_property
    def link(self) -> Link:
        return Link(self.services.hub, self.planner)

    def note_changes(self) -> None:
        with self.services.connection() as conn:
            if Step(conn).joined():
                self.link.noted(conn)

    def to_send(self) -> bytes | None:
        with self.services.connection() as conn:
            return self.link.to_send(conn) if Step(conn).joined() else None

    def arrived(self) -> None:
        with self.services.connection() as conn:
            self.link.arrived(conn)

    def heard(self, sent: bytes) -> float | None:
        """What another device sent; in how many seconds there's more of a plan to do, as `planning` says it."""
        with self.services.connection() as conn:
            self.link.heard(conn, bytes(sent))
        return self.planning()

    def answer(self, method: str, url: str, body: str | None, headers: Mapping[str, str],
               later: Callable[[int, str], None] | None = None) -> tuple[int, str]:  # fmt: skip
        """The status and the JSON for what the web app asked; `LATER` when it waits for a plan, and `later` is given
        them once it's made (page/asked.py)."""
        run = lambda: self.answered(method, url, body, headers)  # noqa: E731
        if self.planner is None or later is None:
            return run()
        name, said = urlsplit(url).path.rsplit("/", 1)[-1], list[tuple[int, str]]()
        if name == NEWEST:
            self.questions.replaced(name, (422, written_down(server.refused(FieldError("changes", REPLACED))[1])))
        waited = False

        def done(answer: tuple[int, str]) -> None:
            later(*answer) if waited else said.append(answer)

        waited = not self.questions.ask(Question(name, run, done, self.services.clock()))
        return LATER if waited else said[0]

    def answered(self, method: str, url: str, body: str | None, headers: Mapping[str, str]) -> tuple[int, str]:
        parts = urlsplit(url)
        asked = Asked({k.lower(): v for k, v in headers.items()})
        try:
            status, said = self.found(method, unquote(parts.path), parts.query, body, asked)
            if parts.path.startswith("/api/c/"):
                self.note_changes()
        except Wrong as wrong:
            status, said = 422, {"detail": wrong.detail}
        except Exception as error:  # noqa: BLE001 (said to you, and kept in Settings → Advanced → Diagnose)
            status, said = server.refused(error) or server.failed(self.services, method, parts.path, 1, error)
        return status, written_down(said)

    def found(self, method: str, path: str, address: str, body: str | None, asked: Asked) -> Answer:
        _, _, kind, name = path.split("/", 3) if path.count("/") == 3 else ("", "", "", "")
        spec = REGISTRY.get(name)
        if spec is None or spec.mutates != (kind == "c") or kind not in ("c", "q"):
            return 404, {"detail": "Not Found"}
        by_get = not spec.mutates and query_by_get(spec)
        if method != ("GET" if by_get else "POST"):
            return 405, {"detail": "Method Not Allowed"}
        given = parse_qs(address, keep_blank_values=True)
        if spec.mutates:
            how = read(Preview, given.get("preview", ["false"])[-1], "query", "preview")
            out = server.execute(self.services, spec, asked, sent(spec, body), PREVIEW[how],
                                 asked.headers.get("idempotency-key"))  # fmt: skip
        else:
            inp = read(spec.input_type, in_address(spec.input_type, given), "query") if by_get else sent(spec, body)
            out = server.look(self.services, spec, asked, inp)
        return 200, written(spec).dump_python(written(spec).validate_python(out, from_attributes=True), mode="json",
                                              by_alias=True)  # fmt: skip


def written_down(said: Any) -> str:
    return json.dumps(said, ensure_ascii=False, separators=(",", ":"))


def in_address(model: type[BaseModel], given: Mapping[str, list[str]]) -> dict[str, Any]:
    """What an address says of each field: all of it where the field is a list, else the last."""
    lists = {f.alias or name for name, f in model.model_fields.items() if "list[" in str(f.annotation)}
    return {k: v if k in lists else v[-1] for k, v in given.items()}


def sent(spec: Spec, body: str | None) -> Any:
    """The body as the command takes it; {} for none where nothing has to be said."""
    if not body:
        if has_required(spec.input_type):
            raise Wrong("body", [{"type": "missing", "loc": (), "msg": "Field required", "input": None}])
        return {}
    try:
        said = json.loads(body)
    except json.JSONDecodeError as e:
        raise Wrong("body", [{"type": "json_invalid", "loc": (e.pos,), "msg": "JSON decode error", "input": {},
                              "ctx": {"error": e.msg}}]) from None  # fmt: skip
    return read(spec.input_type, said, "body") if said is not None or has_required(spec.input_type) else {}


def read(kind: Any, said: Any, where: str, *name: str) -> Any:
    try:
        return adapter(kind).validate_python(said)
    except ValidationError as e:
        raise Wrong(where, [w | {"loc": (*name, *w["loc"])} for w in e.errors(include_url=False)]) from None


@cache
def adapter(kind: Any) -> TypeAdapter:
    return TypeAdapter(kind)


@cache
def written(spec: Spec) -> TypeAdapter:
    """How its answer is written down: a command's, with what came of it around what it gives."""
    if not spec.mutates:
        return TypeAdapter(spec.output_type)
    return TypeAdapter(
        create_model(f"{camel(spec.name)}Result", __base__=CommandResult, result=(spec.output_type, ...))
    )
