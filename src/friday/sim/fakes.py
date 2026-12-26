"""Stand-ins for Google Calendar, Gmail and the Anthropic client, for tests and `fridayd demo`: calendars and mail
held in memory with the same call chains (`service.events().list(...).execute()`), times given back in the
calendar's offset as Google does, and an AI that answers from a script."""

import base64
import itertools
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

from dateutil.rrule import rrulestr
from googleapiclient.errors import HttpError

# The calendars' timezone, not a fixed offset: a fixed -04:00 put every time after the clocks went back an hour
# early, and a weekly repeat made in October came back at 2pm instead of 3pm in November.
EASTERN = ZoneInfo("America/New_York")


class Call:
    def __init__(self, answer: Callable[[], Any]):
        self.answer = answer

    def execute(self) -> Any:
        return self.answer()


def instant(part: dict[str, str]) -> datetime:
    return datetime.fromisoformat(part.get("dateTime") or part["date"] + "T00:00:00+00:00")


class FakeGoogle:
    def __init__(
        self,
        calendars: dict[str, list[dict[str, Any]]] | None = None,
        primary: str | None = None,
        names: dict[str, str] | None = None,
        rules: dict[str, str] | None = None,
        roles: dict[str, str] | None = None,
        reminders: dict[str, int | list[dict[str, Any]]] | None = None,
    ):
        self.calendars_by_id = calendars or {}
        self.rules = rules or {}  # a repeating event's id → its RRULE, for the event its instances come from
        self.primary = primary
        self.names = {cid: cid.split("@")[0] for cid in self.calendars_by_id} | (names or {})
        self.roles = roles or {}  # a calendar's accessRole ("reader" for one shared read-only); else you own it
        # a calendar's default reminders: its pop-up, minutes before its events, or all of them as Google lists them
        self.reminders = {
            c: [{"method": "popup", "minutes": r}] if isinstance(r, int) else r for c, r in (reminders or {}).items()
        }
        self.ids = itertools.count(1)
        self.used: set[tuple[str, str]] = set()  # ids each calendar has given: a deleted event's is never given again
        self.writes: list[str] = []
        self.patches: list[dict[str, Any]] = []  # what each patch sent
        self.instances_fail = 0  # how many lookups of a repeat's times fail first (Google down a moment)

    def calendarList(self) -> "FakeGoogle":  # noqa: N802 (Google's name)
        return self

    def calendars(self) -> "FakeGoogle":
        return self

    def events(self) -> "Events":
        return Events(self)

    def list(self, pageToken: str | None = None) -> Call:  # noqa: N803
        listed = [
            {"id": c, "summary": self.names[c], "primary": c == self.primary}
            | ({"accessRole": self.roles[c]} if c in self.roles else {})
            | ({"defaultReminders": self.reminders[c]} if c in self.reminders else {})
            for c in self.calendars_by_id
        ]
        return Call(lambda: {"items": listed})

    def get(self, calendarId: str) -> Call:  # noqa: N803
        def found() -> dict[str, Any]:
            if calendarId not in self.calendars_by_id:
                raise HttpError(SimpleNamespace(status=404, reason="Not Found"), b"Not Found")
            return {"id": calendarId, "defaultReminders": self.reminders.get(calendarId, [])}

        return Call(found)

    def insert(self, body: dict[str, Any]) -> Call:
        def make() -> dict[str, Any]:
            cid = f"friday{next(self.ids)}@group"
            self.calendars_by_id[cid], self.names[cid] = [], body["summary"]
            return {"id": cid}

        return Call(make)


