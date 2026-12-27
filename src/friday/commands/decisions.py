"""What only you can decide, waiting in the Inbox (27 Oct: "remove notifications and put that under review…
decisions but in the inbox with a notification symbol and a way to let the user know to actually go check it").

- A lock that makes work late: keep it (`lock_keep`) or let it move (`resolve`). Until you answer, the plan keeps it;
  nothing waits on you. Only a lock that makes work a quarter hour late or more is asked about
  (`planner.service.ASK_FROM_HOURS`).
- Work that will be late: the options (skip an event, a later night, …), or leave it late (`late_accept`).

An answer stands until it costs an hour more: a lock you kept is asked about again only when the work it's about gets
an hour later than when you answered. Leaving work late stands a day, whatever you add, and after that until it's an
hour later than when you answered (19 Nov, a user: asked "3-5 times in the last few hours", every add making it an
hour later; your choice "A day, then only if later"). It's kept until the work is done or dropped."""

import json
from collections.abc import Callable

from friday.api.commands import Changed, LateAcceptInput, LockKeepInput
from friday.api.types import LateItem, WaitingStep
from friday.api.views import Decision, DecisionOption, EvidenceLine
from friday.commands.registry import Ctx, command
from friday.core.db import rows
from friday.core.items import FieldError
from friday.core.time import clock_time, format_utc, parse_utc, to_local
from friday.planner.service import ASK_FROM_HOURS
from friday.planner.snapshot import read_snapshot
from friday.planner.store import current_plan, kv_get

AGAIN_HOURS = 1.0  # an answer is asked again once the work it's about is this much later
QUIET_MIN = 24 * 60  # leaving work late isn't asked about again for a day, however much later it gets


def decisions(ctx: Ctx, report: dict, late: list[LateItem]) -> list[Decision]:
    """The current plan's questions for you, late work first, without those you answered; then where what Friday
    learned disagrees with what you said (commands/conflicts.py)."""
    out = []
    accepted = kv_get(ctx.conn, "late_accepted", {}, ctx.user_id) or {}
    asked = [i for i in asked_late(ctx, late) if not answered(accepted, i.item_id, i.hours, ctx.now_utc)]
    if asked:
        one = f"{asked[0].title} will be late" if asked[0].planned else f"{asked[0].title} isn't planned"
        out.append(
            Decision(
                key="late",
                kind="late",
                title=one if len(asked) == 1 else f"{len(asked)} things will be late",
                detail="Friday can make room (skip an event, a later night, something softer later), or leave it late.",
                hours=round(sum(i.hours for i in asked), 2),
                items=asked,
            )
        )
    kept = kv_get(ctx.conn, "locks_kept", {}, ctx.user_id) or {}
    still = still_locked(ctx)
    for c in report.get("conflicts", []):
        if not still(c) or answered(kept, lock_key(c), c["extra_late_hours"]):
            continue
        at = to_local(parse_utc(c["start"]), ctx.tz)
        out.append(
            Decision(
                key=f"lock:{c['pin_id']}",
                kind="lock",
                title=f"Keep {c['title']} where you locked it?",
                detail=f"Locked at {at:%a} {clock_time(at)}, {lock_cost(c)}",
                pin_id=c["pin_id"],
                item_id=c["item_id"],
                start=ctx.local(c["start"]),
                hours=c["extra_late_hours"],
            )
        )
    from friday.commands.length_question import length_question  # noqa: PLC0415 (it builds on conflicts, as below)

    for c in length_question(ctx, report):
        out.append(
            Decision(
                key=c.key,
                kind="length",
                title=c.title,
                detail=c.detail,
                item_id=int(c.key.removeprefix("length:")),
                options=[DecisionOption(id=o.id, label=o.label, detail=o.detail) for o in c.options],
            )
        )
    from friday.commands.vacations import break_decisions  # noqa: PLC0415 (vacations reads the plan's days)

    out.extend(break_decisions(ctx))
    from friday.commands.conflicts import clashes  # noqa: PLC0415 (conflicts reads the rules, which read the plan)

    for c in clashes(ctx):
        out.append(
            Decision(
                key=f"learned:{c.key}",
                kind="learned",
                title=c.title,
                detail=c.detail,
                update=c.update,
                evidence=[EvidenceLine(label=label, text=text) for label, text in c.evidence],
                options=[
                    DecisionOption(id=o.id, label=o.label, detail=o.detail, recommended=o.recommended)
                    for o in c.options
                ],  # fmt: skip
            )
        )
    return out


