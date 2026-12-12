"""Seed corpus for q25_py_tagstream_parse.

Wire contract (fixture)
-----------------------
A byte stream is a run of blocks.  Block layout:

  [0]      0x02 start byte
  [1]      kind   bit0 trailer present, bit1 fixed six byte payload,
                  bits 4..7 must be 0
  [2]      hdr_len declared header size, must be 3 plus the length of the
                   variable length prefix below
  [3..]    payload length L as an unsigned LEB128 prefix of at most three
           bytes, using the shortest form for its value (a value below 128 is
           one byte, below 16384 two, otherwise three; a multi byte prefix
           whose last byte is zero is not the shortest form)
  then L payload bytes
  then, only when bit0 is set, one byte trailer length T followed by T trailer
  bytes
  then the payload checksum as two little endian bytes:
           CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF, no reflection, no
           final xor) over the payload
  then 0x03 end byte

A candidate block is structurally plausible when its start byte and the end of
the block are in place, kind has no bit above bit3 set, the prefix is at most
three bytes and in its shortest form, L is at most 65535, hdr_len equals 3 plus
the prefix length, and L is exactly 6 when bit1 is set.  A plausible block is
consumed whole up to and including the end byte; it is kept only when the
checksum matches and the end byte is 0x03, otherwise it is dropped.  A
candidate that is not structurally plausible advances the reader by one byte
and that step counts as a resync.

Result tuple, six ints:
  (blocks, payload_bytes, trailer_bytes, dropped, resyncs, digest)
blocks counts kept blocks, payload_bytes the payload of kept blocks,
trailer_bytes the trailer bytes of kept blocks.  digest starts at
0x9E3779B97F4A7C15 and for every kept block does
h = (h * 1000033 + ((kind << 40) ^ (L << 24) ^ crc)) & 0xFFFFFFFFFFFFFFFF.
"""
import binascii
import random

M64 = (1 << 64) - 1


def _prefix(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _block(payload, kind=0, trailer=b"", **bad):
    pre = bad.get("prefix", _prefix(len(payload)))
    kind_ = bad.get("kind", kind)
    hdr = bad.get("hdr_len", 3 + len(pre))
    crc = bad.get("crc", binascii.crc_hqx(payload, 0xFFFF))
    end = bad.get("end", 0x03)
    out = bytearray((0x02, kind_ & 0xFF, hdr & 0xFF))
    out += pre
    out += payload
    if kind_ & 1:
        tlen = bad.get("trailer_len", len(trailer))
        out.append(tlen & 0xFF)
        out += trailer
    out += (crc & 0xFFFF).to_bytes(2, "little")
    out.append(end & 0xFF)
    return bytes(out)


def _build(rnd, nblocks):
    out = []
    for i in range(nblocks):
        r = rnd.random()
        if r < 0.12:
            payload = rnd.randbytes(6)
            kind = 0x02
        elif r < 0.2:
            payload = b""
            kind = 0
        else:
            payload = rnd.randbytes(rnd.randrange(1, 1600))
            kind = 0
        trailer = b""
        if kind == 0 and i % 4 == 1:
            trailer = rnd.randbytes(rnd.randrange(1, 9))
            kind = 0x01
        out.append(_block(payload, kind=kind, trailer=trailer))
    return out


def _attacked(rnd, nblocks):
    """Well formed blocks with six damaged ones spliced in."""
    blocks = _build(rnd, nblocks)
    good = rnd.randbytes(140)
    bad = [
        ("head-vs-prefix", _block(good, prefix=b"\x8c\x01", hdr_len=4)),
        ("short-head", _block(good, hdr_len=2)),
        ("prefix-not-shortest", _block(good, prefix=b"\x8c\x01"[:1] + b"\x00")),
        ("forged-crc", _block(good, crc=0x0BAD)),
        ("fixed-kind-length", _block(rnd.randbytes(5), kind=0x02)),
        ("kind-reserved", _block(good, kind=0x14)),
    ]
    for k, (_name, b) in enumerate(bad):
        blocks.insert(min(3 + 5 * k, len(blocks)), b)
    return blocks


def streams():
    rnd = random.Random(20261221)
    out = [("empty", b"")]
    out.append(("clean", b"".join(_build(rnd, 90))))
    out.append(("attacked", b"".join(_attacked(rnd, 55))))
    out.append(("fixed-only",
                b"".join(_block(rnd.randbytes(6), kind=0x02) for _ in range(40))))
    out.append(("no-trailer",
                b"".join(_block(rnd.randbytes(rnd.randrange(1, 200)), trailer=b"",
                              kind=0) for _ in range(40))))
    edge = [
        _block(b""),
        _block(b"", kind=0x01, trailer=b"trailer-only"),
        _block(rnd.randbytes(6), kind=0x02),
        _block(rnd.randbytes(300), kind=0x01, trailer=b"abcd"),
        _block(rnd.randbytes(65535)),
    ]
    out.append(("edge-classes", b"".join(edge)))
    out.append(("end-byte-noise", b"".join([
        _block(rnd.randbytes(40), end=0x00),
        _block(rnd.randbytes(40)),
    ])))
    return out


def timing():
    rnd = random.Random(881)
    out = []
    for i in range(700):
        payload = rnd.randbytes(rnd.randrange(300, 1800))
        trailer = rnd.randbytes(rnd.randrange(1, 9)) if i % 5 == 0 else b""
        out.append(_block(payload, kind=0x01 if trailer else 0, trailer=trailer))
    out.insert(200, _block(rnd.randbytes(65535)))
    return b"".join(out)
