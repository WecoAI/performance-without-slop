# smittix/intercept: run time of `DeviceCorrelator`

Improve the run time (lower is better) of the code in `utils/correlation.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [smittix/intercept](https://github.com/smittix/intercept)
- **Original pull request:** [#444](https://github.com/smittix/intercept/pull/444): perf(correlation): 2.9x faster correlate by parsing BT devices once
- **Base commit:** [`6bd91b6a38e5`](https://github.com/smittix/intercept/commit/6bd91b6a38e5c1d2bb4a8fbe6335d5b384b091f6)
- **Scored files:** `utils/correlation.py`
- **Functions the pull request changed** (a hint): `DeviceCorrelator`, `DeviceObservation`
- **Gain of the merged pull request on this task's workload:** 2.54x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
