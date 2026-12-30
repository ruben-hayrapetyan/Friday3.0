//! remake.py: the big move, a stretch of the week taken apart and put back together.

use crate::kernel::{ready_at, set_owner, REMAKE};
use crate::model::{Model, State};
use crate::moves::{chunk_around, clear_range, fill_range, may_take, one_move, pick_movable_slot, units_between, Span};
use crate::rng::Rng;

const MOST_OUT: usize = 14;
const BLINK: f64 = 0.08;
const IN_WEEK: i64 = 0;
const WAITING: i64 = 1;
const BACK: i64 = 2;
const FAR: f64 = 1e300;

/// How each item stands in this move, then the items taken out in turn: the two rows of `scratch`.
struct Out {
    row: usize,
}

impl Out {
    fn how(&self, st: &State, i: usize) -> i64 {
        st.scratch[i]
    }
    fn listed(&self, st: &State, q: usize) -> usize {
        st.scratch[self.row + q] as usize
    }
    fn list(&self, st: &mut State, i: usize, n: usize) {
        st.scratch[i] = WAITING;
        st.scratch[self.row + n] = i as i64;
    }
}

/// Apply one random move of the given kind; returns how many items it touched (0 = nothing proposed).
pub fn propose(m: &Model, st: &mut State, protected: &[u8], mv: usize, touched: &mut [i64], rng: &mut Rng) -> usize {
    if mv == REMAKE {
        remake(m, st, protected, touched, rng)
    } else {
        one_move(m, st, protected, mv, touched, rng)
    }
}

/// Work left out or late, or a meal with no time.
fn in_trouble(m: &Model, st: &State, i: usize) -> bool {
    let kind = m.amount_kind[i];
    if m.last_slot[i] <= m.first_slot[i] || kind > 1 {
        return false;
    }
    if kind == 1 {
        return st.placed[i] == 0;
    }
    if st.placed[i] < m.need[i] {
        return true;
    }
    m.hard_due[i] != 0
        && (m.due_slot[i] + 1..=m.last_slot[i]).any(|s| st.owner(s as usize) == i as i64 && !m.on_time(i, s as usize))
}

/// An item in trouble, each as likely as the next.
fn pick_trouble(m: &Model, st: &State, rng: &mut Rng) -> Option<usize> {
    let mut found = None;
    let mut seen = 0;
    for i in 0..m.items {
        if in_trouble(m, st, i) {
            seen += 1;
            if rng.randint(0, seen) == 0 {
                found = Some(i);
            }
        }
    }
    found
}

fn take_out_whole(m: &Model, st: &mut State, out: &Out, i: usize, n: usize) -> usize {
    if out.how(st, i) != IN_WEEK {
        return n;
    }
    out.list(st, i, n);
    for s in m.first_slot[i] as usize..=m.last_slot[i] as usize {
        if st.owner(s) == i as i64 && !m.locked(i, s) {
            set_owner(m, st, s, -1);
        }
    }
    n + 1
}

/// Take out every movable piece standing from slot `first` until `units` of room have gone by (slots item i may take,
/// or any slots without one).
fn clear_stretch(
    m: &Model,
    st: &mut State,
    out: &Out,
    i: Option<usize>,
    first: i64,
    units: i64,
    mut n: usize,
) -> usize {
    let mut room = 0;
    let mut s = first as usize;
    while s < m.slots && room < units && n < MOST_OUT {
        let o = st.owner(s);
        if o >= 0 && !m.locked(o as usize, s) && i != Some(o as usize) {
            let (a, b) = chunk_around(m, st, s as i64);
            clear_range(m, st, a, b);
            if out.how(st, o as usize) == IN_WEEK {
                out.list(st, o as usize, n);
                n += 1;
            }
        }
        if i.is_none_or(|i| m.allowed(i, s)) {
            room += m.units[s];
        }
        s += 1;
    }
    n
}

