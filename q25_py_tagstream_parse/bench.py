# -*- coding: utf-8 -*-
"""Print the two metrics for TagStreamParser."""
import os
import sys
import time
import tracemalloc

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cases
from core import TagStreamParser


def run(data, step):
    inst = TagStreamParser()
    if step <= 0:
        inst.feed(data)
    else:
        for i in range(0, len(data), step):
            inst.feed(data[i:i + step])
    return inst.finish()


def main():
    data = cases.timing()
    t0 = time.perf_counter()
    run(data, 4096)
    dt = time.perf_counter() - t0
    tracemalloc.start()
    run(data, 4096)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    rate = (len(data) / 1024.0 / dt) if dt else 0.0
    print("bytes=%d seconds=%.4f KiB/s=%.1f peak_bytes=%d"
          % (len(data), dt, rate, peak))
    print("TagStreamParser: 16KB tier needs 20x of the reference, 64KB tier needs 60x")


main()
