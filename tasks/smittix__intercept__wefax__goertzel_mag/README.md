# smittix/intercept: run time of `_goertzel_mag`

Improve the run time (lower is better) of the code in `utils/wefax.py` without changing its output. The task is built from a pull request that the project's maintainers merged; the agent starts from the commit just before it.

- **Project:** [smittix/intercept](https://github.com/smittix/intercept)
- **Original pull request:** [#427](https://github.com/smittix/intercept/pull/427): perf(wefax): 6.7x faster tone detection, reuse SSTV goertzel_mag
- **Base commit:** [`947d7eff14dc`](https://github.com/smittix/intercept/commit/947d7eff14dc948416559de13b26fa7771bd87d9)
- **Scored files:** `utils/wefax.py`
- **Functions the pull request changed** (a hint): `_goertzel_mag`
- **Gain of the merged pull request on this task's workload:** 8.66x
- **Task sets:** `pws-full`
- **Licence:** Apache-2.0. The project's licence files are in this folder (`LICENSE`); `merged_pr.diff`, the patches under `card/` and the workload keep that licence.

`task.json` holds these fields for the tools; [docs/TASKS.md](../../docs/TASKS.md) says what the other files are.
