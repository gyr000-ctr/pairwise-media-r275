"""Seed corpus for q25_py_grad_align.

Wire contract (fixture)
-----------------------
A byte stream is a run of envelopes.  Envelope layout, little endian, header is
18 bytes:

  [0:2]   magic b"GB"
  [2:4]   env_len   whole envelope length in bytes, header included
  [4]     kind      bit0 trailer present, bits 3..7 must be 0
  [5]     hdr_len   declared header size, must be 18
  [6:8]   count     number of update records
  [8:12]  seq       envelope sequence
  [12:14] crc       CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF, no
                    reflection, no final xor) over the record area followed by
                    the payload area
  [14:16] payload_len
  [16:18] trailer_len  trailer byte count, must be 0 when bit0 is clear
  [18:18+10*count]  update records, 10 bytes each: key u16, delta i64 signed,
                    in units of 1e-6
  then payload_len payload bytes, then trailer_len trailer bytes, then zero
  padding so that env_len is a multiple of 4;
  pad = (-(18 + 10*count + payload_len + trailer_len)) % 4.

A candidate envelope is plausible when the magic matches, 18 <= env_len <=
65535, hdr_len == 18, kind has no bit above bit2 set, trailer_len is 0 when
bit0 is clear, and
env_len == 18 + 10*count + payload_len + trailer_len + pad.  A plausible
envelope is consumed whole and is kept only when its crc matches; a rejected
one is dropped.  A non-plausible candidate advances the reader by one byte and
that step counts as a resync.

Result tuple, seven ints:
  (envelopes, updates, sum_all, sum_abs, max_abs, resyncs, digest)
envelopes counts kept envelopes, updates the records inside them.  sum_all is
the exact signed sum of the deltas reduced modulo 2**64; sum_abs adds the
magnitudes reduced the same way; max_abs keeps the largest magnitude.  digest
starts at 0x9E3779B97F4A7C15 and for every record of a kept envelope does
h = (h * 1000033 + ((key << 40) ^ (delta & 0xFFFFFFFFFFFFFFFF)))
    & 0xFFFFFFFFFFFFFFFF
in stream order.
"""
import binascii
import random

HDR = 18
REC = 10
M64 = (1 << 64) - 1


def _rec(key, delta):
    return key.to_bytes(2, "little") + delta.to_bytes(8, "little", signed=True)


def _env(seq, recs, payload=b"", trailer=b"", kind=0, **bad):
    area = b"".join(_rec(k, d) for k, d in recs)
    plen = bad.get("payload_len", len(payload))
    tlen = bad.get("trailer_len", len(trailer))
    pad = (-(HDR + len(area) + plen + tlen)) % 4
    env_len = bad.get("env_len", HDR + len(area) + plen + tlen + pad)
    crc = bad.get("crc", binascii.crc_hqx(area + payload, 0xFFFF))
    head = bytearray(b"GB")
    head += (env_len & 0xFFFF).to_bytes(2, "little")
    head += bytes((bad.get("kind", kind) & 0xFF, bad.get("hdr_len", HDR)))
    head += (bad.get("count", len(recs)) & 0xFFFF).to_bytes(2, "little")
    head += (seq & 0xFFFFFFFF).to_bytes(4, "little")
    head += (crc & 0xFFFF).to_bytes(2, "little")
    head += (plen & 0xFFFF).to_bytes(2, "little")
    head += (tlen & 0xFFFF).to_bytes(2, "little")
    return bytes(head) + area + payload + trailer + b"\x00" * pad


def _build(rnd, nenv, seq0=0):
    out = []
    seq = seq0
    for i in range(nenv):
        nrec = rnd.choice((1, 2, 3, 5, 8))
        recs = []
        for _ in range(nrec):
            pick = rnd.random()
            if pick < 0.07:
                delta = rnd.choice((10 ** 16, 10 ** 16 + 1, -(10 ** 16), 2 ** 53 + 1))
            elif pick < 0.18:
                delta = 0
            else:
                delta = rnd.randrange(-50000, 50000)
            recs.append((rnd.randrange(0, 48), delta))
        trailer = b"T" * rnd.randrange(1, 7) if i % 5 == 0 else b""
        kind = 0x01 if trailer else (0x02 if i % 7 == 0 else 0)
        payload = rnd.randbytes(rnd.randrange(0, 900))
        out.append(_env(seq, recs, payload=payload, trailer=trailer, kind=kind))
        seq = (seq + 1) & 0xFFFFFFFF
    return out


def _flatten(envs):
    return b"".join(envs)


def _attacked(rnd, nenv):
    """Well formed envelopes with six damaged ones spliced in."""
    envs = _build(rnd, nenv)
    bad = [
        ("len-vs-count", _env(900, [(1, 5)] * 20, count=23)),
        ("short-head", _env(901, [(2, 7)], hdr_len=12)),
        ("trailer-misalign",
         _env(902, [(3, 9)], kind=0x01, trailer=b"AB", trailer_len=6)),
        ("forged-crc", _env(903, [(4, 11), (5, -3)], payload=b"\x00" * 64, crc=0x1234)),
        ("len-under-min", _env(904, [], env_len=8)),
        ("kind-reserved", _env(905, [(6, 13)], kind=0x28)),
    ]
    for k, (_name, e) in enumerate(bad):
        envs.insert(min(4 + 7 * k, len(envs)), e)
    return envs


def streams():
    rnd = random.Random(20261220)
    out = [("empty", b"")]
    out.append(("clean", _flatten(_build(rnd, 90))))
    out.append(("seq-wrap", _flatten(_build(rnd, 45, seq0=0xFFFFFFF0))))
    out.append(("attacked", _flatten(_attacked(rnd, 60))))
    a = _env(0, [(0, 1)])
    b = _env(1, [(65535, -1), (7, 10 ** 16)], payload=b"\xaa" * 3)
    c = _env(2, [], kind=0x01, trailer=b"only-trailer")
    d = _env(3, [], kind=0x02, payload=b"payload-without-records")
    big = _env(4, [(i % 97, (i * 7919) % 200000 - 100000) for i in range(3)],
               payload=rnd.randbytes(65000))
    out.append(("edge-classes", a + b + c + d + big))
    out.append(("all-zero", _flatten([_env(i, [(i, 0)], payload=b"\x00" * 8)
                                      for i in range(20)])))
    return out


def timing():
    rnd = random.Random(4611)
    envs = []
    seq = 0
    for _ in range(900):
        nrec = rnd.choice((1, 2, 3, 5, 8))
        recs = [(rnd.randrange(0, 48), rnd.randrange(-50000, 50000))
                for _ in range(nrec)]
        payload = rnd.randbytes(rnd.randrange(300, 1800))
        envs.append(_env(seq, recs, payload=payload))
        seq += 1
    envs.insert(300, _env(5000, [(1, 10 ** 16), (2, -1)], payload=bytes(60000)))
    envs.insert(700, _env(5001, [(3, 5)], payload=bytes(20000)))
    return b"".join(envs)
