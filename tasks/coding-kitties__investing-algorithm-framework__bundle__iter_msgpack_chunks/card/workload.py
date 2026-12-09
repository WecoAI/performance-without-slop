"""Workload for coding-kitties/investing-algorithm-framework::_iter_msgpack_chunks.

Mirrors tests/infrastructure/services/test_backtest_service.py::
TestFilteredOutMetadataUpdate::test_vector_backtest_filtered_out_then_passes:
a one-year 2h vector backtest of SimpleVectorStrategy with daily snapshots
and checkpointing. The backtest itself runs once in setup(); the timed
region is the production persistence path ``Backtest.save`` ->
``save_bundle`` -> ``_atomic_write_document`` -> ``_iter_msgpack_chunks``.
"""
import atexit
import hashlib
import os
import shutil
import tempfile
from datetime import datetime, timedelta, timezone

import os as _os
from pathlib import Path as _Path


def _pristine_root(legacy):
    # 25 Nov 2026 path fix (same as the 23 Nov one): the card named an absolute baseline path. Use that path if
    # it exists, else the pristine baseline next to the tree under test, else the tree under test.
    if _os.path.isdir(legacy):
        return _Path(legacy)
    tree = _Path(_os.environ.get("PERFORMBENCH_TREE", "."))
    sib = tree.parent / "baseline"
    return sib if sib.is_dir() else tree



RESOURCE_DIR = str(_pristine_root("cache/targets/coding-kitties__investing-algorithm-"
                                  "framework__bundle__iter_msgpack_chunks/baseline") / "tests/resources")
ALGORITHM_ID = "bench001"

TARGET_MODULES = ["investing_algorithm_framework.domain.backtesting.bundle"]

_backtests = []


def _make_strategy():
    import pandas as pd
    from investing_algorithm_framework import (
        TradingStrategy, DataSource, DataType, PositionSize, Schedule,
        TimeUnit, SignalSide, signal_series_from_column,
    )

    class SimpleVectorStrategy(TradingStrategy):
        schedule = Schedule.every(2, TimeUnit.HOUR)

        def __init__(self, algorithm_id, market="BITVAVO", symbol="BTC"):
            data_sources = [DataSource(
                identifier=f"{symbol}_ohlcv", data_type=DataType.OHLCV,
                time_frame="2h", market=market, symbol=f"{symbol}/EUR",
                pandas=True,
            )]
            super().__init__(
                algorithm_id=algorithm_id, data_sources=data_sources,
                schedule=Schedule.every(2, TimeUnit.HOUR), symbols=[symbol],
                position_sizes=[
                    PositionSize(symbol=symbol, percentage_of_portfolio=50.0)
                ],
            )

        def generate_signal_series(self, data):
            for symbol in self.symbols:
                df = data[f"{symbol}_ohlcv"].copy()
                buy = pd.Series(False, index=df.index)
                buy.iloc[::10] = True
                sell = pd.Series(False, index=df.index)
                sell.iloc[5::10] = True
                df["_buy_signal"] = buy
                df["_sell_signal"] = sell
                yield signal_series_from_column(
                    df, "_buy_signal", side=SignalSide.OPEN_LONG,
                    symbol=symbol, source="test_fixture")
                yield signal_series_from_column(
                    df, "_sell_signal", side=SignalSide.CLOSE_LONG,
                    symbol=symbol, source="test_fixture")

    return SimpleVectorStrategy(algorithm_id=ALGORITHM_ID)


