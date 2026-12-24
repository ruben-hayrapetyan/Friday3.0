"""A stand-in for a school's Canvas API (https://canvas.cornell.edu/api/v1), the parts Friday uses, as Instructure's
reference has them: GET users/self, GET planner/items (start_date, end_date, per_page; pages by the Link header's
rel="next"), GET planner/overrides, POST planner/overrides and PUT planner/overrides/{id} (`marked_complete`).
Planner items look as Canvas sends them: `plannable_id`, `plannable_type` (assignment, quiz, discussion_topic,
calendar_event, planner_note…), `plannable` {id, title, due_at (UTC), points_possible, assignment_id for a quiz},
`planner_override` {id, marked_complete} or null, `submissions` {submitted, excused, graded…} or false, `html_url`
(a path), `context_name` (the course). A due picked as a day in Canvas is 11:59pm that day, your time.

Each assignment, quiz and graded discussion has its instructions in its course's list (GET courses/{id}/assignments):
`description`, HTML, null while it's locked; `updated_at`; and asked for by `assignment_ids[]`, at most a hundred, one
that isn't there refuses them all with a 400, as Canvas's own code does (assignments_api_controller.rb). Its planner
item's `plannable` says `updated_at` too (planner_item.rb; a discussion's changes with each reply)."""

import itertools
import re
from datetime import datetime, time
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from tests.integrations.kit import FakeService, Harness

PREFIX = "/api/v1"
SITE = "canvas.cornell.edu"
ZONE = ZoneInfo("America/New_York")  # new_app's


def canvas_due(when: str | None) -> str | None:
    if not when:
        return None
    local = (
        datetime.fromisoformat(when) if "T" in when else datetime.combine(datetime.fromisoformat(when), time(23, 59))
    )
    return local.replace(tzinfo=ZONE).astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")


