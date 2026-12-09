# translate/translate: run time of `tsunit.getcontextname`

Improve the run time (lower is better) of the code in `translate/storage/ts2.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [translate/translate](https://github.com/translate/translate)
- **Original pull request:** [#6693](https://github.com/translate/translate/pull/6693): perf(ts2): check first child for context name, 2.5x faster .ts parsing
- **Base commit:** [`6a4234b9c87b`](https://github.com/translate/translate/commit/6a4234b9c87b945cd683610d384c0d0cf6839bc5)
- **Scored files:** `translate/storage/ts2.py`
- **Functions the pull request changed** (a hint): `tsunit.getcontextname`
- **Gain of the merged pull request on this task's workload:** 2.42x
- **Task sets:** `pws-full`
- **Licence:** GPL-3.0. The project's licence files are in this folder (`COPYING`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
