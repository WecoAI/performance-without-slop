"""Workload for PreferredAI/cornac::_semantic_metric_scores.

Mirrors tests/cornac/eval_methods/test_semantic_id_metrics.py::
test_cce_matches_all_bucket_permutations[predicted2]: ranked Semantic-ID predictions
containing invalid and repeated IDs are compacted and scored against buckets of
different sizes for Recall@K / NDCG@K at several cutoffs.  Instead of calling the
private helper, the workload goes through the production entry point
NextItemEvaluation.evaluate(..., semantic_id_metrics=True) with a FixedSID-style
SemanticIDMixin model (same contract as the repo test model), scaled to many test
queries with a generative-retrieval sized beam of multi-level Semantic IDs.
"""
import math
import random
import warnings

import numpy as np

TARGET_MODULES = ["cornac.eval_methods.next_item_evaluation"]   # diagnostic only

N_USERS = 40
N_TRAIN_ITEMS = 300
N_UNKNOWN_ITEMS = 20
N_TEST_SESSIONS = 500
SID_LEN = 4
BEAM = 50


def setup():
    global NextItemEvaluation, Recall, NDCG, FixedSID
    from cornac.eval_methods import NextItemEvaluation
    from cornac.metrics import Recall, NDCG
    from cornac.models import NextItemRecommender, SemanticIDMixin

    class FixedSID(NextItemRecommender, SemanticIDMixin):
        """Repo test model contract, with history-dependent beams prepared up front."""

        def __init__(self, codes, beams, scores):
            super().__init__("FixedSID")
            self.codes = np.asarray(codes, dtype="int64").reshape(-1, SID_LEN)
            self.beams = [np.asarray(b, dtype="int64").reshape(-1, SID_LEN) for b in beams]
            self.scores = np.asarray(scores, dtype="float64")
            self.calls = 0

        def semantic_id_catalog(self):
            return self.codes

        def _score_with_semantic_ids(self, user_idx, history_items, **kwargs):
            self.calls += 1
            last = int(history_items[-1])
            return self.scores, self.beams[(last * 7 + len(history_items)) % len(self.beams)]

        def score(self, user_idx, history_items, **kwargs):
            return self._score_with_semantic_ids(user_idx, history_items, **kwargs)[0]

    globals()["FixedSID"] = FixedSID
    run(make_inputs(0, split="dev"))


def _make_data(r):
    train, test = [], []
    t = 0
    for i in range(N_TRAIN_ITEMS):          # every train item is known, index k for "i{k}"
        train.append(("u0", "trall", f"i{i}", t))
        t += 1
    for u in range(N_USERS):
        for s in range(2):
            for _ in range(r.randint(2, 6)):
                train.append((f"u{u}", f"tr{u}_{s}", f"i{r.randrange(N_TRAIN_ITEMS)}", t))
                t += 1
    for s in range(N_TEST_SESSIONS):
        u = r.randrange(N_USERS)
        for _ in range(r.choice([1, 2, 2, 3, 4, 5])):
            if r.random() < 0.05:
                item = f"x{r.randrange(N_UNKNOWN_ITEMS)}"
            else:
                item = f"i{r.randrange(N_TRAIN_ITEMS)}"
            test.append((f"u{u}", f"te{s}", item, t))
            t += 1
    return train, test


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    train, test = _make_data(r)
    ev = NextItemEvaluation.from_splits(train, test, fmt="USIT", mode="next", semantic_id_metrics=True)
    total = ev.total_items
    # multi-level IDs; buckets of size 1..4 as in the repo test's groups of 2/1/3 items
    sids = []
    while len(sids) < total:
        sid = tuple(r.randrange(16) for _ in range(SID_LEN - 1)) + (0,)
        sids.extend([sid] * min(r.choice([1, 1, 1, 2, 2, 3, 4]), total - len(sids)))
    r.shuffle(sids)
    distinct = sorted(set(sids))
    beams = []
    for b in range(64):
        n = BEAM if b % 8 else r.choice([0, 3, 7])      # a few short / empty beams
        beam = []
        for _ in range(n):
            x = r.random()
            if x < 0.10:
                beam.append(tuple(r.randrange(16) for _ in range(SID_LEN - 1)) + (9,))  # invalid ID
            elif x < 0.25 and beam:
                beam.append(r.choice(beam))                                              # repeated ID
            else:
                beam.append(r.choice(distinct))
        beams.append(beam)
    scores = [r.random() for _ in range(total)]
    return {"ev": ev, "codes": sids, "beams": beams, "scores": scores}


def run(inputs):
    ev = inputs["ev"]
    outs = []
    for user_based in (False, True):
        model = FixedSID(inputs["codes"], inputs["beams"], inputs["scores"])
        metrics = [Recall(1), NDCG(5), Recall(10), NDCG(10), Recall(20), NDCG(20)]
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                result, val = ev.evaluate(model, metrics, user_based)
            except Exception as exc:  # captured as an observable result
                outs.append(("exc", type(exc).__name__, str(exc)))
                continue
        outs.append((result, val, [(w.category.__name__, str(w.message)) for w in caught], model.calls))
    return outs


def _num(v):
    if isinstance(v, (float, np.floating)):
        f = float(v)
        return ["nan" if math.isnan(f) else repr(f), type(v).__name__]
    if isinstance(v, (int, np.integer)):
        return [int(v), type(v).__name__]
    return [repr(v), type(v).__name__]


def normalize(outs):
    return [_normalize_one(o) for o in outs]


def _normalize_one(out):
    if out[0] == "exc":
        return list(out)
    result, val, caught, calls = out
    avg = [[k, _num(v)] for k, v in result.metric_avg_results.items()
           if k not in ("Train (s)", "Test (s)")]
    user = []
    for k, d in result.metric_user_results.items():
        user.append([k, type(d).__name__,
                     [[_num(uk), [_num(x) for x in vs]] for uk, vs in d.items()]])
    return {
        "type": type(result).__name__,
        "model_name": result.model_name,
        "avg_keys": list(result.metric_avg_results.keys()),
        "avg": avg,
        "user": user,
        "val": None if val is None else repr(val),
        "warnings": caught,
        "calls": calls,
    }
