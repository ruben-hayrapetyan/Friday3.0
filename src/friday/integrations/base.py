"""What every integration is (10 Nov: "since this app is not only for university students, the
personally tailored list of canvas, gmail, calendar, and syllabus is not enough"): a connector that reads a service's
to-dos as `Remote`s and, when it works both ways, writes done and reopen back. The shared sync (integrations/sync.py)
does everything else the same way for all of them: stored once, changed in place, gone means done, your edits kept.

A connector speaks to its service only through `Http`, which says every failure in words to act on and never puts the
token in one; tests hand it a fake service (tests/integrations/kit.py)."""

import hashlib
import json
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, ClassVar, Literal, Protocol

import httpx

TIMEOUT_S = 30
GONE = (404, 410)


@dataclass(frozen=True)
class Remote:
    """One to-do as the service has it, in Friday's terms. `due` is local ("2026-11-20" for a whole day,
    "2026-11-20T17:00" for a time) or UTC ("…Z"); `minutes` is the service's own length, when it keeps one."""

    external_id: str
    title: str
    due: str | None = None
    minutes: int | None = None
    notes: str = ""
    url: str | None = None
    done: bool = False
    firm: bool = True  # its due is a deadline; False: the day you meant to do it (Todoist's due beside a deadline)

    def digest(self) -> str:
        """Changes when anything Friday reads from it changes."""
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True)
class Caps:
    two_way: bool = True  # done and reopen in Friday go back to the service
    lengths: bool = False  # the service keeps a length (an estimate, a duration)
    kind: str = "Task"  # what a to-do from it is when its title says nothing more (C97): "Task", or "Work task"
    on_mac: bool = False  # read and written by the Mac app (Apple Reminders), not over the internet
    lists: bool = False  # you choose which of its lists are read (Notion's databases); its ids are "<list>/<to-do>"
    # (or it says which list each is in: `members`, Apple Reminders)
    list_in_id: bool = False  # its ids are "<list>/<to-do>": one moved to another list there has a new one
    off_removes: bool = False  # a list switched off takes its to-dos out of Friday at once, not asking (Reminders)
    gone_is_done: bool = True  # one no longer there was done there; not for Slack's mentions, which only age out
    late_ok: bool = True  # an open task overdue by under a year still comes in; not a school's (a missed deadline)
    # each one read by your AI as mail is, only what asks you to do something coming to the Inbox (Slack's mentions:
    # 3 Dec, a tester saw every mention there; the user's choice "Your AI reads it"); with no AI, they wait unread
    ai_reads: bool = False


Problem = Literal["token", "access", "rate", "down", "answer"]


class ConnectorError(RuntimeError):
    """A failure in words to act on; `problem` says which kind, for the contract and the status line."""

    def __init__(self, problem: Problem, message: str, retry_after_s: int | None = None):
        super().__init__(message)
        self.problem, self.retry_after_s = problem, retry_after_s


@dataclass(frozen=True)
class Here:
    """What Friday knows that a connector's read goes by (one with a `here` is told, 23 Dec): the time, your timezone,
    and each to-do of its that's still kept in step, by its id there, with the due it had when last read (on your
    clock, None without one)."""

    now: datetime
    timezone: str | None
    known: dict[str, str | None]


class Connector(Protocol):
    kind: ClassVar[str]  # the source kind ("todoist")
    name: ClassVar[str]  # what the app calls the service ("Todoist")
    caps: ClassVar[Caps]

    def check(self) -> str:
        """The account the token belongs to, said back to you ("ruben@…"); ConnectorError when it doesn't work."""
        ...

    def read(self) -> list[Remote]:
        """Every to-do of yours the service has open now."""
        ...

    def write(self, external_id: str, op: Literal["done", "reopen"]) -> None:
        """Mark it done, or open again, there. Done twice is no error."""
        ...

    # And only where a service needs it (the sync asks with hasattr): `here`, what Friday knows (Here), set before a
    # read; `unsaid(ids)`, those of the to-dos missing from the read that this read couldn't have shown (in a list no
    # longer read, before the days asked for), so nothing says they were done; `held_back()`, those it saw that aren't
    # for Friday now (in a list switched off, given to someone else): out of your plan, not done; `open_there(id,
    # said)`, asked of one missing from the read (`said`: its text as last read), whether it's to do there all the same,
    # so it left your plan without being done (False: finished, or gone); `remember`, what a read learned that the next
    # ones go by, kept in the source's config.


