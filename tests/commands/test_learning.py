"""Learning through the registry (DESIGN §21): questions about tomorrow, answers, the refit after the review,
approving or resetting, drags, rule proposals, wall questions and check-ins."""

import json
from pathlib import Path

import pytest

from friday.commands.refit import prepare_questions
from friday.core.items import FieldError
from friday.core.time import format_utc
from friday.planner.service import replan
from friday.planner.store import current_plan
from tests.commands.helpers import App, new_app


@pytest.fixture
def app(tmp_path: Path) -> App:
    app = new_app(tmp_path, horizon_days=3)
    for text in ("essay due wed 17:00 ~3h", "reading due wed ~2h", "laundry ~1h", "PS2 due wed 12:00 ~2h", "gym ~1h"):
        app.do("add", text=text)
    replan(app.conn, app.now_utc)
    return app


def answer_all(app: App, answer: str = "a") -> None:
    for q in app.do("questions")["comparisons"]:
        app.do("compare_answer", id=q["id"], answer=answer)


def test_up_to_three_questions_a_day_show_two_versions_of_tomorrow(app: App) -> None:
    made = prepare_questions(app.conn, app.now_utc)
    asked = app.do("questions")["comparisons"]
    assert 1 <= made <= 3 and len(asked) == made and {q["day"] for q in asked} == {"2026-10-20"}
    assert all(q["a"] != q["b"] for q in asked)
    assert prepare_questions(app.conn, app.now_utc) == 0  # the day's are asked


def test_answers_are_fitted_after_the_review_and_wait_for_approval(app: App) -> None:
    prepare_questions(app.conn, app.now_utc)
    answer_all(app)
    app.at("2026-10-19T21:00").do("review_submit")
    learned = app.do("learning")
    assert learned["version"] == 0 and learned["suggested"] and learned["comparisons"] == len(app.table("comparisons"))
    app.do("learn_apply", version=learned["suggested"]["version"])
    replan(app.conn, app.now_utc)
    assert json.loads(current_plan(app.conn)["report"])["profile_version"] == learned["suggested"]["version"]
    assert app.do("learning")["version"] == learned["suggested"]["version"]


def test_auto_mode_moves_a_weight_at_most_half_again_a_week(app: App) -> None:
    app.do("settings_set", key="learn", value={"weights": "auto"})
    prepare_questions(app.conn, app.now_utc)
    answer_all(app)
    app.at("2026-10-19T21:00").do("review_submit")
    theta = app.do("learning")["multipliers"]
    assert theta and all(1 / 1.5 - 1e-9 <= t <= 1.5 + 1e-9 for t in theta.values())


def test_a_reset_puts_the_hand_set_weights_back(app: App) -> None:
    app.do("settings_set", key="learn", value={"weights": "auto"})
    prepare_questions(app.conn, app.now_utc)
    answer_all(app)
    app.at("2026-10-19T21:00").do("review_submit")
    app.do("learn_reset", module="weights")
    assert set(app.do("learning")["multipliers"].values()) == {1.0}


def test_a_block_you_move_is_a_comparison_your_version_won(app: App) -> None:
    item = app.do("items")[0]["id"]
    app.do("pin", id=item, start="2026-10-19T15:00", kind="preferred")
    replan(app.conn, app.now_utc)
    drags = app.table("comparisons")
    assert [(d["source"], d["answer"]) for d in drags] == [("drag", "a")]
    assert app.do("learning")["drags"] == 1


def test_a_proposed_rule_is_added_only_on_yes(app: App) -> None:
    app.conn.execute(
        "INSERT INTO learned_profile (version, created_utc, theta, proposals, wall_decisions, evidence, status) "
        "VALUES (1, 'x', '{}', ?, ?, '{}', 'suggested')",
        [json.dumps({"pending": "fri_sat:late:any", "accepted": [], "refused": []}),
         json.dumps({"pending": None, "decided": {}})],
    )  # fmt: skip
    proposal = app.do("questions")["proposal"]
    assert proposal["sentence"].startswith("You seem to prefer no work on Friday and Saturday late evenings")
    app.do("proposal_answer", kind="rule", name=proposal["name"], yes=True)
    assert "learned:fri_sat:late:any" in [r["name"] for r in app.do("settings")["rules"]]
    assert app.do("questions")["proposal"] is None


