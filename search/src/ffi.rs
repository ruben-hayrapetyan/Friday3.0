//! The plain C interface: every array where Python (or a browser's page) holds it, changed in place.
//!
//! A model or a state comes as a run of 64-bit words: a number, or where an array begins, in the order of compile.py's
//! `Model` and kernel.py's `State`. How long each array is follows from the numbers before it, never from the caller.

use crate::chain::{self, Plan, Search, Tabu};
use crate::kernel;
use crate::least::Giving;
use crate::model::{Kept, Model, State};
use crate::moves;
use crate::remake;
use crate::rng::Rng;
use std::slice::{from_raw_parts, from_raw_parts_mut};
use std::sync::atomic::AtomicI64;

struct Words(*const i64);

impl Words {
    unsafe fn word(&mut self) -> i64 {
        let w = *self.0;
        self.0 = self.0.add(1);
        w
    }
    unsafe fn count(&mut self) -> usize {
        self.word() as usize
    }
    unsafe fn read<'a, T>(&mut self, n: usize) -> &'a [T] {
        from_raw_parts(self.word() as usize as *const T, n)
    }
    unsafe fn change<'a, T>(&mut self, n: usize) -> &'a mut [T] {
        from_raw_parts_mut(self.word() as usize as *mut T, n)
    }
}

/// How many entries a compressed table's row marks say it has.
fn entries(ptr: &[i64]) -> usize {
    ptr[ptr.len() - 1] as usize
}

unsafe fn model<'a>(words: *const i64) -> Model<'a> {
    let mut w = Words(words);
    let (items, slots, days, measures, groups) = (w.count(), w.count(), w.count(), w.count(), w.count());
    let table = items * (slots + 1);
    let units = w.read(slots + 1);
    let day = w.read(slots + 1);
    let day_cap = w.read(days);
    let amount_kind = w.read(items);
    let need = w.read(items);
    let amount_cap = w.read(items);
    let one_sitting = w.read(items);
    let insert_units = w.read(items);
    let min_chunk = w.read(items);
    let held_least = w.read(items);
    let max_chunk = w.read(items);
    let ceiling_day0 = w.read(items);
    let ceiling = w.read(items);
    let first_slot = w.read(items);
    let last_slot = w.read(items);
    let allowed = w.read(table);
    let locked = w.read(table);
    let held = w.read(table);
    let on_time = w.read(table);
    let hard_due = w.read(items);
    let due_slot = w.read(items);
    let capped = w.read(items);
    let dep_ptr = w.read(items + 1);
    let deps = entries(dep_ptr);
    let dep_source = w.read(deps);
    let dep_required = w.read(deps);
    let dep_lag = w.read(deps * (slots + 1));
    let dependents_ptr = w.read(items + 1);
    let dependents = w.read(entries(dependents_ptr));
    let price = w.read(4 * table);
    let over_cost = w.read(4 * items);
    let slot_cost = w.read(table);
    let m_stage = w.read(measures);
    let m_besides_late = w.read(measures);
    let m_const = w.read(measures);
    let h_ptr = w.read(measures + 1);
    let hinges = entries(h_ptr);
    let h_dir = w.read(hinges);
    let h_theta = w.read(hinges);
    let h_coef = w.read(hinges);
    let x_ptr = w.read(table + 1);
    let x_m = w.read(entries(x_ptr));
    let x_c = w.read(entries(x_ptr));
    let st_ptr = w.read(table + 1);
    let st_m = w.read(entries(st_ptr));
    let st_c = w.read(entries(st_ptr));
    let ov_ptr = w.read(items + 1);
    let ov_m = w.read(entries(ov_ptr));
    let ov_c = w.read(entries(ov_ptr));
    let ag_ptr = w.read(table + 1);
    let ag_g = w.read(entries(ag_ptr));
    let any_ptr = w.read(groups + 1);
    let any_m = w.read(entries(any_ptr));
    let any_c = w.read(entries(any_ptr));
    let rules = w.count();
    let rule_price = w.read(rules * table);
    let rule_over = w.read(rules * items);
    let m_rule = w.read(measures);
    #[rustfmt::skip]
    let m = Model {
        items, slots, days, measures, groups, units, day, day_cap, amount_kind, need, amount_cap, one_sitting,
        insert_units, min_chunk, held_least, max_chunk, ceiling_day0, ceiling, first_slot, last_slot, allowed, locked,
        held, on_time, hard_due, due_slot, capped, dep_ptr, dep_source, dep_required, dep_lag, dependents_ptr,
        dependents, price, over_cost, slot_cost, m_stage, m_besides_late, m_const, h_ptr, h_dir, h_theta, h_coef,
        x_ptr, x_m, x_c, st_ptr, st_m, st_c, ov_ptr, ov_m, ov_c, ag_ptr, ag_g, any_ptr, any_m, any_c, rules,
        rule_price, rule_over, m_rule,
    };
    m
}

