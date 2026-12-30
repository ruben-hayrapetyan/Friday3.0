//! least.py `cheapest`: every item's units given out as cheaply as can be, a unit at a time by the cheapest path.

pub const FAR: i64 = 1 << 60;

/// What's given out (price by item and quarter hour, what leaving a unit out costs, each quarter hour's day and the most a
/// day holds), and who holds what so far.
pub struct Giving<'a> {
    pub items: usize,
    pub cells: usize,
    pub price: &'a [i64],
    pub over: &'a [i64],
    pub day: &'a [i64],
    pub most: &'a [i64],
    pub need: &'a [i64],
    pub holder: &'a mut [i64],
    pub used: &'a mut [i64],
    pub dist: &'a mut [i64],
    pub via_cell: &'a mut [i64],
    pub via_node: &'a mut [i64],
    pub waiting: &'a mut [i64],
    pub queue: &'a mut [i64],
}

impl Giving<'_> {
    fn price(&self, i: usize, c: usize) -> i64 {
        self.price[i * self.cells + c]
    }

    fn day_has_room(&self, c: usize) -> bool {
        let d = self.day[c] as usize;
        self.used[d] < self.most[d]
    }

    pub fn cheapest(&mut self) -> i64 {
        // what costs nothing where it stands is cheapest already: earliest cells first, items as they come
        for i in 0..self.items {
            let mut placed = 0;
            for c in 0..self.cells {
                if placed == self.need[i] {
                    break;
                }
                if self.price(i, c) == 0 && self.holder[c] < 0 && self.day_has_room(c) {
                    self.holder[c] = i as i64;
                    self.used[self.day[c] as usize] += 1;
                    placed += 1;
                }
            }
            self.waiting[i] = self.need[i] - placed;
        }
        (0..self.items).map(|i| (0..self.waiting[i]).map(|_| self.place_one(i)).sum::<i64>()).sum()
    }

    fn reach(&mut self, to: usize, reach: i64, cell: usize, from: usize) {
        if reach < self.dist[to] {
            self.dist[to] = reach;
            self.via_cell[to] = cell as i64;
            self.via_node[to] = from as i64;
            self.queue[to] = 1;
        }
    }

    /// One more unit of item `start`, by the cheapest path; returns what it adds.
    fn place_one(&mut self, start: usize) -> i64 {
        self.dist.fill(FAR);
        self.via_cell.fill(-1);
        self.via_node.fill(-1);
        self.queue.fill(0);
        self.dist[start] = 0;
        self.queue[start] = 1;
        let mut best = FAR;
        let mut end = (start, None); // where the path ends: a node, and the free quarter hour it takes, or left out
        loop {
            // the nearest still to look from; one reached more cheaply later is looked from again
            let mut nearest: Option<usize> = None;
            for q in 0..self.dist.len() {
                if self.queue[q] == 1 && nearest.is_none_or(|v| self.dist[q] < self.dist[v]) {
                    nearest = Some(q);
                }
            }
            let Some(v) = nearest else { break };
            self.queue[v] = 0;
            let here = self.dist[v];
            if v < self.items {
                if here + self.over[v] < best {
                    best = here + self.over[v];
                    end = (v, None);
                }
                for c in 0..self.cells {
                    let p = self.price(v, c);
                    let j = self.holder[c];
                    if p >= FAR || j == v as i64 {
                        continue;
                    }
                    if j >= 0 {
                        self.reach(j as usize, here + p - self.price(j as usize, c), c, v);
                    } else if self.day_has_room(c) {
                        if here + p < best {
                            best = here + p;
                            end = (v, Some(c));
                        }
                    } else {
                        self.reach(self.items + self.day[c] as usize, here + p, c, v);
                    }
                }
            } else {
                let d = (v - self.items) as i64;
                for c in 0..self.cells {
                    let j = self.holder[c];
                    if self.day[c] == d && j >= 0 {
                        self.reach(j as usize, here - self.price(j as usize, c), c, v);
                    }
                }
            }
        }
        // walk back: each node on the way takes the quarter hour the one after it gave up
        let (mut v, cell) = end;
        if let Some(c) = cell {
            self.holder[c] = v as i64;
            self.used[self.day[c] as usize] += 1;
        }
        while v != start {
            let c = self.via_cell[v] as usize;
            let u = self.via_node[v] as usize;
            // v gave it to u; or gave it up for the day's sake
            self.holder[c] = if u < self.items { u as i64 } else { -1 };
            v = u;
        }
        best
    }
}
