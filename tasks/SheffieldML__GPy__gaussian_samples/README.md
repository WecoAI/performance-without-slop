# SheffieldML/GPy: run time of `Gaussian.samples`

Improve the run time (lower is better) of the code in `GPy/likelihoods/gaussian.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [SheffieldML/GPy](https://github.com/SheffieldML/GPy)
- **Original pull request:** [#1272](https://github.com/SheffieldML/GPy/pull/1272): perf(gaussian): reuse sample scale -- 75% less time
- **Base commit:** [`dc38124abf74`](https://github.com/SheffieldML/GPy/commit/dc38124abf746b98a61a9b65ca06033193dc2eb8)
- **Scored files:** `GPy/likelihoods/gaussian.py`
- **Functions the pull request changed** (a hint): `Gaussian.samples`
- **Gain of the merged pull request on this task's workload:** 80.10x
- **Task sets:** `pws-full`
- **Licence:** BSD-3-Clause. The project's licence files are in this folder (`LICENSE.txt`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