unsafe fn state<'a>(words: *const i64, m: &Model) -> State<'a> {
    let mut w = Words(words);
    let log = w.count();
    State {
        owner: w.change(m.slots),
        placed: w.change(m.items),
        measure_value: w.change(m.measures),
        group_count: w.change(m.groups),
        stage_value: w.change(3),
        besides_late: w.change(1),
        day_units: w.change(m.days),
        item_violations: w.change(m.items),
        log_slot: w.change(log),
        log_owner: w.change(log),
        counters: w.change(4),
        scratch: w.change(2 * (m.items + 2)),
        kept: Kept {
            owner: w.change(m.slots),
            placed: w.change(m.items),
            measure_value: w.change(m.measures),
            group_count: w.change(m.groups),
            besides_late: w.change(1),
            day_units: w.change(m.days),
        },
    }
}

/// Numbers drawn from one seed, a whole one under each bound and a real one after it: what the two are compared on
/// first.
///
/// # Safety
/// Each pointer must begin an array of `n`.
#[no_mangle]
pub unsafe extern "C" fn friday_draws(seed: i64, bounds: *const i64, n: i64, whole: *mut i64, real: *mut f64) -> i64 {
    let mut rng = Rng::new(seed);
    for q in 0..n as usize {
        *whole.add(q) = rng.randint(0, *bounds.add(q));
        *real.add(q) = rng.random();
    }
    n
}

/// # Safety
/// `m` and `st` as this file's top says; `owner` one entry a slot.
#[no_mangle]
pub unsafe extern "C" fn friday_init_state(m: *const i64, st: *const i64, owner: *const i16) -> i64 {
    let m = model(m);
    kernel::init_state(&m, &mut state(st, &m), from_raw_parts(owner, m.slots));
    0
}

/// # Safety
/// `m` as this file's top says; `owner` one entry a slot, then one a rule, a measure, a group and an item.
#[no_mangle]
pub unsafe extern "C" fn friday_rule_totals(
    m: *const i64,
    owner: *const i16,
    out: *mut i64,
    values: *mut i64,
    counts: *mut i64,
    placed: *mut i64,
) -> i64 {
    let m = model(m);
    kernel::rule_totals(
        &m,
        from_raw_parts(owner, m.slots),
        from_raw_parts_mut(out, m.rules),
        from_raw_parts_mut(values, m.measures),
        from_raw_parts_mut(counts, m.groups),
        from_raw_parts_mut(placed, m.items),
    );
    0
}

/// `tries` moves of one kind one after another, whatever walls they break, keeping every count: for comparing.
///
/// # Safety
/// `m` and `st` as this file's top says; `protected` one a item, `touched` two more than that, `said` one a try.
#[no_mangle]
pub unsafe extern "C" fn friday_propose_many(
    m: *const i64,
    st: *const i64,
    protected: *const u8,
    seed: i64,
    mv: i64,
    tries: i64,
    touched: *mut i64,
    said: *mut i64,
) -> i64 {
    let m = model(m);
    let st = &mut state(st, &m);
    let protected = from_raw_parts(protected, m.items);
    let touched = from_raw_parts_mut(touched, m.items + 2);
    let mut rng = Rng::new(seed);
    for q in 0..tries as usize {
        st.counters[0] = 0;
        let mut n = remake::propose(&m, st, protected, mv as usize, touched, &mut rng);
        if n > 0 {
            n = moves::add_dependents(&m, touched, n);
            for &i in &touched[..n] {
                let v = kernel::item_violations(&m, st, i as usize);
                st.counters[1] += v - st.item_violations[i as usize];
                st.item_violations[i as usize] = v;
            }
        }
        *said.add(q) = n as i64;
    }
    tries
}

/// What a search is given, from where each part begins.
#[allow(clippy::too_many_arguments)]
unsafe fn search<'a>(
    m: &Model,
    protected: *const u8,
    weights: &'a [f64],
    cap: &'a [i64],
    cumulative: *const f64,
    touched: *mut i64,
    new_counts: *mut i64,
) -> Search<'a> {
    Search {
        protected: from_raw_parts(protected, m.items),
        weights,
        cap,
        cumulative: from_raw_parts(cumulative, kernel::REMAKE + 1),
        touched: from_raw_parts_mut(touched, m.items + 2),
        new_counts: from_raw_parts_mut(new_counts, m.items + 2),
    }
}