Transport = httpx.BaseTransport | None  # a fake service, in tests


def signed_out(name: str) -> ConnectorError:
    """A sign-in the service no longer takes, or won't renew (24 Dec, the audit: "make a new token and paste it again",
    over a Sign in button; or the service's own "AADSTS70000: …")."""
    return ConnectorError("token", f"{name}'s sign-in ran out or was taken back: press Sign in again")


@dataclass
class Http:
    """A service's API: its address, your token as it wants it, and failures said plainly."""

    name: str
    base: str
    headers: dict[str, str]
    transport: Transport = None
    sent: list[str] = field(default_factory=list)  # method and path of each request, for the contract
    fresh: Callable[[], dict[str, str]] | None = None  # headers made for each request (a signed-in service's token)
    signs_in: bool = False  # connected by signing in on the service's page (integrations/oauth.py): no token to paste

    def client(self) -> httpx.Client:
        headers = self.headers | (self.fresh() if self.fresh else {})
        return httpx.Client(base_url=self.base, headers=headers, timeout=TIMEOUT_S, transport=self.transport)

    def call(self, method: str, path: str, allow: tuple[int, ...] = (), **kw: Any) -> httpx.Response:
        """The answer; a failure said in words, except the statuses in `allow`, which the connector reads itself (a
        GraphQL service's 400 says what went wrong in its body)."""
        self.sent.append(f"{method} {path}")
        try:
            with self.client() as client:
                answer = client.request(method, path, **kw)
        except httpx.TimeoutException as error:
            raise ConnectorError("down", f"{self.name} didn't answer in time: Friday tries again shortly") from error
        except httpx.HTTPError as error:
            raise ConnectorError("down", f"Friday couldn't reach {self.name}: check the internet connection") from error
        if answer.status_code in allow:
            return answer
        if answer.status_code in (401, 407):
            if self.signs_in:
                raise signed_out(self.name)
            raise ConnectorError("token", f"{self.name} didn't accept the token: make a new one and paste it again")
        if answer.status_code == 403:
            raise ConnectorError("access", f"{self.name} refused: the token can't see this (check its permissions)")
        if answer.status_code == 429:
            after = answer.headers.get("retry-after", "")
            wait = int(after) if after.isdecimal() else None
            raise ConnectorError("rate", f"{self.name} asked Friday to slow down: it tries again later", wait)
        if answer.status_code >= 500:
            raise ConnectorError("down", f"{self.name} is having trouble ({answer.status_code}): Friday tries again")
        if answer.status_code >= 400:
            raise ConnectorError("answer", f"{self.name} refused the request ({answer.status_code})")
        return answer

    def json(self, method: str, path: str, allow: tuple[int, ...] = (), **kw: Any) -> Any:
        return self.body_of(self.call(method, path, allow, **kw))

    def one(self, path: str, **kw: Any) -> Any:
        """One thing, asked for by its id; None when it's gone."""
        answer = self.call("GET", path, allow=GONE, **kw)
        return None if answer.status_code in GONE else self.body_of(answer)

    def body_of(self, answer: httpx.Response) -> Any:
        try:
            return answer.json()
        except ValueError as error:
            raise ConnectorError("answer", f"{self.name} answered with something Friday can't read") from error


def pages(fetch: Callable[[str | None], tuple[list[Any], str | None]], most: int = 100) -> Iterator[Any]:
    """Every result of a paged list, following the cursor; at most `most` pages (a runaway cursor stops)."""
    cursor: str | None = None
    for _ in range(most):
        found, cursor = fetch(cursor)
        yield from found
        if not cursor:
            return
