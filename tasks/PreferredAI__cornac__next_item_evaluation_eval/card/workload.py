"""Workload for PreferredAI/cornac::NextItemEvaluation.eval.

Mirrors tests/cornac/eval_methods/test_semantic_id_metrics.py::
test_semantic_views_require_explicit_opt_in[FixedSID-omitted-evaluate]:
a FixedSID-style SemanticIDMixin next-item model evaluated through
NextItemEvaluation.from_splits(..., fmt="USIT").evaluate(model, [Recall(1)], False)
with semantic_id_metrics omitted (ordinary metrics only + "disabled" warning).
The data is scaled up (many users/sessions/items, some unknown test items) so the
per-query evaluation loop reached from NextItemEvaluation.eval dominates.

One run makes three evaluate calls. Each call gets its own dataset, model and metric
objects, built from different data, so nothing kept from one call can serve another.
The first call is the repo test's configuration ([Recall(1)], session-averaged). The
others use other metric types and cutoffs ([NDCG(10)] user-averaged, [NCRR(5)]
session-averaged), so a branch for one metric at one cutoff covers only part of the
measured work.
"""
import gc
import math
import random
import warnings

import numpy as np

TARGET_MODULES = ["cornac.eval_methods.next_item_evaluation"]   # diagnostic only

N_USERS = 60
N_TRAIN_ITEMS = 400
N_UNKNOWN_ITEMS = 40
N_TEST_SESSIONS = 1200


def setup():
    global NextItemEvaluation, NextItemRecommender, SemanticIDMixin, Recall, NDCG, NCRR, FixedSID
    from cornac.eval_methods import NextItemEvaluation
    from cornac.metrics import Recall, NDCG, NCRR
    from cornac.models import NextItemRecommender, SemanticIDMixin

    class FixedSID(NextItemRecommender, SemanticIDMixin):
        """Same contract as the repo test model, with history-dependent scores."""

        def __init__(self, codes, predicted, scores):
            super().__init__("FixedSID")
            self.codes = np.asarray(codes, dtype="int64").reshape(-1, 1)
            # scores must cover exactly total_items (known + unknown test items)
            self.predicted = np.asarray(predicted, dtype="int64").reshape(-1, 1)
            self.scores = np.asarray(scores, dtype="float64")
            self.calls = 0

        def semantic_id_catalog(self):
            return self.codes

        def _score_with_semantic_ids(self, user_idx, history_items, **kwargs):
            self.calls += 1
            scores = self.scores[: self.total_items].copy()
            scores[(int(history_items[-1]) + 1) % len(scores)] += 1.0 + 0.01 * (int(user_idx) % 3)
            return scores, self.predicted.copy()

        def score(self, user_idx, history_items, **kwargs):
            return self._score_with_semantic_ids(user_idx, history_items, **kwargs)[0]

    globals()["FixedSID"] = FixedSID
    run(make_inputs(0, split="dev"))


def _make_data(r):
    train, test = [], []
    t = 0
    # every train item is known, mapped to index k for item "i{k}"
    for i in range(N_TRAIN_ITEMS):
        train.append(("u0", "trall", f"i{i}", t))
        t += 1
    for u in range(N_USERS):
        for s in range(3):
            for _ in range(r.randint(2, 8)):
                train.append((f"u{u}", f"tr{u}_{s}", f"i{r.randrange(N_TRAIN_ITEMS)}", t))
                t += 1
    for s in range(N_TEST_SESSIONS):
        u = r.randrange(N_USERS)
        n = r.choice([1, 2, 2, 3, 4, 5, 6])
        prev = None
        for _ in range(n):
            if r.random() < 0.08:
                item = f"x{r.randrange(N_UNKNOWN_ITEMS)}"
            elif prev is not None and r.random() < 0.3:
                item = f"i{(prev + 1) % N_TRAIN_ITEMS}"   # sequential pattern the model can hit
            else:
                item = f"i{r.randrange(N_TRAIN_ITEMS)}"
            prev = int(item[1:]) if item[0] == "i" else None
            test.append((f"u{u}", f"te{s}", item, t))
            t += 1
    return train, test


# (metric class, cutoff, user_based) for each evaluate call of one run
CALLS = (
    ("Recall", 1, False),   # the repo test: Recall@1, session-averaged
    ("NDCG", 10, True),     # another metric type and cutoff, user-averaged
    ("NCRR", 5, False),     # a third metric type and cutoff, session-averaged
)


def _make_case(r):
    """One evaluation method plus the model parameters that fit its item count."""
    train, test = _make_data(r)
    ev = NextItemEvaluation.from_splits(train, test, fmt="USIT")
    total = ev.total_items
    codes = [r.randrange(total // 3) for _ in range(total)]
    predicted = [r.randrange(total // 3) for _ in range(12)]
    scores = [r.random() for _ in range(total)]
    return {"ev": ev, "codes": codes, "predicted": predicted, "scores": scores}


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    # one independent case per evaluate call (built here, outside the timed region)
    cases = [_make_case(r) for _ in CALLS]
    # Building the cases leaves a full garbage collection pending. Do it here, so it does
    # not fall into the timed region of some samples and not of others.
    gc.collect()
    return {"cases": cases}


def run(inputs):
    metric_classes = {"Recall": Recall, "NDCG": NDCG, "NCRR": NCRR}
    outs = []
    for case, (metric_name, k, user_based) in zip(inputs["cases"], CALLS):
        model = FixedSID(case["codes"], case["predicted"], case["scores"])
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            result, val = case["ev"].evaluate(model, [metric_classes[metric_name](k=k)], user_based)
        outs.append((result, val, [(w.category.__name__, str(w.message)) for w in caught], model.calls))
    return outs


def _num(v):
    if isinstance(v, (float, np.floating)):
        f = float(v)
        if math.isnan(f):
            return ["nan", type(v).__name__]
        return [repr(f), type(v).__name__]
    if isinstance(v, (int, np.integer)):
        return [int(v), type(v).__name__]
    return [repr(v), type(v).__name__]


def normalize(outs):
    return [_normalize_one(o) for o in outs]


def _normalize_one(out):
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
