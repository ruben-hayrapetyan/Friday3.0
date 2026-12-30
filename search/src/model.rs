//! What the search reads (compile.py Model) and what it changes (kernel.py State). Tables are flat, a row after another.

pub struct Model<'a> {
    pub items: usize,
    pub slots: usize,
    pub days: usize,
    pub measures: usize,
    pub groups: usize,
    pub units: &'a [i64],
    pub day: &'a [i64],
    pub day_cap: &'a [i64],
    pub amount_kind: &'a [i64],
    pub need: &'a [i64],
    pub amount_cap: &'a [i64],
    pub one_sitting: &'a [u8],
    pub insert_units: &'a [i64],
    pub min_chunk: &'a [i64],
    pub held_least: &'a [i64],
    pub max_chunk: &'a [i64],
    pub ceiling_day0: &'a [i64],
    pub ceiling: &'a [i64],
    pub first_slot: &'a [i64],
    pub last_slot: &'a [i64],
    pub allowed: &'a [u8],
    pub locked: &'a [u8],
    pub held: &'a [u8],
    pub on_time: &'a [u8],
    pub hard_due: &'a [u8],
    pub due_slot: &'a [i64],
    pub capped: &'a [u8],
    pub dep_ptr: &'a [i64],
    pub dep_source: &'a [i64],
    pub dep_required: &'a [i64],
    pub dep_lag: &'a [i64],
    pub dependents_ptr: &'a [i64],
    pub dependents: &'a [i64],
    pub price: &'a [i64],
    pub over_cost: &'a [i64],
    pub slot_cost: &'a [f64],
    pub m_stage: &'a [i64],
    pub m_besides_late: &'a [u8],
    pub m_const: &'a [i64],
    pub h_ptr: &'a [i64],
    pub h_dir: &'a [i64],
    pub h_theta: &'a [i64],
    pub h_coef: &'a [i64],
    pub x_ptr: &'a [i64],
    pub x_m: &'a [i64],
    pub x_c: &'a [i64],
    pub st_ptr: &'a [i64],
    pub st_m: &'a [i64],
    pub st_c: &'a [i64],
    pub ov_ptr: &'a [i64],
    pub ov_m: &'a [i64],
    pub ov_c: &'a [i64],
    pub ag_ptr: &'a [i64],
    pub ag_g: &'a [i64],
    pub any_ptr: &'a [i64],
    pub any_m: &'a [i64],
    pub any_c: &'a [i64],
    pub rules: usize,
    pub rule_price: &'a [i64],
    pub rule_over: &'a [i64],
    pub m_rule: &'a [i64],
}

impl Model<'_> {
    /// Where item i's slot s is in a table of items by slots.
    #[inline(always)]
    pub fn at(&self, i: usize, s: usize) -> usize {
        i * (self.slots + 1) + s
    }
    #[inline(always)]
    pub fn allowed(&self, i: usize, s: usize) -> bool {
        self.allowed[self.at(i, s)] != 0
    }
    #[inline(always)]
    pub fn locked(&self, i: usize, s: usize) -> bool {
        self.locked[self.at(i, s)] != 0
    }
    #[inline(always)]
    pub fn on_time(&self, i: usize, s: usize) -> bool {
        self.on_time[self.at(i, s)] != 0
    }
    /// The entries of row `r` in a compressed table.
    #[inline(always)]
    pub fn row(ptr: &[i64], r: usize) -> std::ops::Range<usize> {
        ptr[r] as usize..ptr[r + 1] as usize
    }
}

pub struct Kept<'a> {
    pub owner: &'a mut [i16],
    pub placed: &'a mut [i64],
    pub measure_value: &'a mut [i64],
    pub group_count: &'a mut [i64],
    pub besides_late: &'a mut [i64],
    pub day_units: &'a mut [i64],
}

pub struct State<'a> {
    pub owner: &'a mut [i16],
    pub placed: &'a mut [i64],
    pub measure_value: &'a mut [i64],
    pub group_count: &'a mut [i64],
    pub stage_value: &'a mut [i64],
    pub besides_late: &'a mut [i64],
    pub day_units: &'a mut [i64],
    pub item_violations: &'a mut [i64],
    pub log_slot: &'a mut [i64],
    pub log_owner: &'a mut [i64],
    pub counters: &'a mut [i64],
    pub scratch: &'a mut [i64],
    pub kept: Kept<'a>,
}

impl State<'_> {
    #[inline(always)]
    pub fn owner(&self, s: usize) -> i64 {
        self.owner[s] as i64
    }
}
