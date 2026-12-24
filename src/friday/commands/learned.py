"""The learned energy map, wired (DESIGN §21.7): the nightly fit, and what the planner takes from it, kept in `kv`
(`learned_energy`) with whether you approved it; in `auto` mode it is used without asking. It learns from default-pace
days only. And the switches of both what's learned here and Friday's lengths (commands/estimates.py)."""

import json
import sqlite3
from datetime import date, timedelta
from typing import Any

from friday.api.commands import Changed, LearnModuleInput
from friday.commands.estimates import ENERGY_DAYS, in_use, learning_starts
from friday.commands.progress import day_bounds
from friday.commands.registry import Ctx, command
from friday.commands.settings import write_setting
from friday.commands.writer import Writer
from friday.core import zones
from friday.core.db import one, rows
from friday.core.pace import Dials, dials_on
from friday.core.time import format_utc, parse_utc, planning_date, to_local
from friday.core.vacations import break_dates
from friday.learn.energy import Seen, prices
from friday.planner.snapshot import pace_periods
from friday.planner.store import kv_get, load_settings
from friday.planner.timed import is_sitting


def default_pace_days(conn: sqlite3.Connection, settings: dict[str, Any], user_id: int) -> Any:
    periods, default = list(pace_periods(conn, user_id)), settings["pace"].default
    # a default pace that isn't saved (friday.toml may say one) is the usual dials, not a crash (audit, 12 Nov)
    usual = settings["paces"].get(default, Dials())
    paces = settings["paces"] | {default: usual}

    on_break = break_dates(conn, user_id)  # a break teaches nothing either (core/vacations.py)

    def is_default(day: date) -> bool:
        return day not in on_break and dials_on(day, periods, paces, default, settings["pace"].weekly) == usual

    return is_default


def learn_nightly(conn: sqlite3.Connection, now_utc: int, user_id: int = 1) -> None:
    """Refit the energy map; the server's nightly job and the simulator run this."""
    settings = load_settings(conn, user_id)
    if settings["time"].timezone is None or settings["sleep"] is None:
        return
    if settings["learn"].energy != "off":
        keep(conn, user_id, "learned_energy", fit_energy(conn, settings, now_utc, user_id))


def keep(conn: sqlite3.Connection, user_id: int, name: str, value: dict[str, Any] | None) -> None:
    if value is None:
        return
    before = kv_get(conn, name, None, user_id)
    wanted = bool(kv_get(conn, f"{name}_wanted", False, user_id))  # switched on before anything was learned
    value["approved"] = before.get("approved", wanted) if before else wanted
    conn.execute(
        "INSERT INTO kv (user_id, key, value) VALUES (?, ?, ?) ON CONFLICT (user_id, key) DO UPDATE SET value = "
        "excluded.value",
        [user_id, name, json.dumps(value)],
    )


