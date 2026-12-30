"""Everything Friday can be asked says the same on every device of yours (change 1). 26 Dec: the questions were asked of
a laptop and a phone one by one, and six of them differed; the phone's Inbox had none of your lectures. What a device
says only of itself is written down below, with why; a question that's new is asked too, or said there."""

import json
import random
import re
from collections.abc import Iterator
from datetime import date
from typing import Any
from urllib.parse import urlencode

import pytest

from friday.commands.fetching import sync
from friday.commands.registry import REGISTRY
from friday.core.time import format_local, to_local
from friday.server.app import query_by_get
from friday.sim.fakes import FakeGoogle, event
from tests.commands.helpers import TZ
from tests.devices.test_calendars import CLASSES, WORK
from tests.devices.test_cards import FAIR, PS5, read
from tests.devices.test_link import Around, Device, around, settled, two  # noqa: F401 (fixtures)
from tests.devices.test_repeats import CLUB, LECTURES, WEEKLY, times
from tests.stress.random_worlds import change

# Asked of nobody here: what each device says of itself, of what it's connected to or what it has done.
OF_ITS_OWN = {
    "ai_check": "its AI", "ai_models": "its AI", "local_models": "its AI", "backup_look": "its backups",
    "backups": "its backups", "diagnose": "what happened on it", "google_calendars": "the calendars it reads",
    "google_connect_status": "its Google", "gmail_app_accounts": "its mail", "integration_lists": "its apps",
    "integration_token_page": "its apps", "integrations": "its apps", "log_list": "what was done on it",
    "mac_calendars": "the calendars it reads", "mac_writes": "what it's to write", "mail_app_accounts": "its mail",
    "mail_log": "its mail", "reminder_writes": "what it's to write", "tokens": "who may ask it",
    "update_status": "its version", "calendars_elsewhere": "the calendars the others read",
    "learning": "what it learned: each learns by itself", "whatif": "a week it plans anew: another may be as good",
}  # fmt: skip
# Parts of an answer, by where they are in it
PARTS_OF_ITS_OWN = re.compile(
    r"^calendar_targets\[\d+\]\.device|^phone_snapshot\.calendar_targets\[\d+\]\.device"  # "on Laptop", said elsewhere
    r"|\.(plan_id|generation|plan_generation)$|^status\.(data_dir|settings_version)$"  # its own numbers and folder
    r"|^inbox\.sources|^settings\.gcal\.(read|trusted)"  # what it reads
    r"|^changes\.rule_totals_before"  # the plan before, as it had it
    r"|^week_review\.moves"  # how often you moved something, on it
    r"|^fit\.later\[\d+\]\.item_id"  # the number it would give what's tried
    r"|^fit\.seconds$"  # how long it took to plan
)


def given(device: Device) -> dict[str, list[dict[str, Any]]]:
    """What to ask with, where a question needs something: the same for both, by the same numbers."""
    items = {i["title"]: i for i in device.app.table("items")}
    late = {"command": "add", "input": {"title": "Essay", "duration_min": 600, "due": "2026-10-20T17:00"}}
    blocks = [b["key"] for b in device.ask("plan")["blocks"]]
    rules = [r["name"] for r in device.ask("rules")]
    return {
        "item": [{"id": i["id"]} for i in items.values()],
        "why": [{"key": k} for k in blocks[:6]],
        "why_not": [{"key": k} for k in blocks[:4]] + [{"key": k, "start": "2026-10-21T20:00"} for k in blocks[:2]],
        "suggestion_effect": [{"id": s["id"]} for s in device.ask("inbox")["suggestions"]],
        "event_mode": [{"title": t} for t in ("Dinner with Sam", "CHEM 2090 Prelim 2", "Office hours")],
        "exam_focus_for": [{"title": t} for t in ("CHEM 2090 Prelim 2", "MATH 1920 Final")],
        "fit": [late],  # not planned anew ("exact"): of two weeks as good as each other either may come
        "lighten": [{"start": "2026-10-19"}, {"start": "2026-10-20", "days": 1}],
        "other_way": [{"seed": 1}],
        "parse": [{"text": t} for t in ("chem pset due fri 5pm", "Lab report", "gym mwf 7-8am")],
        "plate_line": [{"text": "Statistics MWF 10-10:50"}],
        "rule_clash": [{"name": n} for n in rules[:5]],
        "rule_why": [{"name": n} for n in rules[:5]],
        "vacation_day": [{"date": d} for d in ("2026-10-21", "2026-10-31")],
        "whatif_shove": [{"changes": [], "range": "18:00-22:00 wed"}],
    }


def questions() -> list[str]:
    return sorted(name for name, spec in REGISTRY.items() if not spec.mutates and name not in OF_ITS_OWN)


def answer_of(device: Device, name: str, asked: dict[str, Any]) -> Any:
    """What its page says to one, which mustn't be that it can't."""
    by_get = query_by_get(REGISTRY[name])
    url = f"/api/q/{name}" + (f"?{urlencode(asked)}" if by_get and asked else "")
    status, said = device.page.answer("GET" if by_get else "POST", url, None if by_get else json.dumps(asked), {})
    assert status == 200, (name, asked, said)
    return json.loads(said)


