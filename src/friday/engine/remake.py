"""The big move (change 6, 23 Dec): take a stretch of the week apart and put it back together.

The eleven small moves (moves.py) shift one or two pieces, so work that fits only once several others have all made way
stayed late or unplaced: three hours of grading with an hour of something in every three-hour gap (24 Dec), ten steps
that wait on each other. This one clears a space, for an item in trouble when there is one, with what it waits for and
what waits for it when they're in the way, then puts everything back one at a time: soonest due, longest, or shuffled,
each piece where it costs least by the slot prices. The rest of the cost (a day's load, long runs) is counted exactly
once it stands, and the chain keeps the result or undoes all of it, as with any move.

Numba keeps chain.py's compiled code until chain.py changes (its note): a change here needs one there.
"""

import numpy as np

from friday.engine.kernel import REMAKE, kernel, set_owner
from friday.engine.moves import (
    chunk_around,
    clear_range,
    fill_range,
    may_take,
    one_move,
    pick_movable_slot,
    units_between,
)

MOST_OUT = 14  # items taken out at once
BLINK = 0.08  # a place passed over now and then, so the same week isn't put back the same way
OUT, LIST = 0, 1  # rows of st.scratch: how an item stands in this move, and the items taken out in turn
IN_WEEK, WAITING, BACK = 0, 1, 2
FAR = 1e300


@kernel
def propose(M, st, protected, move, touched):
    """Apply one random move of the given kind; returns how many items it touched (0 = nothing proposed)."""
    if move == REMAKE:
        return remake(M, st, protected, touched)
    return one_move(M, st, protected, move, touched)


@kernel
def in_trouble(M, st, i):
    """Work left out or late, or a meal with no time."""
    kind = M.amount_kind[i]
    if M.last_slot[i] <= M.first_slot[i] or kind > 1:
        return False
    if kind == 1:
        return st.placed[i] == 0
    if st.placed[i] < M.need[i]:
        return True
    if M.hard_due[i]:
        for s in range(M.due_slot[i] + 1, M.last_slot[i] + 1):
            if st.owner[s] == i and not M.on_time[i, s]:
                return True
    return False


@kernel
def pick_trouble(M, st):
    """An item in trouble, each as likely as the next; −1 when none is."""
    found = -1
    seen = 0
    for i in range(M.I):
        if in_trouble(M, st, i):
            seen += 1
            if np.random.randint(0, seen) == 0:
                found = i
    return found


@kernel
def take_out(M, st, i, a, b, n):
    """Clear a..b, a movable piece of item i, and list i as taken out. Returns how many are now."""
    clear_range(M, st, a, b)
    if st.scratch[OUT, i] == IN_WEEK:
        st.scratch[OUT, i] = WAITING
        st.scratch[LIST, n] = i
        return n + 1
    return n


@kernel
def take_out_whole(M, st, i, n):
    if st.scratch[OUT, i] != IN_WEEK:
        return n
    st.scratch[OUT, i] = WAITING
    st.scratch[LIST, n] = i
    for s in range(M.first_slot[i], M.last_slot[i] + 1):
        if st.owner[s] == i and not M.locked[i, s]:
            set_owner(M, st, s, -1)
    return n + 1


@kernel
def clear_stretch(M, st, i, first, units, n):
    """Take out every movable piece standing from slot `first` until `units` of room have gone by (slots item i may
    take, or any slots when i is −1)."""
    room = 0
    s = first
    while s < M.S and room < units and n < MOST_OUT:
        o = st.owner[s]
        if o >= 0 and not M.locked[o, s] and o != i:
            a, b = chunk_around(M, st, s)
            n = take_out(M, st, o, a, b, n)
        if i < 0 or M.allowed[i, s]:
            room += M.units[s]
        s += 1
    return n


@kernel
def ready_from(M, st, i):
    """The first slot item i may start in: after what it waits for. S when something it waits for isn't done."""
    first = M.first_slot[i]
    for d in range(M.dep_ptr[i], M.dep_ptr[i + 1]):
        source = M.dep_source[d]
        done = 0
        ready_at = M.S + 5
        for s in range(M.first_slot[source], M.last_slot[source] + 1):
            if st.owner[s] == source:
                done += M.units[s]
                if done >= M.dep_required[d]:
                    ready_at = s + 1
                    break
        while first <= M.last_slot[i] and M.dep_lag[d, first] < ready_at:
            first += 1
        if first > M.last_slot[i]:
            return M.S
    return first


@kernel
def needed_by(M, st, i):
    """The last slot item i may use: before the first of what waits for it and stands in the week."""
    last = M.last_slot[i]
    for e in range(M.dependents_ptr[i], M.dependents_ptr[i + 1]):
        j = M.dependents[e]
        if st.scratch[OUT, j] == WAITING:
            continue
        begins = -1
        for s in range(M.first_slot[j], M.last_slot[j] + 1):
            if st.owner[s] == j and not M.locked[j, s]:
                begins = s
                break
        if begins < 0:
            continue
        for d in range(M.dep_ptr[j], M.dep_ptr[j + 1]):
            if M.dep_source[d] == i and M.dep_required[d] >= M.need[i]:
                last = min(last, M.dep_lag[d, begins] - 1)
    return last


