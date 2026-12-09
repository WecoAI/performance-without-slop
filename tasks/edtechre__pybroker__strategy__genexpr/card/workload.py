"""Workload for edtechre/pybroker::<genexpr> (src/pybroker/strategy.py:152).

Mirrors benchmarks.bench_backtest.BacktestBarLoop.time_backtest_bar_loop: a noop
execution over 50 symbols x 504 business days driven through
BacktestMixin.backtest_executions (which calls _date_to_active_syms). A small
ragged-calendar backtest with a recording/trading exec fn is appended so the
misaligned branch and per-bar symbol order stay observable.
"""
from collections import defaultdict

import numpy as np
import pandas as pd

TARGET_MODULES = ["pybroker.strategy"]   # diagnostic only


def _synthetic_ohlcv(n_symbols, n_days, seed):
    # Same construction as benchmarks/bench_backtest.py::_synthetic_ohlcv.
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2015-01-02", periods=n_days, freq="B")
    rows = []
    for sym_idx in range(n_symbols):
        sym = f"SYM{sym_idx:03d}"
        price = 100.0 + rng.standard_normal(n_days).cumsum() * 0.5
        high = price + rng.uniform(0.1, 1.0, n_days)
        low = price - rng.uniform(0.1, 1.0, n_days)
        open_ = price + rng.uniform(-0.5, 0.5, n_days)
        volume = rng.integers(1_000, 100_000, n_days).astype(float)
        for i, d in enumerate(dates):
            rows.append((d, open_[i], high[i], low[i], price[i], volume[i], price[i], sym))
    return pd.DataFrame(
        rows,
        columns=["date", "open", "high", "low", "close", "volume", "vwap", "symbol"],
    )


def _noop_exec_fn(_ctx):
    pass


def setup():
    global pybroker, Execution, BacktestMixin, BacktestSettings, StrategyConfig, Portfolio
    import pybroker
    from pybroker import StrategyConfig
    from pybroker.portfolio import Portfolio
    from pybroker.strategy import BacktestMixin, BacktestSettings, Execution
    np.random.seed(42)
    pybroker.clear_params()
    pybroker.disable_logging()
    pybroker.disable_progress_bar()
    run(make_inputs(0, split="dev"))


def make_inputs(seed, split="dev"):
    big = _synthetic_ohlcv(n_symbols=50, n_days=252 * 2, seed=42 + seed)
    small = _synthetic_ohlcv(n_symbols=6, n_days=60, seed=7 + seed)
    rng = np.random.default_rng(1234 + seed)
    # Ragged calendars: each symbol misses a different random subset of bars.
    keep = np.ones(len(small), dtype=bool)
    for k in range(6):
        idx = rng.choice(60, size=3 + 2 * k, replace=False) + 60 * k
        keep[idx] = False
    ragged = small[keep].reset_index(drop=True)
    return {"big": big, "ragged": ragged}


def _backtest(df, fn):
    symbols = sorted(df["symbol"].unique().tolist())
    execution = Execution(
        id=1,
        symbols=frozenset(symbols),
        fn=fn,
        model_names=frozenset(),
        indicator_names=frozenset(),
    )
    portfolio = Portfolio(cash=100_000, record_portfolio_bars=False, record_position_bars=False)
    ret = BacktestMixin().backtest_executions(
        config=StrategyConfig(max_long_positions=3),
        executions={execution},
        before_exec_fn=None,
        after_exec_fn=None,
        backtest_settings=BacktestSettings(),
        rotation_sizer=None,
        sessions=defaultdict(dict),
        models={},
        indicator_data={},
        test_data=df,
        portfolio=portfolio,
        exit_dates={},
    )
    return ret, portfolio


def run(inputs):
    calls = []

    def rec_fn(ctx):
        calls.append((ctx.symbol, str(ctx.dt), float(ctx.close[-1]), len(ctx.close)))
        pos = ctx.long_pos()
        if pos is None:
            ctx.buy_shares = 10
            ctx.score = float(ctx.close[-1])
        elif len(ctx.close) % 7 == 0:
            ctx.sell_all_shares()

    big_ret, big_pf = _backtest(inputs["big"], _noop_exec_fn)
    try:
        r_ret, r_pf = _backtest(inputs["ragged"], rec_fn)
        ragged = {
            "ret": sorted(r_ret.keys()),
            "calls": calls,
            "cash": str(r_pf.cash),
            "equity": str(r_pf.equity),
            "orders": [repr(o) for o in r_pf.orders],
            "trades": [repr(t) for t in r_pf.trades],
            "long_positions": sorted((s, repr(p)) for s, p in r_pf.long_positions.items()),
        }
    except Exception as e:  # keep exceptions observable
        ragged = {"exc": type(e).__name__, "msg": str(e), "calls": calls}
    return {
        "big": {
            "ret_type": type(big_ret).__name__,
            "ret": sorted(big_ret.keys()),
            "cash": str(big_pf.cash),
            "equity": str(big_pf.equity),
            "orders": len(big_pf.orders),
            "trades": len(big_pf.trades),
        },
        "ragged": ragged,
    }


def normalize(out):
    return out
