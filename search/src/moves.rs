//! moves.py: the eleven small moves. Slots are i64 here, −1 for none, as there.

use crate::kernel::set_owner;
use crate::model::{Model, State};
use crate::rng::Rng;

const SHIFT: usize = 0;
const SWAP: usize = 1;
const GROW: usize = 2;
const SHRINK: usize = 3;
const TRANSFER: usize = 4;
const SPLIT: usize = 5;
const MERGE: usize = 6;
const FAR_SHIFT: usize = 7;
const INSERT: usize = 8;
const DROP: usize = 9;
const EJECT: usize = 10;

pub type Span = (i64, i64);
pub const NOWHERE: Span = (1, 0);

/// One piece of an item being moved: whose, and its first and last slot.
#[derive(Clone, Copy)]
struct Piece {
    i: usize,
    a: i64,
    b: i64,
}

fn within(span: Span, t: i64) -> bool {
    span.0 <= t && t <= span.1
}

/// W2, and W9 for protected items: a slot i may own.
#[inline]
pub fn may_take(m: &Model, protected: &[u8], i: usize, t: i64) -> bool {
    if t < 0 || t >= m.slots as i64 {
        return false;
    }
    if protected[i] != 0 {
        m.on_time(i, t as usize)
    } else {
        m.allowed(i, t as usize)
    }
}

pub fn pick_movable_slot(m: &Model, st: &State, rng: &mut Rng) -> i64 {
    for _ in 0..40 {
        let s = rng.randint(0, m.slots as i64);
        let o = st.owner(s as usize);
        if o >= 0 && !m.locked(o as usize, s as usize) {
            return s;
        }
    }
    -1
}

/// The unlocked run of slot s's owner around s (W3: locked slots never move).
pub fn chunk_around(m: &Model, st: &State, s: i64) -> Span {
    let i = st.owner(s as usize);
    let mine = |t: i64| st.owner(t as usize) == i && !m.locked(i as usize, t as usize);
    let (mut a, mut b) = (s, s);
    while a > 0 && mine(a - 1) {
        a -= 1;
    }
    while b + 1 < m.slots as i64 && mine(b + 1) {
        b += 1;
    }
    (a, b)
}

pub fn units_between(m: &Model, a: i64, b: i64) -> i64 {
    (a..=b).map(|t| m.units[t as usize]).sum()
}

/// The last slot e such that c..e holds exactly `units` item i may take, or −1. A slot is free, or in a range being
/// vacated.
#[allow(clippy::too_many_arguments)]
fn fits(m: &Model, st: &State, protected: &[u8], i: usize, c: i64, units: i64, v1: Span, v2: Span) -> i64 {
    let mut u = 0;
    let mut t = c;
    while u < units {
        if !may_take(m, protected, i, t) {
            return -1;
        }
        if st.owner(t as usize) != -1 && !within(v1, t) && !within(v2, t) {
            return -1;
        }
        u += m.units[t as usize];
        t += 1;
    }
    if u != units {
        return -1;
    }
    t - 1
}

/// The first slot b such that b..e holds exactly `units`, or −1.
fn start_ending_at(m: &Model, e: i64, units: i64) -> i64 {
    let mut u = 0;
    let mut t = e;
    while u < units {
        if t < 0 {
            return -1;
        }
        u += m.units[t as usize];
        t -= 1;
    }
    if u != units {
        return -1;
    }
    t + 1
}

/// The slots at one end of chunk a..b holding exactly k units, or (−1, −1).
fn end_piece(m: &Model, a: i64, b: i64, k: i64, at_end: bool) -> Span {
    if at_end {
        let start = start_ending_at(m, b, k);
        return if start < a { (-1, -1) } else { (start, b) };
    }
    let mut u = 0;
    let mut t = a;
    while u < k && t <= b {
        u += m.units[t as usize];
        t += 1;
    }
    if u != k {
        return (-1, -1);
    }
    (a, t - 1)
}

pub fn clear_range(m: &Model, st: &mut State, a: i64, b: i64) {
    fill_range(m, st, -1, a, b);
}

pub fn fill_range(m: &Model, st: &mut State, i: i64, a: i64, b: i64) {
    for t in a..=b {
        set_owner(m, st, t as usize, i);
    }
}

/// Move a piece to start at c, keeping its units. Returns 1 when done.
fn relocate(m: &Model, st: &mut State, protected: &[u8], p: Piece, c: i64, touched: &mut [i64]) -> usize {
    let e = fits(m, st, protected, p.i, c, units_between(m, p.a, p.b), (p.a, p.b), NOWHERE);
    if e < 0 || c == p.a {
        return 0;
    }
    clear_range(m, st, p.a, p.b);
    fill_range(m, st, p.i as i64, c, e);
    touched[0] = p.i as i64;
    1
}

