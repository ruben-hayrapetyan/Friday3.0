"""What's latest is what came last, whichever device it's from: a device's numbers say who made a thing, not when."""

from pathlib import Path
from typing import Any

import pytest

from friday.planner.service import replan
from tests.devices.devices import Device, share, together


@pytest.fixture
def two(tmp_path: Path) -> list[Device]:
    """The first of these numbers lower, and does its part second."""
    devices = together(tmp_path)
    for key in ("sleep_tracking", "meal_tracking"):
        devices[0].do("settings_set", key=key, value={"on": True})
    share(devices)
    return devices


def on_both(two: list[Device], earlier: Any, later: Any) -> None:
    """One done on the phone, then one on the laptop, neither having heard of the other's."""
    laptop, phone = two
    earlier(phone)
    laptop.later(10)
    phone.later(10)
    later(laptop)
    share(two)


def test_the_nap_youre_taking(two: list[Device]) -> None:
    on_both(two, lambda d: d.do("nap_start"), lambda d: d.do("nap_start"))
    for d in two:
        d.later(20)
        assert d.app.do("sleep")["napping"]["start"].endswith("T09:10")


def test_the_meal_youre_eating(two: list[Device]) -> None:
    on_both(two, lambda d: d.do("meal_start", kind="snack"), lambda d: d.do("meal_start", kind="breakfast"))
    for d in two:
        assert d.app.do("meals")["eating"]["kind"] == "breakfast"
        d.later(5)
        d.do("meal_end")
        assert [r[0] for r in d.conn.execute("SELECT kind FROM meals WHERE end_utc IS NOT NULL")] == ["breakfast"]


def test_the_to_do_of_that_name(two: list[Device]) -> None:
    """Waiting for "essay": the one you added last."""
    on_both(
        two,
        lambda d: d.do("add", title="Essay", duration_min=60, notes="first"),
        lambda d: d.do("add", title="Essay", duration_min=60, notes="second"),
    )
    for n, d in enumerate(two):
        made = d.do("add", text=f"Slides {n} after:essay ~1h")["item"]["id"]
        waits = d.conn.execute("SELECT i.notes FROM dependencies d JOIN items i ON i.id = d.depends_on_id "
                               "WHERE d.item_id = ?", [made]).fetchone()  # fmt: skip
        assert waits["notes"] == "second"


def test_a_projects_steps_as_you_added_them(two: list[Device]) -> None:
    project = two[0].do("add", title="Thesis", duration_min=60)["item"]["id"]
    share(two)
    on_both(
        two,
        lambda d: d.do("add", title="Outline", duration_min=60, parent_id=project),
        lambda d: d.do("add", title="Draft", duration_min=60, parent_id=project),
    )
    for n, d in enumerate(two):
        replan(d.conn, d.app.now_utc)
        [shown] = d.app.do("projects")
        (outline, draft) = shown["children"]
        assert (outline["title"], draft["title"]) == ("Outline", "Draft")
        assert shown["waits"][str(draft["id"])] == [outline["id"]]
        planned = dict(d.conn.execute("SELECT item_id, min(start_utc) FROM blocks GROUP BY item_id").fetchall())
        assert planned[outline["id"]] < planned[draft["id"]]
        d.do("template_save", project_id=project, name=f"Mine {n}")
        saved = d.app.do("settings")["templates"][f"Mine {n}"]
        assert [step["title"] for step in saved] == ["Outline", "Draft"]
