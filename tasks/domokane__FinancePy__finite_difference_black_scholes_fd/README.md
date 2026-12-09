# domokane/FinancePy: run time of `black_scholes_fd`

Improve the run time (lower is better) of the code in `financepy/models/finite_difference.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [domokane/FinancePy](https://github.com/domokane/FinancePy)
- **Original pull request:** [#431](https://github.com/domokane/FinancePy/pull/431): perf(models): 2.2x faster black_scholes_fd (test_american_put)
- **Base commit:** [`d937b34748cf`](https://github.com/domokane/FinancePy/commit/d937b34748cf508344195d77e0fe7cb8bbb771c5)
- **Scored files:** `financepy/models/finite_difference.py`
- **Functions the pull request changed** (a hint): `black_scholes_fd`, `fd_roll_backwards`, `calculate_fd_matrix`
- **Gain of the merged pull request on this task's workload:** 2.10x
- **Task sets:** `pws-full`
- **Licence:** GPL-3.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
