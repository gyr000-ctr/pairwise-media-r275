"""Multiplexed fragment parser over a chunked byte stream.

Return the six counters described by the corpus contract.  The stream arrives
in chunks of arbitrary size, so a packet may be split anywhere.
"""


class MuxSliceParser:
    def __init__(self):
        raise NotImplementedError

    def feed(self, chunk):
        raise NotImplementedError

    def finish(self):
        raise NotImplementedError
