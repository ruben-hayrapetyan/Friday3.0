"""Other ways to plan the same work (personal's three options): asked for on demand beside m16's live
plan. Each way is described by how it differs from your plan, rule by rule; picking one makes it your plan (the next
replan starts afresh with its weights, for a week) and counts as a comparison your pick won, which is how Friday
learns what you like (DESIGN §21)."""

import json
from collections.abc import Mapping
from typing import Any

from friday.api.commands import Changed, OneWayOut, OtherWay, OtherWayInput, OtherWayPickInput, OtherWaysOut
from friday.api.types import Empty
from friday.commands.owners import hours_by_name
from friday.commands.queries import block_out
from friday.commands.registry import Ctx, command, query
from friday.core.time import format_utc, parse_utc
from friday.planner.assemble import AssembledPlan
from friday.planner.learning import learnable
from friday.planner.snapshot import at_your_weights, learned, read_snapshot, take_snapshot
from friday.planner.store import current_plan, kv_get
from friday.planner.views import WAY_TRIES, signature, yours_ahead
from friday.planner.views import other_way as find_way
from friday.planner.views import other_ways as find_ways

PICK_DAYS = 7
WAYS = 2  # ways shown


@query("other_ways")
def other_ways(ctx: Ctx, inp: Empty) -> OtherWaysOut:
    """Two other ways to plan what you have, each made afresh; nothing is saved."""
    yours = current_report(ctx)
    found = find_ways(take_snapshot(ctx.conn, ctx.now_utc, ctx.user_id))
    ways = [way_out(ctx, yours, w, seed, plan) for w, seed, plan in found]
    return OtherWaysOut(current=yours.get("rule_totals", {}), ways=ways)


@query("other_way")
def other_way(ctx: Ctx, inp: OtherWayInput) -> OneWayOut:
    """One other way to plan what you have, made afresh with seed `seed` (none when it came out as your plan); the
    app asks for them one at a time and keeps the first two unlike each other."""
    snapshot = take_snapshot(ctx.conn, ctx.now_utc, ctx.user_id)
    weights, plan = find_way(snapshot, inp.seed)
    yours = signature(plan.blocks) == signature(yours_ahead(snapshot))
    way = None if yours else way_out(ctx, current_report(ctx), weights, inp.seed, plan)
    return OneWayOut(way=way, tries=WAY_TRIES, wanted=WAYS)


def current_report(ctx: Ctx) -> dict[str, Any]:
    saved = current_plan(ctx.conn, ctx.user_id)
    return json.loads(saved["report"]) if saved else {}


def way_out(ctx: Ctx, yours: dict[str, Any], weights: dict[str, float], seed: int, plan: AssembledPlan) -> OtherWay:
    """A way beside your plan, given by its report. Each was made with weights of its own, so both are read at the ones
    you set (23 Dec, the audit: a way with your very sittings was described as "Fewer, longer sittings")."""
    mine, theirs = costs(ctx, yours), costs(ctx, plan.report)
    late = {int(k): v for k, v in plan.report.get("late_hours", {}).items()}
    return OtherWay(
        weights=weights,
        seed=seed,
        summary=difference(mine, theirs, tuple(mine)),
        blocks=[block_out(ctx, b.item_id, b.start_utc, b.end_utc) for b in plan.blocks],
        hours=round(sum(b.end_utc - b.start_utc for b in plan.blocks) / 60, 1),
        sessions=len(plan.blocks),
        late=hours_by_name(ctx, late),
        rule_totals=plan.report.get("rule_totals", {}),
        signature=signature(plan.blocks),
    )


def costs(ctx: Ctx, made: dict[str, Any]) -> dict[str, float]:
    """What each rule costs in a plan, by its report, at the weights you set. The two prices kept beside a late-night
    rule are weighed as it is but for what Friday learned of you (build.sleep_first), so that isn't taken out of them
    (24 Dec, the audit: they weren't compared at all, and a way with more work past your bedtime didn't say so)."""
    rules, times = learnable(ctx.settings), dict(made.get("weighed", {}))
    taught = learned(ctx.conn, ctx.now_utc, ctx.settings, ctx.user_id).get("multipliers", {})
    beside = {f"{r}:{part}": r for r in rules for part in ("past_bed", "after_midnight")}
    times |= {name: times.get(r, 1.0) / taught.get(r, 1.0) for name, r in beside.items()}
    return at_your_weights(made.get("rule_totals", {}), (*rules, *beside), ctx.settings["engine"].scale, times)