/// # Safety
/// `m` and `st` as this file's top says; the rest as long as chain.py's `run_chain` has them, `cap` of `caps`.
#[no_mangle]
pub unsafe extern "C" fn friday_run_chain(
    m: *const i64,
    st: *const i64,
    protected: *const u8,
    weights: *const f64,
    cap: *const i64,
    caps: i64,
    cumulative: *const f64,
    touched: *mut i64,
    new_counts: *mut i64,
    steps: i64,
    t0: f64,
    t1: f64,
    walls: i64,
    penalty: f64,
    seed: i64,
    best_owner: *mut i16,
    stats: *mut i64,
    best_info: *mut f64,
    cancel: *mut i64,
    enough: f64,
) -> f64 {
    let m = model(m);
    let st = &mut state(st, &m);
    let (weights, cap) = (from_raw_parts(weights, 3), from_raw_parts(cap, caps as usize));
    let mut on = search(&m, protected, weights, cap, cumulative, touched, new_counts);
    let by = Plan { steps, t0, t1, walls: walls == 1, penalty, seed, enough };
    chain::run_chain(
        &m,
        st,
        &mut on,
        &by,
        from_raw_parts_mut(best_owner, m.slots),
        from_raw_parts_mut(stats, 3 * (kernel::REMAKE + 1)),
        from_raw_parts_mut(best_info, 3),
        AtomicI64::from_ptr(cancel),
    )
}

/// # Safety
/// `m` and `st` as this file's top says; the rest as chain.py's `sample_deltas` has them, `out` three a try.
#[no_mangle]
pub unsafe extern "C" fn friday_sample_deltas(
    m: *const i64,
    st: *const i64,
    protected: *const u8,
    cumulative: *const f64,
    touched: *mut i64,
    new_counts: *mut i64,
    n: i64,
    seed: i64,
    out: *mut i64,
) -> i64 {
    let m = model(m);
    let st = &mut state(st, &m);
    let mut on = search(&m, protected, &[], &[], cumulative, touched, new_counts);
    chain::sample_deltas(&m, st, &mut on, n, seed, from_raw_parts_mut(out, 3 * n as usize))
}

/// # Safety
/// `m` and `st` as this file's top says; the rest as chain.py's `tabu` has them, `cap` of `caps`.
#[no_mangle]
pub unsafe extern "C" fn friday_tabu(
    m: *const i64,
    st: *const i64,
    protected: *const u8,
    weights: *const f64,
    cap: *const i64,
    caps: i64,
    cumulative: *const f64,
    touched: *mut i64,
    new_counts: *mut i64,
    iters: i64,
    candidates: i64,
    tenure: i64,
    seed: i64,
    best_owner: *mut i16,
    best_info: *mut f64,
    until: *mut i64,
    moves: *mut i64,
    seeds: *mut i64,
) -> i64 {
    let m = model(m);
    let st = &mut state(st, &m);
    let (weights, cap) = (from_raw_parts(weights, 3), from_raw_parts(cap, caps as usize));
    let mut on = search(&m, protected, weights, cap, cumulative, touched, new_counts);
    let candidates = candidates as usize;
    let mut by = Tabu {
        iters,
        candidates,
        tenure,
        seed,
        until: from_raw_parts_mut(until, m.items),
        moves: from_raw_parts_mut(moves, candidates),
        seeds: from_raw_parts_mut(seeds, candidates),
    };
    chain::tabu(&m, st, &mut on, &mut by, from_raw_parts_mut(best_owner, m.slots), from_raw_parts_mut(best_info, 3));
    0
}

/// # Safety
/// The arrays as least.py's `cheapest` has them: `items` by `cells`, and `days` of the most a day holds.
#[no_mangle]
pub unsafe extern "C" fn friday_cheapest(
    items: i64,
    cells: i64,
    days: i64,
    price: *const i64,
    over: *const i64,
    day: *const i64,
    most: *const i64,
    need: *const i64,
    holder: *mut i64,
    used: *mut i64,
    dist: *mut i64,
    via_cell: *mut i64,
    via_node: *mut i64,
    waiting: *mut i64,
    queue: *mut i64,
) -> i64 {
    let (items, cells, days) = (items as usize, cells as usize, days as usize);
    let nodes = items + days;
    Giving {
        items,
        cells,
        price: from_raw_parts(price, items * cells),
        over: from_raw_parts(over, items),
        day: from_raw_parts(day, cells),
        most: from_raw_parts(most, days),
        need: from_raw_parts(need, items),
        holder: from_raw_parts_mut(holder, cells),
        used: from_raw_parts_mut(used, days),
        dist: from_raw_parts_mut(dist, nodes),
        via_cell: from_raw_parts_mut(via_cell, nodes),
        via_node: from_raw_parts_mut(via_node, nodes),
        waiting: from_raw_parts_mut(waiting, nodes),
        queue: from_raw_parts_mut(queue, nodes),
    }
    .cheapest()
}
