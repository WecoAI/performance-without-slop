# smittix/intercept: peak memory of `envelope_columns`

Improve the peak memory (lower is better) of the code in `utils/subghz_inspect.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [smittix/intercept](https://github.com/smittix/intercept)
- **Original pull request:** [#443](https://github.com/smittix/intercept/pull/443): perf(subghz): cut envelope_columns peak memory 84% on 2 s windows
- **Base commit:** [`6bd91b6a38e5`](https://github.com/smittix/intercept/commit/6bd91b6a38e5c1d2bb4a8fbe6335d5b384b091f6)
- **Scored files:** `utils/subghz_inspect.py`
- **Functions the pull request changed** (a hint): `envelope_columns`
- **Gain of the merged pull request on this task's workload:** 5.01x
- **Task sets:** `pws` (the main set) and `pws-full`
- **Difficulty:** easy
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