def setup():
    global _workdir
    from investing_algorithm_framework import (
        create_app, RESOURCE_DIRECTORY, BacktestDateRange, Study, Universe,
        BacktestWindow, BacktestEngine, BacktestRunConfiguration,
        SnapshotInterval, Backtest,
    )
    _workdir = tempfile.mkdtemp(prefix="pb_iaf_")
    atexit.register(shutil.rmtree, _workdir, ignore_errors=True)
    # App backtests create a SQLite database under RESOURCE_DIRECTORY.
    # Copy the benchmark's market data into a process-private resource root
    # so neither setup nor persistence can mutate the frozen baseline.
    resource_dir = os.path.join(_workdir, "resources")
    shutil.copytree(os.path.join(RESOURCE_DIR, "data"),
                    os.path.join(resource_dir, "data"))
    storage_dir = os.path.join(_workdir, "storage")
    os.makedirs(storage_dir)

    end_date = datetime(2024, 6, 1, tzinfo=timezone.utc)
    date_range = BacktestDateRange(
        start_date=end_date - timedelta(days=365), end_date=end_date,
        name="Test Period")
    study = Study(
        universe=Universe(market="BITVAVO", trading_symbol="EUR"),
        initial_capital=1000, risk_free_rate=0.027,
        backtest_windows=[BacktestWindow(train_range=date_range)],
        engines=[BacktestEngine.VECTOR],
    )
    # Deterministic trade/order ids so the persisted bytes are
    # reproducible across processes.
    import uuid
    import random
    from investing_algorithm_framework.infrastructure.services.backtesting \
        import vector_backtest_service, vector_native
    rng = random.Random(1234)

    def seeded_uuid4():
        return uuid.UUID(int=rng.getrandbits(128), version=4)

    saved_uuid4 = (vector_backtest_service.uuid4, vector_native.uuid4)
    vector_backtest_service.uuid4 = seeded_uuid4
    vector_native.uuid4 = seeded_uuid4
    # Capture the in-memory Backtest object the service persists.
    original_save = Backtest.save

    def capturing_save(self, *args, **kwargs):
        _backtests.append(self)
        return original_save(self, *args, **kwargs)

    Backtest.save = capturing_save
    try:
        app = create_app(config={RESOURCE_DIRECTORY: resource_dir})
        app.run_backtests(
            strategies=[_make_strategy()], study=study,
            # Strict filter as in the repo test: the strategy is filtered
            # out and the service persists it via Backtest.save.
            window_metrics_filter_function=lambda b, d: b.filter(
                lambda row: row["summary.number_of_trades_closed"] >= 1000),
            run_configuration=BacktestRunConfiguration(
                snapshot_interval=SnapshotInterval.DAILY,
                backtest_storage_directory=storage_dir,
                use_checkpoints=True,
            ),
        )
    finally:
        Backtest.save = original_save
        vector_backtest_service.uuid4, vector_native.uuid4 = saved_uuid4
    assert _backtests, "backtest was never persisted"
    global _base_metadata
    _base_metadata = dict(_backtests[-1].metadata or {})
    for backtest_run in _backtests[-1].get_all_backtest_runs():
        backtest_run.created_at = datetime(2024, 6, 2, tzinfo=timezone.utc)
    run(make_inputs(0))


def make_inputs(seed, split="dev"):
    """Seeded extra bundle metadata covering the msgpack leaf types."""
    import random
    r = random.Random(seed if split == "dev" else seed + 100_000)
    extra = {"bench_seed": seed}
    for i in range(32):
        extra[f"k{i}"] = r.choice([
            r.randint(-2 ** 40, 2 ** 40), r.random() * 1e6, r.random() < 0.5,
            None, "s" * r.randint(0, 40), bytes(r.randrange(256)
                                               for _ in range(r.randint(0, 64))),
            [r.randint(-300, 300) for _ in range(r.randint(0, 8))],
            (r.random(), str(r.random())),
            {"nested": {"v": r.randint(0, 2 ** 20), "w": [None, True]}},
        ])
    return {"metadata": extra}


def run(inputs):
    from investing_algorithm_framework.domain.backtesting.bundle import (
        save_bundle,
    )
    backtest = _backtests[-1]
    backtest.metadata = {**_base_metadata, **inputs["metadata"]}
    out_dir = tempfile.mkdtemp(dir=_workdir)
    try:
        try:
            path = save_bundle(backtest, out_dir, merge=False)
        except Exception as exc:  # pragma: no cover - reported as result
            return {"error": type(exc).__name__, "msg": str(exc)}
        with open(path, "rb") as fh:
            blob = fh.read()
        return {"name": os.path.basename(path), "blob": blob}
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)


def normalize(out):
    if "error" in out:
        return out
    blob = out["blob"]
    # Compressed bytes, plus the decompressed msgpack stream, must match
    # the unmodified writer exactly.
    import zstandard
    raw = zstandard.ZstdDecompressor().stream_reader(blob[8:]).read()
    return {
        "name": out["name"],
        "header": blob[:8].hex(),
        "size": len(blob),
        "sha256": hashlib.sha256(blob).hexdigest(),
        "raw_size": len(raw),
        "raw_sha256": hashlib.sha256(raw).hexdigest(),
    }
