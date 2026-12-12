//! Throughput and residency of the frame index folder.

use std::time::Instant;

use q25_rs_index_fold::{fold, HEADER};

struct Lcg(u64);

impl Lcg {
    fn new(seed: u64) -> Lcg {
        Lcg(seed ^ 0x5151_2026_0025)
    }

    fn next(&mut self) -> u64 {
        self.0 = self
            .0
            .wrapping_mul(6364136223846793005)
            .wrapping_add(1442695040888963407);
        self.0 ^ (self.0 >> 33)
    }

    fn byte(&mut self) -> u8 {
        (self.next() >> 24) as u8
    }

    fn below(&mut self, n: u32) -> u32 {
        ((self.next() >> 33) as u32) % n
    }
}

fn crc16(data: &[u8]) -> u16 {
    let mut c: u16 = 0xFFFF;
    for &b in data {
        c ^= (b as u16) << 8;
        let mut k = 0;
        while k < 8 {
            c = if c & 0x8000 != 0 {
                (c << 1) ^ 0x1021
            } else {
                c << 1
            };
            k += 1;
        }
    }
    c
}

fn corpus(frames: usize) -> Vec<u8> {
    let mut lcg = Lcg::new(0x2750_2026);
    let mut out = Vec::new();
    let mut ts = 0u32;
    for i in 0..frames {
        let n = 200 + lcg.below(900) as usize;
        let mut body = vec![0u8; n];
        for b in body.iter_mut() {
            *b = lcg.byte();
        }
        let tag: &[u8] = if i % 7 == 0 { b"KL" } else { b"" };
        let mut flags = if i % 13 == 0 { 0x02u8 } else { 0u8 };
        if !tag.is_empty() {
            flags |= 0x01;
        }
        let pad = (4 - (HEADER + body.len() + tag.len()) % 4) % 4;
        let total = HEADER + body.len() + tag.len() + pad;
        out.push(b'K');
        out.push(b'Z');
        out.extend_from_slice(&(total as u16).to_le_bytes());
        out.extend_from_slice(&(body.len() as u16).to_le_bytes());
        out.push(16);
        out.push(flags);
        out.push(tag.len() as u8);
        out.push(0);
        out.extend_from_slice(&(i as u16).to_le_bytes());
        out.extend_from_slice(&ts.to_le_bytes());
        out.extend_from_slice(&crc16(&body).to_le_bytes());
        out.extend_from_slice(&((i % 5) as u16).to_le_bytes());
        out.extend_from_slice(&body);
        out.extend_from_slice(tag);
        for _ in 0..pad {
            out.push(0);
        }
        ts = ts.wrapping_add(40);
    }
    out
}

fn main() {
    let src = corpus(8000);
    let mut out: Vec<u8> = Vec::with_capacity(src.len() * 2 + 64);
    let t0 = Instant::now();
    let stats = fold(&src, &mut out);
    let dt = t0.elapsed().as_secs_f64();
    assert_eq!(stats.out_len, out.len());
    println!(
        "bytes={} seconds={:.4} GB/s={:.2} kept={} dropped={} resynced={} payload={} out_len={}",
        src.len(),
        dt,
        src.len() as f64 / dt / 1e9,
        stats.kept,
        stats.dropped,
        stats.resynced,
        stats.payload,
        stats.out_len
    );
    println!("index fold: 32KB tier needs 4x of the reference, 256KB tier needs 8x");
}
