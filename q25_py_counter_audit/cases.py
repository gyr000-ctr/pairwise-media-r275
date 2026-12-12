"""Seed corpus for q25_py_counter_audit.

Wire contract (fixture)
-----------------------
A byte stream is a run of sample records.  Record layout, little endian, header
is 14 bytes:

  [0:2]   magic b"QL"
  [2:4]   total    whole record length in bytes, header included
  [4]     ver      must be 1
  [5]     shard    0..7
  [6:8]   seq      sample sequence of that shard, wraps at 65536
  [8:10]  weight
  [10:12] crc      CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF, no
                   reflection, no final xor) over the payload area
  [12:14] note_len note byte count
  then the payload area: value i32 signed, then note_len note bytes
  then zero padding so that total is a multiple of 4;
  pad = (-(14 + 4 + note_len)) % 4.

A candidate record is plausible when the magic matches, 18 <= total <= 65535,
ver == 1, shard <= 7, and total == 18 + note_len + pad.  A plausible record is
consumed whole and is kept only when its crc matches; a record rejected that way
counts as dropped.  A non-plausible candidate advances the reader by one byte.

Invariant kept by the audit
---------------------------
For every shard the audit remembers the last kept record.  A kept record whose
seq equals that shard's previous kept seq is not applied again: it counts as a
duplicate when its weight and value are both unchanged, and as a conflict when
either differs.  Otherwise it is applied and becomes the shard's new last
record.  weighted_sum adds weight * value of applied records reduced modulo
2**64, max_abs keeps the largest magnitude of an applied value, and digest
starts at 0x9E3779B97F4A7C15 and for every applied record does
h = (h * 1000033 + ((shard << 48) ^ (seq << 32) ^ (value & 0xFFFFFFFF)))
    & 0xFFFFFFFFFFFFFFFF.

Result tuple, seven ints:
  (applied, duplicates, conflicts, dropped, weighted_sum, max_abs, digest)
"""
import binascii
import random

HDR = 14
M64 = (1 << 64) - 1


def _rec(seq, shard, weight, value, note=b"", **bad):
    note_field = bad.get("note_len", len(note))
    pad = (-(HDR + 4 + note_field)) % 4
    total = bad.get("total", HDR + 4 + note_field + pad)
    area = value.to_bytes(4, "little", signed=True) + note
    crc = bad.get("crc", binascii.crc_hqx(area, 0xFFFF))
    head = bytearray(b"QL")
    head += (total & 0xFFFF).to_bytes(2, "little")
    head += bytes((bad.get("ver", 1) & 0xFF, shard & 0xFF))
    head += (seq & 0xFFFF).to_bytes(2, "little")
    head += (weight & 0xFFFF).to_bytes(2, "little")
    head += (crc & 0xFFFF).to_bytes(2, "little")
    head += (note_field & 0xFFFF).to_bytes(2, "little")
    return bytes(head) + area + b"\x00" * pad


def _build(rnd, nrec, seq0=0):
    out = []
    nxt = [seq0] * 8
    last = [None] * 8
    for i in range(nrec):
        shard = rnd.randrange(0, 8)
        weight = rnd.randrange(1, 40)
        value = rnd.randrange(-50000, 50000)
        note = rnd.randbytes(rnd.randrange(0, 60)) if i % 3 == 0 else b""
        prior = last[shard]
        if prior is not None:
            r = rnd.random()
            if r < 0.12:
                out.append(prior[3])
                continue
            if r < 0.18:
                out.append(_rec(prior[0], shard, weight, value, note))
                continue
        rec = _rec(nxt[shard], shard, weight, value, note)
        out.append(rec)
        last[shard] = (nxt[shard], weight, value, rec)
        nxt[shard] = (nxt[shard] + 1) & 0xFFFF
    return out


def _attacked(rnd, nrec):
    """Well formed records with six damaged ones spliced in."""
    recs = _build(rnd, nrec)
    bad = [
        ("len-vs-note", _rec(900, 1, 5, 7, note=b"\x01" * 20, note_len=40)),
        ("short-head", _rec(901, 2, 3, 4, total=12)),
        ("note-misalign", _rec(902, 3, 6, 9, note=b"abc", total=21)),
        ("forged-crc", _rec(903, 4, 7, 11, note=b"\x00" * 16, crc=0x2468)),
        ("ver-wrong", _rec(904, 5, 2, 3, ver=2)),
        ("shard-out-of-range", _rec(905, 11, 2, 3)),
    ]
    for k, (_name, r) in enumerate(bad):
        recs.insert(min(4 + 6 * k, len(recs)), r)
    return recs


def streams():
    rnd = random.Random(20261222)
    out = [("empty", b"")]
    out.append(("clean", b"".join(_build(rnd, 140))))
    out.append(("seq-wrap", b"".join(_build(rnd, 90, seq0=65520))))
    out.append(("attacked", b"".join(_attacked(rnd, 80))))
    out.append(("single-shard", b"".join(_build(rnd, 60))))
    edge = [
        _rec(0, 0, 1, 0),
        _rec(1, 1, 65535, -2147483648, note=b"n" * 3),
        _rec(2, 2, 7, 2147483647),
        _rec(3, 3, 2, -1, note=rnd.randbytes(255)),
        _rec(4, 4, 9, 5, note=rnd.randbytes(65000)),
        _rec(4, 4, 9, 5, note=rnd.randbytes(65000)),
    ]
    out.append(("edge-classes", b"".join(edge)))
    return out


def timing():
    rnd = random.Random(3307)
    out = []
    for i in range(1200):
        note = rnd.randbytes(rnd.randrange(0, 800)) if i % 2 == 0 else b""
        out.append(_rec(i & 0xFFFF, i % 8, 1 + (i % 30),
                        rnd.randrange(-90000, 90000), note))
    out.insert(300, _rec(60000, 3, 9, 12, rnd.randbytes(60000)))
    out.insert(800, _rec(60001, 4, 11, -13, rnd.randbytes(40000)))
    return b"".join(out)