class FakeCanvas(FakeService):
    host = SITE

    def __init__(self, token: str, page_size: int = 100):
        super().__init__(token)
        self.items: dict[str, dict[str, Any]] = {}
        self.overrides: dict[int, dict[str, Any]] = {}
        self.page_size = page_size
        self.ids = itertools.count(51_001)
        self.override_ids = itertools.count(1)
        self.assignments: dict[int, dict[str, Any]] = {}  # by its assignment's id
        self.closed: set[int] = set()  # courses whose list the school doesn't let you read
        self.updates = itertools.count(1)

    def add(self, title: str, due: str | None = None, kind: str = "assignment", course: str = "CS 2110",
            points: float | None = 10, assignment: int | None = None, instructions: str | None = None,
            course_id: int = 301) -> str:  # fmt: skip
        plannable_id = next(self.ids)
        plannable: dict[str, Any] = {"id": plannable_id, "title": title, "due_at": canvas_due(due),
                                     "points_possible": points, "updated_at": self.stamp()}  # fmt: skip
        if kind == "quiz" or (kind == "discussion_topic" and instructions is not None):  # one that's graded
            plannable["assignment_id"] = assignment or plannable_id + 900_000
        if kind == "assignment" or "assignment_id" in plannable:
            its = plannable.get("assignment_id") or plannable_id
            self.assignments[its] = {
                "id": its, "course_id": course_id, "name": title, "description": instructions,
                "due_at": plannable["due_at"], "updated_at": plannable["updated_at"], "locked_for_user": False,
            }  # fmt: skip
        path = {"assignment": "assignments", "quiz": "quizzes", "discussion_topic": "discussion_topics"}.get(kind, "x")
        key = f"{kind}:{plannable_id}"
        self.items[key] = {
            "plannable_id": plannable_id, "plannable_type": kind, "plannable": plannable, "planner_override": None,
            "submissions": {"submitted": False, "excused": False, "graded": False, "late": False, "missing": False}
            if kind != "calendar_event" else False,
            "html_url": f"/courses/{course_id}/{path}/{plannable_id}", "context_name": course, "course_id": course_id,
            "plannable_date": plannable["due_at"],
        }  # fmt: skip
        return key

    def stamp(self) -> str:
        """An `updated_at`, each later than the last."""
        n = next(self.updates)
        return f"2026-10-0{1 + n // 1440}T{n // 60 % 24:02}:{n % 60:02}:00Z"

    def assignment(self, key: str) -> dict[str, Any]:
        plannable = self.items[key]["plannable"]
        return self.assignments[plannable.get("assignment_id") or plannable["id"]]

    def rewrite(self, key: str, instructions: str | None) -> None:
        """Its instructions changed by the teacher."""
        self.assignment(key)["description"] = instructions
        self.touch(key)

    def touch(self, key: str) -> None:
        """Anything of it changed, or a discussion got a reply."""
        self.items[key]["plannable"]["updated_at"] = self.assignment(key)["updated_at"] = self.stamp()

    def lock(self, key: str, until: str | None) -> None:
        """Locked until then (UTC), as its instructions; open again with None, which changes no `updated_at`."""
        self.assignment(key).update(locked_for_user=until is not None, unlock_at=until)

    def asked(self) -> list[tuple[int, list[int]]]:
        """Each time a course's instructions were asked for: the course, and which assignments (none: its whole
        list)."""
        lists = [r for r in self.requests if self.path(r).endswith("/assignments")]
        return [(int(self.path(r).split("/")[2]), [int(i) for i in r.url.params.get_list("assignment_ids[]")])
                for r in lists]  # fmt: skip

    def course_list(self, request: httpx.Request, course: int) -> httpx.Response:
        there = {i: a for i, a in self.assignments.items() if a["course_id"] == course}
        if course in self.closed:
            said = {"status": "unauthorized", "errors": [{"message": "user not authorized to perform that action"}]}
            return httpx.Response(403, json=said)
        wanted = [int(i) for i in request.url.params.get_list("assignment_ids[]")]
        if len(wanted) > 100:
            return httpx.Response(400, json={"message": "Request contains too many assignment_ids. Limit 100"})
        if missing := [i for i in wanted if i not in there]:
            return httpx.Response(400, json={"message": f"Invalid assignment_ids: {','.join(map(str, missing))}"})
        shown = [there[i] for i in wanted] if wanted else list(there.values())
        return self.paged(request, [a | ({"description": None} if a["locked_for_user"] else {}) for a in shown])

    def mark(self, key: str, done: bool) -> None:
        item = self.items[key]
        o = item["planner_override"]
        if o is None:
            o = {"id": next(self.override_ids), "plannable_type": item["plannable_type"],
                 "plannable_id": item["plannable_id"], "marked_complete": done, "dismissed": False}  # fmt: skip
            self.overrides[o["id"]] = o
            item["planner_override"] = o
        o["marked_complete"] = done

    def path(self, request: httpx.Request) -> str:
        return request.url.path.removeprefix(PREFIX)

    def writes(self) -> list[str]:
        return [f"{r.method} {self.path(r)}" for r in self.requests if r.method in ("POST", "PUT")]

    def paged(self, request: httpx.Request, found: list[Any]) -> httpx.Response:
        size = min(int(request.url.params.get("per_page", 10)), 100, self.page_size)
        page = int(request.url.params.get("page", 1))
        headers = {}
        if page * size < len(found):
            nxt = request.url.copy_merge_params({"page": page + 1})
            headers["Link"] = f'<{nxt}>; rel="next", <{request.url.copy_merge_params({"page": 1})}>; rel="first"'
        return httpx.Response(200, json=found[(page - 1) * size : page * size], headers=headers)

    @staticmethod
    def within(item: dict[str, Any], asked: httpx.QueryParams) -> bool:
        """Due in the days asked for, as Canvas's planner answers (23 Dec: it gave everything, so what lies before
        the window was never missing here); one with no due is answered too."""
        due = item["plannable"]["due_at"]
        return due is None or asked["start_date"] <= due[:10] <= asked["end_date"]

    def respond(self, request: httpx.Request) -> httpx.Response:
        path, method = self.path(request), request.method
        if method == "GET" and path == "/users/self":
            return httpx.Response(200, json={"id": 4401, "name": "Maria Lopez", "short_name": "Maria"})
        if method == "GET" and path == "/planner/items":
            assert {"start_date", "end_date"} <= set(request.url.params), request.url  # a window, as Friday asks
            return self.paged(request, [i for i in self.items.values() if self.within(i, request.url.params)])
        if method == "GET" and path == "/planner/overrides":
            return self.paged(request, list(self.overrides.values()))
        if method == "GET" and (course := re.fullmatch(r"/courses/(\d+)/assignments", path)):
            return self.course_list(request, int(course[1]))
        body = self.body(request)
        if method == "POST" and path == "/planner/overrides":
            key = f"{body['plannable_type']}:{body['plannable_id']}"
            if key not in self.items:
                return httpx.Response(404, json={"errors": [{"message": "The specified resource does not exist."}]})
            self.mark(key, bool(body["marked_complete"]))
            return httpx.Response(200, json=self.items[key]["planner_override"])
        parts = path.strip("/").split("/")
        if method == "PUT" and parts[:2] == ["planner", "overrides"] and len(parts) == 3:
            o = self.overrides.get(int(parts[2]))
            if o is None:
                return httpx.Response(404, json={"errors": [{"message": "The specified resource does not exist."}]})
            o["marked_complete"] = bool(body["marked_complete"])
            return httpx.Response(200, json=o)
        return httpx.Response(404, json={"errors": [{"message": f"No {method} {path}"}]})


def _finish(fake: FakeCanvas, key: str) -> None:
    fake.items[key]["submissions"]["submitted"] = True


def _is_done(fake: FakeCanvas, key: str) -> bool:
    item = fake.items[key]
    return bool((item["planner_override"] or {}).get("marked_complete") or item["submissions"]["submitted"])


HARNESS = Harness(
    kind="canvas",
    token="7~stand-in-not-a-real-token",  # not shaped like a real one: no scanner takes it for a leak
    fake=FakeCanvas,
    add=lambda fake, title, due=None, minutes=None: fake.add(title, due or "2026-11-30"),  # Canvas: dated ones only
    move=lambda fake, key, due: fake.items[key]["plannable"].update(due_at=canvas_due(due)),
    rename=lambda fake, key, title: fake.items[key]["plannable"].update(title=title),
    finish=_finish,
    open_again=lambda fake, key: fake.items[key]["submissions"].update(submitted=False),
    is_done=_is_done,
    two_way=True,
    lengths=False,
    fields={"site": SITE},
)
