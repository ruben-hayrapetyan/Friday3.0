//! The Mersenne Twister as numba draws from it: `np.random.seed`, `random()` and `randint(low, high)`.

const N: usize = 624;

pub struct Rng {
    mt: [u32; N],
    at: usize,
}

impl Rng {
    pub fn new(seed: i64) -> Rng {
        let mut mt = [0u32; N];
        let mut s = seed as u32; // numba keeps a seed's low 32 bits
        for (q, slot) in mt.iter_mut().enumerate() {
            *slot = s;
            s = 1812433253u32.wrapping_mul(s ^ (s >> 30)).wrapping_add(q as u32 + 1);
        }
        Rng { mt, at: N }
    }

    fn next(&mut self) -> u32 {
        if self.at == N {
            for q in 0..N {
                let y = (self.mt[q] & 0x8000_0000) | (self.mt[(q + 1) % N] & 0x7fff_ffff);
                self.mt[q] = self.mt[(q + 397) % N] ^ (y >> 1) ^ if y & 1 == 1 { 0x9908_b0df } else { 0 };
            }
            self.at = 0;
        }
        let mut y = self.mt[self.at];
        self.at += 1;
        y ^= y >> 11;
        y ^= (y << 7) & 0x9d2c_5680;
        y ^= (y << 15) & 0xefc6_0000;
        y ^ (y >> 18)
    }

    /// In [0, 1).
    pub fn random(&mut self) -> f64 {
        let a = (self.next() >> 5) as f64;
        let b = (self.next() >> 6) as f64;
        (a * 67108864.0 + b) / 9007199254740992.0
    }

    /// The low `bits` bits of a draw, or of two for more than 32.
    fn bits(&mut self, bits: u32) -> i64 {
        if bits <= 32 {
            return (self.next() & (u32::MAX >> (32 - bits))) as i64;
        }
        let high = (self.next() & (u32::MAX >> (64 - bits))) as u64; // the high ones first
        let low = self.next() as u64;
        ((high << 32) | low) as i64
    }

    /// In low..high. One draw is thrown away for each that falls past the end; a range of one draws nothing.
    pub fn randint(&mut self, low: i64, high: i64) -> i64 {
        let n = high - low;
        if n <= 1 {
            return low;
        }
        let bits = 64 - (n - 1).leading_zeros();
        loop {
            let r = self.bits(bits);
            if r < n {
                return low + r;
            }
        }
    }

    /// Yes as often as no.
    pub fn half(&mut self) -> bool {
        self.random() < 0.5
    }
}
