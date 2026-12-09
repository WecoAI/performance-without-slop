"""Throughput of GCRA / TokenBucket admission decisions (vutran1710/PyrateLimiter#328).

A rate limiter's hot path is `GCRA.step(rates, state, now, weight)`, called once per request. The workload replays
40 request streams of 2500 requests each (100000 decisions per rep) through `GCRA` and `TokenBucket`: full bursts,
steady traffic, idle gaps, weights above the burst, and 10% of streams with two stacked rates. Every decision
(admitted or retry-after) and the final state are checked. Metric: decisions per second after one untimed warm-up
rep (higher is better).
"""
import hashlib
import random

TARGET_MODULES = ["pyrate_limiter.abstracts.algorithm"]
N_STREAMS, N_EVENTS = 40, 2500


def setup():
    global GCRA, TokenBucket, Rate, Duration
    from pyrate_limiter.abstracts.algorithm import GCRA, TokenBucket
    from pyrate_limiter.abstracts.rate import Duration, Rate


def make_inputs(seed):
    rng = random.Random(seed)
    streams = []
    for s in range(N_STREAMS):
        limit = rng.choice([3, 5, 10, 50, 100, 1000, 7])
        interval = rng.choice([Duration.SECOND, Duration.MINUTE, 250, 1000, 3])
        burst = rng.choice([None, 1, limit, limit * 2 if limit < 500 else limit])
        rates = [Rate(limit, interval, burst)]
        if s % 10 == 9:
            rates.append(Rate(limit * 10, Duration.HOUR))
        now = 1_731_000_000_000 + rng.randrange(10**6)
        events = []
        for _ in range(N_EVENTS):
            r = rng.random()
            now += 0 if r < 0.4 else (rng.randrange(1, 5) if r < 0.9 else rng.randrange(100, 5000))
            w = 1 if rng.random() < 0.9 else rng.randrange(1, (rates[0].burst or limit) + 3)
            events.append((now, w))
        streams.append((s % 2, rates, events))
    return streams


def run(streams):
    out = []
    for alg_id, rates, events in streams:
        alg = GCRA() if alg_id == 0 else TokenBucket()
        state = alg.initial(rates)
        admitted = 0
        h = 0
        for now, w in events:
            state, d = alg.step(rates, state, now, w)
            if d.failing_rate is None:
                admitted += 1
                code = 0
            else:
                code = (rates.index(d.failing_rate) + 1) * 1_000_003 + (d.retry_after_ms if d.retry_after_ms is not None else -7)
            h = (h * 1_000_000_007 + code + 1) % (1 << 61)
        out.append((admitted, h, [int(x) for x in state], alg.consumed(rates, state, events[-1][0])))
    return out


def normalize(out):
    return [list(o) for o in out]
