"""Workload for coding-kitties/investing-algorithm-framework::BacktestHistory.__init__.

Mirrors tests/infrastructure/services/test_backtest_service.py::TestGetCheckpoints::
test_get_checkpoints_identifies_missing_algorithms: BacktestService.get_checkpoints
loads checkpointed Backtest bundles from the repo's test resources, which builds a
disk-backed BacktestHistory for every run's snapshots/trades/orders and every
metrics time series. The store is narrowed to one checkpointed algorithm per call
(chosen by seed) so a sample stays around one second.
"""
import gc
import hashlib
import json
import os
import random
import tempfile
import struct
from datetime import datetime, timezone

TARGET_MODULES = ["investing_algorithm_framework.domain.backtesting.history"]   # diagnostic only

# Read-only fixture data from the pristine baseline tree.
import os as _os
from pathlib import Path as _Path


def _pristine_root(legacy):
    # 23 Nov 2026 path fix: the card named an absolute baseline path. Use, in order, that path if it exists,
    # the pristine baseline next to the tree under test (<root>/<slug>/{baseline,candidate}), or the tree under test.
    if _os.path.isdir(legacy):
        return _Path(legacy)
    tree = _Path(_os.environ.get("PERFORMBENCH_TREE", "."))
    sib = tree.parent / "baseline"
    return sib if sib.is_dir() else tree


RESOURCES = str(_pristine_root("cache/targets/coding-kitties__investing-algorithm-framework__history___init/"
                               "baseline") / "tests/resources/backtest_reports_for_testing")
ALGORITHMS = ["3cccceb1", "47293173", "cb76aaeb", "7663c4cd"]
REQUESTED = ["0aa37205", "e8c2060c"]
_STORES = {}


def setup():
    global BacktestService, BacktestDateRange, DATE_RANGE
    from investing_algorithm_framework import BacktestDateRange
    from investing_algorithm_framework.infrastructure import BacktestService
    DATE_RANGE = BacktestDateRange(
        start_date=datetime(2022, 12, 3, tzinfo=timezone.utc),
        end_date=datetime(2025, 12, 2, tzinfo=timezone.utc),
    )
    key = f"{DATE_RANGE.start_date.isoformat()}_{DATE_RANGE.end_date.isoformat()}"
    with open(os.path.join(RESOURCES, "checkpoints.json")) as f:
        checkpoints = json.load(f)
    root = tempfile.mkdtemp(prefix="pb_iaf_")
    for algo in ALGORITHMS:
        assert algo in checkpoints[key]
        store = os.path.join(root, algo)
        os.makedirs(store)
        os.symlink(os.path.join(RESOURCES, algo), os.path.join(store, algo))
        with open(os.path.join(store, "checkpoints.json"), "w") as f:
            json.dump({key: [algo]}, f)
        _STORES[algo] = store
    run(make_inputs(0, split="dev"))              # warm caches outside the timed region


def make_inputs(seed, split="dev"):
    gc.collect()                                  # untimed: settle garbage from earlier samples
    r = random.Random(seed if split == "dev" else seed + 100_000)
    return {"storage_directory": _STORES[r.choice(ALGORITHMS)], "algorithm_ids": list(REQUESTED)}


def run(inputs):
    return BacktestService.get_checkpoints(
        algorithm_ids=inputs["algorithm_ids"],
        backtest_date_range=DATE_RANGE,
        storage_directory=inputs["storage_directory"],
    )


def _jsonable(value):
    """Type-tag keys as well as values; retain insertion/sequence order."""
    tag = f"{type(value).__module__}.{type(value).__qualname__}"
    if isinstance(value, dict):
        return [tag, [[_jsonable(k), _jsonable(v)] for k, v in value.items()]]
    if isinstance(value, (list, tuple)):
        return [tag, [_jsonable(v) for v in value]]
    if isinstance(value, (set, frozenset)):
        return [tag, sorted((_jsonable(v) for v in value), key=repr)]
    if value is None or isinstance(value, (bool, int, str)):
        return [tag, value]
    if isinstance(value, float):
        # IEEE bytes distinguish signed zero, infinities and NaN payloads too.
        return [tag, struct.pack('!d', value).hex()]
    return [tag, repr(value)]


def _digest(value):
    """Compact exact semantic evidence, avoiding large retained JSON trees."""
    return hashlib.sha256(json.dumps(
        _jsonable(value), ensure_ascii=True, separators=(',', ':'),
    ).encode('ascii')).hexdigest()


def _record(record):
    return [f"{type(record).__module__}.{type(record).__qualname__}",
            record.to_dict() if hasattr(record, 'to_dict') else record]


def _history(h):
    """Every record of a BacktestHistory, plus the container's own observable state."""
    records = hashlib.sha256()
    for record in h:
        # Fixed-width digests preserve record boundaries and iteration order.
        records.update(bytes.fromhex(_digest(_record(record))))
    out = {"type": type(h).__name__, "len": len(h), "repr": repr(h),
           "model": getattr(getattr(h, "_model", None), "__name__", None),
           "records_sha256": records.hexdigest()}
    if len(h):
        out["first"] = _jsonable(h[0].to_dict() if hasattr(h[0], "to_dict") else h[0])
        out["last"] = _jsonable(h[-1].to_dict() if hasattr(h[-1], "to_dict") else h[-1])
        out["slice_len"] = len(h[1::3])
    return out


def _histories(obj):
    from investing_algorithm_framework.domain.backtesting.history import BacktestHistory
    out = {}
    for name in sorted(vars(obj)):
        value = getattr(obj, name)
        if isinstance(value, BacktestHistory):
            out[name] = _history(value)
    return out


def normalize(out):
    # The transient canonical trees are acyclic. Avoid GC scheduling differences
    # during comparison; make_inputs collects between samples on both trees.
    enabled = gc.isenabled()
    gc.disable()
    try:
        return _normalize(out)
    finally:
        if enabled:
            gc.enable()


def _normalize(out):
    checkpointed, backtests, missing = out
    result = {"type": type(out).__name__,
              "checkpointed": _jsonable(checkpointed), "missing": _jsonable(missing),
              "backtests_type": type(backtests).__name__, "backtests": []}
    for bt in backtests:
        entry = {"type": type(bt).__name__, "algorithm_id": bt.algorithm_id,
                 "dict_sha256": _digest(bt.to_dict()), "runs": [], "metrics": []}
        for r in bt.get_all_backtest_runs():
            entry["runs"].append(_histories(r))
        for m in bt.get_all_backtest_metrics():
            entry["metrics"].append(_histories(m))
        result["backtests"].append(entry)
    return result