fn anywhere(m: &Model, i: usize, rng: &mut Rng) -> i64 {
    rng.randint(m.first_slot[i], m.last_slot[i] + 1)
}

/// Apply one random move of the given kind. Returns how many items it touched (0 = nothing proposed).
pub fn one_move(m: &Model, st: &mut State, protected: &[u8], mv: usize, touched: &mut [i64], rng: &mut Rng) -> usize {
    if mv == INSERT {
        return insert_chunk(m, st, protected, touched, rng);
    }
    let s = pick_movable_slot(m, st, rng);
    if s < 0 {
        return 0;
    }
    let i = st.owner(s as usize) as usize;
    let (a, b) = chunk_around(m, st, s);
    let p = Piece { i, a, b };
    match mv {
        SHIFT => {
            let mut step = rng.randint(1, 5);
            if rng.half() {
                step = -step;
            }
            relocate(m, st, protected, p, a + step, touched)
        }
        FAR_SHIFT => {
            let c = anywhere(m, i, rng);
            relocate(m, st, protected, p, c, touched)
        }
        SWAP => swap(m, st, protected, p, touched, rng),
        GROW => {
            let t = if rng.half() { a - 1 } else { b + 1 };
            if t < 0 || t >= m.slots as i64 || st.owner(t as usize) != -1 || !may_take(m, protected, i, t) {
                return 0;
            }
            set_owner(m, st, t as usize, i as i64);
            touched[0] = i as i64;
            1
        }
        SHRINK => {
            let t = if rng.half() { a } else { b };
            set_owner(m, st, t as usize, -1);
            touched[0] = i as i64;
            1
        }
        TRANSFER => transfer(m, st, protected, p, touched, rng),
        SPLIT => split(m, st, protected, p, touched, rng),
        MERGE => merge(m, st, protected, p, touched, rng),
        DROP => {
            clear_range(m, st, a, b);
            touched[0] = i as i64;
            1
        }
        EJECT => eject(m, st, protected, p, touched, rng),
        _ => 0,
    }
}

/// Swap two equal-unit chunks of different items.
fn swap(m: &Model, st: &mut State, protected: &[u8], p: Piece, touched: &mut [i64], rng: &mut Rng) -> usize {
    let Piece { i, a, b } = p;
    let s2 = pick_movable_slot(m, st, rng);
    if s2 < 0 {
        return 0;
    }
    let j = st.owner(s2 as usize) as usize;
    if j == i {
        return 0;
    }
    let (c, d) = chunk_around(m, st, s2);
    let units = units_between(m, a, b);
    if units_between(m, c, d) != units {
        return 0;
    }
    let e1 = fits(m, st, protected, i, c, units, (a, b), (c, d));
    let e2 = fits(m, st, protected, j, a, units, (a, b), (c, d));
    if e1 < 0 || e2 < 0 || !(e2 < c || e1 < a) {
        return 0;
    }
    clear_range(m, st, a, b);
    clear_range(m, st, c, d);
    fill_range(m, st, i as i64, c, e1);
    fill_range(m, st, j as i64, a, e2);
    touched[0] = i as i64;
    touched[1] = j as i64;
    2
}

/// Move k units from one end of a chunk to beside another chunk of the same item.
fn transfer(m: &Model, st: &mut State, protected: &[u8], p: Piece, touched: &mut [i64], rng: &mut Rng) -> usize {
    let Piece { i, a, b } = p;
    let units = units_between(m, a, b);
    let k = rng.randint(1, 5);
    if k >= units {
        return 0;
    }
    let (ca, cb) = end_piece(m, a, b, k, rng.half());
    if ca < 0 {
        return 0;
    }
    for _ in 0..12 {
        let s2 = anywhere(m, i, rng);
        if st.owner(s2 as usize) != i as i64 || m.locked(i, s2 as usize) || within((a, b), s2) {
            continue;
        }
        let (c, d) = chunk_around(m, st, s2);
        let target = if rng.half() { d + 1 } else { start_ending_at(m, c - 1, k) };
        if target < 0 {
            continue;
        }
        let e = fits(m, st, protected, i, target, k, (ca, cb), NOWHERE);
        if e < 0 {
            continue;
        }
        clear_range(m, st, ca, cb);
        fill_range(m, st, i as i64, target, e);
        touched[0] = i as i64;
        return 1;
    }
    0
}