class Events:
    def __init__(self, google: FakeGoogle):
        self.google = google

    def list(self, calendarId: str, pageToken: str | None = None, **params: Any) -> Call:  # noqa: N803
        def found() -> dict[str, Any]:
            low, high = params.get("timeMin"), params.get("timeMax")
            return {
                "items": [
                    e
                    for e in self.google.calendars_by_id[calendarId]
                    if (low is None or instant(e["end"]) > datetime.fromisoformat(low))
                    and (high is None or instant(e["start"]) < datetime.fromisoformat(high))
                ]
            }

        return Call(found)

    def get(self, calendarId: str, eventId: str) -> Call:  # noqa: N803
        rule = self.google.rules.get(eventId)

        def held() -> dict[str, Any]:
            found = next((e for e in self.google.calendars_by_id.get(calendarId, []) if e["id"] == eventId), None)
            if found is None and (calendarId, eventId) in self.google.used:  # one deleted: Google has it still
                return {"id": eventId, "status": "cancelled"}
            if found is None and not rule:  # as Google answers for an event it doesn't have
                raise HttpError(SimpleNamespace(status=404, reason="Not Found"), b"Not Found")
            return (found or {}) | {"id": eventId} | ({"recurrence": [f"RRULE:{rule}"]} if rule else {})

        return Call(held)

    def insert(self, calendarId: str, body: dict[str, Any]) -> Call:  # noqa: N803
        event = local_times(body) | {"id": body.get("id") or f"e{next(self.google.ids)}"}

        def make() -> dict[str, Any]:
            events = self.google.calendars_by_id[calendarId]
            if (calendarId, event["id"]) in self.google.used or any(e["id"] == event["id"] for e in events):
                # as Google refuses an id it has, or had
                raise HttpError(
                    SimpleNamespace(status=409, reason="Conflict"), b"The requested identifier already exists"
                )
            events.append(event)
            self.google.used.add((calendarId, event["id"]))
            return self.write("insert", event)

        return Call(make)

    def move(self, calendarId: str, eventId: str, destination: str) -> Call:  # noqa: N803
        def take() -> dict[str, Any]:
            events = self.google.calendars_by_id[calendarId]
            found = next((e for e in events if e["id"] == eventId), None)
            if found is None:
                raise HttpError(SimpleNamespace(status=404, reason="Not Found"), b"Not Found")
            if any(e["id"] == eventId for e in self.google.calendars_by_id[destination]):
                raise HttpError(SimpleNamespace(status=409, reason="Duplicate"), b"The requested identifier exists")
            events.remove(found)
            self.google.calendars_by_id[destination].append(found)
            return self.write("move", found | {"destination": destination})

        return Call(take)

    def update(self, calendarId: str, eventId: str, body: dict[str, Any]) -> Call:  # noqa: N803
        def change() -> dict[str, Any]:
            events = self.google.calendars_by_id[calendarId]
            # whole days stay dates, as Google keeps them (19 Nov: a break's all-day event came back as times)
            events[:] = [local_times(body) | {"id": eventId} if e["id"] == eventId else e for e in events]
            return self.write("update", body)

        return Call(change)

    def patch(self, calendarId: str, eventId: str, body: dict[str, Any]) -> Call:  # noqa: N803
        def change() -> dict[str, Any]:
            self.google.patches.append(body)
            events = self.google.calendars_by_id[calendarId]
            found = next((e for e in events if e["id"] == eventId), None)
            if found is None and eventId in self.google.rules and body.get("recurrence"):
                # a repeat listed only as its times, ended: the times after its end are gone
                rule = body["recurrence"][0].removeprefix("RRULE:")
                self.google.rules[eventId] = rule
                if "UNTIL=" in rule:  # an end taken away keeps every time it has (series_end with none, 4 Dec)
                    until = until_of(rule)
                    events[:] = [
                        e for e in events if e.get("recurringEventId") != eventId or instant(e["start"]) <= until
                    ]
                return self.write("patch", body)
            if found is None:  # as Google answers for an event deleted there
                raise HttpError(SimpleNamespace(status=404, reason="Not Found"), b"Not Found")
            patched = local_times(found | body | {k: merged(found[k], body[k]) for k in ("start", "end") if k in body})
            if body.get("recurrence"):  # made to repeat: listed from now on as its times, as singleEvents gives them
                rule = body["recurrence"][0].removeprefix("RRULE:")
                self.google.rules[eventId] = rule
                events[:] = [e for e in events if e["id"] != eventId] + repeated(patched, rule)
                return self.write("patch", patched)
            events[:] = [patched if e["id"] == eventId else e for e in events]
            return self.write("patch", patched)

        return Call(change)

    def instances(
        self, calendarId: str, eventId: str, timeMin: str | None = None, maxResults: int | None = None
    ) -> Call:  # noqa: N803
        def found() -> dict[str, Any]:
            if self.google.instances_fail > 0:
                self.google.instances_fail -= 1
                raise ConnectionError("Google is unavailable")
            times = [e for e in self.google.calendars_by_id[calendarId] if e.get("recurringEventId") == eventId]
            times = [e for e in times if timeMin is None or instant(e["end"]) > datetime.fromisoformat(timeMin)]
            return {"items": sorted(times, key=lambda e: instant(e["start"]))[: maxResults or None]}

        return Call(found)

    def delete(self, calendarId: str, eventId: str) -> Call:  # noqa: N803
        def remove() -> None:
            events = self.google.calendars_by_id[calendarId]
            left = [e for e in events if eventId not in (e["id"], e.get("recurringEventId"))]  # a repeat: all of it
            if len(left) == len(events) and eventId not in self.google.rules:  # as Google says of one it hasn't got
                raise HttpError(SimpleNamespace(status=410, reason="Gone"), b"Resource has been deleted")
            events[:] = left
            self.write("delete", {})

        return Call(remove)

    def write(self, kind: str, event: dict[str, Any]) -> dict[str, Any]:
        self.google.writes.append(kind)
        return event


