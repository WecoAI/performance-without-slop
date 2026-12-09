"""Backtest construction: upstream float auxiliary benchmark plus dtype neighbors."""
import gc
import hashlib
import json
import warnings

TARGET_MODULES = ["bt.backtest"]


def setup():
    global bt, np, pd
    import bt
    import numpy as np
    import pandas as pd
    warm_inputs = make_inputs(0)
    # Prime allocations for a complete retained batch, as used by the evaluator.
    for _ in range(2):
        warm_results = [run(warm_inputs) for _ in range(12)]
        del warm_results
    del warm_inputs
    # Strategy templates contain cycles. Collect between samples, outside timing,
    # so normalization allocations do not trigger unpredictable timed collections.
    gc.collect()
    gc.disable()


def make_inputs(seed):
    gc.collect()
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2020-01-01", periods=252)
    prices = pd.DataFrame(100.0, index=dates, columns=["asset"])
    signals = pd.DataFrame(0.25, index=dates, columns=[f"signal_{i}" for i in range(2000)])
    # Retain the benchmark shape and float dtype, varying some observations per seed.
    signals.iloc[rng.integers(0, 252, 8), rng.integers(0, 2000, 8)] = rng.normal(size=(8, 8))
    signals.iloc[2, 3] = np.nan
    cases = [(bt.Strategy("signals"), prices, {"signals": signals})] * 4

    dates = pd.date_range("2020-03-07", periods=5, tz="America/New_York", name="dates")
    if seed % 2:
        dates = dates.take([0, 0, 1, 3, 4])
    values = [
        ("int64", [0, 1, -1, 2**53, -(2**53)]),
        ("int64", [2**53 + 1, -(2**63), -(2**63) + 1, 2**63 - 1, 0]),
        ("uint64", [0, 2**53 + 1, 2**64 - 1, 2**64 - 2, 2]),
        ("int64", [2**54, 2**54 + 4, -(2**54), -(2**54) - 4, 0]),
        ("Int64", [2**53 + 1, pd.NA, 0, -1, 2**63 - 1]),
        ("UInt64", [2**64 - 1, pd.NA, 0, 1, 2**53 + 1]),
        ("boolean", [True, pd.NA, False, True, False]),
        ("bool", [True, False, True, False, True]),
        ("float32", [1.25, np.nan, np.inf, -np.inf, -0.0]),
        ("float64", [rng.normal(), np.nan, np.inf, -np.inf, -0.0]),
        ("Float64", [1.25, pd.NA, np.inf, -np.inf, 0]),
        ("object", ["a", None, 3, False, "z"]),
        ("string", ["a", pd.NA, "b", "c", "d"]),
        ("category", ["a", "b", None, "a", "b"]),
        ("datetime64[ns]", [pd.Timestamp("2020-01-01"), pd.NaT, pd.Timestamp("2020-01-03"), pd.NaT, pd.Timestamp("2021-01-01")]),
        ("complex128", [1+2j, complex("nan"), 3+4j, 0j, -1j]),
    ]
    columns = [pd.Series(v, index=dates, dtype=d, name=f"c{i}") for i, (d, v) in enumerate(values)]
    mixed = pd.concat(columns, axis=1)
    mixed.columns = pd.Index([f"duplicate_{i // 2}" for i in range(len(columns))], name="observations")
    mixed.attrs = {"source": "dtype-neighbors", "seed": int(seed)}
    series = columns[seed % len(columns)].copy()
    series.name = ("series", seed % 3)
    series.attrs = {"units": "observations"}
    neighbor_prices = pd.DataFrame(100.0, index=dates, columns=["asset"])
    aux = {"mixed": mixed, "series": series, "empty_columns": pd.DataFrame(index=dates),
           "unaligned": series.iloc[1:], "state": {"seed": int(seed)}}
    cases.append((bt.Strategy("neighbors"), neighbor_prices, aux))
    # Exercise the production validation/exception contract too.
    invalid_prices = neighbor_prices.iloc[::-1] if seed % 2 else neighbor_prices.iloc[:0]
    cases.append((bt.Strategy("invalid"), invalid_prices, {"series": series}))
    return cases


def run(inputs):
    results = []
    for strategy, prices, auxiliary in inputs:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                result = bt.Backtest(strategy, prices, additional_data=auxiliary)
                outcome = ("ok", result)
            except Exception as exc:
                outcome = ("error", type(exc).__module__, type(exc).__qualname__, str(exc))
        results.append((outcome, prices, auxiliary, [(type(w.message).__module__, type(w.message).__qualname__, str(w.message)) for w in caught]))
    return results


