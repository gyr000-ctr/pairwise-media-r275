# -*- coding: utf-8 -*-
"""Straightforward materialising block reader; timing denominator only."""
import time

M64 = (1 << 64) - 1
INIT = 0x9E3779B97F4A7C15
MUL = 1000033


def timeit(fn, repeat):
    best = 1e9
    for _ in range(repeat):
        t0 = time.perf_counter()
        fn()
        dt = time.perf_counter() - t0
        if dt < best:
            best = dt
    return best


def _crc16(data):
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def naive(stream):
    pos = 0
    n = len(stream)
    blocks = payload_bytes = trailer_bytes = dropped = resyncs = 0
    h = INIT
    while pos < n:
        if stream[pos] != 0x02:
            pos += 1
            resyncs += 1
            continue
        if pos + 3 > n:
            break
        kind = stream[pos + 1]
        hdr = stream[pos + 2]
        if kind & 0xF0:
            pos += 1
            resyncs += 1
            continue
        j = pos + 3
        val = 0
        shift = 0
        vlen = 0
        ended = False
        while j < n:
            b = stream[j]
            val |= (b & 0x7F) << shift
            shift += 7
            j += 1
            if not (b & 0x80):
                vlen = j - (pos + 3)
                ended = True
                break
            if j - (pos + 3) >= 3:
                break
        if not ended:
            pos += 1
            resyncs += 1
            continue
        if vlen > 1 and stream[j - 1] == 0:
            pos += 1
            resyncs += 1
            continue
        if val > 0xFFFF or hdr != 3 + vlen or ((kind & 0x02) and val != 6):
            pos += 1
            resyncs += 1
            continue
        q = j + val
        tlen = 0
        if kind & 1:
            if q >= n:
                break
            tlen = stream[q]
            q += 1 + tlen
        if q + 3 > n:
            break
        payload = stream[j:j + val]
        want = stream[q] | (stream[q + 1] << 8)
        end = stream[q + 2]
        if _crc16(payload) == want and end == 0x03:
            blocks += 1
            payload_bytes += val
            trailer_bytes += tlen
            h = (h * MUL + (((kind << 40) ^ (val << 24) ^ want) & M64)) & M64
        else:
            dropped += 1
        pos = q + 3
    return (blocks, payload_bytes, trailer_bytes, dropped, resyncs, h)