/// The first slot item i may start in: after what it waits for. Past every slot when something isn't done.
fn ready_from(m: &Model, st: &State, i: usize) -> i64 {
    let last = m.last_slot[i];
    let mut first = m.first_slot[i];
    for d in Model::row(m.dep_ptr, i) {
        let ready = ready_at(m, st.owner, d);
        while first <= last && m.dep_lag[d * (m.slots + 1) + first as usize] < ready {
            first += 1;
        }
        if first > last {
            return m.slots as i64;
        }
    }
    first
}

/// The last slot item i may use: before the first of what waits for it and stands in the week.
fn needed_by(m: &Model, st: &State, out: &Out, i: usize) -> i64 {
    let mut last = m.last_slot[i];
    for e in Model::row(m.dependents_ptr, i) {
        let j = m.dependents[e] as usize;
        if out.how(st, j) == WAITING {
            continue;
        }
        let window = m.first_slot[j] as usize..=m.last_slot[j] as usize;
        let Some(begins) = window.into_iter().find(|&s| st.owner(s) == j as i64 && !m.locked(j, s)) else { continue };
        for d in Model::row(m.dep_ptr, j) {
            if m.dep_source[d] as usize == i && m.dep_required[d] >= m.need[i] {
                last = last.min(m.dep_lag[d * (m.slots + 1) + begins] - 1);
            }
        }
    }
    last
}

/// How a piece may be: units still to place, the least and most of a piece, and where it may stand.
struct Room {
    left: i64,
    least: i64,
    most: i64,
    first: i64,
    last: i64,
}

/// The cheapest free place for a piece of item i, by its slots' prices, or (−1, −1).
fn best_place(m: &Model, st: &State, protected: &[u8], i: usize, room: &Room, rng: &mut Rng) -> Span {
    let &Room { left, least, most, first, last } = room;
    let mut best = FAR;
    let mut place = (-1, -1);
    let mut s = first;
    while s <= last {
        if place.0 >= 0 && m.hard_due[i] != 0 && s > m.due_slot[i] {
            break;
        }
        if st.owner(s as usize) != -1 || !may_take(m, protected, i, s) {
            s += 1;
            continue;
        }
        let a = s;
        let d = m.day[s as usize];
        let mut run = 0;
        while s <= last && st.owner(s as usize) == -1 && m.day[s as usize] == d && may_take(m, protected, i, s) {
            run += m.units[s as usize];
            s += 1;
        }
        let b = s - 1;
        let room = if m.capped[i] != 0 { m.day_cap[d as usize] - st.day_units[d as usize] } else { run };
        let mut want = left.min(run).min(room).min(most);
        if left - want > 0 && left - want < least {
            want = left - least;
        }
        if want < least && want < left {
            continue;
        }
        // beside another piece of its own the two are one: leave the run be when there's a longest piece to keep to
        let beside = (a > 0 && st.owner(a as usize - 1) == i as i64)
            || (b + 1 < m.slots as i64 && st.owner(b as usize + 1) == i as i64);
        if beside && most < m.slots as i64 {
            continue;
        }
        let over = want == left && m.amount_kind[i] <= 1;
        let mut cost = 0.0;
        let mut held = 0;
        let mut t = a;
        for e in a..=b {
            cost += m.slot_cost[m.at(i, e as usize)];
            held += m.units[e as usize];
            while held - m.units[t as usize] >= want && t < e {
                cost -= m.slot_cost[m.at(i, t as usize)];
                held -= m.units[t as usize];
                t += 1;
            }
            if held == want || (held == want + 1 && over && m.units[e as usize] > 1 && held <= room) {
                let each = cost / held as f64;
                if each < best && rng.random() >= BLINK {
                    best = each;
                    place = (t, e);
                }
            }
        }
    }
    place
}

/// Place up to `units` of item i, a piece at a time.
fn put_back(m: &Model, st: &mut State, protected: &[u8], out: &Out, i: usize, units: i64, rng: &mut Rng) {
    let first = ready_from(m, st, i);
    let last = needed_by(m, st, out, i);
    let mut left = units;
    let mut least = m.min_chunk[i];
    let most = if m.max_chunk[i] >= 0 { m.max_chunk[i] } else { m.slots as i64 * 2 };
    if m.one_sitting[i] != 0 && m.amount_kind[i] == 0 {
        least = left;
    }
    while left > 0 && first <= last {
        let (a, b) = best_place(m, st, protected, i, &Room { left, least: least.min(left), most, first, last }, rng);
        if a < 0 {
            return;
        }
        fill_range(m, st, i as i64, a, b);
        left -= units_between(m, a, b);
        if m.one_sitting[i] != 0 {
            return;
        }
    }
}

