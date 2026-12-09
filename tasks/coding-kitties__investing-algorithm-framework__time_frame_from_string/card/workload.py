"""Workload for coding-kitties/investing-algorithm-framework::TimeFrame.from_string.

Mirrors tests/infrastructure/services/test_backtest_service.py::TestValidateAlgorithmIds::
test_validate_many_strategies_with_unique_ids: build many TradingStrategy instances whose
OHLCV DataSource is declared with a string time_frame (DataSource.__post_init__ ->
TimeFrame.from_string) and validate their algorithm ids with BacktestService.
"""
import random
import warnings

TARGET_MODULES = ["investing_algorithm_framework.domain.models.time_frame"]  # diagnostic only

# Mostly the benchmark's "2h", plus the other spellings DataSource accepts.
TIME_FRAMES = ["2h"] * 30 + [
    "2H", "1h", "1H", "4h", "4H", "6h", "8H", "12h", "12H",
    "1d", "1D", "3d", "3D", "1W", "1M", "1Y", "1m", "5m", "15m", "30m", "CURRENT",
]
# Strings that must be rejected (or are near-misses).
BAD_TIME_FRAMES = ["1w", "1y", "2D2", "", "h", "D", "current", "1 h", "2hh", "1HH", "60m", "1Mo"]
# Non-string inputs to the public static method.
NON_STR = [None, 1, 2.0, b"2h", ["2h"]]


def setup():
    global TradingStrategy, DataSource, DataType, PositionSize, Schedule, TimeUnit
    global BacktestService, TimeFrame, MagicMock, Strategy
    warnings.filterwarnings("ignore")
    from unittest.mock import MagicMock
    from investing_algorithm_framework import (
        TradingStrategy, DataSource, DataType, PositionSize, Schedule, TimeUnit,
    )
    from investing_algorithm_framework.infrastructure import BacktestService
    from investing_algorithm_framework.domain.models.time_frame import TimeFrame

    class Strategy(TradingStrategy):
        schedule = Schedule.every(2, TimeUnit.HOUR)

        def __init__(self, algorithm_id, time_frame, market="BITVAVO", symbol="BTC"):
            data_sources = [
                DataSource(
                    identifier=f"{symbol}_ohlcv",
                    data_type=DataType.OHLCV,
                    time_frame=time_frame,
                    market=market,
                    symbol=f"{symbol}/EUR",
                    pandas=True,
                )
            ]
            super().__init__(
                algorithm_id=algorithm_id,
                data_sources=data_sources,
                schedule=Schedule.every(2, TimeUnit.HOUR),
                symbols=[symbol],
                position_sizes=[
                    PositionSize(symbol=symbol, percentage_of_portfolio=50.0)
                ],
            )

        def generate_signal_series(self, data):
            return {}

    run(make_inputs(0, split="dev"))
    # Move the large post-import heap (pandas/polars/ccxt) out of the cyclic GC so
    # occasional full collections do not dominate the timed samples.
    import gc
    gc.collect()
    gc.freeze()


def _service():
    return BacktestService(
        data_provider_service=MagicMock(),
        order_service=MagicMock(),
        portfolio_service=MagicMock(),
        portfolio_snapshot_service=MagicMock(),
        position_repository=MagicMock(),
        trade_service=MagicMock(),
        configuration_service=MagicMock(),
        portfolio_configuration_service=MagicMock(),
    )


def make_inputs(seed, split="dev"):
    r = random.Random(seed if split == "dev" else seed + 100_000)
    batches = []
    for b in range(10):
        tfs = [r.choice(TIME_FRAMES) for _ in range(100)]
        batches.append(("strategies", tfs))
    bad = list(BAD_TIME_FRAMES)
    r.shuffle(bad)
    batches.append(("bad", bad))
    return batches


def _tf(x):
    return None if x is None else (type(x).__name__, x.name, x.value)


def run(inputs):
    out = []
    for kind, tfs in inputs:
        if kind == "strategies":
            res = []
            strategies = []
            for i, tf in enumerate(tfs):
                try:
                    s = Strategy(algorithm_id=f"strategy_{i}", time_frame=tf)
                except Exception as e:  # noqa: BLE001
                    res.append(("err", type(e).__name__, str(e)))
                    continue
                strategies.append(s)
                res.append(("ok", s.algorithm_id,
                            [(ds.identifier, _tf(ds.time_frame)) for ds in s.data_sources]))
            _service()._validate_algorithm_ids(strategies=strategies)
            out.append(res)
        else:
            res = []
            for tf in tfs:
                try:
                    ds = DataSource(identifier="x", data_type=DataType.OHLCV,
                                    time_frame=tf, market="BITVAVO", symbol="BTC/EUR")
                    res.append(("ok", _tf(ds.time_frame)))
                except Exception as e:  # noqa: BLE001
                    res.append(("err", type(e).__name__, str(e)))
            for v in NON_STR:
                try:
                    res.append(("ok", repr(TimeFrame.from_string(v))))
                except Exception as e:  # noqa: BLE001
                    res.append(("err", type(e).__name__, str(e)))
            out.append(res)
    return out


def normalize(out):
    def conv(x):
        if isinstance(x, (list, tuple)):
            return [conv(y) for y in x]
        return x
    return conv(out)