def typename(value):
    return type(value).__module__ + "." + type(value).__qualname__


def scalar(value):
    if value is pd.NA:
        return ["pd.NA"]
    if value is pd.NaT:
        return ["pd.NaT"]
    if isinstance(value, (float, np.floating)):
        return [typename(value), float(value).hex()]
    if isinstance(value, (complex, np.complexfloating)):
        return [typename(value), float(value.real).hex(), float(value.imag).hex()]
    if isinstance(value, (int, np.integer, bool, np.bool_)):
        return [typename(value), str(value)]
    if isinstance(value, (tuple, list)):
        return [typename(value), [scalar(v) for v in value]]
    return [typename(value), str(value)]


def compact(values):
    if len(values) <= 64:
        return values
    return {"length": len(values), "sha256": hashlib.sha256(json.dumps(values, ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()}


class Normalizer:
    """Memoize repeated observations only within one completed workload result."""
    def __init__(self):
        self.memo = {}
        self.dtypes = {}

    def dtype(self, value):
        if value not in self.dtypes:
            self.dtypes[value] = [typename(value), str(value)]
        return self.dtypes[value]

    def index(self, value):
        ident = id(value)
        if ident in self.memo:
            return self.memo[ident][1]
        result = {"type": typename(value), "dtype": str(value.dtype), "names": [scalar(v) for v in value.names],
                  "freq": str(getattr(value, "freqstr", None))}
        if isinstance(value, pd.DatetimeIndex):
            result["values"] = ["datetime", value.asi8.dtype.str, len(value), hashlib.sha256(value.asi8.tobytes()).hexdigest()]
        else:
            values = value.tolist()
            if len(values) > 64 and all(type(v) is str for v in values):
                result["values"] = ["builtins.str", compact(values)]
            else:
                result["values"] = [scalar(v) for v in value]
        if isinstance(value, pd.MultiIndex):
            result["levels"] = [self.index(v) for v in value.levels]
            result["codes"] = [v.tolist() for v in value.codes]
        self.memo[ident] = (value, result)  # Retain the object to prevent id reuse.
        return result

    def encode(self, value):
        if isinstance(value, pd.Index):
            return self.index(value)
        if isinstance(value, (pd.Series, pd.DataFrame)):
            ident = id(value)
            if ident in self.memo:
                return self.memo[ident][1]
            result = {"type": typename(value), "index": self.index(value.index), "attrs": self.encode(value.attrs),
                      "flags": value.flags.allows_duplicate_labels}
            if isinstance(value, pd.DataFrame):
                result["columns"] = self.index(value.columns)
                dtypes = list(value.dtypes)
            else:
                result["name"] = scalar(value.name)
                dtypes = [value.dtype]
            result["dtypes"] = compact([self.dtype(d) for d in dtypes])
            # Hash every numeric byte, including signed zero and NaN; no sampling.
            if dtypes and all(isinstance(d, np.dtype) and d == dtypes[0] and d.kind in "fciu" for d in dtypes):
                array = value.to_numpy()
                result["array"] = [array.dtype.str, list(array.shape), hashlib.sha256(array.tobytes()).hexdigest()]
            else:
                cols = [value] if isinstance(value, pd.Series) else [value.iloc[:, i] for i in range(value.shape[1])]
                result["values"] = [[scalar(v) for v in col] for col in cols]
                result["categories"] = [self.index(col.cat.categories) if isinstance(col.dtype, pd.CategoricalDtype) else None for col in cols]
                result["ordered"] = [col.cat.ordered if isinstance(col.dtype, pd.CategoricalDtype) else None for col in cols]
            self.memo[ident] = (value, result)
            return result
        if isinstance(value, dict):
            return [[scalar(k), self.encode(v)] for k, v in value.items()]
        if isinstance(value, (tuple, list)):
            return [self.encode(v) for v in value]
        return scalar(value)


def normalize(out):
    normalized = []
    normalizer = Normalizer()
    for outcome, prices, auxiliary, caught in out:
        if outcome[0] == "ok":
            result = outcome[1]
            # All attributes affected by preprocessing, plus constructor state.
            state = {k: v for k, v in vars(result).items() if k != "strategy"}
            state["strategy"] = [typename(result.strategy), result.strategy.name]
            normalized.append(["ok", normalizer.encode(state), normalizer.encode(prices), normalizer.encode(auxiliary), caught,
                               [[k, result.additional_data[k] is v] for k, v in auxiliary.items()],
                               result.dates is result.data.index])
        else:
            normalized.append([list(outcome), normalizer.encode(prices), normalizer.encode(auxiliary), caught])
    return normalized
