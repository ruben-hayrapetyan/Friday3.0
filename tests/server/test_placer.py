"""The quick placement after the answer (server/placer.py): a change answers once saved; the placer then places every
change since the saved plan together, keeps it for the plan view, and tells the app which generation it has seen."""

from pathlib import Path
from typing import Any

from friday.commands.registry import run
from friday.planner.service import replan
from friday.server.placer import Placer
from tests.commands.helpers import App, new_app


class Heard:
    def __init__(self) -> None:
        self.events: list[tuple[str, Any]] = []

    def publish(self, event: str, data: Any = None) -> None:
        self.events.append((event, data))


def change(app: App, name: str, **payload: Any) -> Any:
    """A change as the server makes it: answered without its placement."""
    return run(app.conn, name, payload, now_utc=app.now_utc, provisional=False)


def blocks_of(app: App, item_id: int) -> list[tuple[str, str]]:
    return [(b["start"], b["end"]) for b in app.do("plan")["blocks"] if b["item_id"] == item_id]


def test_changes_since_the_saved_plan_are_placed_together(tmp_path: Path) -> None:
    app = new_app(tmp_path, horizon_days=3)
    essay = app.do("add", text="essay due wed ~2h")["item"]["id"]
    replan(app.conn, app.now_utc)
    (start, end), *_ = blocks_of(app, essay)
    heard = Heard()
    placer = Placer(tmp_path / "friday.db", heard, lambda: app.now_utc)  # type: ignore[arg-type]
    added = change(app, "add", text="laundry due tue ~1h")
    pinned = change(app, "pin", id=essay, start="2026-10-20T15:00", end="2026-10-20T17:00", kind="preferred",
                    from_start=start, from_end=end)  # fmt: skip
    assert added.generation is not None and pinned.generation == added.generation + 1
    assert not app.do("plan")["provisional"]  # answered before any placement: the saved plan shows
    placer.request(1, added._placing)  # type: ignore[arg-type]
    placer.request(1, pinned._placing)  # type: ignore[arg-type]
    assert placer.place(app.conn, 1) is not None
    view = app.do("plan")
    assert view["provisional"] and view["generation"] == pinned.generation
    assert blocks_of(app, essay) == [("2026-10-20T15:00", "2026-10-20T17:00")]
    assert blocks_of(app, added.result["item"]["id"]), "the laundry placed with the pin, not lost to it"
    assert heard.events == [("plan.provisional", {"generation": pinned.generation})]


def test_now_and_the_details_say_the_time_the_calendar_shows(tmp_path: Path) -> None:
    """23 Dec, the audit: until the replan landed, a to-do just moved had its new time on the calendar and its old one
    in the Now bar and in its own details."""
    app = new_app(tmp_path, horizon_days=3)
    essay = app.do("add", text="essay due wed ~2h")["item"]["id"]
    replan(app.conn, app.now_utc)
    (start, end), *_ = blocks_of(app, essay)
    placer = Placer(tmp_path / "friday.db", Heard(), lambda: app.now_utc)  # type: ignore[arg-type]

    def everywhere(item_id: int) -> tuple[list, list, tuple | None]:
        now = app.do("now")
        details = [(b["start"], b["end"], b["pinned"]) for b in app.do("item", id=item_id)["blocks"]]
        plan = [(b["start"], b["end"], b["pinned"]) for b in app.do("plan")["blocks"] if b["item_id"] == item_id]
        first = now["current"] or now["next"]  # on now, or what comes
        return plan, details, (first["item_id"], first["start"]) if first else None

    moved = change(app, "pin", id=essay, start="2026-10-20T15:00", end="2026-10-20T17:00", kind="preferred",
                   from_start=start, from_end=end)  # fmt: skip
    placer.request(1, moved._placing)  # type: ignore[arg-type]
    placer.place(app.conn, 1)
    plan, details, coming = everywhere(essay)
    assert plan == details == [("2026-10-20T15:00", "2026-10-20T17:00", "preferred")]
    assert coming == (essay, "2026-10-20T15:00")

    added = change(app, "add", text="laundry due today 9pm ~1h")  # new, and before it
    placer.request(1, added._placing)  # type: ignore[arg-type]
    placer.place(app.conn, 1)
    laundry = added.result["item"]["id"]
    plan, details, coming = everywhere(laundry)
    assert plan == details and coming == (laundry, plan[0][0])
    change(app, "drop", id=laundry)  # deleted, its replan still to come: gone from both at once
    assert app.do("item", id=laundry)["blocks"] == [] and app.do("now")["next"]["item_id"] == essay

    replan(app.conn, app.now_utc)  # and once planned, the plan's own
    plan, details, coming = everywhere(essay)
    assert plan == details and coming == (essay, plan[0][0])


