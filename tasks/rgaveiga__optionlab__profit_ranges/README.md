# rgaveiga/optionlab: run time of `ranges`

Improve the run time (lower is better) of the code in `optionlab/profit.py`, `optionlab/support.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [rgaveiga/optionlab](https://github.com/rgaveiga/optionlab)
- **Original pull request:** [#60](https://github.com/rgaveiga/optionlab/pull/60): perf(profit): 1.8x faster array-model run_strategy via vectorized ranges
- **Base commit:** [`8dc119ca03a1`](https://github.com/rgaveiga/optionlab/commit/8dc119ca03a1bd6167fb894691d7e6e029f2cac8)
- **Scored files:** `optionlab/profit.py`, `optionlab/support.py`
- **Functions the pull request changed** (a hint): `ranges`, `get_pop`, `_get_profit_range`
- **Gain of the merged pull request on this task's workload:** 1.93x
- **Task sets:** `pws-full`
- **Licence:** GPL-3.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
