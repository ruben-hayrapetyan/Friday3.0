//! kernel.py: the plan's totals, kept exact as slots change owner, and the walls.

use crate::model::{Model, State};

pub const REMAKE: usize = 11;
pub const BESIDES_LATE: usize = 3;
pub const CANCEL_EVERY: i64 = 50_000;

pub fn measure_cost(m: &Model, k: usize, value: i64) -> i64 {
    let mut cost = 0;
    for h in Model::row(m.h_ptr, k) {
        let excess = if m.h_dir[h] == 0 { value - m.h_theta[h] } else { m.h_theta[h] - value };
        if excess > 0 {
            cost += m.h_coef[h] * excess;
        }
    }
    cost
}

#[inline]
fn bump(m: &Model, st: &mut State, k: usize, change: i64) {
    if change == 0 {
        return;
    }
    let old = st.measure_value[k];
    let new = old + change;
    st.measure_value[k] = new;
    let added = measure_cost(m, k, new) - measure_cost(m, k, old);
    st.stage_value[m.m_stage[k] as usize] += added;
    if m.m_besides_late[k] != 0 {
        st.besides_late[0] += added;
    }
}

/// 1 when slot t begins a chunk of item i.
#[inline]
fn starts_chunk(m: &Model, owner: &[i16], i: i64, t: usize) -> i64 {
    if i < 0 || t >= m.slots || owner[t] as i64 != i || (t > 0 && owner[t - 1] as i64 == i) {
        return 0;
    }
    1
}

fn overflow(m: &Model, i: usize, placed: i64) -> i64 {
    if m.amount_kind[i] != 0 {
        return 0;
    }
    (m.need[i] - placed).max(0)
}

fn placed_changed(m: &Model, st: &mut State, i: usize, old: i64, new: i64) {
    let change = overflow(m, i, new) - overflow(m, i, old);
    if change != 0 {
        overflow_costs(m, st, i, change);
    }
}

fn overflow_costs(m: &Model, st: &mut State, i: usize, change: i64) {
    for k in 0..3 {
        st.stage_value[k] += m.over_cost[k * m.items + i] * change;
    }
    st.besides_late[0] += m.over_cost[BESIDES_LATE * m.items + i] * change;
    for e in Model::row(m.ov_ptr, i) {
        bump(m, st, m.ov_m[e] as usize, m.ov_c[e] * change);
    }
}

/// Item i enters slot s (`way` 1) or leaves it (−1); the caller updates owner[s].
#[inline]
fn cross_slot(m: &Model, st: &mut State, i: usize, s: usize, way: i64) {
    let idx = m.at(i, s);
    let u = m.units[s];
    let table = m.items * (m.slots + 1);
    for k in 0..3 {
        st.stage_value[k] += way * m.price[k * table + idx];
    }
    st.besides_late[0] += way * m.price[BESIDES_LATE * table + idx];
    for e in Model::row(m.x_ptr, idx) {
        bump(m, st, m.x_m[e] as usize, way * m.x_c[e]);
    }
    for e in Model::row(m.ag_ptr, idx) {
        let g = m.ag_g[e] as usize;
        st.group_count[g] += way;
        if st.group_count[g] == if way == 1 { 1 } else { 0 } {
            for f in Model::row(m.any_ptr, g) {
                bump(m, st, m.any_m[f] as usize, way * m.any_c[f]);
            }
        }
    }
    let old = st.placed[i];
    st.placed[i] = old + way * u;
    placed_changed(m, st, i, old, old + way * u);
    if m.capped[i] != 0 {
        st.day_units[m.day[s] as usize] += way * u;
    }
}

fn apply_start_change(m: &Model, st: &mut State, i: i64, t: usize, before: i64, after: i64) {
    if before == after || i < 0 || t >= m.slots {
        return;
    }
    for e in Model::row(m.st_ptr, m.at(i as usize, t)) {
        bump(m, st, m.st_m[e] as usize, (after - before) * m.st_c[e]);
    }
}

