"""SQLite denial/retry-after workload plus offset and state regression cases.

The large case models a full million-request daily quota (11.6 requests/sec),
using the put/waiting entry points exercised by the native bucket tests.
Fixture population is outside timing. Three denied puts per sample.
"""
import random
import sqlite3

TARGET_MODULES = ['pyrate_limiter.buckets.sqlite_bucket']
BASE = 1_700_000_000_000
ROWS = 1_000_000


def setup():
    global SQLiteBucket, Rate, RateItem, large
    from pyrate_limiter import SQLiteBucket, Rate, RateItem
    large = bucket('daily-log', range(BASE, BASE + ROWS), ROWS)


def bucket(table, stamps, limit):
    conn = sqlite3.connect(':memory:')
    conn.execute(f'CREATE TABLE "{table}" (name VARCHAR, item_timestamp INTEGER)')
    conn.execute(f'CREATE INDEX "idx-{table}" ON "{table}" (item_timestamp)')
    conn.executemany(f'INSERT INTO "{table}" VALUES (?, ?)', (("user's-key", t) for t in stamps))
    conn.commit()
    return SQLiteBucket([Rate(limit, 86_400_000)], conn, table)


def make_inputs(seed, split='dev'):
    rng = random.Random(seed)
    stamps = [BASE + rng.randrange(30) for _ in range(31)]
    rng.shuffle(stamps)
    return stamps


def capture(fn):
    try:
        return ('value', fn())
    except Exception as e:
        return ('exception', type(e).__module__, type(e).__qualname__, str(e))


def run(inputs):
    out = []
    for weight in (1, 2, 7):
        item = RateItem("user's-key", BASE + ROWS, weight)
        out.append((large.put(item), large.waiting(item), large.failing_rate.limit,
                    large._last_wait, large.count()))
    small = bucket('small-log', inputs, len(inputs))
    empty = bucket('empty-log', [], 1)
    try:
        for b in (small, empty):
            out.append([capture(lambda b=b, offset=i: b._peek_timestamp(offset))
                        for i in (-2, -1, 0, 1, 15, 29, 30, 31, 35)])
        item = RateItem('denied', BASE+31, 3)
        out.append((small.put(item), small.waiting(item), small._last_wait))
        small.conn.execute('DELETE FROM "small-log" WHERE rowid % 3 = 0')
        small.conn.commit()
        out.append([small._peek_timestamp(i) for i in (0, 10, 20, 21)])
        small.put(RateItem('new', BASE+32, 2))
        out.append([small._peek_timestamp(i) for i in (0, 1, 2, 20, 22, 23)])
        out.append(small.conn.execute('SELECT name, item_timestamp FROM "small-log" ORDER BY rowid').fetchall())
    finally:
        small.close()
        empty.close()
    return out


def normalize(out):
    def typed(value):
        if isinstance(value, (list, tuple)):
            return [type(value).__name__, [typed(v) for v in value]]
        return [type(value).__name__, value]
    return typed(out)
