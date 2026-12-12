"""Seed corpus for q25_py_mux_slice.

Wire contract (fixture)
-----------------------
A byte stream is a run of fragment packets.  Packet layout, little endian,
header is 14 bytes:

  [0:2]   magic b"MX"
  [2:4]   total    whole packet length in bytes, header included
  [4]     hdr_len  declared header size, must be 14
  [5]     stream   0..15
  [6]     flags    bit0 last fragment, bit1 payload present, bits 4..7 must
                   be 0
  [7]     reserved must be 0
  [8:10]  frag_index
  [10:12] frag_count
  [12:14] crc      CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF, no
                   reflection, no final xor) over the payload
  then the payload: total - 14 bytes, a multiple of 4, empty exactly when bit1
  is clear.

A candidate packet is plausible when the magic matches, hdr_len == 14,
14 <= total <= 65535, stream <= 15, flags has no bit above bit3 set, the
reserved byte is 0, the payload length is a multiple of 4 and is zero exactly
when bit1 is clear, frag_count is at least 1 and frag_index is below it.  A
plausible packet is consumed whole and is kept only when its crc matches;
otherwise it counts as dropped.  A non-plausible candidate advances the reader
by one byte and that step counts as a resync.

Message assembly, per stream
----------------------------
A kept packet with frag_index 0 opens a message for that stream: the announced
fragment count and the accumulated byte count restart.  A kept packet whose
index equals the number of fragments already seen is appended, otherwise it is
only counted.  When a kept packet carries bit0 and the seen count has reached
the announced count the message completes.

Result tuple, six ints:
  (packets, fragments, messages, dropped, resyncs, digest)
packets counts kept packets, fragments counts kept packets that carry a
payload.  digest starts at 0x9E3779B97F4A7C15 and for every kept packet does
h = (h * 1000033 + ((stream << 40) ^ (frag_index << 20) ^ payload_len))
    & 0xFFFFFFFFFFFFFFFF
and for every completed message h = (h * 1000033 + (0x600D ^ stream))
    & 0xFFFFFFFFFFFFFFFF.
"""
import binascii
import random

HDR = 14
M64 = (1 << 64) - 1


def _pkt(stream, index, count, payload=b"", flags=0, **bad):
    total = bad.get("total", HDR + len(payload))
    crc = bad.get("crc", binascii.crc_hqx(payload, 0xFFFF))
    head = bytearray(b"MX")
    head += (total & 0xFFFF).to_bytes(2, "little")
    head += bytes((bad.get("hdr_len", HDR) & 0xFF, stream & 0xFF,
                   bad.get("flags", flags) & 0xFF, bad.get("reserved", 0)))
    head += (bad.get("frag_index", index) & 0xFFFF).to_bytes(2, "little")
    head += (bad.get("frag_count", count) & 0xFFFF).to_bytes(2, "little")
    head += (crc & 0xFFFF).to_bytes(2, "little")
    return bytes(head) + payload


def _build(rnd, nmsg):
    out = []
    for _ in range(nmsg):
        stream = rnd.randrange(0, 4)
        count = rnd.choice((1, 2, 3, 4))
        for k in range(count):
            last = k == count - 1
            payload = rnd.randbytes(4 * rnd.randrange(0, 120))
            flags = 0
            if payload:
                flags = 0x02
            if last:
                flags |= 0x01
            out.append(_pkt(stream, k, count, payload, flags))
        if rnd.random() < 0.1:
            out.append(_pkt(stream, 0, 1, b"", 0x00))
    return out


def _attacked(rnd, nmsg):
    """Well formed packets with six damaged ones spliced in."""
    pkts = _build(rnd, nmsg)
    good = rnd.randbytes(64)
    bad = [
        ("index-vs-count", _pkt(1, 3, 2, good, 0x02)),
        ("short-head", _pkt(2, 0, 1, good, 0x02, hdr_len=10)),
        ("len-under-min", _pkt(3, 0, 1, b"", 0x00, total=10)),
        ("payload-misalign", _pkt(0, 0, 2, rnd.randbytes(6), 0x02)),
        ("forged-crc", _pkt(2, 1, 2, good, 0x03, crc=0x5A5A)),
        ("reserved-set", _pkt(3, 0, 1, good, 0x02, reserved=7)),
    ]
    for k, (_name, p) in enumerate(bad):
        pkts.insert(min(3 + 6 * k, len(pkts)), p)
    return pkts


def streams():
    rnd = random.Random(20261223)
    out = [("empty", b"")]
    out.append(("clean", b"".join(_build(rnd, 70))))
    out.append(("attacked", b"".join(_attacked(rnd, 45))))
    out.append(("single-fragment", b"".join(
        _pkt(i % 4, 0, 1, rnd.randbytes(4 * rnd.randrange(4, 90)), 0x03)
        for i in range(40))))
    out.append(("keepalive-mix", b"".join([
        _pkt(0, 0, 1, b"", 0x00),
        _pkt(1, 0, 3, rnd.randbytes(40), 0x02),
        _pkt(1, 1, 3, rnd.randbytes(40), 0x02),
        _pkt(1, 2, 3, rnd.randbytes(40), 0x03),
        _pkt(2, 0, 2, rnd.randbytes(40), 0x02),
        _pkt(2, 1, 2, b"", 0x03),
    ])))
    edge = [
        _pkt(0, 0, 1, b"", 0x01),
        _pkt(1, 0, 1, rnd.randbytes(4), 0x03),
        _pkt(15, 0, 2, rnd.randbytes(8), 0x02),
        _pkt(15, 1, 2, rnd.randbytes(8), 0x03),
        _pkt(9, 0, 1, rnd.randbytes(65520), 0x03),
        _pkt(8, 0, 1, rnd.randbytes(65520), 0x03),
    ]
    out.append(("edge-classes", b"".join(edge)))
    return out


def timing():
    rnd = random.Random(5039)
    out = []
    for i in range(900):
        stream = i % 8
        payload = rnd.randbytes(4 * rnd.randrange(60, 320))
        out.append(_pkt(stream, 0, 1, payload, 0x03))
    out.insert(450, _pkt(3, 0, 1, rnd.randbytes(65400), 0x03))
    return b"".join(out)
