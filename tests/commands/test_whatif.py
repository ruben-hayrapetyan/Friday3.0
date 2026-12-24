"""What if: changes staged together on a copy of the plan, the calendar as it would be and what they'd cost, never
kept until you keep them; then kept as one change that one Undo takes back."""

from pathlib import Path

import pytest

from friday.commands import whatif
from friday.core.items import FieldError
from friday.planner.service import replan
from tests.commands.helpers import App, new_app

WEEK = {"start": "2026-10-19T00:00", "end": "2026-10-26T00:00"}


@pytest.fixture
def app(tmp_path: Path) -> App:  # Monday 2026-10-19, 9am
    whatif.BEFORE.clear()
    return new_app(tmp_path)


def busy(app: App, *spans: tuple[str, str]) -> None:
    for start, end in spans:
        app.do("add", title="Lab", when="fixed", start=start, end=end)


def tried(app: App, *changes: tuple[str, dict]) -> dict:
    return app.do("whatif", changes=[{"command": c, "input": i} for c, i in changes], **WEEK)


def coffee(start: str = "14:00", end: str = "17:00") -> tuple[str, dict]:
    return "add", {"title": "Coffee", "when": "fixed", "start": f"2026-10-19T{start}", "end": f"2026-10-19T{end}"}


def essay_day(app: App) -> int:
    """The essay can only be written from 2 to 6pm today."""
    busy(app, ("2026-10-19T09:00", "2026-10-19T14:00"), ("2026-10-19T18:00", "2026-10-19T23:30"))
    essay = app.do("add", title="Essay", duration_min=180, due="2026-10-19T23:00")["item"]["id"]
    replan(app.conn, app.now_utc)
    return essay


def test_nothing_is_kept_and_the_calendar_shows_the_change(app: App) -> None:
    essay_day(app)
    kept = (len(app.table("items")), len(app.table("command_log")), len(app.table("plans")))
    out = tried(app, coffee())
    assert (len(app.table("items")), len(app.table("command_log")), len(app.table("plans"))) == kept
    (change,) = out["changes"]
    assert change["said"] == "Add Coffee, Mon 2pm" and change["error"] is None and len(change["created"]) == 1
    assert change["late"] == ["Essay 2 h"]  # the quick check, this change alone
    assert out["verdict"] == "late" and [x["title"] for x in out["later"]] == ["Essay"]
    shown = {f["title"]: (f["start"], f["end"]) for f in out["plan"]["fixed"]}
    assert shown["Coffee"] == ("2026-10-19T14:00", "2026-10-19T17:00")
    essay = [b for b in out["plan"]["blocks"] if b["title"] == "Essay"]
    assert essay and not [b for b in essay if b["start"] < "2026-10-19T17:00" and b["end"] > "2026-10-19T14:00"]
    real = app.do("plan", **WEEK)
    assert "Coffee" not in {f["title"] for f in real["fixed"]}  # the real calendar is untouched


def test_each_change_says_what_it_does_on_top_of_those_before(app: App) -> None:
    essay_day(app)
    out = tried(app, ("add", {"text": "laundry ~1h"}), coffee("15:00", "17:00"))
    first, second = out["changes"]
    assert first["late"] == [] and second["late"] == ["Essay 1 h"]


def test_a_later_change_can_move_what_an_earlier_one_made(app: App) -> None:
    essay_day(app)
    moved = ("edit", {"id": whatif.placeholder(0, 0), "start": "2026-10-20T14:00", "end": "2026-10-20T17:00"})
    out = tried(app, coffee(), moved)
    assert [c["said"] for c in out["changes"]] == ["Add Coffee, Mon 2pm", "Move Coffee to Tue 2pm"]
    assert out["verdict"] == "fits" and not out["later"]  # tomorrow takes nothing from the essay
    shown = {f["title"]: f["start"] for f in out["plan"]["fixed"]}
    assert shown["Coffee"] == "2026-10-20T14:00"


def test_a_refused_change_says_why_and_the_others_still_apply(app: App) -> None:
    essay_day(app)
    out = tried(app, ("edit", {"id": 99999, "start": "2026-10-20T14:00"}), coffee())
    refused, added = out["changes"]
    assert refused["error"] and added["error"] is None and added["created"]
    gone = ("edit", {"id": whatif.placeholder(5, 0), "start": "2026-10-20T14:00"})
    assert "taken out" in tried(app, gone)["changes"][0]["error"]