/// Give slot s to item `new` (−1 frees it), keep every total exact, and log the change.
pub fn set_owner(m: &Model, st: &mut State, s: usize, new: i64) {
    let old = st.owner(s);
    if old == new {
        return;
    }
    let n = st.counters[0] as usize;
    st.log_slot[n] = s as i64;
    st.log_owner[n] = old;
    st.counters[0] = n as i64 + 1;
    let old_here = starts_chunk(m, st.owner, old, s);
    let old_next = starts_chunk(m, st.owner, old, s + 1);
    let new_here = starts_chunk(m, st.owner, new, s);
    let new_next = starts_chunk(m, st.owner, new, s + 1);
    if old >= 0 {
        cross_slot(m, st, old as usize, s, -1);
    }
    st.owner[s] = new as i16;
    if new >= 0 {
        cross_slot(m, st, new as usize, s, 1);
    }
    // A chunk start can change at s and at the slot after it, for both owners.
    let after = starts_chunk(m, st.owner, old, s);
    apply_start_change(m, st, old, s, old_here, after);
    let after = starts_chunk(m, st.owner, old, s + 1);
    apply_start_change(m, st, old, s + 1, old_next, after);
    let after = starts_chunk(m, st.owner, new, s);
    apply_start_change(m, st, new, s, new_here, after);
    let after = starts_chunk(m, st.owner, new, s + 1);
    apply_start_change(m, st, new, s + 1, new_next, after);
}

pub fn undo(m: &Model, st: &mut State) {
    let mut n = st.counters[0];
    while n > 0 {
        n -= 1;
        // Restoring reuses set_owner, which logs; pointing the counter at this entry overwrites it.
        st.counters[0] = n;
        let (slot, owner) = (st.log_slot[n as usize] as usize, st.log_owner[n as usize]);
        set_owner(m, st, slot, owner);
        st.counters[0] = n;
    }
    st.counters[0] = 0;
}

/// Copy the plan and its totals before a big move; the stage values are the chain's to put back.
pub fn keep(st: &mut State) {
    st.kept.owner.copy_from_slice(st.owner);
    st.kept.placed.copy_from_slice(st.placed);
    st.kept.measure_value.copy_from_slice(st.measure_value);
    st.kept.group_count.copy_from_slice(st.group_count);
    st.kept.besides_late.copy_from_slice(st.besides_late);
    st.kept.day_units.copy_from_slice(st.day_units);
}

pub fn put_back_kept(st: &mut State) {
    st.owner.copy_from_slice(st.kept.owner);
    st.placed.copy_from_slice(st.kept.placed);
    st.measure_value.copy_from_slice(st.kept.measure_value);
    st.group_count.copy_from_slice(st.kept.group_count);
    st.besides_late.copy_from_slice(st.kept.besides_late);
    st.day_units.copy_from_slice(st.kept.day_units);
}

/// Empty state → the plan in `owner`, slot by slot.
pub fn init_state(m: &Model, st: &mut State, owner: &[i16]) {
    st.owner.fill(-1);
    st.placed.fill(0);
    st.group_count.fill(0);
    st.stage_value.fill(0);
    st.besides_late[0] = 0;
    st.day_units.fill(0);
    for k in 0..m.measures {
        st.measure_value[k] = m.m_const[k];
        let cost = measure_cost(m, k, m.m_const[k]);
        st.stage_value[m.m_stage[k] as usize] += cost;
        if m.m_besides_late[k] != 0 {
            st.besides_late[0] += cost;
        }
    }
    for i in 0..m.items {
        let missing = overflow(m, i, 0);
        if missing != 0 {
            overflow_costs(m, st, i, missing);
        }
    }
    st.counters[0] = 0;
    for s in 0..m.slots {
        if owner[s] >= 0 {
            set_owner(m, st, s, owner[s] as i64);
        }
    }
    st.counters[0] = 0;
    recompute_violations(m, st);
}

