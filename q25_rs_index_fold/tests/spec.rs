//! Behaviour, budget and throughput checks for the frame index folder.
//!
//! Every corpus is generated here from a fixed pseudo random stream, and the
//! expected index entries are produced by an independent byte at a time reader
//! that shares nothing with the implementation.

use std::alloc::{GlobalAlloc, Layout, System};
use std::cell::Cell;
use std::time::Instant;

use q25_rs_index_fold::{fold, Folded, HEADER};

// ---------------------------------------------------------------------------
// allocation accounting, per thread
// ---------------------------------------------------------------------------
struct Counter;

thread_local! {
    static REC: Cell<bool> = const { Cell::new(false) };
    static LIVE: Cell<u64> = const { Cell::new(0) };
    static PEAK: Cell<u64> = const { Cell::new(0) };
}

fn recording() -> bool {
    REC.try_with(|c| c.get()).unwrap_or(false)
}

unsafe impl GlobalAlloc for Counter {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        let p = System.alloc(layout);
        if !p.is_null() && recording() {
            let size = layout.size() as u64;
            let live = LIVE.with(|c| {
                let v = c.get() + size;
                c.set(v);
                v
            });
            PEAK.with(|c| {
                if live > c.get() {
                    c.set(live);
                }
            });
        }
        p
    }

    unsafe fn dealloc(&self, ptr: *mut u8, layout: Layout) {
        System.dealloc(ptr, layout);
        if recording() {
            LIVE.with(|c| c.set(c.get().saturating_sub(layout.size() as u64)));
        }
    }
}

#[global_allocator]
static ALLOC: Counter = Counter;

fn peak_alloc<F: FnOnce()>(f: F) -> u64 {
    LIVE.with(|c| c.set(0));
    PEAK.with(|c| c.set(0));
    REC.with(|c| c.set(true));
    f();
    REC.with(|c| c.set(false));
    PEAK.with(|c| c.get())
}

// ---------------------------------------------------------------------------
// corpus
// ---------------------------------------------------------------------------
struct Lcg(u64);