def test_skipping_an_optional_event_and_a_rule_are_tried_too(app: App) -> None:
    gym = app.do("add", title="Gym", when="fixed", start="2026-10-19T14:00", end="2026-10-19T16:00")["item"]["id"]
    app.do("add", title="Essay", duration_min=120, due="2026-10-19T20:00")
    replan(app.conn, app.now_utc)
    out = tried(app, ("drop", {"id": gym}), ("rule_add", {"text": "No work after 5pm"}))
    assert [c["said"] for c in out["changes"]] == ["Delete Gym", "Rule: No work after 5pm"]
    assert "Gym" not in {f["title"] for f in out["plan"]["fixed"]}
    assert len(app.table("items")) == 2 and not [r for r in app.table("settings") if "5pm" in str(r)]


@pytest.mark.parametrize("firmness", ["hard", "soft"])
def test_work_pushed_later_or_past_its_due_is_said(app: App, firmness: str) -> None:
    # Dinner out from 6 to 9 takes the evening the reading had. Due tonight for certain, it's read after dinner and
    # Monday's work ends later; due softly, the plan lets it slip to the morning, which is said as late.
    busy(app, ("2026-10-19T09:00", "2026-10-19T18:00"))
    app.do("add", title="Reading", duration_min=120, due="2026-10-19T23:59", firmness=firmness)
    replan(app.conn, app.now_utc)
    out = tried(app, ("add", {"title": "Dinner out", "when": "fixed", "start": "2026-10-19T18:00",
                              "end": "2026-10-19T21:00"}))  # fmt: skip
    if firmness == "hard":
        (day,) = out["later_days"]
        assert day["date"] == "2026-10-19" and day["after"] > day["before"] and out["verdict"] == "tight"
        assert out["said"] == "Fits, with work ending later on Monday"
    else:
        assert out["verdict"] == "late" and out["slipped"] == ["Reading"] and not out["later"]
        assert out["said"] == "Would push Reading past its due"