def asked_late(ctx: Ctx, late: list[LateItem]) -> list[LateItem]:
    """The late work the Inbox asks about: each with the steps waiting behind it, and work with no room that holds
    steps up though the plan doesn't call it late itself."""
    # A step waiting for one that has no room is asked about with it, not apart (19 Nov: "keep them waiting, both ask
    # in inbox and also say why"); leaving that one late leaves them waiting, and stands a day as any late work does.
    from friday.commands.horizon import waiting_behind, waiting_why  # noqa: PLC0415 (horizon reads the plan, as this does)

    behind = waiting_behind(ctx)
    reasons = waiting_why(ctx)
    waits = {step for found in behind.values() for step, _ in found}
    hours = {i.item_id: i.hours for i in late}
    return [
        i.model_copy(
            update={
                "waiting": [
                    WaitingStep(id=s, title=t, why=reasons.get(s, "step")) for s, t in behind.get(i.item_id, [])
                ]
            }
        )
        for i in late
        if i.item_id not in waits
    ] + holding_up(ctx, behind, {i.item_id for i in late}, hours, reasons)


def still_locked(ctx: Ctx) -> Callable[[dict], bool]:
    """Whether a lock the plan asked about still holds: its work still locked at that time, or an event's time still
    held for it (the event's id, negative), not let go (`resolve`) since that plan (23 Dec, the audit: the question came
    back, with its badge, until Friday had planned again, and answering it again was refused). An event deleted, over,
    or given to other work since holds nothing for it either (24 Dec, the audit)."""
    found = rows(ctx.conn, "SELECT item_id, start_utc FROM pins WHERE user_id = ? AND kind = 'locked'", [ctx.user_id])
    locks = {(r["item_id"], r["start_utc"]) for r in found}
    loose = set(kv_get(ctx.conn, "event_holds_loose", [], ctx.user_id) or [])
    holds = kv_get(ctx.conn, "event_holds", {}, ctx.user_id) or {}
    to_come = {
        r["id"]
        for r in rows(
            ctx.conn,
            "SELECT id FROM items WHERE user_id = ? AND status = 'todo' AND (end_utc IS NULL OR end_utc > ?)",
            [ctx.user_id, ctx.now_text],
        )
    }

    def still(c: dict) -> bool:
        event = -c["pin_id"]
        if event < 0:
            return (c["item_id"], c["start"]) in locks
        held = event not in loose and holds.get(str(event)) == c["item_id"]
        return held and event in to_come and c["item_id"] in to_come

    return still


def holding_up(
    ctx: Ctx,
    behind: dict[int, list[tuple[int, str]]],
    late: set[int],
    hours: dict[int, float],
    reasons: dict[int, str] | None = None,
) -> list[LateItem]:
    """Work with no room that steps wait for, when the plan doesn't call it late itself: soft work past its due (1 Dec,
    the user: "scheduling issues when stuff is late ... subparts of a project depending on certain other ones but those
    subparts themselves were late"; a soft step's due passed, its next step waited behind it and was late, and the Inbox
    asked nothing: the step was left out of the question to be asked with the one it waits for, which wasn't asked
    about at all). Asked about with the steps it holds up, their lateness its own; your choice, "Ask in the Inbox".
    Asked once it or a step it holds up is due within the plan's days, as late work is (`slipping`): past them the
    plan's say is a forecast, shown on the Projects page (8 Dec: since the allocator stops such work at its due, work
    with no room before a due weeks away holds up its steps too)."""
    roots = [root for root in behind if root not in late]
    if not roots:
        return []
    ids = roots + [s for root in roots for s, _ in behind[root]]
    marks = ",".join("?" * len(ids))
    found = {
        r["id"]: r
        for r in rows(
            ctx.conn,
            f"SELECT i.id, i.title, COALESCE(i.due_utc, p.due_utc) AS due_utc FROM items i "  # noqa: S608 (only ?s)
            f"LEFT JOIN items p ON p.id = i.parent_id WHERE i.user_id = ? AND i.status = 'todo' AND i.id IN ({marks})",
            [ctx.user_id, *ids],
        )
    }
    horizon_end = ctx.now_utc + ctx.settings["time"].horizon_days * 1440

    def soon(i: int) -> bool:
        return i in found and found[i]["due_utc"] is not None and parse_utc(found[i]["due_utc"]) <= horizon_end

    roots = [root for root in roots if soon(root) or any(soon(s) for s, _ in behind[root])]
    return [
        LateItem(
            item_id=root,
            title=found[root]["title"],
            due=ctx.local(found[root]["due_utc"]) if found[root]["due_utc"] else None,
            hours=round(sum(hours.get(s, 0.0) for s, _ in behind[root]), 2),
            planned=False,
            waiting=[WaitingStep(id=s, title=t, why=(reasons or {}).get(s, "step")) for s, t in behind[root]],
        )
        for root in roots
        if root in found
    ]


def answered(answers: dict, key: int, hours: float, now_utc: int | None = None) -> bool:
    """Whether an answer about `key` still stands: given, and the work it's about isn't an hour later since. Leaving
    work late (an answer that keeps when it was given) also stands for a day after it, however much later."""
    was = answers.get(str(key))
    if was is None:
        return False
    if isinstance(was, dict):
        if now_utc is not None and now_utc - was["at"] < QUIET_MIN:
            return True
        was = was["hours"]
    return hours < was + AGAIN_HOURS