# What a way gains or gives up by each rule (personal's PHRASES): costing less, then costing more.
PHRASES = {
    "late_night": ("less late-night work", "more late-night work"),
    "late_night:past_bed": ("less work past your bedtime", "more work past your bedtime"),  # Sleep first (build.py)
    "late_night:after_midnight": ("less work after midnight", "more work after midnight"),  # Earlier wins (build.py)
    "deep_run": ("shorter stretches of focus", "longer stretches of focus"),
    "weekday_evenings": ("freer weekday evenings", "busier weekday evenings"),
    "weekends": ("freer weekends", "busier weekends"),
    "daily_load": ("lighter days", "heavier days"),
    "even_load": ("work spread more evenly", "work bunched up"),
    "energy": ("more work in your best hours", "less work in your best hours"),
    "chunk_cost": ("fewer, longer sittings", "more, shorter sittings"),
    "same_course": ("fewer switches between courses", "more switches between courses"),
    "buffer": ("more room between blocks", "less room between blocks"),
    "exam_prep_spread": ("exam prep spread over more days", "exam prep crammed into fewer days"),
    "target_shortfall": ("more of your weekly targets", "less of your weekly targets"),
    "elastic_shortfall": ("routines nearer their ideal", "routines cut shorter"),
    "elastic_minimum": ("meals kept", "meals cut"),
    "open_value": ("more time for side projects", "less time for side projects"),
    "finish_early": ("work finished sooner before it's due", "work finished closer to its due"),
    "soft_late": ("soft deadlines kept better", "soft deadlines slipping"),
    "unscheduled": ("more undated work done", "less undated work done"),
    "minimize_changes": ("closer to the plan you have", "further from the plan you have"),
}


ROUNDING = 0.02  # a rule's cost this near your plan's is the same cost, weighed and rounded another way


def difference(current: Mapping[str, float], other: Mapping[str, float], rules: tuple[str, ...]) -> str:
    """What a way gains and gives up against your plan: the two rules it changes most each way, in words."""
    costs_of = lambda r: (current.get(r, 0), other.get(r, 0))  # noqa: E731
    changes = sorted(
        (theirs - mine, r)
        for r in rules
        if r in PHRASES
        for mine, theirs in [costs_of(r)]
        if abs(theirs - mine) > ROUNDING * max(mine, theirs)
    )
    gains = [PHRASES[r][0] for d, r in changes if d < 0][:2]
    costs = [PHRASES[r][1] for d, r in reversed(changes) if d > 0][:2]
    if not gains and not costs:
        return "Much the same, arranged differently"
    text = ", ".join(gains) if gains else "Arranged differently"
    text = text[0].upper() + text[1:]
    return f"{text}; but {' and '.join(costs)}" if costs else text


@command("other_way_pick", affects_plan=True)
def other_way_pick(ctx: Ctx, inp: OtherWayPickInput) -> Changed:
    """Make another way your plan, and learn from the pick."""
    until = format_utc(ctx.now_utc + PICK_DAYS * 1440)
    weights, seed = dict(inp.weights), inp.seed
    before = kv_get(ctx.conn, "other_way", None, ctx.user_id)
    if before and parse_utc(before["until"]) > ctx.now_utc:
        # The ways were made on top of the pick still in force, so this one is both: kept, it plans as shown.
        old = before["weights"]
        weights = {r: old.get(r, 1.0) * inp.weights.get(r, 1.0) for r in {*old, *inp.weights}}
        seed += before.get("seed", 0)
    now = read_snapshot(ctx.conn, ctx.now_utc, ctx.user_id).weighed  # before this pick: the way was made on top of it
    ctx.db.upsert(
        "kv",
        {"user_id": ctx.user_id, "key": "other_way"},
        {"value": json.dumps({"weights": weights, "seed": seed, "until": until})},
    )
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "next_cold"}, {"value": json.dumps(True)})
    current = current_report(ctx)
    scale = ctx.settings["engine"].scale
    rules = learnable(ctx.settings)

    def features(totals: dict[str, int], times: dict[str, float]) -> str:
        return json.dumps({"rules": at_your_weights(totals, rules, scale, times)})

    way = {r: now.get(r, 1.0) * inp.weights.get(r, 1.0) for r in rules}

    ctx.db.insert(
        "comparisons",
        {
            "asked_utc": ctx.now_text,
            "plan_a": "{}",
            "plan_b": "{}",
            "features_a": features(inp.rule_totals, way),
            "features_b": features(current.get("rule_totals", {}), current.get("weighed", now)),
            "answer": "a",
            "answered_utc": ctx.now_text,
            "source": "question",
            "dials": "{}",
        },
    )
    return Changed(message="That's your plan now")