def until_of(rule: str) -> datetime:
    """An RRULE's UNTIL as a moment (a date's is the end of that day in UTC)."""
    found = next(p.split("=")[1] for p in rule.split(";") if p.startswith("UNTIL="))
    if "T" in found:
        return datetime.strptime(found, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    return datetime.strptime(found, "%Y%m%d").replace(tzinfo=UTC) + timedelta(days=1)


def repeated(master: dict[str, Any], rule: str, times: int = 12) -> list[dict[str, Any]]:
    """A repeating event's first `times` times, each with an id of its own and its event's as `recurringEventId`."""
    start, end = (instant(master[k]).astimezone(EASTERN) for k in ("start", "end"))  # repeated by the clock
    out = []
    for at in itertools.islice(rrulestr(rule, dtstart=start), times):
        stamp = at.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
        out.append(
            {k: v for k, v in master.items() if k != "recurrence"}
            | {
                "id": f"{master['id']}_{stamp}",
                "recurringEventId": master["id"],
                "start": {"dateTime": at.astimezone(EASTERN).isoformat()},
                "end": {"dateTime": (at + (end - start)).astimezone(EASTERN).isoformat()},
            }
        )
    return out


def merged(had: dict[str, Any], given: dict[str, Any]) -> dict[str, Any]:
    """A start or end after a patch: what it doesn't name stays, a null takes one off, and a day and a time together
    are refused, as Google does (23 Dec: it was replaced whole here, so no test saw what Google would say)."""
    out = {k: v for k, v in (had | given).items() if v is not None}
    if "date" in out and "dateTime" in out:
        raise HttpError(SimpleNamespace(status=400, reason="Bad Request"), b"Invalid start time.")
    return out


def local_times(body: dict[str, Any]) -> dict[str, Any]:
    """A patch's times as Google gives them back; whole days stay dates."""
    return body | {
        k: {"dateTime": instant(body[k]).astimezone(EASTERN).isoformat()} if "dateTime" in body[k] else body[k]
        for k in ("start", "end")
        if k in body
    }


def event(eid: str, summary: str, start: str, end: str, **extra: Any) -> dict[str, Any]:
    """An event at local New York times like `2026-10-20T14:00`."""
    return {
        "id": eid,
        "summary": summary,
        "start": {"dateTime": datetime.fromisoformat(start).replace(tzinfo=EASTERN).isoformat()},
        "end": {"dateTime": datetime.fromisoformat(end).replace(tzinfo=EASTERN).isoformat()},
    } | extra


def b64(text: str | bytes) -> str:
    raw = text.encode() if isinstance(text, str) else text
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def mail(
    mid: str,
    sender: str,
    subject: str,
    html: str,
    pdf: bytes | None = None,
    bulk: bool = False,
    thread: str | None = None,
) -> dict[str, Any]:
    """A message as `format=full` gives it: an HTML body, maybe a PDF, and for bulk mail an unsubscribe link."""
    parts: list[dict[str, Any]] = [{"mimeType": "text/html", "filename": "", "body": {"data": b64(html)}}]
    if pdf is not None:
        parts.append(
            {"mimeType": "application/pdf", "filename": "ps5.pdf", "body": {"attachmentId": "att", "size": len(pdf)}}
        )
    headers = [{"name": "From", "value": sender}, {"name": "Subject", "value": subject}]
    if bulk:
        headers.append({"name": "List-Unsubscribe", "value": "<https://example.com/unsubscribe>"})
    payload = {"mimeType": "multipart/mixed", "headers": headers, "parts": parts}
    return {"id": mid, "threadId": thread or mid, "payload": payload}


class FakeGmail:
    """users().messages().list/get and .attachments().get over messages held newest first."""

    def __init__(self, messages: list[dict[str, Any]], pdf: bytes = b"%PDF-1.4"):
        self.messages_by_id = {m["id"]: m for m in messages}
        self.pdf = pdf
        self.fetched: list[str] = []
        self.page = 500  # the most it lists at once

    def users(self) -> "FakeGmail":
        return self

    def messages(self) -> "FakeGmail":
        return self

    def attachments(self) -> "Attachments":
        return Attachments(self)

    def list(self, userId: str, q: str, maxResults: int, pageToken: str = "0") -> Call:  # noqa: N803
        at, end = int(pageToken), int(pageToken) + min(maxResults, self.page)
        newest = [*self.messages_by_id.values()]
        found: dict[str, Any] = {
            "messages": [{"id": m["id"], "threadId": m.get("threadId", m["id"])} for m in newest[at:end]]
        }
        return Call(lambda: found | ({"nextPageToken": str(end)} if end < len(newest) else {}))

    def get(self, userId: str, id: str, format: str) -> Call:  # noqa: A002, N803
        return Call(lambda: self.fetched.append(id) or self.messages_by_id[id])


class Attachments:
    def __init__(self, gmail: FakeGmail):
        self.gmail = gmail

    def get(self, userId: str, messageId: str, id: str) -> Call:  # noqa: A002, N803
        return Call(lambda: {"data": base64.urlsafe_b64encode(self.gmail.pdf).decode()})


NOTHING = {"is_syllabus": False, "items": []}


CANT_ANSWER = "The demo's stand-in AI can't answer questions. In your own Friday, the AI you choose would."


@dataclass
class ScriptedClient:
    """The AI from a script: reading mail or a document, the answer whose key appears in it (nothing otherwise);
    sorting events, the kind and title given for each title; a quick-add line, read as just its title."""

    answers: dict[str, dict[str, Any]]
    sorts: dict[str, tuple[str, str]] = field(default_factory=dict)  # an event's title → its kind and title
    calls: list[dict[str, Any]] = field(default_factory=list)

    @property
    def messages(self) -> "ScriptedClient":
        return self

    def create(self, **request: Any) -> Any:
        self.calls.append(request)
        refused(request)
        asked = json.dumps(request["messages"])
        schema = request["output_config"]["format"]["schema"]["properties"]
        if "is_syllabus" in schema:
            answer = next((a for key, a in self.answers.items() if key in asked), NOTHING)
        elif "items" in schema:
            events = json.loads(request["messages"][0]["content"][0]["text"])
            picked = [(e["id"], self.sorts.get(e["title"])) for e in events]
            answer = {"items": [{"id": i, "kind": k_t[0], "title": k_t[1]} for i, k_t in picked if k_t]}
        elif "ok" in schema:  # Settings' "Test the AI"
            answer = {"ok": True}
        elif "actions" in schema:  # Ask AI (24 Dec, the audit: with no answer, the page said to say it another way)
            answer = {"reply": CANT_ANSWER, "actions": []}
        else:
            answer = {"title": request["messages"][0]["content"][0]["text"][:80]}
        return answered(answer)


def refused(request: dict[str, Any]) -> None:
    """Refuse a request Anthropic's API would refuse: a structured-output schema it doesn't take (10 Nov)."""
    from friday.core.strict import strict_problems

    schema = (request.get("output_config") or {}).get("format", {}).get("schema")
    if schema is not None and (problems := strict_problems(schema)):
        raise ValueError("Anthropic would refuse this schema: " + "; ".join(problems))


def answered(answer: dict[str, Any]) -> Any:
    """A reply as structured output gives it: the JSON in a text block."""
    block = SimpleNamespace(type="text", text=json.dumps(answer))
    return SimpleNamespace(content=[block], usage=SimpleNamespace(input_tokens=900, output_tokens=100))
