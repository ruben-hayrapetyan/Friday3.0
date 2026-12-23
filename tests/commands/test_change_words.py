"""What changed: whose the late work is, and what led to it (23 Dec, the audit: two projects' "Prep", both late, were
one "Prep"; and 75 of the 101 commands that change the plan had no words, so your own meals read "After you used meal
log.")."""

import re
from pathlib import Path

from friday.commands.registry import REGISTRY
from tests.commands.helpers import App, new_app

CHANGES = Path(__file__).parents[2] / "web/src/lib/changes.ts"


def test_every_command_that_changes_the_plan_has_words_in_what_changed() -> None:
    words = CHANGES.read_text().partition("const DID")[2].partition("// prettier-ignore")[0]
    said = dict(re.findall(r'\b([a-z_]+): "([^"]+)"', words))
    missing = sorted(name for name, spec in REGISTRY.items() if spec.affects_plan and name not in said)
    assert missing == []
    assert not [w for w in said.values() if w.startswith("used ")]


def late_app(tmp_path: Path) -> tuple[App, list[int]]:
    """Two projects, each with a Prep that was due yesterday evening."""
    app = new_app(tmp_path)
    preps = []
    for name in ("Bio project", "Chem project"):
        project = app.do("add", title=name)["item"]["id"]
        prep = app.do("add", title="Prep", parent_id=project, duration_min=60, due="2026-10-18T23:00")["item"]["id"]
        preps.append(prep)
    app.do("replan")
    return app, preps


def test_what_changed_names_each_late_thing_with_whose_it_is(tmp_path: Path) -> None:
    app, preps = late_app(tmp_path)
    changes = app.do("changes")
    late = {x["item_id"]: x for x in changes["late"]}
    assert {k: x["title"] for k, x in late.items()} == {preps[0]: "Prep: Bio project", preps[1]: "Prep: Chem project"}
    assert all(x["hours"] > 0 and x["before"] is None for x in late.values())  # the plan's own, compared with nothing
    assert {b["title"] for b in changes["added"]} >= {"Prep: Bio project", "Prep: Chem project"}


def test_a_preview_compares_each_late_thing_with_itself(tmp_path: Path) -> None:
    app, preps = late_app(tmp_path)
    out = app.full("add", payload={"title": "Essay", "duration_min": 60, "due": "2026-10-18T22:00"}, preview="full")
    assert out.changes is not None
    late = {x.item_id: x for x in out.changes.late}
    assert {late[i].title for i in preps} == {"Prep: Bio project", "Prep: Chem project"}
    assert all((late[i].before or 0) > 0 for i in preps)  # late already
    (essay,) = [x for x in late.values() if x.title == "Essay"]
    assert essay.before == 0  # late only with the change
