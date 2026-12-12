"""Shard sample audit over a chunked byte stream.

Return the seven counters described by the corpus contract.  The stream arrives
in chunks of arbitrary size, so a record may be split anywhere, and the same
sample may be delivered more than once.
"""


class CounterAudit:
    def __init__(self):
        raise NotImplementedError

    def feed(self, chunk):
        raise NotImplementedError

    def finish(self):
        raise NotImplementedError
