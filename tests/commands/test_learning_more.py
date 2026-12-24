"""Learning's answers at the edges (commands/learning.py): a comparison, a proposal or a profile version that isn't
there says so; a kind order you turn down isn't offered again; and the review offers learned lengths that would do
better than your estimates."""

import json
from pathlib import Path

import pytest

from friday.commands.learned import learn_nightly
from friday.core.items import FieldError
from friday.planner.store import kv_get
from tests.commands.helpers import App, new_app
from tests.commands.test_learned import finish


@pytest.fixture
def app(tmp_path: Path) -> App:
    return new_app(tmp_path)


def test_answers_to_what_wasnt_asked_say_so(app: App) -> None:
    with pytest.raises(FieldError, match="no comparison 5"):
        app.do("compare_answer", id=5, answer="a")
    with pytest.raises(FieldError, match="nothing was proposed"):
        app.do("proposal_answer", kind="rule", name="fri_sat:late:any", yes=True)
    with pytest.raises(FieldError, match="no suggested profile version 3"):
        app.do("learn_apply", version=3)


def test_a_proposal_friday_never_made_is_refused(app: App) -> None:
    app.conn.execute(
        "INSERT INTO learned_profile (version, created_utc, theta, proposals, wall_decisions, evidence, status) "
        "VALUES (1, 'x', '{}', '{\"pending\": null}', '{\"pending\": null, \"decided\": {}}', '{}', 'suggested')"
    )
    with pytest.raises(FieldError, match="no proposal made_up"):
        app.do("proposal_answer", kind="rule", name="made_up", yes=True)


# 24 Dec, the audit: the page asks about a hard rule you worked past in the rule's own words, and Not now holds until
# you've worked past it again, so Friday says when that last was.
def test_a_hard_rule_you_worked_past_is_asked_about_with_when_that_last_was(app: App) -> None:
    late = "you:no-work-after-11pm"
    app.do("rule_add", text="no work after 11pm", strength="Always")
    essay = app.do("add", title="Essay", duration_min=600)["item"]["id"]
    app.conn.execute(
        "INSERT INTO learned_profile (version, created_utc, theta, proposals, wall_decisions, evidence, status) "
        "VALUES (1, 'x', '{}', '{\"pending\": null}', ?, '{}', 'suggested')",
        [json.dumps({"pending": late, "decided": {}})],
    )
    app.at("2026-10-22T09:00")
    app.do("log", id=essay, start="2026-10-20T23:30", end="2026-10-21T00:30")
    app.do("log", id=essay, start="2026-10-19T23:15", end="2026-10-19T23:45")  # an earlier night, logged after
    app.do("log", id=essay, start="2026-10-21T14:00", end="2026-10-21T15:00")  # outside its hours
    asked = app.do("questions")["wall"]
    assert (asked["rule"], asked["last"]) == (late, "2026-10-20T23:30")
    app.do("log", id=essay, start="2026-10-21T23:05", end="2026-10-21T23:35")
    assert app.do("questions")["wall"]["last"] == "2026-10-21T23:05"
    rules = app.do("settings")["rules"]
    app.do("settings_set", key="rules", value=[r for r in rules if r["name"] != late])
    assert app.do("questions")["wall"] is None  # a rule no longer there isn't asked about


def test_a_kind_order_turned_down_is_kept_as_refused(app: App) -> None:
    before = app.do("settings")["kind_order"]
    out = app.do("learn_order", first="Reading", then="Assignment", use=False)
    assert out["message"] == "Friday won't suggest Reading before Assignment again"
    assert kv_get(app.conn, "order_refused") == [["Reading", "Assignment"]]
    assert app.do("settings")["kind_order"] == before
    app.do("learn_order", first="Chore", then="Errand", use=False)
    assert kv_get(app.conn, "order_refused") == [["Reading", "Assignment"], ["Chore", "Errand"]]


def test_nothing_asks_to_use_what_you_timed(tmp_path: Path) -> None:
    """New lengths come from it already (22 Dec); it was offered in the Inbox and the review, "typically 12% off"."""
    app = new_app(tmp_path, now="2026-10-01T09:00", horizon_days=3)
    app.do("area_add", name="CS")
    for n in range(8):
        finish(app, f"problem set {n + 1}", 180, n + 1)
    app.at("2026-10-12T09:00")
    learn_nightly(app.conn, app.now_utc)
    assert not [line for line in app.do("learning")["digest"] if "lengths" in line]
