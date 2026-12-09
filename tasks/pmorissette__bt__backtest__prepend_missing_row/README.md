# pmorissette/bt: run time of `Backtest._prepend_missing_row`

Improve the run time (lower is better) of the code in `bt/backtest.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [pmorissette/bt](https://github.com/pmorissette/bt)
- **Original pull request:** [#654](https://github.com/pmorissette/bt/pull/654): perf(backtest): prepend float rows -- 55% less time
- **Base commit:** [`ae4d362a3ad2`](https://github.com/pmorissette/bt/commit/ae4d362a3ad2f53f4e231f3fc64378ac28b8f10f)
- **Scored files:** `bt/backtest.py`
- **Functions the pull request changed** (a hint): `Backtest._prepend_missing_row`
- **Gain of the merged pull request on this task's workload:** 1.38x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