def test_work_inside_a_never_window_asks_once_and_no_softens_it(app: App) -> None:
    rules = app.do("settings")["rules"] + [
        {
            "type": "time_preference",
            "name": "no_late_work",
            "params": {"start": "07:00", "end": "08:00", "price": "forbid"},
        }
    ]
    app.do("settings_set", key="rules", value=rules)
    item = app.do("items")[0]["id"]
    app.do("log", id=item, start="2026-10-19T07:15", end="2026-10-19T07:45")
    prepare_questions(app.conn, app.now_utc)
    answer_all(app)
    app.at("2026-10-19T21:00").do("review_submit")
    assert app.do("questions")["wall"]["rule"] == "no_late_work"
    app.do("proposal_answer", kind="wall", name="no_late_work", yes=False)
    softened = next(r for r in app.do("settings")["rules"] if r["name"] == "no_late_work")
    assert softened["params"]["price"] == 10.0 and app.do("questions")["wall"] is None


def test_a_check_in_is_asked_only_while_state_inference_is_on(app: App) -> None:
    assert not app.do("questions")["checkin"]
    app.do("settings_set", key="learn", value={"state_inference": "on"})
    assert app.do("questions")["checkin"]
    app.do("checkin", state="tired")
    assert not app.do("questions")["checkin"]


def test_with_learning_off_nothing_is_asked_or_fitted(app: App) -> None:
    app.do("settings_set", key="learn", value={"weights": "off"})
    assert prepare_questions(app.conn, app.now_utc) == 0
    app.at("2026-10-19T21:00").do("review_submit")
    assert app.table("learned_profile") == [] and app.do("learning")["suggested"] is None


def many_answers(app: App, copies: int = 14) -> None:
    """Today's questions answered, then the same answers again as if from other evenings (3 × 15 = 45)."""
    prepare_questions(app.conn, app.now_utc)
    answer_all(app)
    columns = "user_id, asked_utc, plan_a, plan_b, features_a, features_b, answer, answered_utc, source, dials"
    for _ in range(copies):
        app.conn.execute(f"INSERT INTO comparisons ({columns}) SELECT {columns} FROM comparisons WHERE id <= 3")


def test_a_rule_is_proposed_only_once_its_week_comes(app: App) -> None:
    many_answers(app)
    app.at("2026-10-19T21:00").do("review_submit")
    learned = app.do("learning")
    assert learned["comparisons"] == 45 and learned["proposals"]["pending"] is None  # proposals start in week 6
    assert 0 < learned["answer_noise"] < 0.15  # enough answers to measure how noisy they are


def test_enough_answers_from_the_proposal_week_propose_the_best_rule(app: App) -> None:
    """Forty-five evenings of the same two versions of a day, as good as each other by every rule there is: one works in
    the afternoon, the other in the morning or the evening, and you never pick the afternoon."""
    app.do("settings_set", key="learn", value={"proposal_from_week": 0, "proposal_every_weeks": 1})
    prepare_questions(app.conn, app.now_utc)
    (first, *_) = app.table("comparisons")
    app.conn.execute("DELETE FROM comparisons")
    for n in range(45):
        rules = [{"rules": {"chunk_cost": cost}} for cost in ((1.0, 2.0) if n % 3 else (2.0, 1.0))]
        yours = rules[0] | {"templates": {f"weekdays:{('morning', 'evening')[n % 2]}:any": 2.0}}
        other = rules[1] | {"templates": {"weekdays:afternoon:any": 2.0}}
        a, b, answer = (yours, other, "a") if n % 5 else (other, yours, "b")
        row = first | {"id": n + 1, "features_a": json.dumps(a), "features_b": json.dumps(b), "answer": answer,
                       "answered_utc": first["asked_utc"]}  # fmt: skip
        app.conn.execute(
            f"INSERT INTO comparisons ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values())
        )
    app.at("2026-10-19T21:00").do("review_submit")
    assert app.do("learning")["proposals"]["pending"] == "weekdays:afternoon:any"
    assert app.do("questions")["proposal"]["name"] == "weekdays:afternoon:any"


def test_no_proposal_when_proposals_are_off(app: App) -> None:
    app.do("settings_set", key="learn", value={"proposals": "off", "proposal_from_week": 0, "proposal_every_weeks": 1})
    many_answers(app)
    app.at("2026-10-19T21:00").do("review_submit")
    assert app.do("learning")["proposals"]["pending"] is None


