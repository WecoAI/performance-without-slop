# smittix/intercept: peak allocated memory of `read_iq_window`

Improve the peak allocated memory (lower is better) of the code in `utils/subghz_inspect.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [smittix/intercept](https://github.com/smittix/intercept)
- **Original pull request:** [#425](https://github.com/smittix/intercept/pull/425): perf(subghz): halve read_iq_window peak memory (64.1 MB -> 32.0 MB)
- **Base commit:** [`947d7eff14dc`](https://github.com/smittix/intercept/commit/947d7eff14dc948416559de13b26fa7771bd87d9)
- **Scored files:** `utils/subghz_inspect.py`
- **Functions the pull request changed** (a hint): `read_iq_window`
- **Gain of the merged pull request on this task's workload:** 2.00x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
