"""One deterministic global sample order, independent of world size."""
import hashlib


def ordered(rows, batch, steps, seed):
    if len(rows) != 4096:
        raise ValueError('unexpected sample pool')
    if (batch, steps) == (32, 96):
        # Retain the short throughput/continuation control's exact input prefix.
        return rows[:steps * batch]
    if (batch, steps) != (128, 64):
        raise ValueError('unsupported experiment size')
    # The capped selection pool ends in consecutive positive pairs. Reshuffle
    # the complete balanced pool for each epoch before splitting across ranks.
    def shuffled(epoch):
        return sorted(rows, key=lambda r: hashlib.sha256(f'{seed}/{epoch}/{r[0]}'.encode()).digest())

    return shuffled(0) + shuffled(1)


def partition(rows, batch, rank, world):
    if not 0 <= rank < world or batch % world or len(rows) % batch:
        raise ValueError('incomplete global batch')
    local = batch // world
    return [row for i, row in enumerate(rows) if i % batch // local == rank]