@kernel
def best_place(M, st, protected, i, left, least, most, first, last):
    """The cheapest free place for a piece of item i, by its slots' prices: (first slot, last slot), or (−1, −1).

    In each free run the piece is as long as fits, to `left` and `most`, and never leaves less than `least` over. A run
    ends where the day does, for the day's most. Past its due only the first place counts, and only when there's none
    before it: lateness costs more by the hour than anything else could save. What `left` can't fill evenly in
    half-hour slots ends a quarter over, as the walls allow.
    """
    best = FAR
    best_a = -1
    best_b = -1
    s = first
    while s <= last:
        if best_a >= 0 and M.hard_due[i] and s > M.due_slot[i]:
            break
        if st.owner[s] != -1 or not may_take(M, protected, i, s):
            s += 1
            continue
        a = s
        d = M.day[s]
        run = 0
        while s <= last and st.owner[s] == -1 and M.day[s] == d and may_take(M, protected, i, s):
            run += M.units[s]
            s += 1
        b = s - 1
        room = M.day_cap[d] - st.day_units[d] if M.capped[i] else run
        want = min(left, run, room, most)
        if left - want > 0 and left - want < least:
            want = left - least
        if want < least and want < left:
            continue
        # beside another piece of its own the two are one: leave the run be when there's a longest piece to keep to
        beside = (a > 0 and st.owner[a - 1] == i) or (b + 1 < M.S and st.owner[b + 1] == i)
        if beside and most < M.S:
            continue
        over = 1 if want == left and M.amount_kind[i] <= 1 else 0
        cost = 0.0
        held = 0
        t = a
        for e in range(a, b + 1):
            cost += M.slot_cost[i, e]
            held += M.units[e]
            while held - M.units[t] >= want and t < e:
                cost -= M.slot_cost[i, t]
                held -= M.units[t]
                t += 1
            if held == want or (held == want + 1 and over == 1 and M.units[e] > 1 and held <= room):
                each = cost / held
                if each < best and np.random.random() >= BLINK:
                    best = each
                    best_a = t
                    best_b = e
    return best_a, best_b


@kernel
def put_back(M, st, protected, i, units):
    """Place up to `units` of item i, a piece at a time."""
    first = ready_from(M, st, i)
    last = needed_by(M, st, i)
    left = units
    least = M.min_chunk[i]
    most = M.max_chunk[i] if M.max_chunk[i] >= 0 else M.S * 2
    if M.one_sitting[i]:
        least = left if M.amount_kind[i] == 0 else least
    while left > 0 and first <= last:
        a, b = best_place(M, st, protected, i, left, min(least, left), most, first, last)
        if a < 0:
            return
        fill_range(M, st, i, a, b)
        left -= units_between(M, a, b)
        if M.one_sitting[i]:
            return


@kernel
def next_back(M, st, n, by, lead):
    """The next to put back among those taken out: nothing before what it waits for, `lead` as soon as it can be, then
    the soonest due (by 0), the longest (by 1) or any (by 2)."""
    best = -1
    best_key = FAR
    for q in range(n):
        i = st.scratch[LIST, q]
        if st.scratch[OUT, i] != WAITING:
            continue
        waits = False
        for d in range(M.dep_ptr[i], M.dep_ptr[i + 1]):
            if st.scratch[OUT, M.dep_source[d]] == WAITING:
                waits = True
        key = np.random.random()
        if by == 0:
            key += M.due_slot[i] if M.hard_due[i] else M.S + M.last_slot[i]
        elif by == 1:
            key -= M.need[i]
        if i == lead:
            key = -1e9
        if waits:  # a circle of waits still ends: the first of it goes when nothing else can
            key += 1e12
        if key < best_key:
            best_key = key
            best = i
    return best


@kernel
def small(most):
    """Up to `most`, small ones oftener: a big stretch costs as many times more as it's longer."""
    return np.random.randint(0, np.random.randint(0, most + 1) + 1)


@kernel
def remake(M, st, protected, touched):
    n = 0
    lead = pick_trouble(M, st) if np.random.random() < 0.7 else -1
    if lead >= 0:
        n = take_out_whole(M, st, lead, n)
        together = np.random.random() < 0.5
        for d in range(M.dep_ptr[lead], M.dep_ptr[lead + 1]):
            if together and n < MOST_OUT:
                n = take_out_whole(M, st, M.dep_source[d], n)
        for e in range(M.dependents_ptr[lead], M.dependents_ptr[lead + 1]):
            if n < MOST_OUT and not protected[M.dependents[e]]:
                n = take_out_whole(M, st, M.dependents[e], n)
        early = M.first_slot[lead]
        late = max(early, M.due_slot[lead])
        first = np.random.randint(early, late + 1)
        units = max(2, M.need[lead] - st.placed[lead])
        n = clear_stretch(M, st, lead, first, units + small(units), n)
    else:
        s = pick_movable_slot(M, st)
        if s < 0:
            return 0
        a, _ = chunk_around(M, st, s)
        n = clear_stretch(M, st, -1, a, 4 + small(44), n)
    by = np.random.randint(0, 3)
    first_in = lead if np.random.random() < 0.5 else -1
    for _ in range(n):
        i = next_back(M, st, n, by, first_in)
        if i < 0:
            break
        kind = M.amount_kind[i]
        units = M.need[i] - st.placed[i] if kind == 0 else M.insert_units[i]
        if kind != 0:
            units = min(units, M.amount_cap[i] - st.placed[i])
        put_back(M, st, protected, i, units)
        st.scratch[OUT, i] = BACK
        if protected[i] and st.placed[i] < M.need[i]:
            break  # what was on time no longer fits: the chain undoes this whatever the rest would be
    for q in range(n):
        touched[q] = st.scratch[LIST, q]
        st.scratch[OUT, touched[q]] = IN_WEEK
    return n
