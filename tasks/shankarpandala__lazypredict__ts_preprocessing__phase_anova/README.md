# shankarpandala/lazypredict: run time of `_phase_anova`

Improve the run time (lower is better) of the code in `lazypredict/ts_preprocessing.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [shankarpandala/lazypredict](https://github.com/shankarpandala/lazypredict)
- **Original pull request:** [#636](https://github.com/shankarpandala/lazypredict/pull/636): perf(ts_preprocessing): 3.2x faster detect_seasonal_period via fdtrc
- **Base commit:** [`0403266f4354`](https://github.com/shankarpandala/lazypredict/commit/0403266f4354170fc57d703577a956d592fb4dd7)
- **Scored files:** `lazypredict/ts_preprocessing.py`
- **Functions the pull request changed** (a hint): `_phase_anova`, `_seasonal_period_of`
- **Gain of the merged pull request on this task's workload:** 3.20x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
