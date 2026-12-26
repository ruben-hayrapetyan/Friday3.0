"""The fitting side of learning (DESIGN §21): today's comparison questions, and the refit after a review (θ,
answer noise, state, a rule proposal, a wall question) into a new version of the learned profile.
"""

import json
import sqlite3
from collections import defaultdict
from datetime import date, timedelta
from itertools import combinations
from typing import Any

import numpy as np

from friday.commands.registry import Ctx
from friday.core.another import by_another
from friday.core.db import one, rows
from friday.core.settings import minutes_of
from friday.core.time import format_local, format_utc, parse_utc, planning_date, to_local
from friday.engine.rules import in_hour_window, matching_weekdays, parse_clock
from friday.learn.preferences import Comparison, answer_scale, design, fit
from friday.learn.proposals import propose
from friday.learn.queries import choose
from friday.learn.state import StateModel, Week
from friday.planner.learning import day_versions, learnable
from friday.planner.snapshot import read_snapshot
from friday.planner.store import kv_get, load_settings

NOISY = 0.15  # answer noise above which asking stops (§21.4)
AUTO_STEP = 1.5  # in auto mode a weight moves at most ×1.5 or ÷1.5 a week
EMPTY_PROFILE = {
    "proposals": {"pending": None, "accepted": [], "refused": []},
    "walls": {"pending": None, "decided": {}},
}


def profile(conn: sqlite3.Connection, user_id: int, status: str | None = None) -> dict[str, Any] | None:
    sql = "SELECT * FROM learned_profile WHERE user_id = ?" + (" AND status = ?" if status else "")
    found = one(conn, sql + " ORDER BY version DESC LIMIT 1", [user_id, *([status] if status else [])])
    if found is None:
        return None
    return found | {
        k: json.loads(found[k]) if found[k] else None
        for k in ("theta", "state", "proposals", "wall_decisions", "evidence")
    }


def answered(
    conn: sqlite3.Connection, user_id: int, drag_weight: float, since: str = ""
) -> tuple[list[Comparison], list[tuple], list[str]]:
    """Every answered comparison and drag as (winner, loser), their template hours and when each was asked; those
    answered after `since`."""
    out, extras, asked = [], [], []
    found = "SELECT * FROM comparisons WHERE user_id = ? AND answer IN ('a', 'b') AND answered_utc > ? ORDER BY id"
    for r in rows(conn, found, [user_id, since]):
        a, b = json.loads(r["features_a"]), json.loads(r["features_b"])
        win, lose = (a, b) if r["answer"] == "a" else (b, a)
        out.append(Comparison(win["rules"], lose["rules"], drag_weight if r["source"] == "drag" else 1.0))
        extras.append((win.get("templates", {}), lose.get("templates", {})))
        asked.append(r["asked_utc"])
    return out, extras, asked


def weights_since(conn: sqlite3.Connection, user_id: int) -> str:
    """When you last started the weights over: they're learned from the answers after it ("" for all of them)."""
    return kv_get(conn, "learned_weights_since", None, user_id) or ""


def ctx_today(settings: dict[str, Any], now_utc: int) -> date:
    return planning_date(now_utc, settings["time"].timezone, minutes_of(settings["time"].day_start))


def prepare_questions(conn: sqlite3.Connection, now_utc: int, user_id: int = 1, anyway: bool = False) -> int:
    """Draw today's comparison questions about tomorrow, within the budget (§21.4); returns how many were added.
    The server's job runs this once a day, before the evening review. `anyway`: asked though the answers so far are
    noisy or the versions agree, as the sample term does for its last night (sim/history.py), never your Friday."""
    settings = load_settings(conn, user_id)
    learn = settings["learn"]
    if learn.weights == "off" or settings["time"].timezone is None or settings["sleep"] is None:
        return 0
    today = ctx_today(settings, now_utc)
    start = format_utc(now_utc - 24 * 60)
    asked = rows(conn, "SELECT asked_utc FROM comparisons WHERE user_id = ? AND source = 'question'", [user_id])
    today_count = sum(1 for r in asked if r["asked_utc"] >= start)
    this_week = sum(1 for r in asked if r["asked_utc"] >= format_utc(now_utc - 7 * 1440))
    room = min(learn.questions_per_day - today_count, learn.questions_per_week - this_week)
    found, *_ = answered(conn, user_id, learn.drag_weight, weights_since(conn, user_id))
    rules = learnable(settings)
    if room <= 0 or (noise(found, rules) > NOISY and not anyway):
        return 0
    snapshot = read_snapshot(conn, now_utc, user_id)
    theta = snapshot.multipliers or None
    versions = day_versions(snapshot, today + timedelta(days=1), seed=now_utc % 10_000)
    pairs = list(combinations(range(len(versions)), 2))
    made: list[list[object]] = []
    for _ in range(room):
        pick = choose(
            [(versions[i].features, versions[j].features) for i, j in pairs],
            found,
            rules,
            theta,
            0.0 if anyway else learn.query_stop_disagreement,
            seed=now_utc % 10_000 + len(made),
        )
        if pick is None:
            break
        i, j = pairs.pop(pick)
        a, b = versions[i], versions[j]
        made.append(
            [
                user_id,
                format_utc(now_utc),
                json.dumps({"day": str(today + timedelta(days=1)), "blocks": a.blocks}),
                json.dumps({"day": str(today + timedelta(days=1)), "blocks": b.blocks}),
                json.dumps({"rules": a.features, "templates": a.templates}),
                json.dumps({"rules": b.features, "templates": b.templates}),
                json.dumps({}),
            ]
        )
    # The day's questions appear together: written one by one, a review or Inbox read between two found some of them
    # (5 Dec, debian under load: one of three). A savepoint, as a caller may be in a transaction of its own.
    conn.execute("SAVEPOINT questions")
    try:
        conn.executemany(
            "INSERT INTO comparisons (user_id, asked_utc, plan_a, plan_b, features_a, features_b, source, dials) "
            "VALUES (?, ?, ?, ?, ?, ?, 'question', ?)",
            made,
        )
    except BaseException:
        conn.execute("ROLLBACK TO questions")
        conn.execute("RELEASE questions")
        raise
    conn.execute("RELEASE questions")
    return len(made)


