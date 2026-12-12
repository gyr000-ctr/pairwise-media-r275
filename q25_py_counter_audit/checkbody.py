# -*- coding: utf-8 -*-
"""Straightforward materialising audit; timing denominator only."""
import time

HDR = 14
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
    applied = dups = conflicts = dropped = 0
    weighted = max_abs = 0
    h = INIT
    seen = [0] * 8
    last_seq = [0] * 8
    last_w = [0] * 8
    last_v = [0] * 8
    while pos + HDR <= n:
        head = stream[pos:pos + HDR]
        total = head[2] | (head[3] << 8)
        ver = head[4]
        shard = head[5]
        note = head[12] | (head[13] << 8)
        seq = head[6] | (head[7] << 8)
        weight = head[8] | (head[9] << 8)
        plen = 4 + note
        pad = (-(HDR + plen)) % 4
        ok = (head[0] == 0x51 and head[1] == 0x4C
              and HDR + 4 <= total <= 0xFFFF and ver == 1 and shard <= 7
              and total == HDR + plen + pad
              and pos + total <= n)
        if not ok:
            pos += 1
            continue
        area = stream[pos + HDR:pos + HDR + plen]
        if _crc16(area) != (head[10] | (head[11] << 8)):
            dropped += 1
            pos += total
            continue
        value = int.from_bytes(area[0:4], "little", signed=True)
        if seen[shard] and last_seq[shard] == seq:
            if last_w[shard] == weight and last_v[shard] == value:
                dups += 1
            else:
                conflicts += 1
        else:
            applied += 1
            seen[shard] = 1
            last_seq[shard] = seq
            last_w[shard] = weight
            last_v[shard] = value
            weighted += weight * value
            mag = value if value >= 0 else -value
            if mag > max_abs:
                max_abs = mag
            h = (h * MUL + ((shard << 48) ^ (seq << 32)
                            ^ (value & 0xFFFFFFFF))) & M64
        pos += total
    return (applied, dups, conflicts, dropped, weighted & M64, max_abs, h)