def test_with_state_inference_on_the_refit_records_this_weeks_state(app: App) -> None:
    app.do("settings_set", key="learn", value={"state_inference": "on"})
    prepare_questions(app.conn, app.now_utc)
    answer_all(app)
    app.at("2026-10-19T21:00").do("review_submit")
    state = app.do("learning")["state"]
    assert len(state["h"]) == 4 and state["on"] is False and state["mood"] == "normal"


def test_this_weeks_check_in_reaches_the_state(app: App) -> None:
    app.do("settings_set", key="learn", value={"state_inference": "on"})
    prepare_questions(app.conn, app.now_utc)
    answer_all(app)
    app.do("checkin", state="tired")
    app.at("2026-10-19T21:00").do("review_submit")
    assert app.do("learning")["state"]["mood"] == "tired"


def test_turned_down_the_weights_stay_and_it_cant_be_applied_or_turned_down_again(app: App) -> None:
    prepare_questions(app.conn, app.now_utc)
    answer_all(app)
    app.at("2026-10-19T21:00").do("review_submit")
    learned = app.do("learning")
    version = learned["suggested"]["version"]
    out = app.do("learn_reject", version=version)
    assert out["message"] == "Kept the weights as they were"
    after = app.do("learning")
    assert after["suggested"] is None and after["version"] == learned["version"]  # still planning with the old ones
    status = app.conn.execute("SELECT status FROM learned_profile WHERE version = ?", [version]).fetchone()["status"]
    assert status == "rejected"
    replan(app.conn, app.now_utc)
    assert json.loads(current_plan(app.conn)["report"])["profile_version"] != version
    for verb in ("learn_reject", "learn_apply"):
        with pytest.raises(FieldError, match=f"no suggested profile version {version}"):
            app.do(verb, version=version)
    with pytest.raises(FieldError, match="no suggested profile version 99"):
        app.do("learn_reject", version=99)


# 23 Dec, the audit: "Reset weights" put them back for one evening: every answer ever given was read again at the next
# one, and the old weights came back. As lengths and hours do since 30 Nov, they start over from what you do from then.


def read_from(app: App) -> int:
    """How many answers and moves the newest weights were fitted to."""
    kept = json.loads(app.table("learned_profile")[-1]["evidence"])
    return int(kept["comparisons"] + kept["drags"])


def one_more(app: App, at: str) -> None:
    app.at(at)
    columns = "user_id, asked_utc, plan_a, plan_b, features_a, features_b, answer, answered_utc, source, dials"
    app.conn.execute(
        f"INSERT INTO comparisons ({columns}) SELECT user_id, ?, plan_a, plan_b, features_a, features_b, 'b', ?, "
        "source, dials FROM comparisons WHERE id = 1", [format_utc(app.now_utc)] * 2)  # fmt: skip


@pytest.mark.parametrize("module", ["weights", "all"])
@pytest.mark.parametrize("mode", ["auto", "suggest"])
def test_weights_started_over_are_learned_from_answers_since(app: App, module: str, mode: str) -> None:
    app.do("settings_set", key="learn", value={"weights": mode})
    many_answers(app)
    app.at("2026-10-19T21:00").do("review_submit")
    assert read_from(app) == 45
    app.do("learn_reset", module=module)
    app.at("2026-10-20T21:00").do("review_submit")
    assert app.do("learning")["suggested"] is None  # nothing new: as you set them
    one_more(app, "2026-10-21T19:00")
    app.at("2026-10-21T21:00").do("review_submit")
    assert read_from(app) == 1
    assert app.do("learning")["comparisons"] == 46  # your answers stay; the weights don't read those before


def test_one_answer_since_is_read_though_one_was_all_there_was_before(app: App) -> None:
    """The same count as before isn't the same answers."""
    app.do("settings_set", key="learn", value={"weights": "auto"})
    prepare_questions(app.conn, app.now_utc)
    app.do("compare_answer", id=app.do("questions")["comparisons"][0]["id"], answer="a")
    app.at("2026-10-19T21:00").do("review_submit")
    app.do("learn_reset", module="weights")
    before = len(app.table("learned_profile"))
    one_more(app, "2026-10-20T19:00")
    app.at("2026-10-20T21:00").do("review_submit")
    assert len(app.table("learned_profile")) == before + 1 and read_from(app) == 1


