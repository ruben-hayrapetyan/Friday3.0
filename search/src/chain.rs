//! chain.py: propose, check walls, accept or undo; the moves tried for how much they change; and the tabu finish.

use crate::kernel::*;
use crate::model::{Model, State};
use crate::moves::add_dependents;
use crate::remake::propose;
use crate::rng::Rng;
use std::sync::atomic::{AtomicI64, Ordering::Relaxed};

/// What every search here is given: how its stages weigh, what may not go up, how often each move comes, and its room.
pub struct Search<'a> {
    pub protected: &'a [u8],
    pub weights: &'a [f64],
    pub cap: &'a [i64],
    pub cumulative: &'a [f64],
    pub touched: &'a mut [i64],
    pub new_counts: &'a mut [i64],
}

/// A chain's own: how many tries, how warm, what a broken wall costs, and when to stop.
pub struct Plan {
    pub steps: i64,
    pub t0: f64,
    pub t1: f64,
    pub walls: bool,
    pub penalty: f64,
    pub seed: i64,
    pub enough: f64,
}

/// Re-count the touched items' violations; returns the change in the item total.
fn violation_change(m: &Model, st: &State, touched: &[i64], new_counts: &mut [i64]) -> i64 {
    let mut change = 0;
    for (k, &i) in touched.iter().enumerate() {
        let v = item_violations(m, st, i as usize);
        new_counts[k] = v;
        change += v - st.item_violations[i as usize];
    }
    change
}

fn weighted(sv: &[i64], w: &[f64]) -> f64 {
    w[0] * sv[0] as f64 + w[1] * sv[1] as f64 + w[2] * sv[2] as f64
}

fn over_cap(st: &State, cap: &[i64]) -> bool {
    (0..3).any(|k| cap[k] >= 0 && st.stage_value[k] > cap[k])
        || (cap.len() > 3 && cap[3] >= 0 && st.besides_late[0] > cap[3])
}

fn pick_move(cumulative: &[f64], rng: &mut Rng) -> usize {
    let last = cumulative.len() - 1;
    let r = rng.random() * cumulative[last];
    let mut mv = 0;
    while mv < last && r > cumulative[mv] {
        mv += 1;
    }
    mv
}

/// W9: a protected item may never lose units.
fn breaks_protection(m: &Model, st: &State, protected: &[u8], touched: &[i64]) -> bool {
    touched.iter().any(|&i| protected[i as usize] != 0 && st.placed[i as usize] < m.need[i as usize])
}

fn stages(st: &State) -> [i64; 3] {
    [st.stage_value[0], st.stage_value[1], st.stage_value[2]]
}

/// A Metropolis chain with a geometric schedule from t0 to t1 (chain.py run_chain). `stats` is moves by (proposed,
/// accepted, refused by a wall).
#[allow(clippy::too_many_arguments)]
pub fn run_chain(
    m: &Model,
    st: &mut State,
    on: &mut Search,
    by: &Plan,
    best_owner: &mut [i16],
    stats: &mut [i64],
    best_info: &mut [f64],
    cancel: &AtomicI64,
) -> f64 {
    let mut rng = Rng::new(by.seed);
    let standing = total_violations(m, st);
    let mut e_current = weighted(st.stage_value, on.weights) + by.penalty * standing as f64;
    let mut best_e = 1e300;
    if standing == 0 {
        best_e = weighted(st.stage_value, on.weights);
        best_owner.copy_from_slice(st.owner);
        best_info[0] = best_e;
        best_info[1] = 0.0;
    }
    let ratio = if by.t0 > 0.0 { by.t1 / by.t0 } else { 1.0 };
    for step in 0..by.steps {
        // read afresh each time: another thread asks the chain to stop
        if best_e <= by.enough || (step % CANCEL_EVERY == 0 && cancel.load(Relaxed) != 0) {
            break;
        }
        let t = if by.t0 > 0.0 { by.t0 * ratio.powf(step as f64 / by.steps as f64) } else { 0.0 };
        let mv = pick_move(on.cumulative, &mut rng);
        stats[3 * mv] += 1;
        st.counters[0] = 0;
        let old = stages(st);
        let old_item_total = st.counters[1];
        if mv == REMAKE {
            keep(st);
        }
        let n = propose(m, st, on.protected, mv, on.touched, &mut rng);
        if n == 0 {
            st.counters[0] = 0;
            continue;
        }
        let n = add_dependents(m, on.touched, n);
        let touched = &on.touched[..n];
        let item_change = violation_change(m, st, touched, on.new_counts);
        let violations = old_item_total + item_change + day_violations(m, st);
        let refused =
            (by.walls && (violations > 0 || breaks_protection(m, st, on.protected, touched))) || over_cap(st, on.cap);
        if refused {
            stats[3 * mv + 2] += 1;
        } else {
            let e_new = weighted(st.stage_value, on.weights) + by.penalty * violations as f64;
            let delta = e_new - e_current;
            let accept = delta <= 0.0 || (t > 0.0 && rng.random() < (-delta / t).exp());
            if accept {
                for (k, &i) in touched.iter().enumerate() {
                    st.item_violations[i as usize] = on.new_counts[k];
                }
                st.counters[1] = old_item_total + item_change;
                e_current = e_new;
                stats[3 * mv + 1] += 1;
                if violations == 0 {
                    let e_valid = weighted(st.stage_value, on.weights);
                    if e_valid < best_e - 1e-9 {
                        best_e = e_valid;
                        best_owner.copy_from_slice(st.owner);
                        best_info[0] = e_valid;
                        best_info[1] = step as f64;
                    }
                }
                st.counters[0] = 0;
                continue;
            }
        }
        if mv == REMAKE {
            put_back_kept(st);
        } else {
            undo(m, st);
        }
        st.stage_value[..3].copy_from_slice(&old);
        st.counters[0] = 0;
    }
    best_info[2] = total_violations(m, st) as f64;
    e_current
}

