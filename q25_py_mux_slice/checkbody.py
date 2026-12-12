# -*- coding: utf-8 -*-
"""Straightforward materialising mux reader; timing denominator only."""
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
    packets = fragments = messages = dropped = resyncs = 0
    h = INIT
    opened = [0] * 16
    counts = [0] * 16
    seen = [0] * 16
    while pos + HDR <= n:
        head = stream[pos:pos + HDR]
        total = head[2] | (head[3] << 8)
        hdr = head[4]
        st = head[5]
        flags = head[6]
        index = head[8] | (head[9] << 8)
        count = head[10] | (head[11] << 8)
        payload = total - HDR
        ok = (head[0] == 0x4D and head[1] == 0x58
              and hdr == HDR and HDR <= total <= 0xFFFF and st <= 15
              and (flags & 0xF0) == 0 and head[7] == 0
              and (payload & 3) == 0
              and ((flags & 2) and payload or not (flags & 2) and not payload)
              and count >= 1 and index < count
              and pos + total <= n)
        if not ok:
            pos += 1
            resyncs += 1
            continue
        body = stream[pos + HDR:pos + total]
        if _crc16(body) != (head[12] | (head[13] << 8)):
            dropped += 1
            pos += total
            continue
        packets += 1
        h = (h * MUL + (((st << 40) ^ (index << 20) ^ payload) & M64)) & M64
        if flags & 2:
            fragments += 1
        if index == 0:
            opened[st] = 1
            counts[st] = count
            seen[st] = 0
        if opened[st] and index == seen[st]:
            seen[st] += 1
            if flags & 1:
                if seen[st] == counts[st]:
                    messages += 1
                    h = (h * MUL + (0x600D ^ st)) & M64
                opened[st] = 0
        pos += total
    return (packets, fragments, messages, dropped, resyncs, h)
