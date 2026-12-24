//! Friday's search for a plan (src/friday/engine: kernel, moves, remake, chain, least), for where numba can't run: a
//! browser, a phone (change 1, 25 Dec). The same arrays, the same random draws and the same order of sums, so the same
//! week comes out the same plan to the minute: tests/engine/test_rust_search.py runs the two side by side.
//!
//! A change to one of those five Python files needs the same change here; that test fails until it has it.

// The Python's loops over slots and items, kept as they are there so the two can be read side by side.
#![allow(clippy::needless_range_loop)]

pub mod chain;
pub mod ffi;
pub mod kernel;
pub mod least;
pub mod model;
pub mod moves;
pub mod remake;
pub mod rng;