/// Stage changes of n random valid moves from the current state, each undone. Returns how many.
pub fn sample_deltas(m: &Model, st: &mut State, on: &mut Search, n: i64, seed: i64, out: &mut [i64]) -> i64 {
    let mut rng = Rng::new(seed);
    let mut k = 0;
    for _ in 0..n {
        let mv = pick_move(on.cumulative, &mut rng);
        st.counters[0] = 0;
        let old = stages(st);
        let moved = propose(m, st, on.protected, mv, on.touched, &mut rng);
        if moved == 0 {
            st.counters[0] = 0;
            continue;
        }
        let moved = add_dependents(m, on.touched, moved);
        let change = violation_change(m, st, &on.touched[..moved], on.new_counts);
        if st.counters[1] + change + day_violations(m, st) == 0 {
            for (q, was) in old.iter().enumerate() {
                out[3 * k + q] = st.stage_value[q] - was;
            }
            k += 1;
        }
        undo(m, st);
        st.counters[0] = 0;
    }
    k as i64
}

/// How a tabu finish goes, and its room (chain.py tabu).
pub struct Tabu<'a> {
    pub iters: i64,
    pub candidates: usize,
    pub tenure: i64,
    pub seed: i64,
    pub until: &'a mut [i64],
    pub moves: &'a mut [i64],
    pub seeds: &'a mut [i64],
}

/// Each time, the best valid of several moves whose items aren't tabu, even when it's worse. A new best is always allowed.
pub fn tabu(m: &Model, st: &mut State, on: &mut Search, by: &mut Tabu, best_owner: &mut [i16], best_info: &mut [f64]) {
    let mut rng = Rng::new(by.seed);
    let mut best_e = best_info[0];
    let mut e_current = weighted(st.stage_value, on.weights);
    for it in 0..by.iters {
        for q in 0..by.candidates {
            by.moves[q] = pick_move(on.cumulative, &mut rng) as i64;
            by.seeds[q] = rng.randint(1, 1 << 30);
        }
        let mut best_q = None;
        let mut best_delta = 1e300;
        for q in 0..by.candidates {
            rng = Rng::new(by.seeds[q]);
            st.counters[0] = 0;
            let old = stages(st);
            let n = propose(m, st, on.protected, by.moves[q] as usize, on.touched, &mut rng);
            if n == 0 {
                st.counters[0] = 0;
                continue;
            }
            let n = add_dependents(m, on.touched, n);
            let touched = &on.touched[..n];
            let change = violation_change(m, st, touched, on.new_counts);
            let valid = st.counters[1] + change + day_violations(m, st) == 0
                && !breaks_protection(m, st, on.protected, touched)
                && !over_cap(st, on.cap);
            let e_new = weighted(st.stage_value, on.weights);
            let is_tabu = touched.iter().any(|&i| by.until[i as usize] > it);
            if valid && (!is_tabu || e_new < best_e - 1e-9) && e_new - e_current < best_delta {
                best_delta = e_new - e_current;
                best_q = Some(q);
            }
            undo(m, st);
            st.stage_value[..3].copy_from_slice(&old);
            st.counters[0] = 0;
        }
        let Some(q) = best_q else { continue };
        rng = Rng::new(by.seeds[q]);
        st.counters[0] = 0;
        let n = propose(m, st, on.protected, by.moves[q] as usize, on.touched, &mut rng);
        let n = add_dependents(m, on.touched, n);
        let touched = &on.touched[..n];
        let change = violation_change(m, st, touched, on.new_counts);
        for (k, &i) in touched.iter().enumerate() {
            st.item_violations[i as usize] = on.new_counts[k];
            by.until[i as usize] = it + by.tenure;
        }
        st.counters[1] += change;
        st.counters[0] = 0;
        e_current = weighted(st.stage_value, on.weights);
        if e_current < best_e - 1e-9 {
            best_e = e_current;
            best_owner.copy_from_slice(st.owner);
            best_info[1] = it as f64;
        }
    }
    best_info[0] = best_e;
}
