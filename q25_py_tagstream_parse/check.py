# -*- coding: utf-8 -*-
"""Acceptance: behaviour against the packed reference plus two budget tiers."""
import base64
import os
import struct
import tracemalloc
from concurrent.futures import ThreadPoolExecutor

import cases
from core import TagStreamParser

HERE = os.path.dirname(os.path.abspath(__file__))
STRICT_BYTES = 16 * 1024
RELAX_BYTES = 64 * 1024
STRICT_RATIO = 20
RELAX_RATIO = 60


def _gold():
    with open(os.path.join(HERE, "assets", "gold.b64"), "r", encoding="ascii") as f:
        raw = base64.b64decode(f.read().strip())
    n = int.from_bytes(raw[0:4], "little")
    rows, pos = [], 4
    for _ in range(n):
        k = raw[pos]
        pos += 1
        rows.append(struct.unpack_from("<%dQ" % k, raw, pos))
        pos += 8 * k
    return rows


def _run(data, step):
    inst = TagStreamParser()
    if step <= 0:
        inst.feed(data)
    else:
        for i in range(0, len(data), step):
            inst.feed(data[i:i + step])
    return tuple(int(v) for v in inst.finish())

BASE = __import__("checkbody")


def main():
    gold = _gold()
    streams = cases.streams()
    if len(streams) != len(gold):
        print("FAIL corpus/gold size mismatch")
        return 1
    for (name, data), exp in zip(streams, gold):
        got = _run(data, 0)
        if got != exp:
            print("FAIL %s whole: %r != %r" % (name, got, exp))
            return 1
    print("behaviour: %d corpora match the reference" % len(streams))

    for step in (1, 5, 128, 4096, 65536):
        for (name, data), exp in zip(streams, gold):
            got = _run(data, step)
            if got != exp:
                print("FAIL %s split %d: %r != %r" % (name, step, got, exp))
                return 1
    print("split invariance: 5 granularities ok")

    big = cases.timing()
    part = len(big) // 8
    shards = [big[k * part:(k + 1) * part] for k in range(8)]
    seq = [_run(s, 13) for s in shards]
    with ThreadPoolExecutor(max_workers=8) as ex:
        par = list(ex.map(lambda s: _run(s, 17), shards))
    if seq != par:
        print("FAIL eight threads disagree with the sequential pass")
        return 1
    print("eight threads: identical to sequential")

    base = BASE.naive(big)
    if base != _run(big, 4096):
        print("FAIL the denominator disagrees with the implementation")
        return 1
    base_t = min(BASE.timeit(lambda: BASE.naive(big), 1) for _ in range(2))
    run_t = min(BASE.timeit(lambda: _run(big, 4096), 3) for _ in range(2))
    ratio = base_t / run_t if run_t else 0.0

    tracemalloc.start()
    _run(big, 4096)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()

    print("peak resident: %d bytes, throughput ratio: %.1fx" % (peak, ratio))
    if peak <= STRICT_BYTES:
        if ratio < STRICT_RATIO:
            print("FAIL strict tier needs %.0fx, got %.1fx" % (STRICT_RATIO, ratio))
            return 1
    elif peak <= RELAX_BYTES:
        if ratio < RELAX_RATIO:
            print("FAIL relaxed tier needs %.0fx, got %.1fx" % (RELAX_RATIO, ratio))
            return 1
    else:
        print("FAIL peak resident %d over budget" % peak)
        return 1
    print("PASS q25_py_tagstream_parse")
    return 0


raise SystemExit(main())