def test_undoing_the_start_over_reads_them_all_again(app: App) -> None:
    app.do("settings_set", key="learn", value={"weights": "auto"})
    many_answers(app)
    app.at("2026-10-19T21:00").do("review_submit")
    app.do("learn_reset", module="weights")
    app.do("undo", command_id=app.results[-1].command_id)
    one_more(app, "2026-10-20T19:00")
    app.at("2026-10-20T21:00").do("review_submit")
    assert read_from(app) == 46


@pytest.mark.parametrize("module", ["durations", "energy", "state", "proposals"])
def test_starting_another_learner_over_leaves_the_weights_their_answers(app: App, module: str) -> None:
    many_answers(app)
    app.do("learn_reset", module=module)
    app.at("2026-10-19T21:00").do("review_submit")
    assert read_from(app) == 45


# 24 Dec, the audit: with "Read my state" on, the first review with an answer after "Reset weights" failed on every
# evening after it: the state counted every answer ever given, the weights only those since.


@pytest.mark.parametrize("module", ["weights", "all"])
def test_a_review_saves_after_a_reset_with_the_state_read(app: App, module: str) -> None:
    app.do("settings_set", key="learn", value={"state_inference": "on"})
    many_answers(app)
    app.at("2026-10-19T21:00").do("review_submit")
    app.do("learn_reset", module=module)
    one_more(app, "2026-10-27T19:00")
    app.at("2026-10-27T21:00").do("review_submit")
    assert read_from(app) == 1 and len(app.do("learning")["state"]["h"]) == 4
    assert [r["date"] for r in app.table("reviews")] == ["2026-10-19", "2026-10-27"]


def test_the_last_answer_of_a_task_by_task_review_saves_after_a_reset_too(app: App) -> None:
    app.do("settings_set", key="learn", value={"state_inference": "on"})
    many_answers(app)
    app.at("2026-10-19T21:00").do("review_submit")
    app.do("learn_reset", module="weights")
    app.at("2026-10-20T08:00")
    tidy = app.do("add", title="tidy up", duration_min=60, due="2026-10-30T17:00")["item"]["id"]
    app.do("pin", id=tidy, start="2026-10-20T10:00", end="2026-10-20T11:00", kind="locked")
    replan(app.conn, app.now_utc)
    one_more(app, "2026-10-20T21:00")
    for gap in app.do("review")["gaps"]:
        app.do("review_task", item_id=gap["item_id"], status="done")
    assert "2026-10-20" in [r["date"] for r in app.table("reviews")]
    kept = json.loads(app.table("learned_profile")[-1]["evidence"])
    assert (kept["comparisons"], kept["drags"]) == (1, 1)  # that answer and the lock above; none from before the reset


# 24 Dec, the audit: resetting your energy hours made a suggestion for your weights vanish from the Inbox, neither taken
# nor turned down, until another answer.


@pytest.mark.parametrize("module", ["energy", "durations", "state", "proposals"])
def test_resetting_another_part_leaves_a_waiting_suggestion_waiting(app: App, module: str) -> None:
    app.do("settings_set", key="learn", value={"state_inference": "on"})
    many_answers(app)
    app.at("2026-10-19T21:00").do("review_submit")
    waiting = app.do("learning")["suggested"]
    app.do("learn_reset", module=module)
    after = app.do("learning")
    assert after["suggested"] == waiting and waiting is not None
    assert (after["state"] is None) == (module == "state")
    assert app.do("learn_apply", version=waiting["version"])["message"] == "Applied what Friday learned"


def test_resetting_the_weights_lets_the_suggestion_they_led_to_go(app: App) -> None:
    many_answers(app)
    app.at("2026-10-19T21:00").do("review_submit")
    app.do("learn_reset", module="weights")
    assert app.do("learning")["suggested"] is None


def test_resetting_what_was_proposed_forgets_it_with_the_weights_in_use_kept(app: App) -> None:
    app.do("settings_set", key="learn", value={"weights": "auto"})
    many_answers(app)
    app.at("2026-10-19T21:00").do("review_submit")
    version = app.do("learning")["version"]
    empty = {"pending": None, "accepted": [], "refused": []}
    app.conn.execute("UPDATE learned_profile SET proposals = ?", [json.dumps(empty | {"refused": ["weekdays:x:any"]})])
    theta = app.do("learning")["multipliers"]
    app.do("learn_reset", module="proposals")
    after = app.do("learning")
    assert after["proposals"] == empty and (after["version"], after["multipliers"]) == (version, theta)