/// The next to put back among those taken out: nothing before what it waits for, `lead` as soon as it can be, then the
/// soonest due (by 0), the longest (by 1) or any (by 2).
fn next_back(m: &Model, st: &State, out: &Out, n: usize, by: i64, lead: Option<usize>, rng: &mut Rng) -> Option<usize> {
    let mut best = None;
    let mut best_key = FAR;
    for q in 0..n {
        let i = out.listed(st, q);
        if out.how(st, i) != WAITING {
            continue;
        }
        let waits = Model::row(m.dep_ptr, i).any(|d| out.how(st, m.dep_source[d] as usize) == WAITING);
        let mut key = rng.random();
        if by == 0 {
            key += if m.hard_due[i] != 0 { m.due_slot[i] } else { m.slots as i64 + m.last_slot[i] } as f64;
        } else if by == 1 {
            key -= m.need[i] as f64;
        }
        if lead == Some(i) {
            key = -1e9;
        }
        if waits {
            key += 1e12; // a circle of waits still ends: the first of it goes when nothing else can
        }
        if key < best_key {
            best_key = key;
            best = Some(i);
        }
    }
    best
}

/// Up to `most`, small ones oftener.
fn small(most: i64, rng: &mut Rng) -> i64 {
    let high = rng.randint(0, most + 1) + 1;
    rng.randint(0, high)
}

fn remake(m: &Model, st: &mut State, protected: &[u8], touched: &mut [i64], rng: &mut Rng) -> usize {
    let out = Out { row: st.scratch.len() / 2 };
    let mut n = 0;
    let lead = if rng.random() < 0.7 { pick_trouble(m, st, rng) } else { None };
    if let Some(lead) = lead {
        n = take_out_whole(m, st, &out, lead, n);
        let together = rng.half();
        for d in Model::row(m.dep_ptr, lead) {
            if together && n < MOST_OUT {
                n = take_out_whole(m, st, &out, m.dep_source[d] as usize, n);
            }
        }
        for e in Model::row(m.dependents_ptr, lead) {
            let j = m.dependents[e] as usize;
            if n < MOST_OUT && protected[j] == 0 {
                n = take_out_whole(m, st, &out, j, n);
            }
        }
        let early = m.first_slot[lead];
        let late = early.max(m.due_slot[lead]);
        let first = rng.randint(early, late + 1);
        let units = (m.need[lead] - st.placed[lead]).max(2);
        let extra = small(units, rng);
        n = clear_stretch(m, st, &out, Some(lead), first, units + extra, n);
    } else {
        let s = pick_movable_slot(m, st, rng);
        if s < 0 {
            return 0;
        }
        let (a, _) = chunk_around(m, st, s);
        let extra = small(44, rng);
        n = clear_stretch(m, st, &out, None, a, 4 + extra, n);
    }
    let by = rng.randint(0, 3);
    let first_in = if rng.half() { lead } else { None };
    for _ in 0..n {
        let Some(i) = next_back(m, st, &out, n, by, first_in, rng) else { break };
        let kind = m.amount_kind[i];
        let units =
            if kind == 0 { m.need[i] - st.placed[i] } else { m.insert_units[i].min(m.amount_cap[i] - st.placed[i]) };
        put_back(m, st, protected, &out, i, units, rng);
        st.scratch[i] = BACK;
        if protected[i] != 0 && st.placed[i] < m.need[i] {
            break; // what was on time no longer fits: the chain undoes this whatever the rest would be
        }
    }
    for q in 0..n {
        let i = out.listed(st, q);
        touched[q] = i as i64;
        st.scratch[i] = IN_WEEK;
    }
    n
}
