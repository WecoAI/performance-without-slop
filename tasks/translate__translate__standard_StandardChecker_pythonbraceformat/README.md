# translate/translate: run time of `StandardChecker.pythonbraceformat`

Improve the run time (lower is better) of the code in `translate/filters/checks/standard.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [translate/translate](https://github.com/translate/translate)
- **Original pull request:** [#6722](https://github.com/translate/translate/pull/6722): perf(checks): speed up brace checks -- 79.3% faster catalog pass
- **Base commit:** [`4d2eee68a7d8`](https://github.com/translate/translate/commit/4d2eee68a7d8ba841ab0e1b3082507ca3d4768c7)
- **Scored files:** `translate/filters/checks/standard.py`
- **Functions the pull request changed** (a hint): `StandardChecker.pythonbraceformat`
- **Gain of the merged pull request on this task's workload:** 5.24x
- **Task sets:** `pws-full`
- **Licence:** GPL-3.0. The project's licence files are in this folder (`COPYING`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