def lock_cost(conflict: dict) -> str:
    """What a lock makes later, by name: "it makes essay finish 3h later and lab 20 min later." (18 Nov: "it makes
    other work 164h 15m later" was hours summed over several things, read as Friday planning 164 hours ahead.) And,
    when letting it move would make it later itself, by how much."""
    later = conflict.get("later")
    if not later:  # a plan saved before the work was named
        return f"it makes other work {spoken(conflict['extra_late_hours'])} later."
    first = f"{later[0]['title']} finish {spoken(later[0]['hours'])} later"
    if len(later) == 2:
        first += f" and {later[1]['title']} {spoken(later[1]['hours'])} later"
    elif len(later) > 2:
        first += f", and {len(later) - 1} other things later too"
    said = f"it makes {first}."
    if conflict.get("itself_hours", 0) >= ASK_FROM_HOURS:
        said += f" Let go, it would finish {spoken(conflict['itself_hours'])} later itself."
    return said


def spoken(hours: float) -> str:
    """20 min, 1h 10m, 3h."""
    minutes = max(1, round(hours * 60))
    whole, rest = divmod(minutes, 60)
    return f"{whole}h {rest}m" if whole and rest else f"{whole}h" if whole else f"{rest} min"


def report_of(ctx: Ctx) -> dict:
    saved = current_plan(ctx.conn, ctx.user_id)
    return json.loads(saved["report"]) if saved else {}


def lock_key(conflict: dict) -> str:
    """What "Keep" was said of: that work, locked at that time. Not the lock's number, which a new lock takes once the
    old one is gone (23 Dec, the audit: a new lock making work late was never asked about). For an event holding the
    work's time (its id, negative), that work in that event: its time starts now once the event is under way, so the
    question came back every quarter of an hour (24 Dec, the audit)."""
    at = conflict["start"] if conflict["pin_id"] > 0 else f"event:{-conflict['pin_id']}"
    return f"{conflict['item_id']}@{at}"


def locks_now(ctx: Ctx) -> set[str]:
    """Every lock there is, an event holding a task's time too, as the plan has them."""
    pins = read_snapshot(ctx.conn, ctx.now_utc, ctx.user_id).pins
    return {
        lock_key({"pin_id": p.id, "item_id": p.item_id, "start": format_utc(p.start_utc)})
        for p in pins
        if p.kind == "locked"
    }


@command("lock_keep")
def lock_keep(ctx: Ctx, inp: LockKeepInput) -> Changed:
    """Keep locks that make work late where they are; asked again only if they make work an hour later."""
    asked = {c["pin_id"]: c for c in report_of(ctx).get("conflicts", [])}
    there = locks_now(ctx)  # an answer goes with its lock
    kept = {k: v for k, v in (kv_get(ctx.conn, "locks_kept", {}, ctx.user_id) or {}).items() if k in there}
    for pin_id in inp.pin_ids:
        if pin_id not in asked:
            raise FieldError("pin_ids", f"lock {pin_id} isn't making work late")
        kept[lock_key(asked[pin_id])] = asked[pin_id]["extra_late_hours"]
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "locks_kept"}, {"value": json.dumps(kept)})
    titles = ", ".join(asked[p]["title"] for p in inp.pin_ids)
    return Changed(message=f"Kept {titles}")


@command("late_accept")
def late_accept(ctx: Ctx, inp: LateAcceptInput) -> Changed:
    """Leave work late: not asked about again unless it gets an hour later."""
    report = report_of(ctx)
    late = {int(k): hours for k, hours in report.get("late_hours", {}).items()}
    # work with no room that steps wait for is left late with their lateness, as it's asked about (`holding_up`)
    held_up: dict[int, float] = {}
    for step, root in ((int(s), int(r)) for s, r in (report.get("waiting") or {}).items()):
        if root not in late:
            held_up[root] = held_up.get(root, 0.0) + late.get(step, 0.0)
    late |= {k: round(v, 2) for k, v in held_up.items()}
    accepted = kv_get(ctx.conn, "late_accepted", {}, ctx.user_id) or {}
    # Kept until the work is done or dropped (19 Nov: answers for work not late just then were forgotten, and asked
    # again as soon as it was late again).
    open_ids = {
        r[0] for r in ctx.conn.execute("SELECT id FROM items WHERE user_id = ? AND status = 'todo'", [ctx.user_id])
    }
    kept = {k: v for k, v in accepted.items() if int(k) in open_ids}
    for item_id in inp.item_ids:
        if item_id not in late:
            raise FieldError("item_ids", f"item {item_id} isn't late")
        kept[str(item_id)] = {"hours": late[item_id], "at": ctx.now_utc}
    ctx.db.upsert("kv", {"user_id": ctx.user_id, "key": "late_accepted"}, {"value": json.dumps(kept)})
    return Changed(message="Left late" if len(inp.item_ids) != 1 else "Left it late")
