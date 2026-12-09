# translate/translate: run time of `getnumbers`

Improve the run time (lower is better) of the code in `translate/filters/decoration.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [translate/translate](https://github.com/translate/translate)
- **Original pull request:** [#6721](https://github.com/translate/translate/pull/6721): perf(getnumbers): skip scanner state checks -- 26.8% faster
- **Base commit:** [`4d2eee68a7d8`](https://github.com/translate/translate/commit/4d2eee68a7d8ba841ab0e1b3082507ca3d4768c7)
- **Scored files:** `translate/filters/decoration.py`
- **Functions the pull request changed** (a hint): `getnumbers`
- **Gain of the merged pull request on this task's workload:** 1.37x
- **Task sets:** `pws` (the main set) and `pws-full`
- **Difficulty:** medium
- **Licence:** GPL-3.0. The project's licence files are in this folder (`COPYING`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