class Pressed:
    """A device as tests/stress/random_worlds.change presses its buttons."""

    def __init__(self, device: Device) -> None:
        self.device, self.conn = device, device.conn

    @property
    def now(self) -> int:
        return self.device.app.now_utc

    def local(self, moment: int) -> str:
        return format_local(to_local(moment, TZ))

    def later(self, minutes: int) -> None:
        self.device.app.now_utc += minutes

    def do(self, name: str, /, **payload: Any) -> Any:
        return self.device.do(name, **payload) if REGISTRY[name].mutates else self.device.app.do(name, **payload)

    def try_do(self, name: str, /, **payload: Any) -> Any:
        """As its page does: one that's refused is said and changes nothing."""
        status, said = self.device.page.answer("POST", f"/api/c/{name}", json.dumps(payload), {})
        return json.loads(said) if status == 200 else said


def differences(a: Any, b: Any, at: str) -> Iterator[str]:
    if PARTS_OF_ITS_OWN.search(at):
        return
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(a.keys() | b.keys()):
            yield from differences(a.get(k, "nothing"), b.get(k, "nothing"), f"{at}.{k}")
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for n, (x, y) in enumerate(zip(a, b, strict=True)):
            yield from differences(x, y, f"{at}[{n}]")
    elif a != b:
        yield f"{at}: {str(a)[:200]} | {str(b)[:200]}"


def ask_both(one: Device, other: Device) -> list[str]:
    asks = given(one)
    return [
        f"{asked} {said}" if asked else said
        for name in questions()
        for asked in asks.get(name, [{}])
        for said in differences(answer_of(one, name, asked), answer_of(other, name, asked), name)
    ]


def test_how_long_a_plan_took_is_no_part_of_the_answer() -> None:
    """27 Dec: 0.04 seconds on one and 0.05 on the other were two answers, now and then."""
    assert list(differences({"seconds": 0.04, "late": []}, {"seconds": 0.05, "late": []}, "fit")) == []
    assert list(differences({"seconds": 0.04, "late": [1]}, {"seconds": 0.05, "late": []}, "fit")) != []


def a_full_week(laptop: Device, phone: Device) -> None:
    prelim = event("ex", "CHEM 2090 Prelim 2", "2026-10-29T19:30", "2026-10-29T21:00")
    dinner = event("din", "Dinner with Sam", "2026-10-21T18:00", "2026-10-21T19:30", location="Gates 114")
    google = FakeGoogle({CLASSES: [*times("lec", "CS 1110 Lecture", *LECTURES),
                                   *times("club", "Chess club", *CLUB, at="19:00", to="21:00")],
                         WORK: [prelim, dinner]}, rules=dict(WEEKLY))  # fmt: skip
    laptop.do("settings_set", key="gcal", value={"read": ["Classes", "Work"], "trusted": ["Work"]})
    laptop.do("area_add", name="CHEM 2090")
    phone.do("add", title="Lab report", preset="Assignment", duration_min=180, due="2026-10-23T17:00")
    laptop.do("add", title="Read chapter 4", preset="Reading", duration_min=90, due="2026-10-22T12:00")
    phone.do("add", title="Laundry", preset="Chore", duration_min=45)
    phone.do("add", title="Gym", when="fixed", start="2026-10-20T07:00", end="2026-10-20T08:00", every="week")
    laptop.do("add", title="Senior thesis", due="2026-12-04T17:00")
    thesis = next(i["id"] for i in laptop.app.table("items") if i["title"] == "Senior thesis")
    laptop.do("add", title="Outline", parent_id=thesis, duration_min=120)
    phone.do("ongoing_add", title="Research", hours_per_week=3)
    phone.do("vacation_add", name="Fall break", start="2026-10-31", end="2026-11-01", mode="light")
    laptop.do("day_override", date="2026-10-24", wake="12:00")
    for n in (60, 120):
        sync(laptop.conn, laptop.app.now_utc + n, google=google)
    read(laptop, PS5)
    read(laptop, FAIR, kind="ics", letter="fair")
    settled([laptop, phone])
    ids = {i["title"]: i["id"] for i in phone.app.table("items")}
    phone.do("done", id=ids["Laundry"], actual_min=50)
    laptop.do("depend", item_id=ids["Lab report"], depends_on_id=ids["Read chapter 4"])
    phone.do("start", id=ids["Lab report"])
    for d in (laptop, phone):
        d.app.now_utc += 40
    laptop.do("stop", id=ids["Lab report"])
    phone.do("pin", id=ids["Read chapter 4"], start="2026-10-20T14:00", kind="preferred")
    settled([laptop, phone])


def test_every_question_is_asked_or_said_why_not(two: list[Device]) -> None:  # noqa: F811
    needs = {n for n in questions() if any(f.is_required() for f in REGISTRY[n].input_type.model_fields.values())}
    assert needs - given(two[0]).keys() == set(), "say in given() what to ask it with, or in OF_ITS_OWN why not"
    assert {n for n in OF_ITS_OWN if n not in REGISTRY or REGISTRY[n].mutates} == set()


def test_a_laptop_and_a_phone_say_the_same_of_everything(two: list[Device]) -> None:  # noqa: F811
    a_full_week(*two)
    assert ask_both(*two) == []


@pytest.mark.parametrize("seed", range(2))
def test_so_they_do_after_any_changes_on_either(two: list[Device], seed: int) -> None:  # noqa: F811
    rng = random.Random(seed)
    a_full_week(*two)
    for _ in range(14):
        d = rng.choice(two)
        change(Pressed(d), rng, date(2026, 10, 19))
        if rng.random() < 0.6:
            settled(two)
        now = max(each.app.now_utc for each in two) + 5
        for each in two:
            each.app.now_utc = now
    settled(two)
    assert ask_both(*two) == []
