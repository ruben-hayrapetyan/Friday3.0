"""The least lateness any plan could have (change 6, 23 Dec): a floor under the deadlines stage, to know when nothing
can finish earlier and the search may stop.

Every hard item's units are given to quarter hours at what they'd cost there late, each quarter hour to one item, no day
over its most, or left out at what that costs. Forgotten are the walls about pieces, sittings and waits, and every rule
that isn't lateness, all of which only add: so no plan can be less late than the cheapest such giving-out, found exactly
as a flow (a unit at a time by the cheapest path, others moved over when that costs less). A late task's one-time charge
counts by the share of it that's late, which is never more than the charge; whole for one that's late whatever the plan
(late_anyway.soonest_done), which pays it in every plan (25 Dec: a paper with half its hours on time was never proven to
be as little late as can be).
"""

import numpy as np

from friday.engine.compile import Compiled, Model, counts
from friday.engine.kernel import kernel
from friday.engine.late_anyway import soonest_done

FAR = 1 << 60


def least_lateness(c: Compiled) -> int:
    """No valid plan's deadlines value, its lateness alone, is under this."""
    M = c.m
    lateness, left_out = M.price[0, :, : M.S] - M.price[3, :, : M.S], M.over_cost[0] - M.over_cost[3]
    at_once, per_unit = late_charges(M)
    whole = in_every_plan(c, at_once, per_unit)
    at_once[whole > 0] = 0
    per_unit -= whole  # left out, a unit costs several times the charge: the charge, and the rest of it
    late = [i for i in range(M.I) if M.amount_kind[i] == 0 and M.need[i] > 0 and (
        lateness[i].any() or left_out[i] or at_once[i].any() or per_unit[i])]  # fmt: skip
    if not late:
        return 0
    # In thousandths of a point and rounded down, so what a slot's two quarter hours or a task's units share is still a
    # floor and loses nothing that matters.
    cells = np.repeat(np.arange(M.S), counts(M.units[: M.S]))
    need = M.need[late].astype(np.int64)
    each = 1000 * lateness[late] // M.units[: M.S] + 1000 * at_once[late] // need[:, None]
    price = np.where(M.allowed[late, : M.S], each, FAR)[:, cells].astype(np.int64)
    over = 1000 * (left_out[late] + per_unit[late]).astype(np.int64)
    # what doesn't count toward a day's most can't share the day's room: without a limit it's still a floor
    most = M.day_cap.astype(np.int64) if M.capped[late].all() else np.full(M.D, FAR, dtype=np.int64)
    holder, used = np.full(len(cells), -1, dtype=np.int64), np.zeros(M.D, dtype=np.int64)
    work = tuple(np.zeros(len(late) + M.D, dtype=np.int64) for _ in range(5))
    rest = int(cheapest(price, over, M.day[cells].astype(np.int64), most, need, holder, used, *work) // 1000)
    return int(whole.sum()) + rest


def in_every_plan(c: Compiled, at_once: np.ndarray, per_unit: np.ndarray) -> np.ndarray:
    """The one-time charge of each item that can't be on time however the rest is planned; 0 for the others, and where
    leaving a unit out costs less than the charge."""
    whole = np.zeros(c.m.I, dtype=np.int64)
    if at_once.any():
        soonest = soonest_done(c.problem)
        for i, key in enumerate(c.keys):
            own_due = c.problem.items[key].own_due
            if c.m.amount_kind[i] == 0 and c.m.need[i] > 0 and own_due is not None and soonest[key] > own_due:
                charge = int(at_once[i].max())
                whole[i] = charge if per_unit[i] >= charge else 0
    return whole


def late_charges(M: Model) -> tuple[np.ndarray, np.ndarray]:
    """What `late_tasks` charges an item once for any time in a late slot, by slot, and for each unit left out. Read
    from the measures as they are, and only from those that say nothing else."""
    at_once, per_unit = np.zeros((M.I, M.S), dtype=np.int64), np.zeros(M.I, dtype=np.int64)
    said = np.bincount(counts(np.concatenate([M.x_m, M.st_m, M.ov_m, M.any_m])), minlength=M.M)

    def alone(m: int, coefficient: int) -> int:
        counts = M.m_stage[m] == 0 and not M.m_besides_late[m] and M.m_const[m] == 0
        return first_step(M, m) if counts and said[m] == 1 and coefficient == 1 else 0

    for i in range(M.I):
        per_unit[i] = sum(alone(M.ov_m[e], M.ov_c[e]) for e in range(M.ov_ptr[i], M.ov_ptr[i + 1]))
    rows = np.repeat(np.arange(len(M.ag_ptr) - 1), counts(np.diff(M.ag_ptr)))  # each (item, slot) in each group it's in
    for g in range(M.G):
        charge = sum(alone(M.any_m[f], M.any_c[f]) for f in range(M.any_ptr[g], M.any_ptr[g + 1]))
        items, slots = np.divmod(rows[M.ag_g == g], M.S + 1) if charge else ([], [])
        if len(set(items)) == 1:
            at_once[items, slots] += charge
    return at_once, per_unit


def first_step(M: Model, m: int) -> int:
    """What measure m costs at 1, when it costs nothing at 0 and at least as much again for each more; else 0."""
    hinges = range(M.h_ptr[m], M.h_ptr[m + 1])
    if any(M.h_dir[h] != 0 or M.h_coef[h] < 0 or M.h_theta[h] < 0 for h in hinges):
        return 0
    return sum(int(M.h_coef[h]) for h in hinges if M.h_theta[h] == 0)


@kernel
def cheapest(price, over, day, most, need, holder, used, dist, via_cell, via_node, waiting, queue):
    """Give out every item's units as cheaply as can be; returns what it costs.

    Nodes are the items (one that has a unit still to place) and, after them, the days (one a unit too full). From an
    item: into a free quarter hour, or one another item holds, which then has a unit to place. From a full day: any
    item gives up a quarter hour of it. The cheapest such path, taken a unit at a time, keeps the whole cheapest.
    """
    n_items = price.shape[0]
    n_cells = price.shape[1]
    nodes = dist.shape[0]
    total = 0
    left = 0
    # what costs nothing where it stands is cheapest already: earliest cells first, items as they come
    for i in range(n_items):
        placed = 0
        for c in range(n_cells):
            if placed == need[i]:
                break
            if price[i, c] == 0 and holder[c] < 0 and used[day[c]] < most[day[c]]:
                holder[c] = i
                used[day[c]] += 1
                placed += 1
        waiting[i] = need[i] - placed
        left += waiting[i]
    for i in range(n_items):
        for _ in range(waiting[i]):
            total += place_one(price, over, day, most, holder, used, dist, via_cell, via_node, queue, i, n_items,
                               n_cells, nodes)  # fmt: skip
    return total


@kernel
def place_one(price, over, day, most, holder, used, dist, via_cell, via_node, queue, start, n_items, n_cells, nodes):
    """One more unit of item `start`, by the cheapest path; returns what it adds."""
    for v in range(nodes):
        dist[v] = FAR
        via_cell[v] = -1
        via_node[v] = -1
        queue[v] = 0
    dist[start] = 0
    queue[start] = 1
    best = FAR
    end_node = start
    end_cell = -1  # −1: left out
    while True:
        v = -1
        for q in range(nodes):  # the nearest still to look from; one reached more cheaply later is looked from again
            if queue[q] == 1 and (v < 0 or dist[q] < dist[v]):
                v = q
        if v < 0:
            break
        queue[v] = 0
        here = dist[v]
        if v < n_items:
            if here + over[v] < best:
                best = here + over[v]
                end_node = v
                end_cell = -1
            for c in range(n_cells):
                p = price[v, c]
                if p >= FAR:
                    continue
                j = holder[c]
                if j == v:
                    continue
                reach = here + p
                if j >= 0:
                    to = j
                    reach -= price[j, c]
                elif used[day[c]] < most[day[c]]:
                    if reach < best:
                        best = reach
                        end_node = v
                        end_cell = c
                    continue
                else:
                    to = n_items + day[c]
                if reach < dist[to]:
                    dist[to] = reach
                    via_cell[to] = c
                    via_node[to] = v
                    queue[to] = 1
        else:
            d = v - n_items
            for c in range(n_cells):
                j = holder[c]
                if day[c] != d or j < 0:
                    continue
                reach = here - price[j, c]
                if reach < dist[j]:
                    dist[j] = reach
                    via_cell[j] = c
                    via_node[j] = v
                    queue[j] = 1
    # walk back: each node on the way takes the quarter hour the one after it gave up
    v = end_node
    if end_cell >= 0:
        holder[end_cell] = v
        used[day[end_cell]] += 1
    while v != start:
        c = via_cell[v]
        u = via_node[v]
        if u < n_items:
            holder[c] = u  # v gave it to u; a day's free cell only gets its holder
        else:
            holder[c] = -1  # given up for the day's sake
        v = u
    return best
