# AgentEra/Agently: run time of `DataFormatter.sanitize`

Improve the run time (lower is better) of the code in `agently/utils/DataFormatter.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [AgentEra/Agently](https://github.com/AgentEra/Agently)
- **Original pull request:** [#371](https://github.com/AgentEra/Agently/pull/371): perf(sanitize): streamline nested containers -- 48% less time
- **Base commit:** [`b385ab2b8abf`](https://github.com/AgentEra/Agently/commit/b385ab2b8abfaf583d79ddbb1d5218646610a9da)
- **Scored files:** `agently/utils/DataFormatter.py`
- **Functions the pull request changed** (a hint): `DataFormatter.sanitize`
- **Gain of the merged pull request on this task's workload:** 1.97x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