/// W2–W4, W6–W8 for item i (kernel.py item_violations).
pub fn item_violations(m: &Model, st: &State, i: usize) -> i64 {
    let owner = &*st.owner;
    let me = i as i64;
    let mut count = 0;
    let mut placed = 0;
    let mut chunks = 0;
    let mut chunk_units = 0;
    let mut has_coarse = false;
    let mut in_chunk = false;
    let mut youre_on = false;
    let kind = m.amount_kind[i];
    let per_day = kind == 3 || (kind == 2 && m.ceiling[i] > 0);
    let mut units_today = 0;
    let mut current_day: i64 = -1;
    let mut first_unlocked: Option<usize> = None;
    let limit_on = |d: i64| if d == 0 { m.ceiling_day0[i] } else { m.ceiling[i] };
    let last = m.last_slot[i] as usize;
    for s in m.first_slot[i] as usize..last + 2 {
        if s <= last && owner[s] as i64 == me {
            let u = m.units[s];
            placed += u;
            has_coarse |= u > 1;
            if in_chunk {
                chunk_units += u;
            } else {
                chunks += 1;
                chunk_units = u;
                youre_on = false;
            }
            let at = m.at(i, s);
            youre_on |= m.held[at] != 0;
            if first_unlocked.is_none() && m.locked[at] == 0 {
                first_unlocked = Some(s);
            }
            if per_day {
                let d = m.day[s];
                if d != current_day {
                    if current_day >= 0 && units_today > limit_on(current_day) {
                        count += 1;
                    }
                    current_day = d;
                    units_today = 0;
                }
                units_today += u;
            }
            in_chunk = true;
        } else {
            if in_chunk {
                if chunk_units < if youre_on { m.held_least[i] } else { m.min_chunk[i] } {
                    count += 1;
                }
                if m.max_chunk[i] >= 0 && chunk_units > m.max_chunk[i] {
                    count += 1;
                }
            }
            in_chunk = false;
        }
    }
    if per_day && current_day >= 0 && units_today > limit_on(current_day) {
        count += 1;
    }
    let past = |most: i64| placed > most && (placed > most + 1 || !has_coarse);
    let too_much = match kind {
        0 => past(m.need[i]),
        1 => past(m.amount_cap[i]),
        2 => placed > m.amount_cap[i],
        _ => false,
    };
    count += too_much as i64;
    if m.one_sitting[i] != 0 {
        count += (chunks > 1) as i64;
        count += (kind == 0 && placed > 0 && placed < m.need[i]) as i64;
    }
    // The first unlocked slot decides each dependency, because the lag slot never decreases.
    if let Some(first) = first_unlocked {
        for d in Model::row(m.dep_ptr, i) {
            if m.dep_lag[d * (m.slots + 1) + first] < ready_at(m, owner, d) {
                count += 1;
            }
        }
    }
    count
}

/// The slot after which enough of what dependency d waits for is done; past every slot when it never is.
pub fn ready_at(m: &Model, owner: &[i16], d: usize) -> i64 {
    let source = m.dep_source[d] as usize;
    let mut done = 0;
    for s in m.first_slot[source] as usize..=m.last_slot[source] as usize {
        if owner[s] as usize == source && owner[s] >= 0 {
            done += m.units[s];
            if done >= m.dep_required[d] {
                return s as i64 + 1;
            }
        }
    }
    m.slots as i64 + 5
}

pub fn day_violations(m: &Model, st: &State) -> i64 {
    (0..m.days).filter(|&d| st.day_units[d] > m.day_cap[d]).count() as i64
}

pub fn recompute_violations(m: &Model, st: &mut State) {
    let mut total = 0;
    for i in 0..m.items {
        let v = item_violations(m, st, i);
        st.item_violations[i] = v;
        total += v;
    }
    st.counters[1] = total;
}

pub fn total_violations(m: &Model, st: &State) -> i64 {
    st.counters[1] + day_violations(m, st)
}

/// Every rule's cost of the plan in `owner`, from scratch, into out[R].
pub fn rule_totals(
    m: &Model,
    owner: &[i16],
    out: &mut [i64],
    values: &mut [i64],
    counts: &mut [i64],
    placed: &mut [i64],
) {
    let table = m.items * (m.slots + 1);
    out[..m.rules].fill(0);
    values[..m.measures].copy_from_slice(&m.m_const[..m.measures]);
    counts[..m.groups].fill(0);
    placed[..m.items].fill(0);
    for s in 0..m.slots {
        if owner[s] < 0 {
            continue;
        }
        let i = owner[s] as usize;
        let idx = m.at(i, s);
        placed[i] += m.units[s];
        for r in 0..m.rules {
            out[r] += m.rule_price[r * table + idx];
        }
        for e in Model::row(m.x_ptr, idx) {
            values[m.x_m[e] as usize] += m.x_c[e];
        }
        if s == 0 || owner[s - 1] != owner[s] {
            for e in Model::row(m.st_ptr, idx) {
                values[m.st_m[e] as usize] += m.st_c[e];
            }
        }
        for e in Model::row(m.ag_ptr, idx) {
            counts[m.ag_g[e] as usize] += 1;
        }
    }
    for g in 0..m.groups {
        if counts[g] > 0 {
            for f in Model::row(m.any_ptr, g) {
                values[m.any_m[f] as usize] += m.any_c[f];
            }
        }
    }
    for i in 0..m.items {
        let missing = overflow(m, i, placed[i]);
        if missing != 0 {
            for r in 0..m.rules {
                out[r] += m.rule_over[r * m.items + i] * missing;
            }
            for e in Model::row(m.ov_ptr, i) {
                values[m.ov_m[e] as usize] += m.ov_c[e] * missing;
            }
        }
    }
    for k in 0..m.measures {
        out[m.m_rule[k] as usize] += measure_cost(m, k, values[k]);
    }
}
