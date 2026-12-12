//! Frame index folder for the capture mirror.
//!
//! Wire contract (fixture)
//! -----------------------
//! A capture buffer is a run of frames.  Frame layout, little endian, the
//! header is 20 bytes:
//!
//! ```text
//!   [0:2]   magic b"KZ"
//!   [2:4]   total    whole frame length in bytes, header included
//!   [4:6]   body_len
//!   [6]     sub_len  declared header size, must be 16
//!   [7]     flags    bit0 tag present, bit1 keyframe, bits 4..7 must be 0
//!   [8]     tag_len
//!   [9]     reserved must be 0
//!   [10:12] seq
//!   [12:16] ts
//!   [16:18] crc      CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF, no
//!                    reflection, no final xor) over the body
//!   [18:20] stream
//!   [20:20+body_len] body, then tag_len tag bytes, then zero padding so that
//!                    total is a multiple of 4:
//!                    pad = (-(20 + body_len + tag_len)) % 4
//! ```
//!
//! A candidate frame is plausible when the magic matches, sub_len is 16, total
//! is between 20 and 65535, flags has no bit above bit3 set, tag_len is 0 when
//! bit0 is clear, the reserved byte is 0, and
//! total == 20 + body_len + tag_len + pad.  A plausible frame is consumed whole
//! and is kept only when its checksum matches; otherwise it counts as dropped.
//! A non-plausible candidate moves the reader one byte on and counts a resync.
//!
//! Every kept frame appends one eight byte entry to `out`: seq (u16), ts (u32)
//! and stream (u16), all little endian.  `kept` counts the entries written,
//! `payload` adds the body bytes of kept frames, `dropped` counts plausible
//! frames rejected by the checksum and `resynced` counts the single byte steps.

pub const HEADER: usize = 20;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Folded {
    pub kept: u32,
    pub dropped: u32,
    pub resynced: u64,
    pub payload: u64,
    pub out_len: usize,
}

pub fn fold(src: &[u8], out: &mut Vec<u8>) -> Folded {
    todo!()
}