def fit_energy(conn: sqlite3.Connection, settings: dict[str, Any], now_utc: int, user_id: int) -> dict | None:
    """Whether each day's deep and light blocks happened as planned (§21.7), half hour by half hour. A half hour you
    timed other work through counts as worked: the map is about when you work, and doing things in another order
    than planned had marked those hours as ones where work slips (26 Oct)."""
    tz, day_start = settings["time"].timezone, settings["time"].grid_spec().day_start
    today = planning_date(now_utc, tz, day_start)
    is_default = default_pace_days(conn, settings, user_id)
    ctx = Ctx(conn, Writer(conn, user_id), now_utc, "job", user_id, settings)
    energy = {r["id"]: r["energy"] for r in rows(conn, "SELECT id, energy FROM items WHERE user_id = ?", [user_id])}
    began = learning_starts(conn, settings, now_utc, user_id, "energy")
    sessions: dict[int, list[tuple[int, int, int]]] = {}
    for r in rows(
        conn,
        "SELECT item_id, start_utc, end_utc, minutes, source, block_key FROM progress WHERE user_id = ? "
        "AND start_utc >= ?",
        [user_id, format_utc(began)],
    ):
        if is_sitting(r):  # logged too: the Review doesn't ask about what you logged (24 Dec)
            sessions.setdefault(r["item_id"], []).append(
                (parse_utc(r["start_utc"]), parse_utc(r["end_utc"]), r["minutes"])
            )
    answered = {
        r["block_key"]: r["minutes"]
        for r in rows(
            conn,
            "SELECT block_key, minutes FROM progress WHERE user_id = ? AND source = 'review' AND block_key IS NOT NULL",
            [user_id],
        )
    }
    worked = sorted(s[:2] for found in sessions.values() for s in found)  # every timed session, on anything
    # each half hour read where it was planned (19 Dec: read in the zone now, a move shifted every hour learned: New
    # York's 3pm that never happens became noon in Los Angeles)
    kept = zones.history(conn, user_id)
    seen = []
    for back in range(1, ENERGY_DAYS + 1):
        day = today - timedelta(days=back)
        lo, hi = day_bounds(ctx, day)
        if not is_default(day) or hi > now_utc or lo < began:  # a day begun before Start over teaches nothing
            continue
        for b in day_plan(ctx, day):
            if energy.get(b["item_id"]) not in ("deep", "light"):
                continue
            start, end = parse_utc(b["start_utc"]), parse_utc(b["end_utc"])
            timed = [s for s in sessions.get(b["item_id"], []) if abs(s[0] - start) <= 15]
            happened = bool(timed) or answered.get(f"T{b['item_id']}@{b['start_utc']}", 0) > 0
            speed = (sum(s[2] for s in timed) / max(1, end - start)) if timed else None
            for minute in range(start, end, 30):
                local = to_local(minute, zones.zone_at(kept, minute, tz))
                busy = happened or timed_through(worked, minute, min(end, minute + 30))
                seen.append(Seen(local.weekday(), (local.hour * 60 + local.minute) // 30, busy, speed))
    if not seen:
        return None
    return {"prices": prices(seen), "observations": len(seen), "fitted_utc": format_utc(now_utc)}


def timed_through(worked: list[tuple[int, int]], lo: int, hi: int) -> bool:
    """Whether timed work, on anything, covers most of [lo, hi)."""
    covered = sum(max(0, min(b, hi) - max(a, lo)) for a, b in worked if a < hi and b > lo)
    return covered * 2 >= hi - lo


def day_plan(ctx: Ctx, day: date) -> list[dict[str, Any]]:
    """That day's blocks in the last plan saved before it ended: what was planned as the day went, past blocks kept."""
    lo, hi = day_bounds(ctx, day)
    found = one(
        ctx.conn,
        "SELECT id FROM plans WHERE user_id = ? AND created_utc < ? ORDER BY id DESC LIMIT 1",
        [ctx.user_id, format_utc(hi)],
    )
    if found is None:
        return []
    return rows(
        ctx.conn,
        "SELECT * FROM blocks WHERE plan_id = ? AND start_utc >= ? AND start_utc < ?",
        [found["id"], format_utc(lo), format_utc(hi)],
    )


def learned_energy(conn: sqlite3.Connection, settings: dict[str, Any], user_id: int) -> list[list[float]] | None:
    kept = kv_get(conn, "learned_energy", None, user_id)
    return kept["prices"] if in_use(settings, kept, "energy") else None


@command("learn_module", affects_plan=True)
def learn_module(ctx: Ctx, inp: LearnModuleInput) -> Changed:
    """Use, or stop using, what you timed for new lengths, or the learned energy map (your approval in suggest mode)."""
    name = f"learned_{inp.module}"
    # your choice is kept as you make it, learned or not (Friday Notes, 23 Nov: the first click said "Nothing learned
    # yet", saved nothing, and lengths learned later took "off"); what's learned later takes it (`keep`)
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": f"{name}_wanted"}, {"value": json.dumps(inp.use)})
    if inp.module == "durations":
        ctx.plan_unchanged = True  # new lengths only: nothing planned moves
        learn = ctx.settings["learn"]
        if inp.use and learn.durations == "off":  # one switch, wherever it was turned off
            write_setting(ctx, "learn", learn.model_dump() | {"durations": "suggest"})
        on, off = "New lengths come from what you timed", "New lengths are each kind's usual one"
        return Changed(message=on if inp.use else off)
    kept = kv_get(ctx.conn, name, None, ctx.user_id)
    if kept is None:
        ctx.plan_unchanged = True  # a choice kept for later: nothing planned moves
        on = "On: Friday uses your good and bad hours once it has learned them"
        return Changed(message=on if inp.use else "Off")
    if not inp.use and not in_use(
        ctx.settings, kept, "energy"
    ):  # asked in the Inbox, and answered No (24 Dec, the audit)
        ctx.plan_unchanged = True  # they were never used
        return Changed(message="Friday won't ask about your good and bad hours again")
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": name}, {"value": json.dumps(kept | {"approved": inp.use})})
    return Changed(message=f"{'Using' if inp.use else 'Stopped using'} learned good and bad hours")