/// Cut a piece of at least the minimum chunk off a chunk and move it anywhere in the window.
fn split(m: &Model, st: &mut State, protected: &[u8], p: Piece, touched: &mut [i64], rng: &mut Rng) -> usize {
    let units = units_between(m, p.a, p.b);
    let smallest = m.min_chunk[p.i];
    if 2 * smallest > units {
        return 0;
    }
    let k = rng.randint(smallest, units - smallest + 1);
    let (ca, cb) = end_piece(m, p.a, p.b, k, rng.half());
    if ca < 0 {
        return 0;
    }
    let c = anywhere(m, p.i, rng);
    relocate(m, st, protected, Piece { i: p.i, a: ca, b: cb }, c, touched)
}

/// Move a chunk right before or after a sibling chunk of the same item.
fn merge(m: &Model, st: &mut State, protected: &[u8], p: Piece, touched: &mut [i64], rng: &mut Rng) -> usize {
    let units = units_between(m, p.a, p.b);
    for _ in 0..12 {
        let s2 = anywhere(m, p.i, rng);
        if st.owner(s2 as usize) != p.i as i64 || within((p.a, p.b), s2) {
            continue;
        }
        let (c, d) = chunk_around(m, st, s2);
        let target = if rng.half() { d + 1 } else { start_ending_at(m, c - 1, units) };
        if target < 0 {
            continue;
        }
        if relocate(m, st, protected, p, target, touched) == 1 {
            return 1;
        }
    }
    0
}

/// Open a new chunk of a random item with room, as much of its first chunk as fits at a random free place.
fn insert_chunk(m: &Model, st: &mut State, protected: &[u8], touched: &mut [i64], rng: &mut Rng) -> usize {
    let i = rng.randint(0, m.items as i64) as usize;
    if st.placed[i] >= m.amount_cap[i] || m.last_slot[i] <= m.first_slot[i] {
        return 0;
    }
    let t = anywhere(m, i, rng);
    let try_units = |st: &State, units: i64| fits(m, st, protected, i, t, units, NOWHERE, NOWHERE);
    let mut e = try_units(st, m.insert_units[i]);
    if m.one_sitting[i] == 0 {
        let mut u = m.insert_units[i] - 2;
        while e < 0 && u >= m.min_chunk[i] {
            e = try_units(st, u);
            u -= 2;
        }
    }
    if e < 0 && m.one_sitting[i] != 0 && m.amount_kind[i] == 0 {
        e = try_units(st, m.insert_units[i] + 1);
    }
    if e < 0 {
        return 0;
    }
    fill_range(m, st, i as i64, t, e);
    touched[0] = i as i64;
    1
}

/// Move i's chunk onto a place one chunk of another item j holds, and that chunk to a random place in j's window, or
/// into the space i left.
fn eject(m: &Model, st: &mut State, protected: &[u8], p: Piece, touched: &mut [i64], rng: &mut Rng) -> usize {
    let Piece { i, a, b } = p;
    let units = units_between(m, a, b);
    let c = anywhere(m, i, rng);
    let mut j: i64 = -1;
    let mut u = 0;
    let mut t = c;
    while u < units {
        if !may_take(m, protected, i, t) {
            return 0;
        }
        let o = st.owner(t as usize);
        if o != -1 && !within((a, b), t) {
            if m.locked(o as usize, t as usize) || (j != -1 && o != j) || o == i as i64 {
                return 0;
            }
            j = o;
        }
        u += m.units[t as usize];
        t += 1;
    }
    let e = t - 1;
    if u != units || j < 0 {
        return 0;
    }
    let mut s_j = c;
    while st.owner(s_j as usize) != j {
        s_j += 1;
    }
    let (c2, d2) = chunk_around(m, st, s_j);
    let j_at = j as usize;
    if c2 < c && m.locked(j_at, c2 as usize) {
        return 0;
    }
    if (c..=e).any(|q| st.owner(q as usize) == j && !within((c2, d2), q)) {
        return 0;
    }
    let units2 = units_between(m, c2, d2);
    let target = if rng.half() { a } else { anywhere(m, j_at, rng) };
    let e2 = fits(m, st, protected, j_at, target, units2, (a, b), (c2, d2));
    if e2 < 0 || !(e2 < c || target > e) {
        return 0;
    }
    clear_range(m, st, a, b);
    clear_range(m, st, c2, d2);
    fill_range(m, st, i as i64, c, e);
    fill_range(m, st, j, target, e2);
    touched[0] = i as i64;
    touched[1] = j;
    2
}

/// Items waiting on a touched item need their W8 check redone too.
pub fn add_dependents(m: &Model, touched: &mut [i64], n: usize) -> usize {
    let mut all = n;
    for k in 0..n {
        for e in Model::row(m.dependents_ptr, touched[k] as usize) {
            let j = m.dependents[e];
            if !touched[..all].contains(&j) && all < touched.len() {
                touched[all] = j;
                all += 1;
            }
        }
    }
    all
}
