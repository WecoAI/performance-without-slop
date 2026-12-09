# vutran1710/PyrateLimiter: throughput of `GCRA.step`

Improve the throughput (higher is better) of the code in `pyrate_limiter/abstracts/algorithm.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [vutran1710/PyrateLimiter](https://github.com/vutran1710/PyrateLimiter)
- **Original pull request:** [#328](https://github.com/vutran1710/PyrateLimiter/pull/328): perf(gcra): 1.7x faster single-rate GCRA.step (test_gcra full burst)
- **Base commit:** [`7a5ff9065804`](https://github.com/vutran1710/PyrateLimiter/commit/7a5ff906580482f75e224cf0f198d0acf13c2f58)
- **Scored files:** `pyrate_limiter/abstracts/algorithm.py`
- **Functions the pull request changed** (a hint): `GCRA.step`, `GCRA._emission_us`
- **Gain of the merged pull request on this task's workload:** 1.38x
- **Task sets:** `pws-full`
- **Licence:** MIT. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