def noise(found: list[Comparison], rules: tuple[str, ...]) -> float:
    if len(found) < 12:
        return 0.05
    x, weight = design(found, rules)
    return answer_scale(x, np.ones(len(rules)), weight)


def refit(ctx: Ctx) -> int | None:
    """A new profile version when there is new evidence: θ, answer noise, state, a proposal, a wall question.
    In suggest mode it waits for your approval; in auto it applies within ×1.5 a week. Returns the version."""
    learn = ctx.settings["learn"]
    if learn.weights == "off":
        return None
    rules = learnable(ctx.settings)
    found, extras, asked = answered(ctx.conn, ctx.user_id, learn.drag_weight, weights_since(ctx.conn, ctx.user_id))
    last = profile(ctx.conn, ctx.user_id)
    evidence = {"comparisons": sum(c.weight == 1.0 for c in found), "drags": sum(c.weight != 1.0 for c in found)}
    if last and last["evidence"] and {k: last["evidence"].get(k) for k in evidence} == evidence:
        return None
    if not found:
        return None
    active = profile(ctx.conn, ctx.user_id, "active")
    before = (active or {}).get("theta") or dict.fromkeys(rules, 1.0)
    theta = fit(found, rules, learn.prior_sd, learn.theta_min)
    status = "suggested"
    if learn.weights == "auto":
        theta = {
            r: float(np.clip(t, before.get(r, 1) / AUTO_STEP, before.get(r, 1) * AUTO_STEP)) for r, t in theta.items()
        }
        status = "active"
    base = last or EMPTY_PROFILE | {"wall_decisions": EMPTY_PROFILE["walls"]}
    proposals = dict(base.get("proposals") or EMPTY_PROFILE["proposals"])
    proposals["pending"] = proposals.get("pending") or pending_proposal(ctx, found, extras, rules, proposals)
    walls = dict(base.get("wall_decisions") or EMPTY_PROFILE["walls"])
    waiting = hard_rule(
        ctx, walls.get("pending")
    )  # one no longer hard, or gone, doesn't keep the next from being asked
    walls["pending"] = waiting.name if waiting else forbidden_work(ctx, walls)
    changes = [
        {"rule": r, "from": round(before.get(r, 1.0), 2), "to": round(t, 2)}
        for r, t in theta.items()
        if abs(t - before.get(r, 1.0)) / max(before.get(r, 1.0), 1e-9) > 0.1
    ]
    version = (last["version"] if last else 0) + 1
    ctx.db.insert(
        "learned_profile",
        {
            "version": version,
            "created_utc": ctx.now_text,
            "theta": json.dumps(theta),
            "answer_noise": noise(found, rules),
            "state": json.dumps(state(ctx, found, asked, rules)),
            "proposals": json.dumps(proposals),
            "wall_decisions": json.dumps(walls),
            "evidence": json.dumps(evidence | {"changes": changes}),
            "status": status,
        },
    )
    return version