def test_the_plan_without_the_changes_is_yours_or_planned_once_per_generation(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    essay_day(app)
    solves: list[int] = []
    real = whatif.plan_snapshot
    monkeypatch.setattr(whatif, "plan_snapshot", lambda s, warm, stop=None: (solves.append(1), real(s, warm, stop))[1])
    tried(app, coffee())
    assert len(solves) == 1 and not whatif.BEFORE  # your saved plan is the plan without it: only the trial is planned
    app.do("add", text="email prof ~15m")  # a change since the saved plan: the plan without the changes is planned
    tried(app, coffee())
    (first,) = whatif.BEFORE.values()
    tried(app, coffee(), ("add", {"text": "laundry ~1h"}))
    assert len(solves) == 4 and next(iter(whatif.BEFORE.values())) is first  # and kept for the next try


def test_keep_makes_them_all_as_one_and_one_undo_takes_them_back(app: App) -> None:
    essay_day(app)
    items = len(app.table("items"))
    moved = ("edit", {"id": whatif.placeholder(0, 0), "start": "2026-10-20T14:00", "end": "2026-10-20T17:00"})
    changes = [coffee(), moved, ("rule_add", {"text": "No work after 10pm"})]
    out = app.do("whatif_keep", changes=[{"command": c, "input": i} for c, i in changes])
    assert out["message"] == "Kept 3 changes from What if"
    (made,) = [r for r in app.table("items") if r["title"] == "Coffee"]
    assert made["start_utc"] == "2026-10-20T18:00Z"  # 2pm EDT, moved by the second change
    assert any(r["name"].startswith("you:") for r in app.do("rules"))
    log = app.table("command_log")
    assert [r["command"] for r in log[-1:]] == ["whatif_keep"]
    app.do("undo", command_id=log[-1]["id"])
    assert len(app.table("items")) == items and not any(r["name"].startswith("you:") for r in app.do("rules"))


def test_keep_refuses_all_when_one_cant_be_made(app: App) -> None:
    items = len(app.table("items"))
    with pytest.raises(FieldError, match="change 2"):
        app.do("whatif_keep", changes=[{"command": "add", "input": {"text": "laundry ~1h"}},
                                       {"command": "edit", "input": {"id": 99999, "title": "x"}}])  # fmt: skip
    assert len(app.table("items")) == items


def test_a_try_a_newer_one_replaced_gives_way(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    # Changes made in quick succession each ask; one still waiting when a newer comes doesn't spend its 20 seconds.
    essay_day(app)
    who = (str(app.conn.execute("PRAGMA database_list").fetchone()[2]), 1)
    real_snapshot = whatif.take_snapshot

    def newer_comes(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
        whatif.LATEST[who] = whatif.LATEST.get(who, 0) + 5  # a newer try arrives while this one reads the week
        return real_snapshot(*args, **kwargs)

    monkeypatch.setattr(whatif, "take_snapshot", newer_comes)
    with pytest.raises(FieldError, match="newer try"):
        tried(app, coffee())
    monkeypatch.setattr(whatif, "take_snapshot", real_snapshot)
    assert tried(app, coffee())["verdict"] == "late"  # the newest goes ahead


def test_a_kept_rule_undoes_after_the_plan_refreshed(app: App) -> None:
    # 26 Oct: a rule added (here, or kept from What if) left a note for the next replan, which took it, and the undo
    # refused: "kv next_stability changed since".
    essay_day(app)
    rule = {"command": "rule_add", "input": {"text": "No work after 9pm"}}
    for add in (
        lambda: app.full("rule_add", payload=rule["input"]),
        lambda: app.full("whatif_keep", payload={"changes": [rule]}),
    ):
        out = add()
        replan(app.conn, app.now_utc)
        app.do("undo", command_id=out.command_id)
        assert not [r for r in app.do("rules") if r["name"].startswith("you:")]


def test_a_newer_try_stops_the_one_still_solving(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """20 Nov: on a user's week a try took minutes, and one replaced by a newer try (drag, drag) ran to its end while
    the newer waited behind it. Now the newer raises the older's stop, which it checks as it solves."""
    import threading  # noqa: PLC0415

    essay_day(app)
    real = whatif.plan_snapshot
    first = threading.Event()
    stopped: list[bool] = []

    def solving(snapshot: object, warm: bool, stop: object = None) -> object:
        if not first.is_set():  # the first try's solve: long, until something stops it (10 s at most)
            first.set()
            for _ in range(200):
                if stop is not None and stop[0]:  # type: ignore[index]
                    break
                threading.Event().wait(0.05)
            stopped.append(bool(stop is not None and stop[0]))  # type: ignore[index]
        return real(snapshot, warm, stop)  # type: ignore[arg-type]

    monkeypatch.setattr(whatif, "plan_snapshot", solving)
    older: list[object] = []
    thread = threading.Thread(target=lambda: older.append(_try(app, coffee())))
    thread.start()
    assert first.wait(10)
    newer = tried(app, coffee("15:00", "16:00"))
    thread.join(20)
    assert stopped == [True]
    assert isinstance(older[0], Exception) and "a newer try replaced this one" in str(older[0])
    assert newer["changes"][0]["error"] is None


def _try(app: App, *changes: tuple[str, dict]) -> object:
    try:
        return tried(app, *changes)
    except Exception as error:  # noqa: BLE001
        return error


def test_the_plan_without_the_changes_is_made_as_what_if_opens(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    """20 Nov: on a user's week the first try planned twice, without the changes and with them, 22 s. Made as What if
    opens, the first try plans once; it's the same plan a try would have made, kept the same way."""
    essay_day(app)
    whatif.BEFORE.clear()
    solves: list[int] = []
    real = whatif.plan_snapshot
    monkeypatch.setattr(whatif, "plan_snapshot", lambda s, warm, stop=None: (solves.append(1), real(s, warm, stop))[1])
    assert app.do("whatif_ready") == {"planned": False}  # your saved plan is current: nothing to plan
    assert solves == [] and not whatif.BEFORE
    app.do("add", text="email prof ~15m")  # a change since: the plan without the changes needs planning
    assert app.do("whatif_ready") == {"planned": True}
    (kept,) = whatif.BEFORE.values()
    assert len(solves) == 1
    tried(app, coffee())
    assert len(solves) == 2 and next(iter(whatif.BEFORE.values())) is kept  # the try planned once, with the change
    assert app.do("whatif_ready") == {"planned": False}  # opened again: already made


# 23 Dec, the audit: a shove staged in What if asks nothing there, so what asking does first (list the must-dos and
# clear nothing) read as "Fits: nothing gets later", and Keep said "Kept 1 change" with no time cleared.
@pytest.mark.parametrize("given", [{"decision": "ask"}, {}])
def test_a_shove_tried_says_what_it_costs_and_kept_really_clears_the_time(app: App, given: dict) -> None:
    essay_day(app)
    shove = {"range": "14:00-17:00 +0d"} | given
    assert app.do("shove", **shove)["must_do"]  # made for real, it asks
    out = tried(app, ("shove", shove))
    assert out["verdict"] == "late" and [x["title"] for x in out["later"]] == ["Essay"]
    assert out["changes"][0]["late"] == ["Essay 2 h"] and len(out["changes"][0]["created"]) == 1
    fit = app.do("fit", command="shove", input=shove)
    assert fit["verdict"] == "late" and fit["said"] == "Would leave Essay 2 h short of its due"
    app.do("whatif_keep", changes=[{"command": "shove", "input": shove}])
    (made,) = [r for r in app.table("items") if r["title"] == "Shoved"]
    assert (made["start_utc"], made["end_utc"]) == ("2026-10-19T18:00Z", "2026-10-19T21:00Z")


# 23 Dec, the audit: a step takes its due from its project (planner/build.window), and What if looked only at a step's
# own: "Fits, with work ending later on Monday and Tuesday" of a step it planned the morning after its project was due.
@pytest.mark.parametrize("firmness", ["hard", "soft"])
def test_a_step_late_for_its_projects_due_is_said_late_as_check_exactly_says_it(app: App, firmness: str) -> None:
    busy(app, ("2026-10-19T09:00", "2026-10-19T14:00"), ("2026-10-19T17:00", "2026-10-19T23:30"))
    project = app.do("add", title="Talk", preset="Project", due="2026-10-19T23:00", firmness=firmness)["item"]["id"]
    app.do("add", text="Write chapter ~2h", parent_id=project)
    replan(app.conn, app.now_utc)
    out = tried(app, coffee())
    exact = app.do("fit", command="add", input=coffee()[1], exact=True)
    assert out["verdict"] == exact["verdict"] == "late" and "Write chapter" in out["said"]
    assert out["said"] == exact["said"]


def wednesdays(out: dict, title: str) -> list[tuple[str, str]]:
    return sorted((f["start"], f["end"]) for f in out["plan"]["fixed"] if f["title"] == title)


def test_a_repeat_tried_in_words_says_its_first_time_and_its_rule(app: App) -> None:
    # 24 Dec, the audit: the event drawer knew neither, so "yoga every wed" renamed in it became one event
    (made,) = tried(app, ("add", {"text": "yoga every wed 10am"}))["changes"]
    assert (made["start"], made["every"]) == ("2026-10-21T10:00", "rrule:FREQ=WEEKLY;BYDAY=WE")
    assert made["end"] == "2026-10-21T11:00" and len(made["created"]) > 1
    # nothing of the kind for one that doesn't repeat, a to-do, or one refused
    others = tried(app, coffee(), ("add", {"text": "laundry every sun ~1h"}), ("skip", {"id": 999}))["changes"]
    assert [(c["start"], c["end"], c["every"]) for c in others] == [(None, None, None)] * 3


def test_what_you_change_beside_the_words_keeps_the_repeat(app: App) -> None:
    # as the page sends it (web/src/shell/eventDraft.ts `restaged`): the words, and what you changed, which wins
    words = {"text": "yoga every wed 10am", "when": "fixed"}
    renamed = tried(app, ("add", {**words, "title": "Hot yoga"}))
    weeks = wednesdays(renamed, "Hot yoga")  # every one of them, however far off (test_whatif_far.py)
    assert weeks[:2] == [("2026-10-21T10:00", "2026-10-21T11:00"), ("2026-10-28T10:00", "2026-10-28T11:00")]
    assert len(weeks) == len(renamed["changes"][0]["created"])
    assert renamed["changes"][0]["every"] == "rrule:FREQ=WEEKLY;BYDAY=WE" and len(renamed["changes"][0]["created"]) > 1
    later = {"start": "2026-10-21T11:00", "end": "2026-10-21T12:30"}
    (made,) = tried(app, ("add", {**words, **later}))["changes"]
    assert (made["start"], made["end"], made["every"]) == (*later.values(), "rrule:FREQ=WEEKLY;BYDAY=WE")
    thursday = {"start": "2026-10-22T10:00", "end": "2026-10-22T11:00", "every": "rrule:FREQ=WEEKLY;BYDAY=TH"}
    (made,) = tried(app, ("add", {**words, **thursday}))["changes"]
    assert {k: made[k] for k in thursday} == thursday