impl Lcg {
    fn new(seed: u64) -> Lcg {
        Lcg(seed ^ 0x2026_1223_0000_0025)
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

fn table() -> [u16; 256] {
    let mut t = [0u16; 256];
    let mut i = 0usize;
    while i < 256 {
        let mut c = (i as u16) << 8;
        let mut k = 0;
        while k < 8 {
            c = if c & 0x8000 != 0 {
                (c << 1) ^ 0x1021
            } else {
                c << 1
            };
            k += 1;
        }
        t[i] = c;
        i += 1;
    }
    t
}

fn crc16(data: &[u8]) -> u16 {
    let t = table();
    let mut c: u16 = 0xFFFF;
    for &b in data {
        c = (c << 8) ^ t[(((c >> 8) as u8) ^ b) as usize];
    }
    c
}

fn put(
    out: &mut Vec<u8>,
    seq: u16,
    ts: u32,
    body: &[u8],
    flags: u8,
    tag: &[u8],
    stream: u16,
) -> usize {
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
    out.extend_from_slice(&seq.to_le_bytes());
    out.extend_from_slice(&ts.to_le_bytes());
    out.extend_from_slice(&crc16(body).to_le_bytes());
    out.extend_from_slice(&stream.to_le_bytes());
    out.extend_from_slice(body);
    out.extend_from_slice(tag);
    for _ in 0..pad {
        out.push(0);
    }
    total
}

fn corpus(frames: usize, seed: u64) -> (Vec<u8>, Vec<(usize, usize)>) {
    let mut lcg = Lcg::new(seed);
    let mut out = Vec::new();
    let mut spans = Vec::new();
    let mut ts = 0u32;
    for i in 0..frames {
        let n = 100 + lcg.below(1100) as usize;
        let mut body = vec![0u8; n];
        for b in body.iter_mut() {
            *b = lcg.byte();
        }
        let tag: &[u8] = if i % 7 == 0 { b"KL" } else { b"" };
        let mut flags = if i % 13 == 0 { 0x02u8 } else { 0u8 };
        if !tag.is_empty() {
            flags |= 0x01;
        }
        let total = put(
            &mut out,
            i as u16,
            ts,
            &body,
            flags,
            tag,
            (i % 5) as u16,
        );
        spans.push((out.len() - total, total));
        ts = ts.wrapping_add(40);
    }
    (out, spans)
}

fn edge_corpus() -> Vec<u8> {
    let mut out = Vec::new();
    put(&mut out, 0, 0, b"", 0x02, b"", 0);
    put(&mut out, 1, 0, b"", 0x01, b"", 1);
    put(&mut out, 2, 0, &vec![0x5Au8; 65511], 0, b"", 2);
    put(&mut out, 3, 0, b"xyz", 0, b"TTT", 3);
    put(&mut out, 4, 0, &vec![0xEEu8; 40], 0x02, b"", 4);
    out
}

fn damaged_corpus() -> Vec<u8> {
    let (mut buf, spans) = corpus(70, 424242);
    if spans.len() > 20 {
        // declared header shorter than the smallest one
        buf[spans[3].0 + 6] = 12;
        // body length that contradicts the frame length
        let at = spans[8].0;
        buf[at + 4] = buf[at + 4].wrapping_add(9);
        // tag field that the alignment words do not satisfy
        buf[spans[12].0 + 8] = 3;
        // forged checksum
        buf[spans[16].0 + 16] ^= 0xFF;
        // declared length below the smallest header
        let at = spans[18].0;
        buf[at + 2] = 8;
        buf[at + 3] = 0;
        // reserved byte set
        buf[spans[20].0 + 9] = 1;
    }
    buf
}

// ---------------------------------------------------------------------------
// independent reference reader: one byte at a time, no table
// ---------------------------------------------------------------------------
fn naive(src: &[u8]) -> (Folded, Vec<u8>) {
    let n = src.len();
    let mut out: Vec<u8> = Vec::new();
    let mut pos = 0usize;
    let mut kept = 0u32;
    let mut dropped = 0u32;
    let mut resynced = 0u64;
    let mut payload = 0u64;
    while pos + HEADER <= n {
        let h: Vec<u8> = src[pos..pos + HEADER].to_vec();
        let total = (h[2] as usize) | ((h[3] as usize) << 8);
        let blen = (h[4] as usize) | ((h[5] as usize) << 8);
        let sub = h[6];
        let flags = h[7];
        let tlen = h[8] as usize;
        let pad = (4 - (HEADER + blen + tlen) % 4) % 4;
        let ok = h[0] == b'K'
            && h[1] == b'Z'
            && sub == 16
            && total >= HEADER
            && flags & 0xF0 == 0
            && (flags & 1 != 0 || tlen == 0)
            && h[9] == 0
            && total == HEADER + blen + tlen + pad
            && pos + total <= n;
        if !ok {
            pos += 1;
            resynced += 1;
            continue;
        }
        let mut c: u16 = 0xFFFF;
        for &b in &src[pos + HEADER..pos + HEADER + blen] {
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
        let want = (h[16] as u16) | ((h[17] as u16) << 8);
        if c != want {
            dropped += 1;
            pos += total;
            continue;
        }
        kept += 1;
        payload += blen as u64;
        out.extend_from_slice(&h[10..12]);
        out.extend_from_slice(&h[12..16]);
        out.extend_from_slice(&h[18..20]);
        pos += total;
    }
    (
        Folded {
            kept,
            dropped,
            resynced,
            payload,
            out_len: out.len(),
        },
        out,
    )
}

fn run(src: &[u8]) -> (Folded, Vec<u8>) {
    let mut out: Vec<u8> = Vec::with_capacity(src.len() * 2 + 64);
    let stats = fold(src, &mut out);
    (stats, out)
}

// ---------------------------------------------------------------------------
// tests
// ---------------------------------------------------------------------------
#[test]
fn matches_the_reference_reader() {
    let (src, _spans) = corpus(240, 7);
    let (want, want_bytes) = naive(&src);
    let (got, got_bytes) = run(&src);
    assert_eq!(got, want, "counters differ: {:?} vs {:?}", got, want);
    assert_eq!(got_bytes, want_bytes, "index entries differ");

    let edge = edge_corpus();
    let (want, want_bytes) = naive(&edge);
    let (got, got_bytes) = run(&edge);
    assert_eq!(got, want, "edge counters differ");
    assert_eq!(got_bytes, want_bytes, "edge entries differ");
    assert!(got.payload >= 65511, "the long frame must be indexed");
}

#[test]
fn eats_malformed_frames_and_carries_on() {
    let bad = damaged_corpus();
    let (want, want_bytes) = naive(&bad);
    let (got, got_bytes) = run(&bad);
    assert_eq!(got, want, "damaged counters differ");
    assert_eq!(got_bytes, want_bytes, "damaged entries differ");
    assert!(got.resynced > 0, "the damaged buffer must force resyncs");
    assert!(got.dropped > 0, "the damaged buffer must force a checksum drop");

    let (src, _spans) = corpus(120, 11);
    let (want, want_bytes) = naive(&src);
    let (got, got_bytes) = run(&src);
    assert_eq!(got, want);
    assert_eq!(got_bytes, want_bytes);

    let junk = vec![0x13u8; 4096];
    let (got, _bytes) = run(&junk);
    assert_eq!(got.kept, 0);
}

#[test]
fn stays_within_the_small_budget() {
    let (src, _spans) = corpus(600, 19);
    let mut out: Vec<u8> = Vec::with_capacity(src.len() * 2 + 64);
    out.clear();
    let peak = peak_alloc(|| {
        let stats = fold(&src, &mut out);
        assert!(stats.kept > 0);
        assert_eq!(stats.out_len, out.len());
    });
    assert!(
        peak <= 32 * 1024,
        "peak heap {} bytes is over the small budget",
        peak
    );
}

#[test]
fn meets_the_throughput_tiers() {
    let (src, _spans) = corpus(6000, 23);
    let mut out: Vec<u8> = Vec::with_capacity(src.len() * 2 + 64);

    let mut fast = f64::MAX;
    for _ in 0..3 {
        let t0 = Instant::now();
        let stats = fold(&src, &mut out);
        let dt = t0.elapsed().as_secs_f64();
        assert!(stats.kept > 0);
        if dt < fast {
            fast = dt;
        }
    }

    let mut slow = f64::MAX;
    for _ in 0..2 {
        let t0 = Instant::now();
        let (_stats, _bytes) = naive(&src);
        let dt = t0.elapsed().as_secs_f64();
        if dt < slow {
            slow = dt;
        }
    }

    let ratio = slow / fast;
    println!(
        "fold {:.2} GB/s, reference {:.2} GB/s, ratio {:.1}x",
        src.len() as f64 / fast / 1e9,
        src.len() as f64 / slow / 1e9,
        ratio
    );

    let peak = {
        let mut probe: Vec<u8> = Vec::with_capacity(src.len() * 2 + 64);
        probe.clear();
        peak_alloc(|| {
            fold(&src, &mut probe);
        })
    };
    if peak <= 32 * 1024 {
        assert!(
            ratio >= 4.0,
            "small budget tier needs 4x of the reference, got {:.1}x",
            ratio
        );
    } else if peak <= 256 * 1024 {
        assert!(
            ratio >= 8.0,
            "relaxed budget tier needs 8x of the reference, got {:.1}x",
            ratio
        );
    } else {
        panic!("peak heap {} bytes is over every budget", peak);
    }
}

#[test]
fn eight_shards_agree_with_sequential() {
    let (src, _spans) = corpus(400, 29);
    let step = src.len() / 8;
    let shards: Vec<Vec<u8>> = (0..8)
        .map(|i| {
            let end = if i == 7 { src.len() } else { (i + 1) * step };
            src[i * step..end].to_vec()
        })
        .collect();
    let sequential: Vec<(Folded, Vec<u8>)> = shards.iter().map(|s| run(s)).collect();
    let handles: Vec<_> = shards
        .into_iter()
        .map(|s| std::thread::spawn(move || run(&s)))
        .collect();
    for (i, h) in handles.into_iter().enumerate() {
        let got = h.join().expect("worker panicked");
        assert_eq!(got.0, sequential[i].0, "shard {} counters", i);
        assert_eq!(got.1, sequential[i].1, "shard {} entries", i);
    }
}