def pending_proposal(
    ctx: Ctx, found: list[Comparison], extras: list[tuple], rules: tuple[str, ...], proposals: dict[str, Any]
) -> str | None:
    """From week `proposal_from_week`, every `proposal_every_weeks`, the best rule template, if it clears the bar."""
    learn = ctx.settings["learn"]
    if learn.proposals == "off" or len(found) < learn.proposal_min_comparisons:
        return None
    first = one(ctx.conn, "SELECT min(asked_utc) AS t FROM comparisons WHERE user_id = ?", [ctx.user_id])
    if not first or not first["t"]:
        return None
    week = (ctx.now_utc - parse_utc(first["t"])) // (7 * 1440)
    if week < learn.proposal_from_week or (week - learn.proposal_from_week) % learn.proposal_every_weeks:
        return None
    refused = set(proposals.get("refused", [])) | set(proposals.get("accepted", []))
    best, _ = propose(found, extras, rules, refused, learn.proposal_min_gain, seed=int(week))
    return best.name if best else None


def is_hard(rule: Any) -> bool:
    """A "never" rule: a forbid time preference, switched on."""
    return rule.enabled and rule.type == "time_preference" and rule.params.get("price") == "forbid"


def hard_rule(ctx: Ctx, name: str | None) -> Any | None:
    """The hard rule of this name; none once it's gone, bends or is switched off."""
    return next((r for r in ctx.settings["rules"] if r.name == name and is_hard(r)), None)


def forbidden_work(ctx: Ctx, walls: dict[str, Any]) -> str | None:
    """A hard rule that recorded work fell inside, asked about once (§21.6)."""
    asked = (r for r in ctx.settings["rules"] if is_hard(r) and r.name not in walls["decided"])
    return next((r.name for r in asked if worked_inside(ctx, r)), None)


def worked_inside(ctx: Ctx, rule: Any) -> str | None:
    """When recorded work last began inside a hard rule's hours, on the clock it was done by (19 Dec: read in the zone
    now, a move put work done in New York's evening inside "no work after 11pm" in Vienna, and took work past 11pm out
    of it in Los Angeles); none when none did."""
    # As the planner reads the rule (engine/rules/prices.py): its days, or all but `days_except`, by the planning day,
    # and hours that may run past midnight (audit, 12 Nov: "no work after 11pm", 23:00 to 04:00, matched nothing, and
    # "only on weekends" asked about Saturday's work).
    days = matching_weekdays(rule.params.get("days"), rule.params.get("days_except"))
    lo, hi = (parse_clock(rule.params[k]) if rule.params.get(k) else None for k in ("start", "end"))
    for r in rows(
        ctx.conn,
        "SELECT start_utc, end_utc, created_utc FROM progress WHERE user_id = ? AND source IN "
        "('timer', 'review', 'retro') AND start_utc IS NOT NULL ORDER BY start_utc DESC",
        [ctx.user_id],
    ):
        at = parse_utc(r["start_utc"])
        zone = ctx.zone_written(r, r["start_utc"])
        start = to_local(at, zone)
        day = planning_date(at, zone, ctx.day_start)
        if day.weekday() in days and in_hour_window(start.hour * 60 + start.minute, lo, hi):
            return format_local(start)
    return None


def state(ctx: Ctx, found: list[Comparison], asked: list[str], rules: tuple[str, ...]) -> dict[str, Any] | None:
    """With state inference on: this week's units and whether the gate is open (§21.3). `asked`: when each of `found`
    was (24 Dec, the audit: read apart from them, those from before a reset too, every review after it failed)."""
    if ctx.settings["learn"].state_inference != "on":
        return None
    weeks: dict[int, list[int]] = defaultdict(list)
    for n, at in enumerate(asked):
        weeks[parse_utc(at) // (7 * 1440)].append(n)
    seen = [
        Week(*design([found[n] for n in weeks[week_no]], rules), 0, 0, checkin_in(ctx, week_no), None)
        for week_no in sorted(weeks)
    ]
    return units_of(rules, seen, ctx.settings["learn"].state_gate_nats)


@by_another
def units_of(rules: tuple[str, ...], weeks: list[Week], gate: float) -> dict[str, Any]:
    model = StateModel(rules)
    for week in weeks:
        model.score(week, model.predict_h(week.checkin, None), model.theta)
        model.add(week, iters=60)
    h = model.h[-1] if model.h else np.zeros(4)
    return {
        "h": [float(v) for v in h],
        "on": model.units_on(gate),
        "gain": round(model.gain, 2),
        "mood": model.mood(h),
    }


def checkin_in(ctx: Ctx, week_no: int) -> str | None:
    # week_no counts weeks from 1970, as `state` numbers them (12 Nov: counted from year 1, it looked in the year 57)
    epoch = date(1970, 1, 1)
    lo, hi = epoch + timedelta(days=week_no * 7), epoch + timedelta(days=week_no * 7 + 7)
    found = one(
        ctx.conn,
        "SELECT state FROM checkins WHERE user_id = ? AND date >= ? AND date < ? ORDER BY date DESC",
        [ctx.user_id, lo.isoformat(), hi.isoformat()],
    )
    return found["state"] if found else None
