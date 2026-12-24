"""Microsoft To Do (C96, your choice: both ways; C109). Microsoft Graph (https://graph.microsoft.com/v1.0), signed in
in your browser with Microsoft's own page (integrations/oauth.py) through Friday's own app in Microsoft Entra: a public
app with no secret (your answer, 11 Nov), its id kept out of the code (integrations/keys.py, microsoft_client_id),
for personal (Outlook.com, Hotmail) and school or work accounts alike.

What comes in is the open tasks of every To Do list (GET me/todo/lists, then each list's tasks not completed; pages by
@odata.nextLink). To Do's due date is a day (`day_of`). Done here completes the task (PATCH status), opened again makes
it not started; completed or deleted in To Do is done here. A task is known as "<list id>/<task id>"."""

import os
from datetime import datetime, timedelta
from typing import Any, ClassVar, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from friday.core.time import zone
from friday.integrations import keys
from friday.integrations.base import Caps, ConnectorError, Here, Http, Remote, Transport
from friday.integrations.oauth import Provider, Session

API = "https://graph.microsoft.com/v1.0"
AUTHORITY = "https://login.microsoftonline.com/common/oauth2/v2.0"


def client_id() -> str:
    return keys.get("microsoft_client_id")  # Entra → App registrations → Friday → Application (client) ID


TODO = Provider(
    kind="microsoft_todo", name="Microsoft To Do", authorize=f"{AUTHORITY}/authorize", token=f"{AUTHORITY}/token",
    client_id=client_id, scopes=("offline_access", "User.Read", "Tasks.ReadWrite"), extra={"prompt": "select_account"},
)  # fmt: skip


class MicrosoftTodo:
    kind: ClassVar[str] = "microsoft_todo"
    name: ClassVar[str] = "Microsoft To Do"
    caps: ClassVar[Caps] = Caps(two_way=True, lengths=False, list_in_id=True)
    provider: ClassVar[Provider] = TODO
    here: Here | None = None

    def __init__(self, token: str, config: dict[str, Any] | None = None, transport: Transport = None):
        config = config or {}
        self.session = Session(self.provider, token, config.get("_keep"), load=config.get("_load"))
        base = os.environ.get("FRIDAY_API_GRAPH") or API  # another address: only a fake service, in system tests
        self.http = Http(
            self.name,
            base,
            {},
            transport,
            fresh=lambda: {"Authorization": f"Bearer {self.session.access()}"},
            signs_in=True,
        )

    def check(self) -> str:
        me = self.http.json("GET", "/me", params={"$select": "displayName,mail,userPrincipalName"})
        if not isinstance(me, dict):
            raise ConnectorError("answer", "Microsoft's answer about you came back in a shape Friday doesn't know")
        return str(me.get("mail") or me.get("userPrincipalName") or me.get("displayName") or "your Microsoft account")

    def every(self, path: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """Every page of a Graph list, by @odata.nextLink (at most a hundred pages)."""
        found: list[dict[str, Any]] = []
        answer = self.http.json("GET", path, params=params or {})
        for _ in range(100):
            if not isinstance(answer, dict) or not isinstance(answer.get("value"), list):
                raise ConnectorError("answer", "Microsoft's list came back in a shape Friday doesn't know")
            found += answer["value"]
            nxt = answer.get("@odata.nextLink")
            if not nxt:
                break
            answer = self.http.json("GET", nxt)
        return found

    def read(self) -> list[Remote]:
        out: list[Remote] = []
        yours = self.here.timezone if self.here else None
        for todo_list in self.every("/me/todo/lists"):
            tasks = self.every(f"/me/todo/lists/{todo_list['id']}/tasks",
                               {"$filter": "status ne 'completed'", "$top": 100})  # fmt: skip
            out += [remote(t, todo_list, yours) for t in tasks if t.get("status") != "completed"]
        return out

    def write(self, external_id: str, op: Literal["done", "reopen"]) -> None:
        list_id, task_id = external_id.split("/", 1)
        status = "completed" if op == "done" else "notStarted"
        self.http.call("PATCH", f"/me/todo/lists/{list_id}/tasks/{task_id}", json={"status": status})


def day_of(due: dict[str, Any] | None, yours: str | None) -> str | None:
    """The day a task is due, from Graph's moment in a zone of its own ("dateTimeTimeZone"): midnight there is that
    day; any other time is your midnight, told in another zone (UTC), so the day whose midnight it is on your clock
    (23 Dec, the audit: only its date was read, a day early east of Greenwich). From Graph's reference: which of the
    two it sends was never seen against the real service."""
    when = str((due or {}).get("dateTime") or "")
    if when[11:16] in ("", "00:00") or not yours:
        return when[:10] or None
    try:
        there = ZoneInfo(str((due or {}).get("timeZone") or "UTC"))
    except (ZoneInfoNotFoundError, ValueError):  # a Windows name ("W. Europe Standard Time")
        return when[:10]
    local = datetime.fromisoformat(when[:16]).replace(tzinfo=there).astimezone(zone(yours))
    return (local.replace(tzinfo=None) + timedelta(hours=12)).date().isoformat()  # the nearest midnight


def remote(task: dict[str, Any], todo_list: dict[str, Any], yours: str | None = None) -> Remote:
    body = task.get("body") or {}
    notes = str(body.get("content") or "").strip() if body.get("contentType", "text") == "text" else ""
    where = str(todo_list.get("displayName") or "")
    return Remote(
        external_id=f"{todo_list['id']}/{task['id']}",
        title=str(task.get("title") or "Untitled task").strip(),
        due=day_of(task.get("dueDateTime"), yours),
        notes="\n\n".join(x for x in (notes, f"In To Do: {where}" if where else "") if x),
        url="https://to-do.office.com/tasks/",
        done=task.get("status") == "completed",
        firm=True,
    )
