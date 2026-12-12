# -*- coding: utf-8 -*-
"""Straightforward materialising reader; timing denominator only."""
import time

HDR = 18
REC = 10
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
    envs = updates = resyncs = 0
    sum_all = sum_abs = max_abs = 0
    h = INIT
    while pos + HDR <= n:
        head = stream[pos:pos + HDR]
        env_len = head[2] | (head[3] << 8)
        kind = head[4]
        hdr = head[5]
        count = head[6] | (head[7] << 8)
        plen = head[14] | (head[15] << 8)
        tlen = head[16] | (head[17] << 8)
        body = REC * count
        pad = (-(HDR + body + plen + tlen)) % 4
        ok = (head[0] == 0x47 and head[1] == 0x42
              and HDR <= env_len <= 0xFFFF and hdr == HDR
              and (kind & 0xF8) == 0
              and ((kind & 1) or tlen == 0)
              and env_len == HDR + body + plen + tlen + pad
              and pos + env_len <= n)
        if not ok:
            pos += 1
            resyncs += 1
            continue
        area = stream[pos + HDR:pos + HDR + body + plen]
        if _crc16(area) != (head[12] | (head[13] << 8)):
            pos += env_len
            continue
        envs += 1
        updates += count
        for k in range(count):
            rec = stream[pos + HDR + k * REC:pos + HDR + (k + 1) * REC]
            key = rec[0] | (rec[1] << 8)
            delta = int.from_bytes(rec[2:10], "little", signed=True)
            h = (h * MUL + ((key << 40) ^ (delta & M64))) & M64
            sum_all += delta
            mag = delta if delta >= 0 else -delta
            sum_abs += mag
            if mag > max_abs:
                max_abs = mag
        pos += env_len
    return (envs, updates, sum_all & M64, sum_abs & M64, max_abs, resyncs, h)