def test_what_is_under_way_stays_while_the_replan_comes(tmp_path: Path) -> None:
    """The placement begins at the next quarter hour: what you're in the middle of keeps its own start."""
    app = new_app(tmp_path, horizon_days=3)
    essay = app.do("add", text="essay due wed ~2h")["item"]["id"]
    replan(app.conn, app.now_utc)
    (start, end), *_ = blocks_of(app, essay)
    app.at(f"{start[:14]}{int(start[14:]) + 5:02d}")
    placer = Placer(tmp_path / "friday.db", Heard(), lambda: app.now_utc)  # type: ignore[arg-type]
    added = change(app, "add", text="laundry ~1h")
    placer.request(1, added._placing)  # type: ignore[arg-type]
    placer.place(app.conn, 1)
    assert app.do("plan")["provisional"]
    now = app.do("now")
    assert (now["current"]["item_id"], now["current"]["start"]) == (essay, start)
    assert [b["start"] for b in app.do("item", id=essay)["blocks"]][0] == start


def test_changes_a_saved_plan_has_seen_are_let_go(tmp_path: Path) -> None:
    app = new_app(tmp_path, horizon_days=3)
    placer = Placer(tmp_path / "friday.db", Heard(), lambda: app.now_utc)  # type: ignore[arg-type]
    first = change(app, "add", text="essay due wed ~2h")
    placer.request(1, first._placing)  # type: ignore[arg-type]
    replan(app.conn, app.now_utc)
    later = change(app, "add", text="laundry ~1h")
    placer.request(1, later._placing)  # type: ignore[arg-type]
    placer.place(app.conn, 1)
    assert [p[0] for p in placer.due[1]] == [later.generation]
    assert app.do("plan")["generation"] == later.generation


def test_the_plan_says_which_changes_it_has_seen(tmp_path: Path) -> None:
    app = new_app(tmp_path, horizon_days=3)
    made = change(app, "add", text="essay due wed ~2h")
    assert app.do("plan")["generation"] < made.generation
    replan(app.conn, app.now_utc)
    assert app.do("plan")["generation"] >= made.generation


def test_the_phone_is_told_a_quick_placement_isnt_the_plan_yet(tmp_path: Path) -> None:
    """The phone's snapshot says the newest generation while the placement shows (13 Dec: the phone took it for the
    plan, let go of a lock it showed, and the lock vanished until Friday had planned): it says it's provisional, then,
    once planned again, that it isn't."""
    app = new_app(tmp_path, horizon_days=3)
    essay = app.do("add", text="essay due wed ~2h")["item"]["id"]
    replan(app.conn, app.now_utc)
    (start, end), *_ = blocks_of(app, essay)
    assert app.do("phone_snapshot")["provisional"] is False
    placer = Placer(tmp_path / "friday.db", Heard(), lambda: app.now_utc)  # type: ignore[arg-type]
    locked = change(app, "pin", id=essay, start=start, end=end, kind="locked", from_start=start, from_end=end)
    placer.request(1, locked._placing)  # type: ignore[arg-type]
    assert placer.place(app.conn, 1) is not None
    quick = app.do("phone_snapshot")
    assert quick["provisional"] is True and quick["generation"] == locked.generation
    replan(app.conn, app.now_utc)
    planned = app.do("phone_snapshot")
    assert planned["provisional"] is False and planned["generation"] == locked.generation
